"""Ограниченные действия от имени службы. Модель может лишь предложить действие."""

import asyncio
import json
import os
import re
import secrets
import shutil
import time
from pathlib import Path

restart_requested = asyncio.Event()
plans = {}
started = time.monotonic()
LABELS = {"restart": "Перезапустить бота", "backup": "Сделать копию базы"}
LABELS.update(optimize="Обслужить базу", release="Освободить память бота")
DESCR = {
    "optimize": "SQLite обновит статистику и попробует сжать журнал WAL. При активной записи операция может отложиться. Данные не удаляются.",
    "release": "Сборка мусора Python и освобождение кэша SQLite. Переписка, оповещения и файлы сохранятся.",
    "restart": "Приложение отключится примерно на 15 секунд. systemd запустит его снова. Текущие кнопки и черновики устареют. Сам сервер продолжит работу.",
    "backup": "Копия SQLite с заметками и историей останется на этом VPS. Сессия Telegram и файл ключей в неё не входят.",
}


def inspect_db():
    import sqlite3

    from contextlib import closing

    with closing(sqlite3.connect("file:data.db?mode=ro", uri=True, timeout=1)) as conn:
        try:
            until = time.monotonic() + 8
            conn.set_progress_handler(lambda: int(time.monotonic() > until), 10000)
            ok = conn.execute("PRAGMA quick_check(1)").fetchone() == ("ok",)
            return "Проверка пройдена" if ok else "Обнаружена ошибка SQLite"
        finally:
            conn.set_progress_handler(None, 0)


def optimize_db():
    import sqlite3

    db = sqlite3.connect("data.db", timeout=1)
    try:
        db.execute("PRAGMA optimize")
        return db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0] == 0
    finally:
        db.close()


def dbsize():
    return sum(
        os.stat(p).st_size
        for p in ("data.db", "data.db-wal", "data.db-shm")
        if os.path.isfile(p)
    )


def extra_metrics():
    data = {"db_mib": round(dbsize() / 1024**2, 2)}
    for line in Path("/proc/self/status").read_text().splitlines():
        if line.startswith("VmRSS:"):
            data["rss_mib"] = int(line.split()[1]) // 1024
    stats = os.statvfs(".")
    if stats.f_files:
        data["free_inodes_percent"] = round(100 * stats.f_favail / stats.f_files, 1)
    return data


async def service_report():
    result = []
    for unit in (
        "dmgtg",
        "nginx",
        "apache2",
        "caddy",
        "postgresql",
        "redis-server",
        "docker",
    ):
        try:
            proc = await asyncio.create_subprocess_exec(
                "/usr/bin/systemctl",
                "show",
                unit + ".service",
                "-p",
                "LoadState",
                "-p",
                "ActiveState",
                "--no-pager",
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
            try:
                raw, _ = await asyncio.wait_for(proc.communicate(), 2)
            finally:
                if proc.returncode is None:
                    proc.kill()
                    await proc.wait()
        except (OSError, TimeoutError):
            break
        if b"LoadState=loaded" in raw:
            state = dict(
                line.split("=", 1) for line in raw.decode().splitlines() if "=" in line
            )
            label = {
                "active": "работает",
                "failed": "сбой",
                "inactive": "остановлена",
                "activating": "запускается",
            }.get(state.get("ActiveState"), "переход")
            result.append((unit, label))
    return result or [("systemd", "нет доступных сведений")]


async def completed(app, label, result):
    app.put("host_last", {"time": app.now(), "title": label, "result": result})
    return await app.panel(
        "Отчёт VPS",
        [("", "Обновить", "vps")],
        "vps",
        facts=[("Действие", label), ("Итог", result), ("Время", app.stamp(app.now()))],
    )


def snapshot():
    mem = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        k, _, v = line.partition(":")
        if k in {"MemTotal", "MemAvailable"}:
            mem[k] = int(v.split()[0]) // 1024
    fs = shutil.disk_usage(".")
    return {
        **extra_metrics(),
        "cpu": os.cpu_count() or 1,
        "load1_5_15": [round(x, 2) for x in os.getloadavg()],
        "memory_mb": mem["MemTotal"],
        "available_mb": mem["MemAvailable"],
        "disk_gb": round(fs.total / 1024**3, 1),
        "free_gb": round(fs.free / 1024**3, 1),
        "uptime_min": int(float(Path("/proc/uptime").read_text().split()[0]) / 60),
        "process_min": int((time.monotonic() - started) / 60),
    }


def facts(d):
    t = d["uptime_min"]
    return [
        (
            "Нагрузка",
            " / ".join(str(x) for x in d["load1_5_15"]) + f" · {d['cpu']} CPU",
        ),
        ("ОЗУ", f"доступно {d['available_mb']} из {d['memory_mb']} МиБ"),
        ("Диск", f"свободно {d['free_gb']} из {d['disk_gb']} ГиБ"),
        ("Бот", f"ОЗУ {d.get('rss_mib', '—')} МиБ · база {d.get('db_mib', '—')} МиБ"),
        ("В работе", f"{t // 1440} д. {t // 60 % 24} ч. · бот {d['process_min']} мин"),
    ]


def brief():
    return "\n".join(k + " · " + v for k, v in facts(snapshot()))


def direct(text):
    if re.match(r"(?i)^(?:vps|впс|сервер)(?:$|[ :])", text.strip()):
        return True
    return bool(
        re.search(r"(?i)\b(?:vps|впс|мо(?:его|ём|ем|й) сервер(?:а|е)?)\b", text)
        and re.search(
            r"(?i)\b(?:провер\w*|отч[её]т\w*|служб\w*|баз\w*|оптимиз\w*|обслуж\w*|нагруз\w*|памят\w*|диск\w*|анализ\w*|диагност\w*|мест[ао]|перезапус\w*|копи\w*|тормоз\w*|аптайм)\b",
            text,
        )
    )


def cleanup(now):
    for k, item in list(plans.items()):
        if item[0] < now:
            plans.pop(k, None)


async def plan(app, op):
    app.check(op in LABELS, "Действие недоступно.")
    cleanup(app.now())
    nonce = secrets.token_urlsafe(16)
    mid = await app.panel(
        LABELS[op] + "?",
        [("", "Подтвердить", "vpsconfirm " + nonce), ("", "Отмена", "vps")],
        "vps",
        info=DESCR[op] + "\nПодтверждение действует 90 секунд.",
    )
    if mid:
        plans[nonce] = (app.now() + 90, op, mid)


async def confirm(app, nonce):
    cleanup(app.now())
    entry = plans.get(nonce)
    app.check(
        entry and app.ui.origin.get() == entry[2] and app.ui.origin.get(),
        "Подтверди действие на свежей панели VPS.",
    )
    _, op, _ = plans.pop(nonce)
    if op == "optimize":
        before = dbsize()
        ok = await asyncio.to_thread(optimize_db)
        result = (
            "Журнал обработан" if ok else "База занята, сжатие отложено"
        ) + f" · {before // 1024} → {dbsize() // 1024} КиБ"
        return await completed(app, LABELS[op], result)
    if op == "release":
        import gc

        before = extra_metrics().get("rss_mib", "—")
        app.sql("PRAGMA shrink_memory")
        amount = gc.collect()
        return await completed(
            app,
            LABELS[op],
            f"Собрано объектов — {amount} · ОЗУ {before} → {extra_metrics().get('rss_mib', '—')} МиБ",
        )
    if op == "backup":
        filename = app.backup()
        app.put("last_local_backup", app.now())
        return await app.panel(
            "Копия готова", [], "vps", info="/var/lib/dmgtg/" + filename
        )
    app.check(
        op == "restart" and not restart_requested.is_set(), "Перезапуск уже идёт."
    )
    app.check(
        not any(t != asyncio.current_task() for t in app.running),
        "Есть активные задачи. Дождись завершения.",
    )
    app.check(
        not app.sql("select 1 from jobs where s='отправка' limit 1").fetchone(),
        "Подожди завершения отправки.",
    )
    await app.panel(
        "Перезапускаю Inhuman", [], None, info="Через 15 секунд открой .menu."
    )
    restart_requested.set()


async def handle(app, cmd, arg):
    if cmd == "vpsconfirm":
        return await confirm(app, arg)
    key = re.sub(r"^(?:vps|впс|сервер)[: ]*", "", arg.casefold().strip().strip(".!?"))
    if key in {"проверить базу", "проверь базу", "check"}:
        return await completed(
            app, "Проверка SQLite", await asyncio.to_thread(inspect_db)
        )
    if key in {"службы", "services", "покажи службы", "проверь службы"}:
        return await app.panel(
            "Службы VPS",
            [("", "Обновить", "vps services")],
            "vps",
            facts=await service_report(),
        )
    if key == "maintenance":
        last = app.get("host_last")
        return await app.panel(
            "Обслуживание",
            [
                ("", "Проверить базу", "vps check"),
                ("", "Сжать журнал", "vps optimize"),
                ("", "Освободить память", "vps release"),
                ("", "Копия базы", "vps backup"),
                ("", "Рестарт бота", "vps restart"),
            ],
            "vps",
            info=(
                last["title"] + " · " + last["result"] + " · " + app.stamp(last["time"])
            )
            if last
            else "",
        )
    if key in {"optimize", "сожми журнал", "оптимизируй базу"}:
        return await plan(app, "optimize")
    if key in {"release", "освободи память бота"}:
        return await plan(app, "release")
    if key in {
        "restart",
        "рестарт",
        "перезапусти бота",
        "перезапуск бота",
        "перезапусти службу",
    }:
        return await plan(app, "restart")
    if key in {"backup", "копия", "резервная копия", "сделай копию базы", "бэкап"}:
        return await plan(app, "backup")
    data = snapshot()
    if key in {
        "",
        "статус",
        "status",
        "обновить",
        "память",
        "диск",
        "нагрузка",
        "аптайм",
        "сводка",
    }:
        return await app.panel(
            "VPS",
            [
                ("", "Обновить", "vps"),
                ("", "Разбор ИИ", "vps анализ"),
                ("", "Службы", "vps services"),
                ("", "Обслуживание", "vps maintenance"),
                ("", "Задать вопрос", "input vps"),
            ],
            facts=facts(data),
            info="ИИ получит только вопрос и показатели этой панели.",
        )
    app.check(len(arg) <= 900, "Укороти вопрос до 900 символов.")
    app.check(
        not re.search(
            r"(?:\d{6,}:[\w-]{25,}|(?:ka|sk)-[\w-]{16,}|(?:password|пароль|token|ключ)\s*[:=])",
            arg,
            re.IGNORECASE,
        ),
        "Убери секреты из вопроса.",
    )
    system = (
        "Ты анализируешь показатели Linux. Верни короткий JSON с полями action и text. "
        "action может быть report, check (проверка БД), services (состояние служб), optimize (SQLite), release (память бота), backup (копия базы приложения), restart (только рестарт бота). "
        "Всегда выбирай report, кроме явной просьбы о конкретной доступной операции. Перезагрузка ОС недоступна. "
        "text — объяснение на русском, до 500 знаков. Учитывай доступную память, нагрузку и число CPU. "
        "Не утверждай, что что-либо выполнено, не предлагай команды терминала. Нет доступа к логам или процессам."
    )
    text, tag = await app.generate(
        json.dumps({"question": arg, "metrics": data}, ensure_ascii=False),
        role="chat",
        history=[],
        system=system,
    )
    try:
        out = json.loads(text)
    except ValueError:
        out = {}
    if not isinstance(out, dict):
        out = {}
    action = out.get("action")
    if isinstance(action, str) and action in ("services", "check"):
        return await handle(app, "vps", action)
    if isinstance(action, str) and action in LABELS:
        return await plan(app, action)
    summary = out.get("text") if action == "report" else None
    if not isinstance(summary, str) or not summary.strip():
        summary = "Не удалось разобрать ответ модели. Вот текущие показатели."
    return await app.panel(
        "VPS · разбор ИИ",
        [("", "Обновить", "vps"), ("", "Другой вопрос", "input vps")],
        "vps",
        info=summary[:700] + "\n" + tag,
        facts=facts(data),
    )
