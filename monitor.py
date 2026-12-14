"""Проверки каталогов, реальных ответов и стоимости. Данные диалогов в тестах не используются."""

import asyncio
import hashlib
import re
import time
from contextvars import ContextVar

INTERVAL = 600
COMMANDS = {
    "health": "Состояние сервисов и моделей",
    "ping": "Пинг Telegram и время работы бота",
}
ACTIONS = set(COMMANDS) | {
    "modelsview",
    "modeldiff",
    "modelarchive",
    "modelinfo",
    "testnow",
    "testauto",
    "teststop",
    "watch",
    "checkone",
    "pinglist",
    "fleet",
    "refreshhealth",
    "probeoptions",
    "allprobes",
    "streamset",
}


syncing = {}
views = {}
editing = set()
redrawing = ContextVar("catalog_redraw_until", default=0)


def catalog_ids(data):
    ids = data["data"]
    if not isinstance(ids, list) or len(ids) > 50000:
        raise ValueError
    return sorted(
        {
            x["id"]
            for x in ids
            if isinstance(x, dict)
            and isinstance(x.get("id"), str)
            and re.fullmatch(
                r"[^\s\x00-\x1f\x7f\ud800-\udfff\u202a-\u202e\u2066-\u2069]{1,256}",
                x["id"],
            )
        }
    )


def metadata(data, ids):
    allowed = set(ids)
    windows = {}
    names = {}
    for entry in data["data"]:
        if not isinstance(entry, dict):
            continue
        model = entry.get("id")
        if not isinstance(model, str) or model not in allowed:
            continue
        for key in ("context_length", "context_window"):
            size = entry.get(key)
            if type(size) is int and 0 < size < 10**10:
                windows[model] = size
                break
        title = entry.get("display_name") or entry.get("name")
        if (
            model.isdecimal()
            and isinstance(title, str)
            and re.fullmatch(r"[\w./:@+() -]{1,100}", title)
        ):
            names[model] = title.strip() or model
    return {"windows": windows, "names": names}


def name(v, m):
    return v.get("names", {}).get(m, m)


def fleet_key(app):
    return tuple(
        sorted(
            (k, *app.manager.version(v))
            for k, v in app.providers().items()
            if v["enabled"]
        )
    )


async def fleet(app, mode):
    ps = {p: v for p, v in app.providers().items() if v["enabled"]}
    if mode:
        app.check(
            mode in ("on", "off") and app.ui.origin.get(), "Выбери режим в мониторинге."
        )
        for p, v in ps.items():
            app.put("auto8:" + p, mode == "on")
            if mode == "on":
                sync_catalog(app, p, v)
            else:
                app.sql("DELETE FROM probes WHERE provider=?", p)
        return await listing(app)
    total = sum(len(candidates(v)) for v in ps.values())
    active = app.sql("SELECT count(*) FROM probes WHERE enabled=1").fetchone()[0]
    quota = app.get("limit", 50)
    return await app.panel(
        "Автотесты моделей",
        [("", "Проверять все", "fleet on"), ("", "Выключить все", "fleet off")],
        "health",
        info=f"Сейчас включено — {active}. Короткая проба каждые 10 минут для {total} текстовых моделей и новых моделей текущих сервисов. До {144 * total} платных вызовов в сутки при достаточном лимите. Лимит — {quota}. Для диалога остаётся минимум 20 % квоты.",
    )


def at_reserve(app):
    day = app.stamp(app.now())[:10]
    quota = app.get("limit", 50)
    if app.get("calls" + day, 0) >= quota * 4 // 5:
        return True
    budget = app.get("budget", 0)
    cost = app.get("costchat", 0)
    return bool(
        budget and (not cost or app.get("reserved" + day, 0) + cost > budget * 0.8)
    )


def track(key, action, until, session=None):
    views.pop(key, None)
    if action:
        while len(views) >= 20:
            views.pop(next(iter(views)))
        views[key] = (until, action, session)


async def redraw(app):
    # Никогда не создавать новое сообщение и не продлевать срок кнопок автоматически.
    for key, item in list(views.items()):
        until, action, sess = item
        if views.get(key) is not item:
            continue
        if until <= app.now() + 5:
            views.pop(key, None)
            continue
        if sess:
            if sess.busy or not sess.inline_id or sess.chat in app.inlineui.inputs:
                continue
            sess.busy = True
        elif not any(row[2] == key for row in app.callbacks.values()) or app.waiting:
            continue
        editing.add(key)
        ctx = redrawing.set(until)
        origin = app.ui.origin.set(key)
        active = app.inlineui.active.set(sess)
        try:
            async with asyncio.timeout(6):
                await app.command(action, sess.chat if sess else app.OWNER)
        except Exception:  # noqa: BLE001 — ошибка правки панели не должна останавливать мониторинг
            views.pop(key, None)
        finally:
            editing.discard(key)
            app.inlineui.active.reset(active)
            app.ui.origin.reset(origin)
            redrawing.reset(ctx)
            if sess:
                sess.busy = False
        await asyncio.sleep(0.2)


def init(app):
    app.db.executescript("""
    CREATE TABLE IF NOT EXISTS capability(provider TEXT,model TEXT,kind TEXT,checked REAL,ok INTEGER,ms INTEGER,reason TEXT,origin TEXT,PRIMARY KEY(provider,model,kind));
    CREATE TABLE IF NOT EXISTS probes(provider TEXT,model TEXT,enabled INTEGER,last REAL DEFAULT 0,notice TEXT DEFAULT '',PRIMARY KEY(provider,model));
    CREATE INDEX IF NOT EXISTS probes_ready ON probes(enabled,last);
    CREATE TABLE IF NOT EXISTS uptime(provider TEXT,checked REAL,ok INTEGER,ms INTEGER);
    CREATE INDEX IF NOT EXISTS uptime_time ON uptime(provider,checked);
    """)


def forget(app, p):
    app.put("auto8:" + p, False)
    app.put("stream:" + p, False)
    for table in ["capability", "probes", "uptime"]:
        app.sql(f"DELETE FROM {table} WHERE provider=?", p)


def provider_check(app, p, ok, ms):
    app.sql("INSERT INTO uptime VALUES(?,?,?,?)", p, app.now(), int(ok), ms)
    app.sql(
        "DELETE FROM uptime WHERE provider=? AND checked<?", p, app.now() - 7 * 86400
    )


def record(app, p, m, kind, start, reason="", origin="запрос"):
    if p not in app.providers():
        return
    app.sql(
        "REPLACE INTO capability VALUES(?,?,?,?,?,?,?,?)",
        p,
        m,
        kind,
        app.now(),
        int(not reason),
        max(0, round(1000 * (time.monotonic() - start))),
        reason[:180],
        origin,
    )


async def call(app, p, m, kind, path, data, upload=None, raw=False, origin="запрос"):
    start = time.monotonic()
    try:
        answer = await app.api(p, path, data, upload, raw)
        if kind == "chat":
            result = answer["choices"][0]["message"]["content"]
            app.check(
                isinstance(result, str) and result.strip(), "Модель не вернула текст"
            )
        elif kind == "image":
            img = answer["data"][0]
            app.check(img.get("b64_json") or img.get("url"), "Нет изображения")
        elif kind == "stt":
            app.check(isinstance(answer.get("text"), str), "Нет расшифровки")
        elif kind == "tts":
            app.check(isinstance(answer, bytes) and answer, "Нет звука")
    except (
        TimeoutError,
        app.Error,
        OSError,
        app.aiohttp.ClientError,
        ValueError,
        TypeError,
        KeyError,
        AttributeError,
        IndexError,
    ) as e:
        record(app, p, m, kind, start, app.explain(e), origin)
        raise
    if kind != "image":
        record(app, p, m, kind, start, origin=origin)
    return answer


def provider_badge(app, v):
    if not v["enabled"]:
        return "○ выключен"
    if not v.get("checked"):
        return "○ ещё не проверен"
    if app.now() - v["checked"] > INTERVAL * 2:
        return "◷ устарело"
    if v.get("error"):
        return "⚠ " + v["error"][:40]
    return f"● {v.get('ms', 0)} мс · {len(v['models'])} мод."


def status(app, p, m, kind=None):
    if kind:
        row = app.sql(
            "select checked,ok,ms,reason,origin,kind from capability where provider=? and model=? and kind=?",
            p,
            m,
            kind,
        ).fetchone()
    else:
        row = app.sql(
            "select checked,ok,ms,reason,origin,kind from capability where provider=? and model=? order by checked desc limit 1",
            p,
            m,
        ).fetchone()
    if not row:
        return "○ нет теста", "Пока не было запросов"
    t, ok, ms, err, origin, scope = row
    desc = (
        ("✓ ответ" if ok else "⚠ ошибка")
        if app.now() - t < 2 * INTERVAL
        else "◷ устарело"
    )
    return (
        desc,
        f"{app.ui.CAPS.get(scope, scope)} · {origin} · {app.stamp(t)} · {ms} мс · "
        + (err or "ответ получен"),
    )


def dashboard(app, c, p, m, v):
    sess = app.inlineui.active.get()
    key = (
        f"public:{c}:{sess.topic}:"
        if sess and not app.get("reply_private:" + str(c), False)
        else f"history:{c}:"
    )
    hist = app.get(key + app.dialog_name(c), [])
    actual = app.get("system", app.DEFAULT_PROMPT)
    day = app.stamp(app.now())[:10]
    caps = v.get("caps", {}).get(m, [])
    model = status(app, p, m, "chat")[0] if v else "не выбрана"
    if v and m not in available(v):
        model = "вне каталога"
    service = (
        app.ui.InlineAction(v["name"], "provider " + v["name"], provider_badge(app, v))
        if v
        else app.ui.InlineAction("Подключить", "wizard")
    )
    role = "chat" if c == app.OWNER else str(c)
    model_link = app.ui.InlineAction(
        name(v, m) if v else "Выбрать", "models " + role, model if v else ""
    )
    return [
        ("Сервис", service),
        ("Модель", model_link),
        (
            "Доступ",
            ("ключ есть" if app.load("keys.json").get(p) else "нет ключа")
            + f" · {app.get('calls' + day, 0)}/{app.get('limit', 50)} за день",
        ),
        (
            "Диалог",
            app.dialog_name(c) + f" · {len(hist) // 2}/{app.get('context', 6)} пар",
        ),
        (
            "Ответ",
            str(app.get("tokens", 1000))
            + " токенов"
            + (f" · t {app.get('temperature', 0.7)}" if "temp" in caps else ""),
        ),
        ("Функции", "Файлы · память" + (" · фото" if "vision" in caps else "")),
        (
            "Промпт",
            str(len(actual))
            + " зн. · "
            + ("стандартный" if actual == app.DEFAULT_PROMPT else "свой"),
        ),
    ]


def ident(m):
    return hashlib.sha256(m.encode()).hexdigest()[:20]


async def listing(app, arg="", manage=False):
    ps = app.providers()
    rows = []
    for p, v in sorted(ps.items(), key=lambda x: x[1]["name"].casefold()):
        rows.append(
            (
                "",
                v["name"] + " · " + provider_badge(app, v),
                "provider " + v["name"] if manage else "modelsview " + p,
            )
        )
    page = int(arg or 0)
    key = "providers" if manage else "health"
    rows = app.pages(rows, page, key, 6)
    if manage:
        rows.extend(
            [
                ("", "Добавить", "wizard"),
                ("", "Обновить все", "pinglist"),
                ("", "Мониторинг", "health"),
            ]
        )
    else:
        rows.extend(
            [
                ("", "Обновить каталог", "refreshhealth"),
                ("", "Автотесты", "fleet"),
                ("", "Провайдеры", "providers"),
            ]
        )
    active = sum(bool(v["enabled"]) for v in ps.values())
    ok = sum(provider_badge(app, v).startswith("●") for v in ps.values())
    facts = [
        ("Сервисы", f"{active} вкл. · {ok} ответили"),
        (
            "Модели",
            str(sum(len(v["models"]) for v in ps.values() if v["enabled"]))
            + " · каждые 10 мин",
        ),
        ("Опрос", app.stamp(app.get("health_last"))),
        (
            "Тесты ИИ",
            str(app.sql("select count(*) from probes where enabled=1").fetchone()[0])
            + " включено",
        ),
    ]
    if (
        at_reserve(app)
        and app.sql("SELECT 1 FROM probes WHERE enabled=1 LIMIT 1").fetchone()
    ):
        facts.append(("Автотесты", "пауза · резерв дневного лимита или бюджета"))
    if app.get("probe_error"):
        facts.append(("Ошибка проверки", app.get("probe_error")))
    return await app.panel(
        "Провайдеры" if manage else "Мониторинг",
        rows,
        "ai",
        facts=facts,
        live=key + " " + str(page),
        info=(
            "Нажми на сервис, чтобы увидеть его модели."
            if ps
            else "Добавь первый сервис в разделе «Провайдеры»."
        )
        if not manage
        else "",
    )


def available(v):
    if not v.get("date"):
        return model_list(v)
    return sorted(set(v["models"]), key=lambda x: (x not in v["caps"], x.casefold()))


def model_list(v):
    return sorted(
        set(v["models"]) | set(v["caps"]),
        key=lambda x: (x not in v["caps"], x.casefold()),
    )


async def page(app, p, tail, archive=False):
    v = app.providers().get(p)
    app.check(v, "Провайдер удалён.")
    n, query = app.parts(tail)
    n = max(0, int(n or 0))
    missing = sorted(set(v["caps"]) - set(available(v)))
    base = "modelarchive" if archive else "modelsview"
    names = [
        m
        for m in (missing if archive else available(v))
        if query.casefold() in m.casefold() or query.casefold() in name(v, m).casefold()
    ]
    n = min(n, max(0, (len(names) - 1) // 7))
    rows = []
    for m in names[n * 7 : n * 7 + 7]:
        badge = status(app, p, m)[0]
        if archive:
            badge = "нет в списке"
        rows.append(
            (
                "",
                badge + " · " + name(v, m),
                "modelinfo " + p + " " + ident(m) + " " + str(n) + " " + query,
            )
        )
    if n:
        rows.append(("", "←", f"{base} {p} {n - 1} {query}"))
    if n * 7 + 7 < len(names):
        rows.append(("", "→", f"{base} {p} {n + 1} {query}"))
    rows.append(("", "Поиск", f"input {base} {p} 0"))
    if v["enabled"]:
        rows.append(("", "Обновить", "checkone " + p))
    if v["enabled"] and not archive:
        rows.append(("", "Автотесты", "probeoptions " + p))
    if archive:
        rows.append(("", "В каталоге", "modelsview " + p))
    else:
        rows.append(("", "Изменения", "modeldiff " + p))
        if missing:
            rows.append(("", "Вне каталога", "modelarchive " + p))
    if query:
        rows.append(("", "Сбросить фильтр", "modelsview " + p))
    rows.append(("", "Настройки сервиса", "provider " + v["name"]))
    good, total = app.sql(
        "select sum(ok),count(*) from uptime where provider=? and checked>=?",
        p,
        app.now() - 86400,
    ).fetchone()
    facts = [
        ("Каталог", provider_badge(app, v)),
        ("Проверка", app.stamp(v.get("checked"))),
        ("За сутки", f"{good or 0}/{total} успешных проверок"),
        ("Модели", f"{len(names)} · стр. {n + 1}/{max(1, (len(names) + 6) // 7)}"),
    ]
    if v.get("error"):
        facts.append(("Список от", app.stamp(v.get("date"))))
    return await app.panel(
        v["name"] + (" · архив" if archive else " · модели"),
        rows,
        "provider " + v["name"] if not archive else "modelsview " + p,
        facts=facts,
        live=f"{base} {p} {n} {query}".strip(),
        info=v.get("error")
        or (
            "Функции сохранены. Этих моделей нет в последнем каталоге."
            if archive
            else ""
        ),
    )


def model_from(app, p, slug):
    v = app.providers().get(p)
    app.check(v, "Провайдер удалён.")
    model = next((m for m in model_list(v) if ident(m) == slug), None)
    app.check(model, "Список изменился. Открой мониторинг заново.")
    return v, model


async def details(app, p, tail):
    slug, page_arg = app.parts(tail)
    v, m = model_from(app, p, slug)
    caps = v["caps"].get(m, [])
    path = p + " " + slug
    probe = app.sql(
        "select enabled,notice from probes where provider=? and model=?", p, m
    ).fetchone()
    rows = []
    scopes = [cap for cap in caps if cap in {"chat", "tts", "stt", "image"}]
    present = m in available(v)
    if v["enabled"] and present:
        for cap in scopes:
            rows.append(
                ("", "Выбрать · " + app.ui.ROLES[cap], f"model {cap} {v['name']} {m}")
            )
        if "chat" in caps:
            rows.append(("", "Тестовый запрос", "watch " + path))
            if probe and probe[0]:
                rows.append(("", "Отключить автотест", "teststop " + path))
    if probe and probe[0] and "chat" not in caps:
        rows.append(("", "Отключить автотест", "teststop " + path))
    if v["enabled"] and present and "chat" not in caps:
        rows.append(("", "Проверить чат", "trychat " + path))
    rows.append(("", "Возможности", "caps " + path))
    facts = [
        ("Сервис", v["name"]),
        (
            "В каталоге",
            "не проверено"
            if not v.get("date")
            else ("да" if m in v["models"] else "нет"),
        ),
        (
            "Функции",
            ", ".join(app.ui.CAPS.get(cap, cap) for cap in caps) or "не заданы",
        ),
    ]
    if "chat" not in scopes and probe:
        facts.append(("Проба чата", status(app, p, m, "chat")[1]))
    for cap in scopes:
        badge, detail = status(app, p, m, cap)
        facts.append((app.ui.CAPS[cap], badge + " · " + detail))
    if "chat" in caps or probe:
        facts.append(
            (
                "Автотест",
                ("10 мин" if probe and probe[0] else "выкл.")
                + (" · " + probe[1] if probe and probe[1] else ""),
            )
        )
    return await app.panel(
        name(v, m),
        rows,
        (("modelsview " if present else "modelarchive ") + p + " " + page_arg).strip(),
        facts=facts,
        live="modelinfo " + p + " " + tail,
    )


def candidates(v):
    # Не генерируем платные картинки и звук в фоне.
    return [
        m
        for m in available(v)
        if "chat" in v["caps"].get(m, [])
        or (
            not v["caps"].get(m)
            and not re.search(
                r"(?i)(embed|rerank|moderation|whisper|tts|image|dall-e|transcri|video|audio|speech)",
                m,
            )
        )
    ]


async def options(app, cmd, p, tail):
    v = app.providers().get(p)
    app.check(v and v["enabled"], "Сервис недоступен.")
    if cmd in ("allprobes", "streamset"):
        app.check(
            app.ui.origin.get() and tail in ("on", "off"), "Открой карточку сервиса."
        )
        if cmd == "streamset":
            app.put("stream:" + p, tail == "on")
        else:
            app.put("auto8:" + p, tail == "on")
            if tail == "off":
                app.sql("DELETE FROM probes WHERE provider=?", p)
            else:
                app.sql("DELETE FROM probes WHERE provider=? AND enabled=0", p)
                sync_catalog(app, p, v)
    auto = app.get("auto8:" + p, False)
    stream = app.get("stream:" + p, False)
    n = len(candidates(v))
    day = app.stamp(app.now())[:10]
    quota = app.get("limit", 50)
    used = app.get("calls" + day, 0)
    count = app.sql(
        "SELECT COUNT(*) FROM probes WHERE provider=? AND enabled=1", p
    ).fetchone()[0]
    return await app.panel(
        "Автотесты моделей",
        [
            (
                "",
                "Выключить все" if auto else "Проверять все",
                "allprobes " + p + (" off" if auto else " on"),
            ),
            (
                "",
                "Поток · вкл." if stream else "Поток · выкл.",
                "streamset " + p + (" off" if stream else " on"),
            ),
        ],
        "modelsview " + p,
        facts=[
            ("Сервис", v["name"]),
            ("В очереди", str(count)),
            ("За день", f"{used}/{quota}"),
        ],
        info=f"Все текстовые модели, включая новые. Сейчас {n}. До {144 * n} платных запросов в сутки. Интервал 10 минут. Часть лимита остаётся для диалога. Поток нужен для TTFT и требует поддержки SSE.",
    )


def sync_catalog(app, p, v):
    if not (v["enabled"] and app.get("auto8:" + p, False)):
        return
    wanted = set(candidates(v))
    existing = {
        m for (m,) in app.sql("SELECT model FROM probes WHERE provider=?", p).fetchall()
    }
    app.sql("savepoint sync_probes")
    try:
        app.db.executemany(
            "INSERT OR IGNORE INTO probes(provider,model,enabled) VALUES(?,?,1)",
            ((p, m) for m in sorted(wanted - existing)),
        )
        app.db.executemany(
            "DELETE FROM probes WHERE provider=? AND model=?",
            ((p, m) for m in existing - wanted),
        )
    except Exception:
        app.sql("rollback to sync_probes")
        raise
    finally:
        app.sql("release sync_probes")


async def test_chat(app, p, m):
    v = app.providers().get(p, {})
    app.check(
        v.get("enabled")
        and (
            "chat" in v["caps"].get(m, [])
            or (app.get("auto8:" + p, False) and not v["caps"].get(m))
        ),
        "Модель чата не настроена.",
    )
    app.charge("chat")
    data = {
        "model": m,
        "messages": [{"role": "user", "content": "Reply only OK"}],
        "max_tokens": 8,
    }
    async with asyncio.timeout(30):
        await call(app, p, m, "chat", "chat/completions", data, origin="тест")


async def run_probes(app):
    limit = asyncio.Semaphore(2)
    ps = app.providers()
    eligible = {p: set(candidates(v)) for p, v in ps.items() if v["enabled"]}

    async def run(p, m):
        async with limit:
            if at_reserve(app) or m not in eligible.get(p, ()):
                return
            v = app.providers().get(p, {})
            if not v.get("enabled") or (v.get("date") and m not in v["models"]):
                return
            updated = app.sql(
                "UPDATE probes SET last=?,notice='' WHERE provider=? AND model=? AND enabled=1 AND last<=?",
                app.now(),
                p,
                m,
                app.now() - INTERVAL,
            )
            if not updated.rowcount:
                return
            try:
                await test_chat(app, p, m)
            except (
                app.Error,
                app.aiohttp.ClientError,
                OSError,
                ValueError,
                KeyError,
                TypeError,
                IndexError,
                AttributeError,
            ) as exc:
                why = app.explain(exc)
                if isinstance(exc, TimeoutError):
                    record(app, p, m, "chat", time.monotonic() - 30, why, "тест")
                app.sql(
                    "update probes set notice=? where provider=? and model=?",
                    (why[:100]),
                    p,
                    m,
                )

    jobs = app.sql(
        "SELECT provider,model FROM probes WHERE enabled=1 AND last<=? ORDER BY last,rowid LIMIT 100",
        app.now() - INTERVAL,
    ).fetchall()
    for i in range(0, len(jobs), 2):
        if at_reserve(app):
            break
        await asyncio.gather(*(run(p, m) for p, m in jobs[i : i + 2]))


async def probe_timer(app):
    # Календарь проб независим от ответов /models и момента запуска службы.
    while True:
        try:
            if app.sql(
                "select 1 from probes where enabled=1 and last<=? limit 1",
                app.now() - INTERVAL,
            ).fetchone() and not at_reserve(app):
                await run_probes(app)
                await redraw(app)
            if app.get("probe_error"):
                app.put("probe_error", "")
        except Exception as exc:  # noqa: BLE001
            app.put("probe_error", app.explain(exc))
        await asyncio.sleep(5)


async def run(app):
    while True:
        started = time.monotonic()
        try:
            if app.providers():
                await app.refresh("")
                app.put("health_last", app.now())
                await redraw(app)
            app.put("health_error", "")
        except Exception as exc:  # noqa: BLE001 — сбой мониторинга не останавливает получение команд
            app.put("health_error", app.explain(exc))
        await asyncio.sleep(max(1, INTERVAL - (time.monotonic() - started)))


async def handle(app, cmd, arg):
    p, tail = app.parts(arg)
    if cmd == "fleet":
        return await fleet(app, arg)
    if cmd in ("probeoptions", "allprobes", "streamset"):
        return await options(app, cmd, p, tail)
    if cmd in ("ping", "pinglist", "refreshhealth"):
        if arg:
            app.check(
                any(
                    v["name"] == arg and v["enabled"] for v in app.providers().values()
                ),
                "Активный провайдер не найден.",
            )
        await app.refresh(arg)
        if not arg:
            app.put("health_last", app.now())
        return await listing(app, manage=cmd == "pinglist")
    if cmd == "health":
        return await listing(app, arg)
    if cmd == "checkone":
        v = app.providers().get(p)
        app.check(v and v["enabled"], "Сервис выключен.")
        await app.refresh(v["name"])
        return await page(app, p, "")
    if cmd in ("modelsview", "modelarchive"):
        return await page(app, p, tail, cmd == "modelarchive")
    if cmd == "modeldiff":
        v = app.providers().get(p)
        app.check(v, "Провайдер удалён.")
        lines = ["+ " + x for x in v.get("added", [])] + [
            "− " + x for x in v.get("removed", [])
        ]
        n = min(max(0, int(tail or 0)), max(0, (len(lines) - 1) // 12))
        rows = []
        if n:
            rows.append(("", "←", f"modeldiff {p} {n - 1}"))
        if (n + 1) * 12 < len(lines):
            rows.append(("", "→", f"modeldiff {p} {n + 1}"))
        rows.append(("", "Модели", "modelsview " + p))
        return await app.panel(
            "Изменения каталога",
            rows,
            "provider " + v["name"],
            facts=[
                ("Сервис", v["name"]),
                ("Обновление", app.stamp(v.get("changed_at"))),
                ("Новые", len(v.get("added", []))),
                ("Выбыли", len(v.get("removed", []))),
            ],
            live="modeldiff " + arg,
            info="\n".join(lines[12 * n : 12 * n + 12])
            or "Состав каталога пока не менялся.",
        )
    if cmd == "modelinfo":
        return await details(app, p, tail)
    v, m = model_from(app, p, tail)
    app.check(cmd == "teststop" or m in available(v), "Модели больше нет в каталоге.")
    app.check("chat" in v["caps"].get(m, []), "Для этой модели нет проверки чата.")
    if cmd == "watch":
        return await app.panel(
            "Проверить модель?",
            [
                ("", "Один запрос", "testnow " + arg),
                ("", "Каждые 10 минут", "testauto " + arg),
            ],
            "modelinfo " + arg,
            info=f"{v['name']} · {m}\nЗапрос «Reply only OK» без переписки, до 8 токенов ответа. Может тарифицироваться. Автотест — до 144 запросов в сутки на модель. Учитывается общий лимит {app.get('limit', 50)}.",
        )
    app.check(v.get("enabled") or cmd == "teststop", "Сервис выключен.")
    if cmd == "testnow":
        try:
            await test_chat(app, p, m)
        except (
            app.Error,
            app.aiohttp.ClientError,
            OSError,
            KeyError,
            IndexError,
            TypeError,
            ValueError,
            AttributeError,
        ) as exc:
            if isinstance(exc, TimeoutError):
                record(
                    app, p, m, "chat", time.monotonic() - 30, app.explain(exc), "тест"
                )
            return await app.panel(
                "Тест не завершён",
                [("", "К модели", "modelinfo " + arg)],
                "health",
                info=app.explain(exc),
            )
    elif cmd == "testauto":
        app.sql(
            "insert into probes(provider,model,enabled) values(?,?,1) on conflict(provider,model) do update set enabled=1",
            p,
            m,
        )
        await run_probes(app)
    elif cmd == "teststop":
        app.sql("update probes set enabled=0 where provider=? and model=?", p, m)
    return await details(app, p, tail)


def batch(app, entries):
    """Импорт новых сервисов после проверки всего списка."""
    check = app.check
    check(
        isinstance(entries, list) and 1 <= len(entries) <= 500,
        "Ожидается список из 1–500 сервисов.",
    )
    ps = app.providers()
    keys = app.load("keys.json")
    used = {v["name"].casefold() for v in ps.values()}
    new = []
    for i, entry in enumerate(entries, 1):
        err = f"Проверь запись №{i}: новое имя, HTTPS, совместимость OpenAI Bearer, ключ и модели."
        check(isinstance(entry, dict) and entry.get("protocol") == "openai-bearer", err)
        name = entry.get("name", "")
        check(
            isinstance(name, str)
            and app.re.fullmatch(r"[\w-]{1,40}", name)
            and name.casefold() not in used,
            err,
        )
        used.add(name.casefold())
        check(isinstance(entry.get("base_url"), str), err)
        u = app.URL(entry["base_url"].strip().rstrip("/"))
        check(
            u.scheme == "https"
            and u.host
            and not u.user
            and not u.password
            and not u.query
            and not u.fragment,
            err,
        )
        key = entry.get("key")
        caps = entry.get("models")
        check(
            isinstance(key, str)
            and key.strip()
            and "\n" not in key
            and "\r" not in key
            and isinstance(caps, dict)
            and caps,
            err,
        )
        for m, cs in caps.items():
            check(
                isinstance(m, str)
                and app.re.fullmatch(r"\S{1,256}", m)
                and isinstance(cs, list)
                and all(isinstance(cap, str) for cap in cs)
                and set(cs) <= set(app.ui.CAPS)
                and set(cs) & {"chat", "image", "stt", "tts"},
                err,
            )
            check(
                ("vision" not in cs or "chat" in cs)
                and ("edit" not in cs or "image" in cs),
                err,
            )
        p = app.secrets.token_hex(6)
        keys[p] = key.strip()
        ps[p] = {
            "name": name,
            "url": str(u),
            "caps": caps,
            "models": list(caps),
            "enabled": True,
        }
        new.append(p)
    app.save("keys.json", keys)
    app.put("providers", ps)
    missing = {role for role in app.ui.ROLES if not app.get("role" + role)}
    for p in new:
        if not missing:
            break
        for role in tuple(missing):
            for m, cs in ps[p]["caps"].items():
                if ("chat" if role == "auto" else role) in cs:
                    app.put("role" + role, [p, m])
                    missing.remove(role)
                    break
    return len(new)
