"""Навигация в чате отправителя. Контент общих страниц не содержит личных данных."""

import asyncio
import hashlib
import re
import secrets
from contextlib import suppress
from contextvars import ContextVar
from dataclasses import dataclass, field
from pathlib import Path

import desk
import richui as ui
from modules import DEMOS, OPS

ENTRIES = {
    "notify",
    "codex",
    "modules",
    "modlink",
    "menu",
    "start",
    "ai",
    "tools",
    "desk",
    "memo",
    "settings",
    "params",
    "models",
    "providers",
    "health",
    "commands",
    "help",
    "mimic",
    "art",
    "files",
    "vps",
    "status",
    "file",
    "img",
    "notes",
    "tasks",
    "jobs",
    "pick",
    "dialog",
    "business",
    "today",
    "week",
}
pending = {}
buttons = {}
inputs = {}
active = ContextVar("active_inline", default=None)
cover_lock = asyncio.Lock()


@dataclass
class Session:
    chat: int
    until: float
    source: int
    ref: str = field(default_factory=lambda: "inline:" + secrets.token_urlsafe(15))
    inline_id: str = ""
    instance: str = ""
    busy: bool = False
    posted: bool = False
    sending: bool = False
    posted_id: int = 0
    topic: int = 0
    detail: str = ""
    offset: int = 0
    keys: set = field(default_factory=set)
    generation: int = 0


def clean(now):
    for k, (session, _, _) in list(buttons.items()):
        if session.until <= now:
            buttons.pop(k, None)
    for k, (until, _, _) in list(inputs.items()):
        if until <= now:
            inputs.pop(k, None)


def expire(session):
    for k in session.keys:
        buttons.pop(k, None)
    session.keys.clear()


async def configure(app, me):
    app.put("inline_name", me["username"])

    async def set_field(method, **kw):
        try:
            await asyncio.wait_for(app.bot(method, **kw), 6)
            return True
        except (OSError, ValueError, app.Error, app.aiohttp.ClientError):
            return False

    enabled = me.get("supports_inline_queries", False)
    # Настроить режим повторно при смене бота или версии интерфейса.
    if not enabled or app.get("inline_setup") != [me["id"], app.VERSION]:
        ok = await set_field(
            "setMySettings",
            supports_inline_queries=True,
            inline_query_placeholder="Открыть меню",
            callback_query_mode="default",
        )
        if ok:
            app.put("inline_setup", [me["id"], app.VERSION])
        enabled = enabled or ok
    app.put("inline_status", "готово" if enabled else "Включи /setinline в @BotFather")
    named = me.get("first_name") == ui.BRAND or await set_field(
        "setMyName", name=ui.BRAND
    )
    if app.get("name_ru") != [me["id"], ui.BRAND] and await set_field(
        "setMyName", name=ui.BRAND, language_code="ru"
    ):
        app.put("name_ru", [me["id"], ui.BRAND])
    app.put("brand_status", "готово" if named else "Проверь имя в @BotFather")


_banner_cache = (None, None, "")


async def banner_data():
    global _banner_cache
    file = Path("banner.jpg")
    try:
        stat = file.stat()
        if stat.st_size > 15 * 1024**2:
            return None, ""
        key = (stat.st_dev, stat.st_ino, stat.st_mtime_ns, stat.st_size)
        if _banner_cache[0] != key:
            body = await asyncio.to_thread(file.read_bytes)
            _banner_cache = (key, body, hashlib.sha256(body).hexdigest())
        return _banner_cache[1:]
    except OSError:
        return None, ""


async def cover_id(app):
    # Inline API принимает только уже загруженное медиа. При первом запуске
    # получаем file_id через тихую отправку владельцу, затем снимаем фото.
    cover, digest = await banner_data()
    if not cover:
        return None
    key = f"banner:{app.bot_id}:" + digest
    async with cover_lock:
        cached = app.get(key)
        if cached:
            return cached
        try:
            msg = await asyncio.wait_for(
                app.bot(
                    "sendPhoto",
                    chat_id=app.OWNER,
                    photo="attach://banner",
                    disable_notification=True,
                    _cover=cover,
                ),
                8,
            )
            fid = ui.photo_id(msg)
            if fid:
                app.put(key, fid)
            with suppress(app.Error, OSError, app.aiohttp.ClientError, ValueError):
                await asyncio.wait_for(
                    app.bot(
                        "deleteMessage", chat_id=app.OWNER, message_id=msg["message_id"]
                    ),
                    3,
                )
            return fid
        except (app.Error, OSError, app.aiohttp.ClientError, ValueError, KeyError):
            return None


async def answer(app, q):
    if q.get("from", {}).get("id") != app.OWNER:
        return
    item = pending.pop(q.get("query"), None)
    if not item:
        return
    result_id, rich = item
    body = {
        "type": "article",
        "id": result_id,
        "title": ui.BRAND,
        "input_message_content": {"rich_message": rich},
    }
    params = {
        "inline_query_id": q["id"],
        "results": [body],
        "cache_time": 0,
        "is_personal": True,
    }
    try:
        await app.bot("answerInlineQuery", **params)
    except app.Remote as exc:
        if exc.status != 400 or not rich.get("media"):
            raise
        body["input_message_content"]["rich_message"] = strip_cover(rich)
        await app.bot("answerInlineQuery", **params)


def strip_cover(rich):
    return {
        "skip_entity_detection": True,
        "html": rich["html"].replace('<img src="tg://photo?id=cover"/>', ""),
    }


# В общих чатах показываем только статические заголовки и кнопки. Значения
# и подписи из БД открываются владельцу через answerCallbackQuery.
SAFE = (
    {
        "Мониторинг",
        "Диалоги",
        "Задать вопрос",
        "Создать файл",
        "Сохранить файлом",
        "Повторить",
        "Продолжить",
        "Сменить модель",
        "Модели",
        "Параметры",
        "Настройки",
        "Звук",
        "Параметры ИИ",
        "Состояние",
        "Проверить кнопки",
        "Провайдеры",
        "Справка",
        "Telegram Business",
        "Заметки",
        "Проверить",
        "Удалить",
        "Добавить",
        "Ключ",
        "Сменить ключ",
        "Ключ API",
        "Отключить",
        "Включить",
        "Переименовать",
        "Настроить",
        "Статус моделей",
        "Список сервисов",
        "Подключить API",
        "Kaminet",
        "Другой API",
        "Проверить сейчас",
        "Поиск",
        "Найти",
        "Дальше →",
        "← Раньше",
        "←",
        "→",
        "Статус",
        "Сбросить",
        "Обновить",
        "Обновить модели",
        "Функции",
        "Уточнить возможности",
        "Настройки сервиса",
        "Тестовый запрос",
        "Один запрос",
        "Каждые 10 минут",
        "Отключить автотест",
        "Выбрать",
        "Роли моделей",
        "Доступ",
        "Сервис",
        "Модель",
        "Создать",
        "Создать картинку",
        "Размер",
        "Качество",
        "Записать",
        "Напомнить",
        "Задания",
        "Запланировать отправку",
        "Сегодня",
        "Неделя",
        "Задачи",
        "Статистика",
        "Непрочитанные",
        "Закладки",
        "Шаблоны",
        "Повторения",
        "25 минут",
        "Каталог",
        "Открыть",
        "Изменить",
        "Подтвердить",
        "Отмена",
        "Выключить везде",
        "Создать копию",
        "Состояние сервисов",
        "Отключить автоответы везде",
        "Копия базы",
        "Разбор ИИ",
        "Рестарт бота",
        "Вопрос об этом VPS",
        "Изменить инструкцию",
        "Цены",
        "Инструкция",
        "Голос",
        "Распознавание",
        "Озвучка",
        "Редактор",
        "Перевод (язык и текст)",
        "Пересказ",
        "Варианты ответа",
        "Озвучить",
        "Расшифровать",
        "Сохранить",
        "Извлечь звук",
        "Стикер",
        "Сжать",
        "PDF",
        "Удалить фон",
        "DOCX",
        "XLSX",
        "JSON",
        "MD",
        "CSV",
        "TXT",
        "Сохранить последний ответ",
        "Скачать",
        "Найти команду",
        "Все команды",
        "Мой день",
        "Запустить",
        "Новая задача",
        "На паузу",
        "Черновики",
        "Автоответы",
        "Сменить",
        "Профиль",
        "Изучить",
        "Предпросмотр",
        "Остановить",
        "Назад к списку",
        "Память",
        "Очистить",
        "Экспорт",
        "Отправить",
        "Готово",
        "Проверить чат",
        "Удалить ключ",
        "Настроить модели",
        "Удаление фона",
        "Новый сервис",
        "Данные",
        "Подключить",
        "Другой вопрос",
        "К модели",
        "Возможности",
        "Сменить адрес",
        "Ключи API",
        "Всё меню",
        "Мои записи",
        "Настройки ИИ",
        "Подробнее",
        "Получить форму",
        "Показать",
        "Заменить",
        "Авторизация",
        "Выбрать чат",
    }
    | {n for n, _ in ui.HOME}
    | set(desk.GROUPS)
    | {"." + k for k in desk.CAT}
)
SAFE.update(ui.CAPS.values())
SAFE.update({"✓ " + x for x in ui.CAPS.values()})
SAFE.update({"Выбрать · " + x for x in ui.ROLES.values()})
SAFE.update(
    [
        "Выбрать чат",
        "Журнал",
        "Отключить везде",
        "Настроить авто",
        "Пауза",
        "Возобновить",
        "Выключить",
        "Исключить",
        "Забыть",
        "✓ Черновики",
        "Контекст",
        "Токены",
        "Запросы",
        "Бюджет",
        "Тихие часы",
        "Глубина",
        "Дней",
        "Текст",
        "Речь",
        "Этот чат",
        "Выбрать модель",
        "Другие чаты",
        "Сохранить последний ответ",
        "Сбросить фильтр",
        "Отключить автотест",
        "Ввод",
        "Подключить провайдера",
    ]
)
SAFE.update(
    {
        "Ответы в чате",
        "Здесь",
        "✓ Здесь",
        "В личку бота",
        "✓ В личку бота",
        "Очистить контекст",
        "Готовые примеры",
        "Библиотека",
        "Новый модуль",
        "Задать имя",
        "Файл .py или JSON",
        "Установить",
        "Экспорт JSON",
        "Отменить шаг",
        "К установке",
        "Изменения",
        "Перевод",
        "Без ИИ",
        "Файлы",
        "Калькулятор",
        "Время",
        "Объём текста",
        "Ключевые слова",
        "Выжимка",
        "Остановить задачи",
        "Активные чаты",
        "Отключить везде",
        "Обработка текста",
        "Работа с файлами",
        "Общая модель",
        "Остановить",
        "Фильтр",
        "Тесты",
        "Ответов в час",
        "Температура",
        "Модель для чата",
        "Обновить все",
        "В каталоге",
        "Вне каталога",
        "Список моделей",
        "Доступны",
        "Архив",
        "Новые",
        "Выбыли",
    }
)
SAFE.update(OPS.values())
SAFE.update(
    [
        "Своё значение",
        "Изучить все",
        "Сменить канал",
        "Выполненные",
        "Просроченные",
        "Напоминания",
        "Другой запрос",
        "Возобновить",
        "Вернуть в список",
    ]
)
SAFE.update(v["name"] for v in DEMOS)
SAFE.update(
    {
        "Система",
        "Обработка",
        "Исключения",
        "Личное",
        "Медиа",
        "Расписание",
        "Утилиты",
        "Антимут",
        "Codex",
        "Напрямую",
        "Через Codex",
        "ИИ и модели",
        "VPS",
        "Мой стиль",
        "Модули",
        "Команды",
        "Картинки",
    }
)
SAFE.update(
    mark + label
    for mark in ("● ", "○ ")
    for label in ("Упоминания", "Ответы", "Удаления")
)
SAFE.update(
    mark + label
    for mark in ("", "✓ ")
    for label in ("Включено", "Один раз", "Выключено")
)
HEADERS = SAFE | {
    ui.BRAND,
    "🏴‍☠️ Inhuman · ИИ",
    "🖥 VPS",
    "🎨 Картинки",
    "Инструменты",
    "Записи",
    "Мой календарь",
    "Параметры ИИ",
    "Сохранить ответ",
    "🌐 Провайдеры",
    "📶 Мониторинг",
    "Изображения",
    "Справка · Inhuman",
    "Подключить провайдера",
    "Создать файл",
    "Сделать копию базы?",
    "Перезапустить бота?",
    "Перезапускаю Inhuman",
    "Копия готова",
    "✓ Кнопка работает",
    "Проверить модель?",
    "Модели по назначению",
    "Сохранено",
    "Безопасный ввод",
    "Ключ сохранён",
    "Проверка ключа",
    "Ответ",
    "Ввод",
    "Изучить все личные чаты?",
    "Настройки модели",
    "Очистить контекст?",
    "Удалить модуль?",
    "Изменения каталога",
    "Остановить все текущие запросы?",
    "Отключить автоответы во всех чатах?",
    "Отключить сводку дня?",
    "Отправить записи в личку бота?",
    *desk.CAT.values(),
    *ui.PATHS,
}


def public_model(label):
    import replyhub

    name = str(label)
    if (
        not name
        or len(name) > 300
        or replyhub.SECRET.search(name)
        or re.search(r"[\x00-\x1f\u202a-\u202e\u2066-\u2069]", name)
    ):
        return "Модель"
    return name


SAFE.update(
    {
        "Автотесты",
        "Проверять все",
        "Выключить все",
        "Поток · вкл.",
        "Поток · выкл.",
        "Из GitHub",
        "Файл .py или JSON",
        "Проверить базу",
        "Обслуживание",
        "Освободить память",
        "Сжать журнал",
        "Обновить каталог",
        "Проверить сейчас",
        "Автотесты моделей",
        "Составить отчёт",
        "Отменить ход",
    }
)
SAFE.update(
    {"Службы", "Службы VPS", "Обслужить базу?", "Освободить память бота?", "Отчёт VPS"}
)
SAFE.update({"Список мутов", "Список мутов пуст", "Модерация", "Выбрать по ID"})
HEADERS.update(SAFE)


def protect(title, rows, info, facts):
    public_title = title if title in HEADERS else ui.BRAND
    details = [] if title == public_title else [str(title)]
    clean_rows = []
    shortcuts = []
    for label, value in facts:
        if isinstance(value, ui.InlineAction):
            name = label if label in SAFE else value.label
            if label == "Модель" and value.action.startswith("models "):
                name = public_model(value.label)
            shortcuts.append(("", name, value.action))
        details.append(str(label) + " · " + str(value))
    if info:
        details.append(info)
    for i, (label, name, action) in enumerate([*shortcuts, *rows], 1):
        caption = str(name)
        if action.startswith(("peerchange ", "copyset ", "peerpanel ")):
            pass
        elif action.startswith("tune ") and len(action.split()) == 3:
            caption = action.split()[2]
        elif action.startswith("module "):
            details.append(f"{i}. {name}")
            caption = "Модуль " + str(i)
        elif action.startswith(("modelsview ", "provider ")) and " · " in caption:
            caption = "Сервис № " + str(i)
            details.append(f"{i}. {name}")
        elif action.startswith(("modelinfo ", "model ")):
            caption = public_model(name)
            details.append(f"{i}. {name}")
        elif action.startswith("models ") and caption not in SAFE:
            caption = (
                public_model(name) if not caption.startswith(("←", "→")) else caption
            )
        elif caption not in SAFE:
            details.append(f"{i}. {label} {caption}".strip())
            caption = f"№ {i}"
        elif label:
            details.append(f"{i}. {label} · {caption}")
        clean_rows.append(("", caption, action))
    detail = "\n".join(details)
    if detail:
        clean_rows.insert(0, ("", "Мои данные", "_detail"))
    return public_title, clean_rows, detail[:24000]


async def verify(app):
    # Возвращаем ответ inline через настоящий канал Bot API и MTProto, не выбирая результат.
    from telethon.tl.types import BotInlineMessageRichMessage

    query = secrets.token_urlsafe(21)
    rid = secrets.token_urlsafe(12)
    rich, _ = ui.render(ui.BRAND, [("", n, a) for n, a in ui.HOME], None)
    pending[query] = (rid, rich)
    try:
        results = await asyncio.wait_for(
            app.user.inline_query(
                "@" + app.get("inline_name"), query, entity=app.OWNER
            ),
            13,
        )
        app.check(
            query not in pending
            and any(
                x.result.id == rid
                and isinstance(x.result.send_message, BotInlineMessageRichMessage)
                for x in results
            ),
            "Нет Rich Message в ответе inline.",
        )
    finally:
        pending.pop(query, None)


async def post(app, session, rich):
    name = app.get("inline_name")
    app.check(name, "Бот ещё запускается.")
    query = secrets.token_urlsafe(21)
    rid = secrets.token_urlsafe(12)
    try:
        pending[query] = (rid, rich)
        results = await asyncio.wait_for(
            app.user.inline_query("@" + name, query, entity=session.chat), 18
        )
        chosen = next((x for x in results if x.result.id == rid), None)
        app.check(chosen and query not in pending, "Нет результата меню.")
        session.sending = True
        sent = await asyncio.wait_for(
            chosen.click(entity=session.chat, reply_to=session.source, silent=True), 20
        )
        session.posted_id = getattr(sent, "id", 0) or 0
        session.posted = True
        app.put("inline_status", "готово")
    finally:
        pending.pop(query, None)


async def show(app, title, rows, back, info, facts, live=""):
    session = active.get()
    detail = ""
    if session.chat != app.OWNER:
        model_header = (
            public_model(title)
            if live.startswith("modelinfo ")
            else (
                "Модели" if live.startswith(("modelsview ", "modelarchive ")) else None
            )
        )
        title, rows, detail = protect(title, rows, info, facts)
        title = model_header or title
        info, facts = "", ()
    if session.chat != app.OWNER and title == "Спросить":
        info = "Напиши .ask и вопрос или ответь на панель после выбора «Задать вопрос»."
    if session.chat != app.OWNER and title == "Автотесты моделей":
        info = "Проверки могут быть платными. Перед включением открой «Мои данные»."
    rich, actions = ui.render(title, rows, back, info, await cover_id(app), facts)
    if not session.posted:
        await post(app, session, rich)
    else:
        app.check(session.inline_id, "Открой панель командой .menu.")
        try:
            await app.bot(
                "editMessageText",
                inline_message_id=session.inline_id,
                rich_message=rich,
            )
        except app.Remote as exc:
            if exc.status != 400 or not rich.get("media"):
                raise
            await app.bot(
                "editMessageText",
                inline_message_id=session.inline_id,
                rich_message=strip_cover(rich),
            )
    expire(session)
    session.detail = detail
    session.offset = 0
    session.generation += 1
    session.until = app.monitor.redrawing.get() or app.now() + 900
    app.monitor.track(session.ref, live, session.until, session)
    for key, action in actions.items():
        session.keys.add(key)
        buttons[key] = (session, action, app.binding(action))
    return session.ref


async def send(app, chat, mid, line, topic=0):
    session = Session(chat, app.now() + 900, mid, topic=topic)
    token = active.set(session)
    try:
        action = {"ask": "askpanel", "img": "art", "dialog": "dialog list"}.get(
            line, line
        )
        await app.command(action, chat)
        if line == "ask" and session.posted_id:
            inputs[chat] = (app.now() + 300, "ask", session)
    except Exception as exc:  # noqa: BLE001 — без повторной отправки при неоднозначном результате
        expire(session)
        app.put("inline_status", "Ошибка · " + type(exc).__name__)
        with suppress(Exception):
            await app.alerts.send(
                app,
                chat,
                "Меню недоступно. Проверь inline-режим бота и разрешения чата. Повторить — .menu",
                reply_to=mid,
                silent=True,
            )
    finally:
        active.reset(token)


def run(app, session, action, obj=None):
    if session.busy:
        return False
    session.busy = True

    async def work():
        if (
            action in ("cancelnow", "cancel")
            or action.startswith("halt ")
            or action in ("mimic stopall", "stopall")
            or action.endswith(" mimic stopall")
        ):
            return await app.dispatch(
                "cancel" if action == "cancelnow" else action, session.chat, obj
            )
        if app.parts(action)[0] in (
            "menu",
            "status",
            "settings",
            "ai",
            "tools",
            "models",
            "providers",
            "desk",
            "memo",
            "commands",
            "section",
            "vpsconfirm",
        ):
            return await app.command(action, session.chat, obj)
        async with app.locks:
            return await app.command(action, session.chat, obj)

    tok = active.set(session)
    origin = ui.origin.set(session.ref)
    try:
        ok = app.submit(
            work(),
            long=action.endswith("learn all"),
            on_done=lambda: setattr(session, "busy", False),
        )
        if not ok:
            session.busy = False
        return ok
    finally:
        active.reset(tok)
        ui.origin.reset(origin)


def bound(app, session, action):
    ctx = active.set(session)
    try:
        return app.binding(action)
    finally:
        active.reset(ctx)


async def callback(app, q):
    if q.get("from", {}).get("id") != app.OWNER:
        return
    key = q.get("data")
    hit = buttons.get(key)
    iid = q.get("inline_message_id")
    instance = q.get("chat_instance", "")

    async def ack(text=""):
        params = {"callback_query_id": q["id"]}
        if text:
            params.update(text=text[:180], show_alert=True)
        with suppress(Exception):
            await asyncio.wait_for(app.bot("answerCallbackQuery", **params), 2)

    if not hit or not iid or q.get("message"):
        return await ack("Обнови меню командой .menu")
    session, action, binding = hit
    if (
        session.until <= app.now()
        or session.inline_id not in ("", iid)
        or session.instance not in ("", instance)
        or binding != bound(app, session, action)
    ):
        return await ack("Обнови меню командой .menu")
    session.inline_id = iid
    session.instance = instance
    app.put("callback_ok", app.now())
    app.put("inline_callback_ok", app.now())
    if action == "_detail":
        start = session.offset
        piece = session.detail[start : start + 152]
        session.offset = (
            start + len(piece) if start + len(piece) < len(session.detail) else 0
        )
        return await ack(piece + ("\nЕщё → нажми снова" if session.offset else ""))
    if action.startswith("halt "):
        await ack()
        tok = active.set(session)
        try:
            return await app.dispatch(action, session.chat)
        finally:
            active.reset(tok)
    if action in ("mimic stopall", "stopall") or action.endswith(" mimic stopall"):
        await ack()
        tok = active.set(session)
        try:
            return await app.dispatch(action, session.chat)
        finally:
            active.reset(tok)
    if session.busy:
        return await ack("Завершаю предыдущее действие.")
    if action.startswith("input "):
        cmd = action.partition(" ")[2]
        inputs[session.chat] = (app.now() + 300, cmd, session)
        if cmd == "modupload":
            return await ack(
                "Пришли .py или .json без подписи в личку бота. В Избранном можно ответить файлом на эту панель."
            )
        actual = cmd.removeprefix("target " + str(session.chat) + " ")
        publish = (
            session.chat != app.OWNER
            and not app.get("reply_private:" + str(session.chat), False)
            and (app.parts(actual)[0] in app.replyhub.HERE or actual.startswith("x_"))
        )
        helptext = "Ответь на это меню сообщением."
        if actual in ("ask", "ai"):
            helptext = "Ответь на меню или напиши .ask и вопрос."
        if publish:
            helptext += " Ответ увидит весь чат."
        else:
            helptext += " Личные данные вводи у бота."
        return await ack(ui.prompt(cmd)[:88] + "\n" + helptext)
    inputs.pop(session.chat, None)
    if not run(app, session, action):
        return await ack("Очередь заполнена.")
    buttons.pop(key, None)
    return await ack()
