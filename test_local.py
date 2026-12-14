import asyncio
import io
import os
import sqlite3
import subprocess
import tempfile
from types import SimpleNamespace as N
from unittest.mock import AsyncMock

from PIL import Image

import assistant as a


async def test():
    a.init()
    a.bot = AsyncMock(return_value={"message_id": 1234})
    a.say = AsyncMock()
    a.bot_id = 999
    await a.menu("ai", "", a.OWNER)
    html = a.bot.call_args.kwargs["rich_message"]["html"]
    assert 'style="danger"' in html and "callback_data" in html
    k = next(iter(a.callbacks))
    a.dispatch = AsyncMock()
    q = {
        "id": "abc",
        "from": {"id": 1},
        "message": {
            "message_id": 1234,
            "from": {"id": 999},
            "chat": {"id": a.OWNER, "type": "private"},
        },
        "data": k,
    }
    await a.update({"callback_query": q})
    await a.update(
        {
            "message": {
                "from": {"id": 1},
                "chat": q["message"]["chat"],
                "text": ".backup",
            }
        }
    )
    assert not a.dispatch.called
    q["from"]["id"] = a.OWNER
    for _ in range(2):
        await a.update({"callback_query": q})
    assert a.dispatch.call_count == 1
    a.put(
        "providers",
        {
            "1": {"name": "A", "enabled": True, "models": ["old"]},
            "2": {"name": "B", "enabled": True, "models": ["old"]},
        },
    )
    a.api = AsyncMock(side_effect=[a.Error("HTTP 429"), {"data": [{"id": "new"}]}])
    await a.refresh("")
    assert a.providers()["1"]["models"] == ["old"] and a.providers()["2"]["models"] == [
        "new"
    ]
    ps = a.providers()
    ps["2"]["caps"] = {"new": ["chat", "image"]}
    a.put("providers", ps)
    await a.command("model chat B new")
    await a.command("model image B new")
    a.api = AsyncMock(
        return_value={
            "choices": [{"message": {"content": "тестовый ответ"}}],
            "usage": {"total_tokens": 2},
        }
    )
    await a.command("ask вопрос")
    assert a.get(f"history:{a.OWNER}:Основной")[-1]["content"] == "тестовый ответ"
    mock_picture = io.BytesIO()
    Image.new("RGB", (100, 100), "green").save(mock_picture, "PNG")
    a.api = AsyncMock(
        return_value={
            "data": [{"b64_json": a.base64.b64encode(mock_picture.getvalue()).decode()}]
        }
    )
    a.file = AsyncMock()
    await a.command("img рисунок")
    assert a.file.call_count == 2
    a.put("budget", 3)
    a.put("costchat", 2)
    a.charge()
    try:
        a.charge()
    except a.Error:
        pass
    else:
        raise AssertionError()
    a.put("budget", 0)
    a.user = N(
        get_entity=AsyncMock(return_value=N(bot=False)),
        send_message=AsyncMock(return_value=N(id=9)),
    )
    a.put("quiet", "0-0")
    c = 42
    orig = asyncio.sleep

    async def instant(n):
        pass

    asyncio.sleep = instant
    for mode in ("manual", "off", "stop", "ok"):
        a.change(c, mode="on", until=0)
        a.batches[c] = ["привет"]

        async def fake(c, s, mode=mode):
            if mode == "manual":
                await a.event(
                    N(
                        chat_id=c,
                        is_private=True,
                        out=True,
                        sender_id=a.OWNER,
                        message=N(
                            raw_text="привет", id=10, fwd_from=None, via_bot_id=None
                        ),
                    )
                )
            if mode == "off":
                a.change(c, mode="off")
            if mode == "stop":
                a.stopall()
            return "привет"

        a.imitation = fake
        await a.respond(c, a.state(c)["rev"])
        assert a.user.send_message.call_count == int(mode == "ok")
    asyncio.sleep = orig
    assert a.once("in:42:1") and not a.once("in:42:1")
    await a.command("note тест")
    await a.command("remind 1m текст")
    a.sql("update jobs set d=0")
    a.db.close()
    a.init()
    a.say.reset_mock()
    await a.tick()
    await a.tick()
    assert a.say.call_count == 1
    copy = sqlite3.connect(a.backup())
    assert (
        copy.execute("pragma integrity_check").fetchone()[0] == "ok"
        and copy.execute("select t from notes").fetchone()[0] == "тест"
    )
    copy.close()
    b = io.BytesIO()
    Image.new("RGB", (120, 60), "red").save(b, "PNG")
    pic = a.picture(b.getvalue(), size=80)
    assert Image.open(io.BytesIO(pic)).size == (80, 40)
    assert a.pdf("Привет", [pic]).startswith(b"%PDF")
    wav = await asyncio.to_thread(
        subprocess.check_output,
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "sine=duration=1",
            "-f",
            "wav",
            "pipe:1",
        ],
    )
    assert (await a.convert(wav, "ogg")).startswith(b"OggS")
    try:
        await a.convert(b"wrong", "mp3")
    except a.Error:
        pass
    else:
        raise AssertionError()
    for ip in ["127.0.0.1", "10.1.2.3", "::1", "169.254.169.254"]:
        try:
            a.public(ip)
        except a.Error:
            continue
        raise AssertionError()
    a.db.close()
    print("OK")


with tempfile.TemporaryDirectory() as td:
    os.chdir(td)
    asyncio.run(test())
