"""Ограниченный вывод, без запросов к провайдерам и копирования журналов."""

import json
import sqlite3
import sys
import time
from pathlib import Path

import telethon


def yes(x):
    return "да" if x else "нет"


def run():
    pid = int(sys.argv[1] or "0")
    print("Python", sys.version.split()[0], "· Telethon", telethon.__version__)
    print(
        "Файлы входа",
        yes(
            all(
                Path(f).is_file() and Path(f).stat().st_size > 0
                for f in ("owner.session", "account.json")
            )
        ),
    )
    print(
        "Права данных закрыты",
        yes(
            all(
                (Path(f).stat().st_mode & 0o077) == 0
                for f in (".", "account.json", "owner.session", "keys.json")
                if Path(f).exists()
            )
        ),
    )
    print("Баннер на диске", yes(Path("banner.jpg").is_file()))
    ready = (
        json.loads(Path("ready.json").read_text())
        if Path("ready.json").exists()
        else {}
    )
    print("Готовность процесса", yes(pid > 0 and ready.get("pid") == pid))
    print(
        "Rich inline на старте",
        yes(pid > 0 and ready.get("pid") == pid and ready.get("inline")),
    )
    db = sqlite3.connect("file:data.db?mode=ro", uri=True, timeout=3)
    print("SQLite", yes(db.execute("pragma quick_check").fetchone()[0] == "ok"))

    def get(key, d=None):
        row = db.execute("select v from kv where k=?", (key,)).fetchone()
        return json.loads(row[0]) if row else d

    for name, key in [
        ("Планировщик", "tick"),
        ("Проверка моделей", "health_last"),
        ("Нажатие владельца", "callback_ok"),
        ("Inline-нажатие владельца", "inline_callback_ok"),
    ]:
        t = get(key)
        print(
            name,
            str(int(max(0, time.time() - t))) + " с назад"
            if isinstance(t, (int, float)) and t
            else "нет данных",
        )
    print(
        "Прокси Codex",
        yes(
            Path(__file__).with_name("codex-ready").is_file()
            and get("codex_mode", True)
        ),
    )
    print(
        "Оповещения",
        sum(bool(get("notice:" + k, True)) for k in ("deleted",)),
        "из 1 · пропущено при переполнении",
        get("notice_skips", 0),
    )
    mods = get("modules:v1", {})
    print(
        "Модули",
        len(mods),
        "· включены",
        sum(bool(v["enabled"]) for v in mods.values()),
    )
    ps = get("providers", {})
    print(
        "Модели в активных каталогах",
        sum(len(v["models"]) for v in ps.values() if v["enabled"]),
    )
    print(
        "Сервисы",
        len(ps),
        "· включены",
        sum(bool(v["enabled"]) for v in ps.values()),
        "· ошибки",
        sum(bool(v.get("error")) for v in ps.values()),
    )
    if db.execute(
        "select 1 from sqlite_master where type='table' and name='probes'"
    ).fetchone():
        print(
            "Автотесты · в очереди",
            db.execute("select count(*) from probes where enabled=1").fetchone()[0],
        )
        print(
            "Проверки чата за 20 минут · всего и успешных",
            *db.execute(
                "select count(*),coalesce(sum(ok),0) from capability where kind='chat' and checked>=?",
                (time.time() - 1200,),
            ).fetchone(),
        )
    print("Меню Telegram настроено", yes(get("command_status") == "готово"))
    print("Последняя проверка inline", yes(get("inline_status") == "готово"))
    print(
        "Зависших отправок",
        db.execute(
            "select count(*) from jobs where s in ('отправка','проверить')"
        ).fetchone()[0],
    )
    db.close()


if __name__ == "__main__":
    try:
        run()
    except Exception as error:  # noqa: BLE001 — печатаем только тип ошибки
        print("Проверка прервана · " + type(error).__name__)
        sys.exit(1)
