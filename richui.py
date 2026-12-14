"""Разметка Rich Messages. Все надписи и значения экранируются здесь."""

import html
import secrets
from contextvars import ContextVar
from dataclasses import dataclass

BRAND = "🏴‍☠️ Inhuman userbot"
HOME = [
    ("Спросить", "askpanel"),
    ("ИИ и модели", "ai"),
    ("Мой день", "desk"),
    ("Уведомления", "notify"),
    ("Инструменты", "tools"),
    ("Настройки", "settings"),
]
# Пути — только статические маркеры разделов. Динамические имена здесь не используются.
PATHS = {
    "Уведомления": "inbox",
    "Сообщение удалено": "inbox",
    "Тебя упомянули": "inbox",
    "Ответ тебе": "inbox",
    "Исключения": "inbox/mute",
    "Антимут": "dot",
    "Модерация": "chat",
    "Список мутов": "chat/mutes",
    "Список мутов пуст": "chat/mutes",
    "Система": "sys",
    "Codex": "sys/codex",
    "Расписание": "day/time",
    "Личное": "day/files",
    "Утилиты": "tools/local",
    "Медиа": "tools/media",
    "Текст": "tools/text",
    "Работа с ИИ": "ai",
    "Спросить": "ask",
    "ИИ и модели": "ai",
    "Диалоги": "ai/history",
    "Картинки": "image",
    "Мой стиль": "style",
    "Мой день": "day",
    "Задачи": "day/tasks",
    "Инструменты": "tools",
    "Модули": "modules",
    "Библиотека": "modules/lib",
    "Новый модуль": "modules/new",
    "Команды": "bin",
    "VPS": "sys",
    "Службы VPS": "sys/services",
    "Отчёт VPS": "sys/report",
    "Обслуживание": "sys/maintenance",
    "Автотесты моделей": "ai/tests",
    "Модели": "ai/models",
    "Настройки": "config",
    "Параметры ИИ": "ai/config",
    "Провайдеры": "ai/providers",
    "Мониторинг": "ai/status",
    "Модели по назначению": "ai/models",
    "Ключи API": "config/keys",
    "Состояние": "sys/status",
    "Звук": "audio",
    "Записи": "notes",
    "Создать файл": "files",
    "Автоответы": "style/config",
    "Ответы в чате": "config/reply",
    "Изменения каталога": "ai/diff",
    "Подключить провайдера": "ai/connect",
    "Цены": "ai/cost",
    "Справка": "man",
    "Обработка текста": "tools/text",
    "Работа с файлами": "tools/files",
}


def tone(action, nav=False):
    if action.startswith("peerchange "):
        return "danger" if action.endswith(" off") else "success"
    if action.startswith("copyset "):
        return {"on": "success", "off": "danger"}.get(action.split()[1], "")
    if (
        nav
        or action.startswith(("modremove ", "wipeok ", "halt ", "mute ", "vpsconfirm "))
        or action.endswith(" remove-confirm")
    ):
        return "danger"
    if action.startswith(("modinstall ", "confirm ", "modpreview ", "unmute ")):
        return "success"
    if action.startswith("alertset "):
        return "success" if action.endswith(" off") else ""
    return ""


# Цвет задаётся целой строке. Остальные действия сохраняют цвет темы клиента.
ACCENT = {
    BRAND: ("primary", "success"),
    "Спросить": ("primary",),
    "ИИ и модели": ("primary",),
    "Инструменты": ("primary",),
    "Настройки": ("primary",),
    "Мой день": ("success",),
    "Модули": ("primary",),
    "Провайдеры": ("primary",),
    "Картинки": ("primary",),
    "Создать файл": ("primary",),
    "Расписание": ("success",),
    "Мой стиль": ("primary",),
    "Медиа": ("primary",),
    "Система": ("primary",),
    "VPS": ("primary",),
    "Текст": ("primary",),
}

# Статические варианты удобны с мобильного. Собственное значение вводится отдельно.
PRESETS = {
    "context": ("Контекст", 6, ["1", "3", "6", "10", "15", "20"], "params"),
    "tokens": (
        "Токены",
        1000,
        ["256", "512", "1000", "2048", "4096", "8192"],
        "params",
    ),
    "temperature": (
        "Температура",
        0.7,
        ["0", "0.2", "0.5", "0.7", "1", "1.5"],
        "params",
    ),
    "limit": ("Запросы", 50, ["0", "10", "25", "50", "100", "250"], "params"),
    "budget": ("Бюджет", 0, ["0", "10", "25", "50", "100", "500"], "params"),
    "days": ("Дней", 60, ["7", "14", "30", "60", "90", "365"], "configextra"),
    "depth": ("Глубина", 200, ["10", "50", "100", "200", "500", "1000"], "configextra"),
    "cooldown": ("Пауза", 30, ["1", "5", "15", "30", "60", "120"], "configextra"),
    "replies": ("Ответов в час", 10, ["1", "3", "5", "10", "15", "30"], "configextra"),
    "quiet": ("Тихие часы", "23-8", ["0-0", "22-7", "23-8", "0-8"], "configextra"),
    "size": (
        "Размер",
        "Авто",
        ["512x512", "1024x1024", "1536x1024", "1024x1536"],
        "art",
    ),
}
for _item, _title in (
    ("chat", "Текст"),
    ("image", "Картинки"),
    ("tts", "Озвучка"),
    ("stt", "Речь"),
    ("bg", "Удаление фона"),
):
    PRESETS["cost" + _item] = (_title, 0, ["0", "1", "2", "5", "10", "20"], "prices")


async def tune(app, arg, c):
    name, v = app.parts(arg)
    app.check(name in PRESETS, "Параметр неизвестен.")
    title, default, options, back = PRESETS[name]
    if v:
        app.check(v in options and app.ui.origin.get(), "Выбери вариант кнопкой.")
        return await app.command("set " + name + " " + v, c)
    current = str(app.get(name, default))
    rows = [
        ("", ("✓ " if item == current else "") + item, "tune " + name + " " + item)
        for item in options
    ]
    rows.append(("", "Своё значение", "input set " + name))
    return await app.panel(
        title, rows, back, info=prompt("set " + name), facts=[("Сейчас", current)]
    )


origin = ContextVar("origin", default=None)
active_job = ContextVar("active_job", default="")
ROLES = {
    "chat": "Диалог",
    "auto": "Автоответы",
    "image": "Картинки",
    "stt": "Распознавание",
    "tts": "Озвучка",
}
CAPS = {**ROLES, "temp": "Температура", "vision": "Фото", "edit": "Редактирование"}
MODES = {"off": "Выключено", "on": "Автоответы", "draft": "Черновики", "pause": "Пауза"}
LABELS = {"auto": "Автоответ", "draft": "Из черновика", "schedule": "По расписанию"}


def role_name(r):
    return ROLES.get(r, "Чат " + r)


@dataclass(frozen=True)
class InlineAction:
    label: str
    action: str
    note: str = ""

    def __str__(self):
        return self.label + (" · " + self.note if self.note else "")


def render(title, rows, back, info="", banner=None, facts=()):
    def esc(t):
        return html.escape(str(t), quote=False)

    actions = {}

    def button(name, action, nav=False, accent=""):
        key = secrets.token_urlsafe(15)
        actions[key] = action
        color = tone(action, nav) or accent
        style = f' style="{color}"' if color else ""
        label = str(name).strip() or "Открыть"
        if len(label) > 58:
            label = label[:36] + "…" + label[-18:]
        return f'<tg-button type="callback_data"{style} data="{key}">{esc(label)}</tg-button>'

    blocks = []
    rich = {"skip_entity_detection": True}
    if banner:
        rich["media"] = [{"id": "cover", "media": {"type": "photo", "media": banner}}]
        blocks.append('<img src="tg://photo?id=cover"/>')
    if title == BRAND:
        blocks.append("<h2>" + esc(title) + "</h2>")
    elif title:
        path = PATHS.get(title, "inhuman")
        blocks.append(
            "<p><code>~/"
            + path
            + "</code>  <b>"
            + esc(
                title[0].lower() + title[1:]
                if "А" <= title[0] <= "Я" and not title.startswith(("ИИ", "ОЗУ", "API"))
                else title
            )
            + "</b></p>"
        )
    if facts:

        def value(cell):
            if isinstance(cell, InlineAction):
                suffix = " · " + esc(cell.note) if cell.note else ""
                return button(cell.label, cell.action) + suffix
            return esc(cell)

        lines = [
            "<tr><td><b>" + esc(a) + "</b></td><td>" + value(b) + "</td></tr>"
            for a, b in facts
        ]
        blocks.append('<table compact="compact">' + "".join(lines) + "</table>")
    if info:
        blocks.extend("<p>" + esc(x) + "</p>" for x in info.splitlines() if x.strip())

    index = 0

    def row(items, nav=False):
        nonlocal index
        colors = ACCENT.get(title, ())
        accent = (
            colors[index]
            if index < len(colors)
            and not nav
            and len(items) == 2
            and not any(tone(a) or a == "_detail" for _, a in items)
            else ""
        )
        blocks.append(
            "<tg-button-row>"
            + "".join(button(n, c, nav, accent) for n, c in items)
            + "</tg-button-row>"
        )
        if not any(a == "_detail" for _, a in items):
            index += 1

    buffered = []
    for label, name, action in rows:
        if buffered and (
            label
            or action == "_detail"
            or buffered[0][1] == "_detail"
            or len(str(name)) + len(str(buffered[0][0])) > 30
        ):
            row(buffered)
            buffered = []
        if label:
            blocks.append("<p>" + esc(label) + "</p>")
            row([(name, action)])
        else:
            buffered.append((name, action))
            if len(buffered) == 2:
                row(buffered)
                buffered = []
    if buffered:
        row(buffered)
    if back:
        row(
            ([("‹ Назад", back)] if back != "menu" else []) + [("Главная", "menu")],
            nav=True,
        )
    rich["html"] = "".join(blocks)
    return rich, actions


def photo_id(obj):
    if isinstance(obj, dict):
        photos = obj.get("photo")
        if (
            isinstance(photos, list)
            and photos
            and isinstance(photos[-1], dict)
            and photos[-1].get("file_id")
        ):
            return photos[-1]["file_id"]
        obj = list(obj.values())
    if isinstance(obj, list):
        for item in obj:
            found = photo_id(item)
            if found:
                return found


TIPS = {
    "vps": "Напиши вопрос о сервере. Например, «Хватает ли памяти?» или «Сделай копию базы».",
    "todo": "Что нужно сделать? Введи текст задачи.",
    "priority": "Выбери приоритет числом от 1 до 3. 3 — самый высокий.",
    "due": "Введи срок по Москве, например 18:00, 2h или 2027-01-31T15:00. Для снятия срока напиши нет.",
    "edit": "Пришли новую формулировку задачи.",
    "daily": "Во сколько присылать план дня по Москве? Например, 08:30.",
    "routine": "Период, время и текст. Пример — будни 09:00 Проверить почту. Также доступны каждый и выходные.",
    "findcmd": "Напиши часть названия или описания команды.",
    "template": "Введи имя и текст шаблона. Например, привет Добрый день, {текст}!",
    "use": "Чем заменить {текст} в шаблоне?",
    "bookmarks": "Что искать в сохранённых цитатах?",
    "search": "Введи слово для поиска в переписке.",
    "ocr": "Пришли фото с текстом для распознавания.",
    "bookmark": "Пришли текст цитаты. Можно также ответить командой .bookmark на сообщение.",
    "timer": "Укажи длительность и подпись. Например, 10m Проверить духовку.",
    "calc": "Введи математический пример. Например, 2500 * 0.85.",
    "count": "Пришли текст, чтобы подсчитать слова и оценить время чтения.",
    "ask": "Напиши вопрос. Можно приложить фото, документ или голосовое.",
    "img": "Опиши картинку или пришли фото с описанием изменений.",
    "tr": "Сначала язык, затем текст. Например, «английский Доброе утро».",
    "summary": "Пришли текст или документ для пересказа.",
    "suggest": "Перешли фразу как цитату в ответе или вставь текст собеседника.",
    "voice": "Пришли текст для озвучки или аудиофайл.",
    "stt": "Пришли голосовое или аудио для расшифровки.",
    "save": "Пришли файл или прямую ссылку HTTPS.",
    "audio": "Пришли видео. Извлеку звук в MP3.",
    "sticker": "Пришли фото для стикера.",
    "compress": "Пришли фото или видео. В подписи можно указать качество от 1 до 95.",
    "pdf": "Пришли текст или фото для PDF.",
    "nobg": "Пришли фото. Оно будет отправлено в remove.bg.",
    "note": "Напиши текст заметки.",
    "remind": "Укажи срок и текст, например «15m проверить почту» или «18:30 позвонить». Время московское.",
    "schedule": "Укажи время по Москве и сообщение, например «19:30 Я на месте». Перед отправкой будет подтверждение.",
    "dialog new": "Как назвать новый диалог?",
    "dialog rename": "Введи новое название диалога.",
    "mimic profile": "Опиши свой стиль и предпочтения для этого чата.",
    "mimic preview": "Пришли пример входящего сообщения. Ответ увидишь только ты.",
    "set size": "Укажи размер, допустимый для модели, например 1024x1024.",
    "set quality": "Укажи значение качества из документации модели.",
    "set voice": "Укажи идентификатор голоса у своего провайдера.",
    "set system": "Как ассистенту отвечать в обычных диалогах?",
    "set quiet": "Начало и конец тихих часов по Москве, например 23-8. Значение 0-0 отключает их.",
    "set days": "За сколько дней изучать переписку? От 1 до 365.",
    "set depth": "Сколько исходящих проверить? От 10 до 3000.",
    "set cooldown": "На сколько минут делать паузу после твоего ответа? От 1 до 1440.",
    "set replies": "Сколько автоответов разрешить за час во всех чатах? От 1 до 60.",
    "set limit": "Сколько запросов в день разрешить? От 0 до 5000.",
    "set budget": "Дневной резерв в целых единицах. Ноль отключает бюджет. Цены задаются в параметрах ИИ.",
    "set tokens": "Максимальный ответ в токенах, от 32 до 8192.",
    "set context": "Сколько последних пар реплик хранить в диалоге? От 1 до 20.",
    "set temperature": "Укажи число от 0 до 2. Применяется только для моделей с поддержкой температуры.",
}


def prompt(cmd):
    if cmd == "modpick":
        return "Укажи числовой ID участника группы."
    if cmd == "time":
        return "Введи город, например Токио, Лондон или Москва."
    if cmd == "days":
        return "До какой даты считаем дни? Например, 2027-01-01."
    if cmd == "focus":
        return "Сколько минут выделить на работу?"
    if cmd.startswith("x_"):
        return "Пришли текст для модуля ." + cmd
    if cmd == "modlink":
        return "Пришли ссылку на .py или .json в публичном репозитории GitHub."
    if cmd == "modupload":
        return "Пришли модуль .py или .json до 16 КиБ без подписи."
    if cmd == "modname":
        return "Введи короткое имя команды и название. Например, list Список покупок."
    if cmd.startswith("modprompt "):
        return "Опиши, что ИИ должен сделать с текстом. До 1200 знаков, без ключей."
    if cmd in ("brief", "keywords"):
        return "Пришли текст, TXT или PDF с текстовым слоем."
    if cmd == "newapi":
        return "Пришли имя и адрес OpenAI-совместимого API с Bearer. Пример — Сервис https://example.org/v1"
    if cmd.startswith("newurl "):
        return "Укажи новый базовый HTTPS-адрес. Понадобится новый ключ."
    if cmd.startswith("set cost"):
        return "Введи максимальную цену одного запроса целым числом."
    if cmd.startswith("target "):
        cmd = cmd.split(" ", 2)[-1]
    if cmd.startswith("file "):
        return (
            "Опиши содержимое файла "
            + cmd.split()[-1].upper()
            + ". Можно приложить документ или фото."
        )
    if cmd.startswith(("modelsview ", "modelarchive ")):
        return "Введи часть названия модели для поиска в каталоге сервиса."
    if cmd.startswith("models "):
        return "Введи часть названия модели."
    if cmd.startswith("provider "):
        return "Введи новое имя сервиса без пробелов."
    if cmd.startswith("decide "):
        return "Введи исправленный ответ. Перед отправкой покажу его ещё раз."
    if cmd.startswith("note edit "):
        return "Пришли новую версию заметки."
    if cmd.split()[0] in ("edit", "priority", "due", "use", "search"):
        cmd = cmd.split()[0]
    if cmd not in TIPS:
        import desk

        if cmd in desk.WRITING:
            return desk.WRITING[cmd][0] + ". Пришли исходный текст."
    return TIPS.get(cmd, "Пришли значение для ." + cmd)
