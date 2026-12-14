"""Метрики одного запроса. Время первого текста измеряется только в потоке."""

import asyncio
import html
import json
import secrets
import time
from contextlib import suppress
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import timedelta

from telethon.tl.functions import PingRequest

current = ContextVar("inhuman_turn", default=None)


async def ping(app, chat=None, source=None):
    start = time.perf_counter()
    try:
        req = PingRequest(ping_id=secrets.randbits(63))
        pong = await asyncio.wait_for(app.user(req), 8)
        if pong.ping_id != req.ping_id:
            raise ValueError
        ms = f"{(time.perf_counter() - start) * 1000:.3f}"
        up = str(timedelta(seconds=int(time.monotonic() - app.hostops.started)))
        msg = f"⚡️ <b>𝙿𝚒𝚗𝚐:</b> <code>{ms}</code> <b>𝚖𝚜</b>\n🕓 <b>𝚄𝚙𝚝𝚒𝚖𝚎:</b> <code>{up}</code>"
    except Exception:  # noqa: BLE001
        msg = "Telegram не подтвердил пинг. Попробуй ещё раз."
    if chat is None:
        return await app.bot(
            "sendMessage", chat_id=app.OWNER, text=msg, parse_mode="HTML"
        )
    return await app.alerts.send(
        app, chat, msg, parse_mode="html", reply_to=source, silent=True
    )


def count(n):
    return str(n) if n < 1000 else f"{n / 1000:.1f}".removesuffix(".0") + "k"


def positive(value):
    return value if type(value) is int and 0 < value < 10**10 else 0


@dataclass
class Turn:
    question: str
    number: int
    start: float = field(default_factory=time.perf_counter)
    first: float = 0
    elapsed: float = 0
    total: int = 0
    completion: int = 0
    window: int = 0
    streamed: bool = False

    def finish(self, r, window):
        self.elapsed = max(0.001, time.perf_counter() - self.start)
        usage = r.get("usage")
        usage = usage if isinstance(usage, dict) else {}
        self.total = positive(usage.get("total_tokens"))
        self.completion = positive(usage.get("completion_tokens"))
        self.window = positive(window)
        self.streamed = bool(r.get("_ih_stream") is True and self.first)

    def format(self, model, rich=True):
        def code(s):
            return "<code>" + s + "</code>" if rich else s

        name = "<b>" + html.escape(model) + "</b>" if rich else model
        line = ["🏷 " + name, "🗃 " + code(f"[{self.number}]")]
        if self.total:
            n = count(self.total)
            if self.window:
                n += "/" + count(self.window)
            line.append("📊 " + code(("≈" if "k" in n else "") + n))
        line.append("⏲ " + code(f"{self.elapsed:.1f} с"))
        lines = [" · ".join(line)]
        extra = []
        if self.completion:
            extra.append(
                "📈 " + code(f"{self.completion / self.elapsed:.1f} ток/с AVG")
            )
        if self.streamed:
            extra.append("🕓 " + code(f"TTFT {self.first:.2f} с"))
        if extra:
            lines.append(" · ".join(extra))
        if not rich:
            return "\n".join(lines)
        result = "".join("<p>" + s + "</p>" for s in lines)
        if self.question:
            result += (
                "<details><summary>Запрос</summary><p>"
                + html.escape(self.question, quote=False)
                + "</p></details>"
            )
        return result


async def read_sse(app, content):
    parts = []
    fields = []
    result = {}
    finished = False
    size = 0
    turn = current.get()
    async for line in content:
        size += len(line)
        app.check(size <= 4_000_000, "Слишком длинный поток.")
        line = line.decode("utf-8").rstrip("\r\n")
        if line.startswith("data:"):
            fields.append(line[5:].lstrip())
        if line or not fields:
            continue
        data = "\n".join(fields)
        fields.clear()
        if data.strip() == "[DONE]":
            finished = True
            break
        item = json.loads(data)
        app.check(isinstance(item, dict) and not item.get("error"), "Ошибка потока.")
        for k in ("model", "usage"):
            if item.get(k):
                result[k] = item[k]
        for choice in item.get("choices") or []:
            if choice.get("index", 0) != 0:
                continue
            delta = (choice.get("delta") or {}).get("content")
            if isinstance(delta, str) and delta:
                if not parts and turn:
                    turn.first = time.perf_counter() - turn.start
                parts.append(delta)
            if choice.get("finish_reason"):
                finished = True
    app.check(finished and parts, "Поток прерван или пуст.")
    return {
        **result,
        "choices": [{"message": {"content": "".join(parts)}}],
        "_ih_stream": True,
    }


async def busy(app, dst, job, model):
    # Не мигаем карточкой на быстрых ответах.
    await asyncio.sleep(1.3)
    session = app.inlineui.Session(
        dst.chat, app.now() + 310, dst.message, topic=dst.topic
    )
    rich, actions = app.ui.render("", [("", "Отменить ход", "halt " + job)], None)
    rich["html"] = (
        "<p>🏷 <b>" + html.escape(model) + "</b> · готовлю ответ…</p>" + rich["html"]
    )
    try:
        await app.inlineui.post(app, session, rich)
        for k, action in actions.items():
            session.keys.add(k)
            app.inlineui.buttons[k] = (session, action, app.binding(action))
        await asyncio.Event().wait()
    finally:
        app.inlineui.expire(session)
        if session.posted_id:
            with suppress(Exception):
                await asyncio.wait_for(
                    app.user.delete_messages(dst.chat, [session.posted_id]), 4
                )
