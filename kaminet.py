"""Предустановка Kaminet. Только адрес из запроса и одна проба без истории."""

import asyncio
import re
import secrets
import time

import monitor

ROOT = "https://ai.kaminet.xyz/kaminet/v1"
NAME = "Kaminet"


def candidate(ids):
    names = [
        m
        for m in ids
        if not re.search(
            r"embed|tts|whisper|image|dall.?e|moderation|audio|rerank|video|music|transcrib|speech|sora|flux|veo",
            m,
            re.IGNORECASE,
        )
    ]

    def score(m):
        return (
            not bool(re.search(r"mini|nano|flash|lite|small", m, re.IGNORECASE)),
            not bool(
                re.search("chat|gpt|gemini|qwen|claude|deepseek", m, re.IGNORECASE)
            ),
            m.casefold(),
        )

    return min(names, key=score) if names else None


async def connect(app, key, wanted=""):
    app.check(
        isinstance(key, str) and re.fullmatch(r"[!-~]{8,500}", key),
        "Проверь ключ Kaminet.",
    )
    ps = app.providers()
    ident = next(
        (k for k, v in ps.items() if v["name"].casefold() == NAME.casefold()), None
    )
    if ident:
        app.check(
            ps[ident]["url"].rstrip("/") == ROOT,
            "Имя Kaminet занято сервисом с другим URL. Сначала переименуй его.",
        )
    else:
        ident = secrets.token_hex(6)
    started = time.monotonic()
    async with asyncio.timeout(35):
        catalog = await app.http(ROOT + "/models", key=key, retry=True)
    ids = sorted(
        {
            x["id"]
            for x in catalog["data"]
            if isinstance(x, dict)
            and isinstance(x.get("id"), str)
            and re.fullmatch(r"\S{1,256}", x["id"])
        }
    )
    app.check(ids, "Kaminet вернул пустой каталог. Сохранённые настройки не менялись.")
    app.check(
        not wanted or wanted in ids, "Указанная модель отсутствует в каталоге Kaminet."
    )
    elapsed = round(1000 * (time.monotonic() - started))
    keys = app.load("keys.json")
    prev = ps.get(ident, {})
    caps = prev.get("caps", {}) if keys.get(ident) == key else {}
    if keys.get(ident) != key:
        monitor.forget(app, ident)
    keys[ident] = key
    app.save("keys.json", keys)
    ps[ident] = {
        "url": ROOT,
        "name": NAME,
        "enabled": True,
        "caps": caps,
        "models": ids,
        **monitor.metadata(catalog, ids),
        "date": app.now(),
        "checked": app.now(),
        "ms": elapsed,
        "error": "",
    }
    app.put("providers", ps)
    monitor.provider_check(app, ident, True, elapsed)
    print(f"Kaminet · в каталоге {len(ids)} · {elapsed} мс")
    m = wanted or candidate(ids)
    if not m:
        print("Нет подходящей модели чата. Посмотри каталог в .health.")
        return False
    # Не назначать роль и функцию до проверки ответа.
    start = time.monotonic()
    try:
        app.charge("chat")
        async with asyncio.timeout(35):
            await monitor.call(
                app,
                ident,
                m,
                "chat",
                "chat/completions",
                {
                    "model": m,
                    "max_tokens": 24,
                    "messages": [{"role": "user", "content": "Reply only OK"}],
                },
                origin="проверка",
            )
    except (
        app.Error,
        OSError,
        app.aiohttp.ClientError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        AttributeError,
    ) as exc:
        if isinstance(exc, TimeoutError):
            monitor.record(app, ident, m, "chat", start, app.explain(exc), "проверка")
        print("Каталог сохранён. Проба чата не удалась · " + app.explain(exc))
        return False
    caps[m] = list(dict.fromkeys([*caps.get(m, []), "chat"]))
    app.put("providers", ps)
    if not app.get("rolechat"):
        app.put("rolechat", [ident, m])
        print("Установлена первая модель диалога.")
    else:
        print(
            "Текущая модель оставлена без изменений. Выбрать Kaminet можно через .ai."
        )
    print("Ответ получен · " + re.sub(r"[^a-zA-Z0-9._:/-]", "?", m))
    return True


async def setup(app, wanted="", replace=False):
    key = None
    if not replace:
        for ident, provider in app.providers().items():
            if (
                provider["name"].casefold() == NAME.casefold()
                and provider["url"].rstrip("/") == ROOT
            ):
                key = app.load("keys.json").get(ident)
    print("Kaminet · " + ROOT + " · одна короткая проба чата, возможна тарификация.")
    if not key:
        if app.sys.stdin.isatty():
            key = app.getpass.getpass("Ключ Kaminet (ввод скрыт): ").strip()
        else:
            key = app.sys.stdin.read(512).strip()
    async with app.aiohttp.ClientSession(
        connector=app.aiohttp.TCPConnector(resolver=app.Public(), limit=3),
        cookie_jar=app.aiohttp.DummyCookieJar(),
    ) as session:
        app.web = session
        return await connect(app, key, wanted)
