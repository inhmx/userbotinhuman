"""Доставка явных запросов владельца. Отправитель и адресат не задаются моделью."""

import asyncio
import io
import re
from contextvars import ContextVar
from dataclasses import dataclass

import desk
import richui

# Нет экспорта личных записей, .target, сводок переписки, настроек или действий VPS.
HERE = {
    "ask",
    "ai",
    "repeat",
    "brief",
    "keywords",
    "tr",
    "summary",
    "suggest",
    "stt",
    "file",
    "img",
    "voice",
    "audio",
    "mp3",
    "compress",
    "pdf",
    "nobg",
    "sticker",
    "calc",
    "count",
    "time",
    "days",
} | set(desk.WRITING)
route = ContextVar("direct_reply", default=None)
SECRET = re.compile(
    r"(?i)(?:\b\d{6,12}:[\w-]{28,}|(?:ka|sk)-[a-z0-9_-]{20,}|(?:api[_ -]?(?:hash|key)|bot[_ -]?token)\s*[=:]\s*\S{8,}|\bIH1\.[a-z0-9_-]+\.)"
)


@dataclass(frozen=True)
class Destination:
    chat: int
    message: int
    topic: int = 0


def topic(m):
    reply = getattr(m, "reply_to", None)
    if getattr(reply, "forum_topic", False):
        return (
            getattr(reply, "reply_to_top_id", None)
            or getattr(reply, "reply_to_msg_id", None)
            or 0
        )
    return 0


def history(c, dialog):
    dest = route.get()
    if dest and dest.chat == c:
        return f"public:{c}:{dest.topic}:{dialog}"
    return f"history:{c}:{dialog}"


def eligible(app, line, obj):
    cmd, arg = app.parts(line)
    if cmd not in HERE or (cmd in {"ai", "file", "img", "ask"} and not (arg or obj)):
        return False
    if cmd in {"ask", "ai"} and not obj and app.hostops.direct(arg):
        return False
    # Автосводки и сбор фото из чужих сообщений остаются личными.
    return not (cmd in {"summary", "pdf"} and arg.isdigit() and not obj)


async def text(app, value):
    dst = route.get()
    if not dst:
        raise app.Error("Не выбран чат.")
    value = value.strip()
    app.check(value and not SECRET.search(value), "Ответ похож на секрет или пуст.")
    while value:
        cut = min(3500, len(value))
        while len(value[:cut].encode("utf-16-le")) > 8000:
            cut -= 128
        if cut < len(value):
            cut = (
                max(
                    value.rfind("\n", cut // 2, cut), value.rfind(" ", cut // 2, cut), 0
                )
                or cut
            )
        part, value = value[:cut], value[cut:].lstrip()
        # Не даём исходящему ответу запустить команду даже при гонке NewMessage.
        if part.startswith((".", "/")):
            part = "\u2060" + part
        m = await app.alerts.send(
            app,
            dst.chat,
            part,
            reply_to=dst.message,
            parse_mode=None,
            link_preview=False,
            silent=True,
        )
        app.sql(
            "replace into sent values(?,?,?,?)", dst.chat, m.id, app.now(), "answer"
        )
        if value:
            await asyncio.sleep(0.8)


async def file(app, data, name, kind):
    dst = route.get()
    buf = io.BytesIO(data)
    buf.name = name
    m = await app.user.send_file(
        dst.chat,
        buf,
        reply_to=dst.message,
        parse_mode=None,
        silent=True,
        voice_note=kind == "voice",
        force_document=kind == "document",
    )
    app.sql("replace into sent values(?,?,?,?)", dst.chat, m.id, app.now(), "answer")


async def error(app, exc=None):
    if isinstance(exc, app.Remote):
        hint = f"Сервис вернул HTTP {exc.status}."
        if exc.status == 400:
            hint += " Проверь совместимость модели и режим потока."
        elif exc.status in (401, 403):
            hint += " Проверь ключ и доступ к модели."
        elif exc.status == 429:
            hint += " Достигнут лимит сервиса."
    elif isinstance(exc, app.Error) and str(exc).startswith(
        (
            "Дневной лимит",
            "Лимит бюджета",
            "Поток прерван",
            "Ошибка потока",
            "Codex не вернул",
        )
    ):
        hint = str(exc)
    elif isinstance(exc, TimeoutError):
        hint = "Истекло время ожидания."
    elif isinstance(exc, app.Error) and str(exc).startswith("Сначала подключи модель"):
        hint = "Выбери модель в разделе «ИИ и модели»."
    elif isinstance(exc, app.Error) and str(exc) == "Нет истории":
        hint = "В этом чате ещё нет публичных вопросов."
    elif isinstance(exc, app.Error) and "секрет" in str(exc):
        hint = "Возможный секрет. Запрос остановлен."
    else:
        hint = "Не удалось выполнить запрос. Проверь настройки и права чата."
    await text(app, hint)


async def controls(app, cmd, arg, c):
    sess = app.inlineui.active.get()
    key = "reply_private:" + str(c)
    if cmd == "replyset":
        app.check(
            sess and c == sess.chat and arg in ("here", "private"),
            "Открой настройки в нужном чате.",
        )
        app.put(key, arg == "private")
        cmd = "replymode"
    private = app.get(key, False)
    if cmd == "replymode":
        if not sess:
            return await app.panel(
                "Ответы в чате",
                [("", "Спросить", "input ask")],
                "settings",
                info="Здесь ответы остаются в личке. Для другой переписки открой в ней .menu → Настройки → Ответы в чате.",
            )
        return await app.panel(
            "Ответы в чате",
            [
                ("", ("✓ " if not private else "") + "Здесь", "replyset here"),
                ("", ("✓ " if private else "") + "В личку бота", "replyset private"),
                ("", "Спросить", "askpanel"),
            ],
            "settings",
            info="Выбор действует в этом чате для вопросов, редактора, файлов и модулей. Сама команда остаётся видимой.",
        )
    if cmd == "repeatpanel":
        cmd = "askpanel"
    if cmd == "askpanel":
        rows = [
            ("", "Задать вопрос", "input ask"),
            ("", "Картинки", "art"),
            ("", "Создать файл", "files " + str(c)),
            ("", "Сменить модель", "models " + ("chat" if c == app.OWNER else str(c))),
        ]
        if sess and not private:
            rows.extend(
                [
                    ("", "Повторить", "repeatpublic"),
                    ("", "Продолжить", "continuepublic"),
                    ("", "Очистить контекст", "resetpublic"),
                ]
            )
        elif (private or not sess) and app.get(f"history:{c}:" + app.dialog_name(c)):
            rows.extend(
                [("", "Повторить", "repeat"), ("", "Продолжить", "ask Продолжай")]
            )
        return await app.panel("Спросить", rows, "menu")
    app.check(sess and sess.chat == c and not private, "Открой меню в нужном чате.")
    dst = Destination(c, sess.source, sess.topic)
    name = app.dialog_name(c)
    k = f"public:{c}:{dst.topic}:{name}"
    if cmd == "resetpublic":
        return await app.panel(
            "Очистить контекст?",
            [("", "Подтвердить", "erasepublic"), ("", "Отмена", "askpanel")],
            "askpanel",
            info="Очистится история ответов здесь для текущего диалога. Сообщения в Telegram останутся.",
        )
    if cmd == "erasepublic":
        app.put("rev:" + k, app.secrets.token_hex(6))
        app.put(k, [])
        app.put("date" + k, app.now())
        app.put("answer:" + k, None)
        app.put("turn:" + k, 0)
        return await controls(app, "askpanel", "", c)
    app.check(app.get(k), "Нет истории")
    token = route.set(dst)
    try:
        try:
            await app.tool(
                "repeat" if cmd == "repeatpublic" else "ask",
                "" if cmd == "repeatpublic" else "Продолжай",
                c,
                None,
            )
        except Exception as exc:  # noqa: BLE001 — без подробностей провайдера в общем чате
            await error(app, exc)
    finally:
        route.reset(token)
    return await controls(app, "askpanel", "", c)


def model_name(tag):
    # Обязательный формат производственного generate — «сервис / модель · токенов N».
    raw = tag.partition(" / ")[2].split(" · токенов ", 1)[0].strip()
    if not raw or SECRET.search(raw) or not re.fullmatch(r"[\w./:@+() _-]{1,180}", raw):
        return ""
    return raw


def answer_html(value, model, banner, turn=None):
    import html

    rich, _ = richui.render("", [], None, banner=banner)
    parts = [
        rich["html"],
        turn.format(model)
        if turn
        else "<p>🏷 <b>" + html.escape(model, quote=False) + "</b></p>",
    ]
    # Разрешаем только выделение и код. Сгенерированная HTML-разметка не выполняется.
    code = False
    for chunk in value.split(chr(96) * 3):
        if code:
            parts.append(
                "<pre>" + html.escape(chunk.strip("\n"), quote=False) + "</pre>"
            )
        else:
            for paragraph in re.split(r"\n\s*\n", chunk.strip()):
                if not paragraph:
                    continue
                safe = html.escape(paragraph, quote=False)
                safe = re.sub(r"\*\*([^*\n]{1,256})\*\*", r"<b>\1</b>", safe)
                safe = re.sub("\x60([^\x60\\n]{1,300})\x60", r"<code>\1</code>", safe)
                parts.append("<p>" + safe + "</p>")
        code = not code
    rich["html"] = "".join(parts)
    return rich


async def answer(app, out, tag, turn=None):
    dst = route.get()
    app.check(dst and not SECRET.search(out), "Возможный секрет.")
    model = model_name(tag)
    if not model:
        return await text(app, out)
    if (
        app.get("inline_name")
        and hasattr(app.user, "inline_query")
        and len(out.encode("utf-8")) < 30000
    ):
        session = app.inlineui.Session(
            dst.chat, app.now() + 900, dst.message, topic=dst.topic
        )
        try:
            rich = answer_html(out, model, await app.inlineui.cover_id(app), turn)
            await app.inlineui.post(app, session, rich)
            return
        except Exception as exc:  # noqa: BLE001 — после неоднозначного сбоя повтор не отправляется
            from telethon.errors import BadRequestError, ForbiddenError

            if session.sending and not isinstance(
                exc, (BadRequestError, ForbiddenError)
            ):
                app.put("answer_status", "Доставка не подтверждена")
                return
    from pathlib import Path

    if turn:
        model = turn.format(model, False)
    if Path("banner.jpg").is_file() and hasattr(app.user, "send_file"):
        try:
            short = len((model + out).encode("utf-16-le")) < 1990
            await app.user.send_file(
                dst.chat,
                "banner.jpg",
                caption=(model + "\n\n" + out) if short else model,
                reply_to=dst.message,
                parse_mode=None,
                silent=True,
            )
            if not short:
                await text(app, out)
            return
        except Exception as exc:  # noqa: BLE001
            from telethon.errors import BadRequestError, ForbiddenError

            if not isinstance(exc, (BadRequestError, ForbiddenError)):
                return
    await text(app, model + "\n\n" + out)
