"""Личные уведомления. Текст недавних входящих хранится только в ограниченном буфере RAM."""

import asyncio
import re
from collections import Counter, OrderedDict
from contextlib import suppress
from dataclasses import dataclass

from telethon.errors import RPCError
from telethon.tl import types

MAX = 6000
TTL = 12 * 3600
KINDS = {"deleted": "Удаления"}
PANEL_ACTIONS = {"peerpanel", "peerchange", "mutepage", "modpick", "copyset"}
ACTIONS = PANEL_ACTIONS | {
    "notify",
    "alertset",
    "mutelist",
    "mute",
    "unmute",
    "dot",
    "dotmode",
}
cache = OrderedDict()
known = OrderedDict()
pending = Counter()
removed = OrderedDict()
usernames = set()
queue = None
latched = set()


@dataclass(frozen=True)
class Notice:
    chat: int
    mid: int
    author: int
    name: str
    title: str
    text: str
    born: float


def setup(app):
    global queue
    cache.clear()
    known.clear()
    pending.clear()
    removed.clear()
    usernames.clear()
    latched.clear()
    queue = asyncio.Queue(350)
    app.sql(
        "create table if not exists mute_button(k text primary key,mid integer,uid integer,bot integer,expires real)"
    )
    app.sql("delete from mute_button where expires<=?", app.now())


def enabled(app, kind):
    return kind == "deleted" and app.get("notice:" + kind, True)


def trim(app):
    for d in (cache, known, removed):
        while d:
            first = next(iter(d))
            value = d[first]
            born = value.born if isinstance(value, Notice) else value[0]
            if len(d) <= MAX and born + TTL > app.now():
                break
            d.popitem(last=False)


def queue_item(app, kind, n):
    if not enabled(app, kind) or (
        kind == "deleted" and str(n.author) in app.get("muted:v1", {})
    ):
        return
    if queue.full():
        queue.get_nowait()
        queue.task_done()
        app.put("notice_skips", app.get("notice_skips", 0) + 1)
    queue.put_nowait((kind, n))


def username(account):
    usernames.update(
        x.username.lower()
        for x in getattr(account, "usernames", None) or []
        if x.active
    )
    if getattr(account, "username", None):
        usernames.add(account.username.lower())


def explicit(app, m):
    for ent in getattr(m, "entities", None) or []:
        if isinstance(ent, types.MessageEntityMentionName) and ent.user_id == app.OWNER:
            return True
        if isinstance(ent, types.MessageEntityMention):
            data = (m.raw_text or "").encode("utf-16-le")
            handle = data[ent.offset * 2 : 2 * (ent.offset + ent.length)].decode(
                "utf-16-le", "ignore"
            )
            if handle.lstrip("@").lower() in usernames:
                return True
    return False


def display(entity, ident):
    value = getattr(entity, "title", "") or " ".join(
        x
        for x in [
            getattr(entity, "first_name", None),
            getattr(entity, "last_name", None),
        ]
        if x
    )
    return (value or getattr(entity, "username", None) or str(ident))[:70]


def blocked(app, m, entity):
    media = getattr(m, "media", None)
    return (
        getattr(m, "noforwards", False)
        or getattr(entity, "noforwards", False)
        or getattr(m, "ttl_period", None)
        or getattr(media, "ttl_seconds", None)
        or getattr(m, "action", None)
        or app.replyhub.SECRET.search(m.raw_text or "")
        or (getattr(m, "raw_text", "") or "").startswith("IH1.")
    )


def channel_key(c, is_channel):
    return c if is_channel or c <= -1000000000000 else 0


def remember(app, c, mid, sender):
    key = (c, mid)
    known[key] = (app.now(), sender)
    known.move_to_end(key)
    trim(app)


async def observe(app, e, edited=False):
    c = e.chat_id
    m = e.message
    sender = e.sender_id or (c if c and c < 0 else None)
    if (
        not c
        or not sender
        or c in {app.OWNER, app.bot_id, 777000}
        or sender in {app.OWNER, app.bot_id, 777000}
        or getattr(e, "out", False)
    ):
        return
    now = app.now()
    if getattr(m, "date", None) and now - m.date.timestamp() > TTL:
        return
    key = (channel_key(c, getattr(e, "is_channel", False)), m.id)
    previous = cache.get(key)
    if edited and (not previous or previous.chat != c or previous.author != sender):
        return
    if not edited and (c, m.id) in known:
        return
    remember(app, c, m.id, sender)
    if key in removed or app.state(c).get("exclude"):
        return
    chat = getattr(e, "chat", None)
    protected = blocked(app, m, chat) or (c < 0 and chat is None)
    if previous and previous.chat != c:
        cache.pop(key, None)
        removed[key] = (now,)
        return
    if protected:
        cache.pop(key, None)
    txt = (m.raw_text or "").strip() or (
        "[Вложение]" if getattr(m, "media", None) else "[Без текста]"
    )
    if protected:
        txt = "Содержимое скрыто."
    n = Notice(
        c,
        m.id,
        sender,
        display(getattr(e, "sender", None), sender),
        display(chat, c),
        txt[:4096],
        previous.born if previous else now,
    )
    if (
        not protected
        and enabled(app, "deleted")
        and str(sender) not in app.get("muted:v1", {})
    ):
        cache[key] = n
        trim(app)


async def deleted(app, e):
    trim(app)
    for mid in e.deleted_ids:
        key = (e.chat_id or 0, mid)
        n = cache.pop(key, None)
        if not n:
            continue
        removed[key] = (app.now(),)
        if n.born + TTL > app.now() and not app.state(n.chat).get("exclude"):
            queue_item(app, "deleted", n)


def mute_hit(app, k):
    row = app.sql(
        "select expires,uid,mid from mute_button where k=? and bot=? and expires>?",
        k,
        app.bot_id,
        app.now(),
    ).fetchone()
    if row:
        return row[0], "mute " + str(row[1]), row[2], None


async def outside_archive(app, chat):
    from telethon import utils
    from telethon.tl.functions.messages import GetPeerDialogsRequest

    try:
        async with asyncio.timeout(5):
            peer = await app.user.get_input_entity(chat)
            result = await app.user(
                GetPeerDialogsRequest(peers=[types.InputDialogPeer(peer=peer)])
            )
            for dialog in result.dialogs:
                if utils.get_peer_id(dialog.peer) == chat:
                    return dialog.folder_id in (None, 0)
    except (RPCError, OSError, ValueError, TypeError, AttributeError) as exc:
        app.put("notice_failure", type(exc).__name__)
    return False


async def deliver(app, kind, n):
    if not enabled(app, kind) or app.state(n.chat).get("exclude"):
        return
    if kind == "deleted" and str(n.author) in app.get("muted:v1", {}):
        return
    if kind == "deleted" and not await outside_archive(app, n.chat):
        return
    title = "Сообщение удалено"
    rows = (
        [("", "Скрыть удаления автора", "mute " + str(n.author))]
        if kind == "deleted"
        else []
    )
    mid = await app.panel(
        title,
        rows,
        None,
        info=n.text,
        facts=[
            ("Автор", n.name + " · " + str(n.author)),
            ("Чат", n.title),
            ("Получено", app.stamp(n.born) + " МСК"),
        ],
        fresh=True,
    )
    if rows and mid:
        for key, hit in list(app.callbacks.items()):
            if hit[2] == mid and hit[1].startswith("mute "):
                app.sql(
                    "replace into mute_button values(?,?,?,?,?)",
                    key,
                    mid,
                    n.author,
                    app.bot_id,
                    app.now() + 30 * 86400,
                )
    app.put("notice_last", app.now())


async def worker(app):
    while True:
        kind, n = await queue.get()
        try:
            await deliver(app, kind, n)
        except Exception as exc:  # noqa: BLE001 — без текста уведомления в журнале
            app.put("notice_failure", type(exc).__name__)
        finally:
            queue.task_done()
            del n
        await asyncio.sleep(1.05)


async def handle(app, cmd, arg, c):
    ui = app.inlineui.active.get()
    if cmd in PANEL_ACTIONS:
        return await operate(app, cmd, arg, c)
    if cmd == "dot":
        return await dot_panel(app, c)
    if cmd == "dotmode":
        app.check(
            ui and ui.chat == c and app.ui.origin.get(), "Включай режим в нужном чате."
        )
        app.check(
            arg == "off" or await can_copy(app, c),
            "Проверь права группы или Telegram Business.",
        )
        set_dot(app, c, arg)
        return await dot_panel(app, c)
    if cmd == "alertset":
        key, value = app.parts(arg)
        app.check(key in KINDS and value in ("on", "off") and app.ui.origin.get())
        app.put("notice:" + key, value == "on")
        if key == "deleted" and value == "off":
            cache.clear()
    if cmd in ("mute", "unmute"):
        app.check(app.ui.origin.get() and re.fullmatch(r"-?\d{1,20}", arg))
        muted = app.get("muted:v1", {})
        if cmd == "mute":
            app.check(not ui, "Только из личного уведомления.")
            muted[arg] = True
            for key, n in list(cache.items()):
                if str(n.author) == arg:
                    cache.pop(key)
            app.sql("delete from mute_button where uid=?", int(arg))
            app.put("muted:v1", muted)
            return await app.panel(
                "Удаления скрыты",
                [("", "Вернуть", "unmute " + arg)],
                "notify",
                fresh=True,
                info="Автор " + arg + " · во всех чатах.",
            )
        muted.pop(arg, None)
        app.put("muted:v1", muted)
        cmd, arg = "mutelist", ""
    if cmd == "mutelist":
        rows = [
            ("", "Вернуть · " + uid, "unmute " + uid) for uid in app.get("muted:v1", {})
        ]
        return await app.panel(
            "Исключения",
            app.pages(rows, int(arg or 0), "mutelist", 6),
            "notify",
            info="" if rows else "Нет скрытых авторов.",
        )
    rows = []
    for k, label in KINDS.items():
        state = enabled(app, k)
        rows.append(
            (
                "",
                ("● " if state else "○ ") + label,
                "alertset " + k + (" off" if state else " on"),
            )
        )
    rows.append(("", "Исключения", "mutelist"))
    return await app.panel(
        "Уведомления",
        rows,
        info=""
        if ui and c != app.OWNER
        else "В личку бота · ● включено\nУдаления доступны, пока текст есть в памяти, до 12 часов.",
    )


def set_dot(app, c, mode):
    app.check(c not in (777000, app.bot_id) and mode in ("on", "once", "off"))
    app.put("dot:" + str(c), mode)


DOT = {"on": "Включено", "once": "Один раз", "off": "Выключено"}


async def dot_panel(app, c):
    if not app.inlineui.active.get():
        return await app.panel(
            "Антимут",
            [],
            "settings",
            info="В нужном чате напиши .dot once для одного дубля, .dot on для всех, .dot off для отключения.",
        )
    return await controls(app, c)


def is_muted(app, c, uid):
    if c > 0:
        return bool(app.get(f"private_mute:{c}"))
    return str(uid) in app.get(f"groupmute:{c}", {})


async def controls(app, c, uid=0):
    if c in (app.OWNER, app.bot_id, 777000):
        return await app.panel(
            "Модерация",
            [],
            "settings",
            info="Открой настройки в нужной группе или личной переписке.",
        )
    if c > 0:
        uid = c
    mode = app.get(f"dot:{c}", "off")
    rows = []
    if c < 0:
        rows.extend(
            [("", "Выбрать по ID", "input modpick"), ("", "Список мутов", "mutepage 0")]
        )
    if mode == "off":
        rows.append(("", "Один раз", "copyset once " + str(uid)))
    else:
        rows.append(
            (
                "",
                "Один раз" if mode != "once" else "✓ Один раз",
                "copyset once " + str(uid),
            )
        )
    rows.append(("", "Настройки", "settings"))
    suffix = " · " + str(uid) if c < 0 and uid else ""
    if uid:
        muted = is_muted(app, c, uid)
        rows.append(
            (
                "",
                ("Выключить мут" if muted else "Включить мут") + suffix,
                f"peerchange {uid} " + ("off" if muted else "on"),
            )
        )
    rows.append(
        (
            "",
            "Выключить антимут" if mode != "off" else "Включить антимут",
            "copyset " + ("off" if mode != "off" else "on") + " " + str(uid),
        )
    )
    return await app.panel("Модерация", rows, None)


async def display_controls(app, e, uid=0, index=False):
    if not app.get("inline_name") or not hasattr(app.user, "inline_query"):
        return False
    line = "mutepage 0" if index else f"peerpanel {uid}"
    return app.submit(
        app.inlineui.send(
            app, e.chat_id, e.message.id, line, app.replyhub.topic(e.message)
        )
    )


async def operate(app, cmd, arg, c):
    from types import SimpleNamespace

    session = app.inlineui.active.get()
    app.check(session and session.chat == c, "Открой настройки в нужной переписке.")
    a, b = app.parts(arg)
    if cmd == "mutepage":
        ids = list(app.get(f"groupmute:{c}", {}))
        rows = [("", "Участник · " + uid, "peerpanel " + uid) for uid in ids]
        rows = app.pages(rows, max(0, int(a or 0)), "mutepage", 6)
        rows.extend(
            [("", "Выбрать по ID", "input modpick"), ("", "Модерация", "peerpanel 0")]
        )
        return await app.panel(
            "Список мутов" if ids else "Список мутов пуст", rows, None
        )
    if cmd == "copyset":
        app.check(app.ui.origin.get() and a in DOT, "Открой панель заново.")
        app.check(
            a == "off" or await can_copy(app, c),
            "Проверь права группы или Telegram Business.",
        )
        set_dot(app, c, a)
        return await controls(app, c, int(b))
    app.check(re.fullmatch("[0-9]{1,16}", a), "Нужен числовой ID.")
    uid = int(a)
    if cmd == "peerpanel" and uid == 0:
        return await controls(app, c)
    app.check(
        uid > 0 and uid not in (app.OWNER, app.bot_id) and (c < 0 or uid == c),
        "Выбери участника этой группы.",
    )
    if cmd == "peerchange":
        app.check(app.ui.origin.get() and b in ("on", "off"), "Открой панель заново.")
        return await group_command(
            app,
            SimpleNamespace(chat_id=c),
            "mute" if b == "on" else "unmute",
            str(uid),
            from_panel=True,
        )
    return await controls(app, c, uid)


async def send(app, c, text, **kw):
    entity = kw.pop("peer", c)
    ident = (c, text.strip())
    pending[ident] += 1
    try:
        msg = await app.user.send_message(entity, text, **kw)
        app.sql("replace into sent values(?,?,?,?)", c, msg.id, app.now(), "service")
        return msg
    finally:
        pending[ident] -= 1
        if not pending[ident]:
            del pending[ident]


async def duplicate(app, e):
    c, m = e.chat_id, e.message
    mode = app.get("dot:" + str(c), "off")
    text = (m.raw_text or "").rstrip()
    if (
        mode not in ("on", "once")
        or not text
        or c in (777000, app.bot_id)
        or text.lstrip().startswith((".", "/"))
        or getattr(m, "file", None)
        or getattr(m, "from_scheduled", False)
        or getattr(m, "via_business_bot_id", None)
        or getattr(m, "offline", False)
        or getattr(m, "post", False)
        or blocked(app, m, getattr(e, "chat", None))
    ):
        return
    if getattr(m, "date", None) and app.now() - m.date.timestamp() > 45:
        return
    if len((text + ".").encode("utf-16-le")) > 8192 or not app.once(f"dot:{c}:{m.id}"):
        return
    if mode == "once":
        set_dot(app, c, "off")
    try:
        business = {}
        if c > 0:
            cid = await business_right(app, "can_reply")
            app.check(
                cid and c not in (app.OWNER, 777000, app.bot_id),
                "Нет права ответа Business.",
            )
            business = {"business_connection_id": cid}
        elif not await admin_group(app, c):
            set_dot(app, c, "off")
            return
        kw = {
            "chat_id": c,
            "text": text,
            "disable_notification": True,
            "link_preview_options": {"is_disabled": True},
        }
        topic = app.replyhub.topic(m)
        if topic:
            kw["message_thread_id"] = topic
        msg = await app.bot("sendMessage", **kw, **business)
        if not text.endswith("."):
            await app.bot(
                "editMessageText",
                **business,
                chat_id=c,
                message_id=msg["message_id"],
                text=text + ".",
                link_preview_options={"is_disabled": True},
            )
        app.put("dot_last", app.now())
    except Exception as exc:  # noqa: BLE001 — не повторять отправку с неизвестным результатом
        set_dot(app, c, "off")
        app.put("dot_error", type(exc).__name__)
        with suppress(Exception):
            await app.plain(
                "Антимут приостановлен. Telegram не подтвердил отправку или правку. Проверь права и ограничения чата."
            )


async def admin_group(app, c):
    if c >= 0:
        return False

    async def allowed(uid):
        row = await app.bot("getChatMember", chat_id=c, user_id=uid)
        return row.get("status") == "creator" or (
            row.get("status") == "administrator"
            and (row.get("can_delete_messages") or c > -1000000000000)
        )

    try:
        async with asyncio.timeout(5):
            return all(await asyncio.gather(allowed(app.OWNER), allowed(app.bot_id)))
    except (app.Error, OSError, app.aiohttp.ClientError, ValueError, AttributeError):
        return False


async def group_command(app, e, cmd, arg, from_panel=False):
    c = e.chat_id

    async def success(text, uid=0, index=False):
        if from_panel:
            return await controls(app, c, uid)
        if not await display_controls(app, e, uid, index):
            return await report(text)

    async def report(text):
        if from_panel:
            raise app.Error(text)
        await send(app, c, text, reply_to=e.message.id, silent=True, parse_mode=None)

    if c > 0:
        if c in (app.OWNER, 777000, app.bot_id) or getattr(
            getattr(e, "chat", None), "bot", False
        ):
            return
        key = f"private_mute:{c}"
        if arg and arg != str(c):
            return await report(
                "В личке команда действует только на собеседника. Напиши её без ID."
            )
        if cmd == "mutes":
            return await success("Мут включён" if app.get(key) else "Мут выключен")
        if cmd == "unmute":
            app.put(key, None)
            return await success("Мут снят", c)
        cid = await business_right(app, "can_delete_all_messages")
        if not cid:
            return await report(
                "Проверь .business и разреши боту удалять все сообщения."
            )
        app.put(key, {"cid": cid, "since": int(app.now())})
        return await success(
            "Мут включён · новые входящие будут удаляться. Отмена — .unmute"
        )
    if cmd == "mutes":
        ids = list(app.get(f"groupmute:{c}", {}))
        return await success(
            "Мут · " + (", ".join(ids) if ids else "список пуст"), index=True
        )
    if arg:
        uid = int(arg) if re.fullmatch("[1-9][0-9]{0,15}", arg) else None
    else:
        msg = await e.get_reply_message() if e.is_reply else None
        uid = getattr(msg, "sender_id", None)
    if not uid or uid <= 0 or uid in (app.OWNER, app.bot_id):
        return await report("Ответь на сообщение участника или укажи его числовой ID.")
    key = f"groupmute:{c}"
    if cmd == "unmute":
        rows = app.get(key, {})
        rows.pop(str(uid), None)
        app.put(key, rows)
        return await success(f"Мут снят · {uid}", uid)
    if not await admin_group(app, c):
        return await report("Тебе и боту нужны права на удаление сообщений в группе.")
    try:
        target = await app.bot("getChatMember", chat_id=c, user_id=uid)
    except (app.Error, OSError, app.aiohttp.ClientError):
        return await report("Не удалось проверить участника.")
    if target.get("status") not in ("member", "restricted") or target.get(
        "user", {}
    ).get("is_bot"):
        return await report("Выбери обычного участника группы.")
    rows = app.get(key, {})
    rows[str(uid)] = int(app.now())
    app.put(key, rows)
    return await success(f"Мут · {uid} · снять командой .unmute {uid}", uid)


async def moderate(app, m):
    chat = m.get("chat", {})
    user = m.get("from", {})
    c = chat.get("id")
    uid = user.get("id")
    if (
        chat.get("type") not in ("group", "supergroup")
        or not uid
        or m.get("sender_chat")
        or uid in (app.OWNER, app.bot_id)
        or user.get("is_bot")
        or not m.get("message_id")
    ):
        return
    key = f"groupmute:{c}"
    since = app.get(key, {}).get(str(uid))
    if not since or m.get("date", 0) < max(since, app.now() - 90):
        return
    if not await admin_group(app, c):
        return
    target = await app.bot("getChatMember", chat_id=c, user_id=uid)
    if (
        target.get("status") not in ("member", "restricted")
        or app.get(key, {}).get(str(uid)) != since
    ):
        return
    await app.bot("deleteMessage", chat_id=c, message_id=m["message_id"])


async def business_right(app, right, cid=None):
    cid = cid or app.get("business", {}).get("id")
    if not cid:
        return None
    try:
        async with asyncio.timeout(6):
            row = await app.bot("getBusinessConnection", business_connection_id=cid)
        if (
            row.get("id") != cid
            or row.get("user", {}).get("id") != app.OWNER
            or row.get("user_chat_id") != app.OWNER
        ):
            return None
        app.accept_connection(row)
        if row.get("is_enabled") and (row.get("rights") or {}).get(right):
            return cid
    except (OSError, ValueError, app.Error, app.aiohttp.ClientError):
        return None


async def can_copy(app, c):
    if c < 0:
        return await admin_group(app, c)
    return c not in (0, 777000, app.OWNER, app.bot_id) and bool(
        await business_right(app, "can_reply")
    )


async def business_incoming(app, m):
    chat = m.get("chat", {})
    c = chat.get("id")
    cid = m.get("business_connection_id")
    sender = m.get("from", {})
    if (
        chat.get("type") != "private"
        or not c
        or c <= 0
        or c in (app.OWNER, app.bot_id, 777000)
        or sender.get("id") != c
        or sender.get("is_bot")
        or m.get("sender_business_bot")
        or not cid
        or not m.get("message_id")
        or not m.get("date")
    ):
        return
    if not app.get("business", {}).get("id"):
        await business_right(app, "can_reply", cid)
    key = f"private_mute:{c}"
    rule = app.get(key)
    if (
        not rule
        or rule["cid"] != cid
        or app.get("business", {}).get("id") != cid
        or m["date"] < max(rule["since"], app.now() - 90)
    ):
        return
    if not await business_right(app, "can_delete_all_messages", cid):
        if app.get(key) == rule:
            app.put(key, None)
            await app.plain(
                "Мут в личке остановлен. Проверь подключение Business и право удаления всех сообщений."
            )
        return
    if app.get(key) != rule:
        return
    try:
        await app.bot(
            "deleteBusinessMessages",
            business_connection_id=cid,
            message_ids=[m["message_id"]],
        )
    except (OSError, app.Error, app.aiohttp.ClientError):
        if app.get(key) == rule:
            app.put(key, None)
            await app.plain("Telegram не подтвердил удаление. Мут в личке остановлен.")
