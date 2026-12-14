"""Инструменты Inhuman. Для доступа к Telegram и базе используется объект основного приложения."""

import ast
import json
import math
import operator
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

WRITING = {
    "fix": (
        "Исправить ошибки",
        "Исправь орфографию, грамматику и пунктуацию. Сохрани авторский тон. Верни только текст.",
    ),
    "rewrite": (
        "Переформулировать",
        "Переформулируй ясным естественным языком, сохрани все имена, даты и смысл.",
    ),
    "short": (
        "Сократить текст",
        "Сократи примерно вдвое. Сохрани ключевые факты, условия и оговорки.",
    ),
    "formal": (
        "Деловой стиль",
        "Составь деловое письмо по исходному тексту. Не добавляй обязательств.",
    ),
    "friendly": (
        "Сделать мягче",
        "Предложи тёплую и тактичную формулировку без изменения смысла и границ.",
    ),
    "reply": (
        "Написать ответ",
        "Напиши один короткий ответ от первого лица. Не придумывай фактов и обещаний.",
    ),
    "explain": (
        "Объяснить проще",
        "Объясни простыми словами. Добавь наглядный пример и опиши ограничения.",
    ),
    "outline": (
        "Составить конспект",
        "Сделай структурированный конспект с заголовками, тезисами и вопросами.",
    ),
    "plan": (
        "Спланировать работу",
        "Разложи цель на последовательные выполнимые шаги. Укажи зависимости и первый шаг.",
    ),
    "actions": (
        "Выделить поручения",
        "Выдели поручения, исполнителей и сроки из материала. Неизвестные пометь явно. Ничего не планируй автоматически.",
    ),
    "ideas": (
        "Найти идеи",
        "Предложи пять разных идей, для каждой укажи первый шаг и возможный недостаток.",
    ),
    "compare": (
        "Сравнить варианты",
        "Сопоставь варианты по одинаковым критериям. Отдельно отметь недостающие данные и рекомендацию.",
    ),
    "minutes": (
        "Итоги встречи",
        "Составь протокол: участники, решения, разногласия, следующие шаги. Не приписывай участникам несказанное.",
    ),
    "ocr": (
        "Прочитать фото",
        "Перепиши видимый текст с фото максимально точно. Неразборчивое пометь [неразборчиво].",
    ),
}

# Короткое описание используется и для нативного меню команд Telegram.
GROUPS = {
    "Основное": {
        "start": "Открыть главное меню",
        "menu": "Панель ассистента",
        "dot": "Антимут в этом чате",
        "notify": "Уведомления об удалениях",
        "codex": "Локальный прокси Codex",
        "modules": "Модули и свои команды",
        "modlink": "Установить модуль с GitHub",
        "vps": "Сервер и управление службой",
        "help": "Краткая справка",
        "commands": "Каталог всех команд",
        "findcmd": "Найти команду",
        "desk": "Личный органайзер",
        "today": "План на сегодня",
        "week": "Ближайшие семь дней",
        "inbox": "Непрочитанные личные чаты",
        "stopall": "Отключить все автоответы",
    },
    "Задачи": {
        "todo": "Добавить задачу",
        "tasks": "Список задач и поиск",
        "task": "Открыть задачу",
        "done": "Завершить задачу",
        "reopen": "Вернуть в работу",
        "due": "Назначить срок",
        "priority": "Выставить приоритет",
        "edit": "Поменять текст задачи",
        "deltask": "Удалить задачу",
        "completed": "Выполненные задачи",
        "overdue": "Просроченные задачи",
        "progress": "Статистика задач",
    },
    "Время и расписание": {
        "remind": "Напомнить к сроку",
        "schedule": "Запланировать отправку",
        "jobs": "Очередь отправок и напоминаний",
        "drop": "Отменить задание",
        "timer": "Таймер с сообщением",
        "focus": "Сеанс фокусировки",
        "routine": "Повторяющееся напоминание",
        "routines": "Все повторения",
        "unroutine": "Остановить повторение",
        "daily": "Ежедневная сводка",
        "dailyoff": "Отключить сводку",
        "time": "Мировое время",
        "days": "Дни до даты",
    },
    "Заметки и переписка": {
        "memo": "Панель заметок",
        "note": "Создать или изменить заметку",
        "notes": "Поиск заметок",
        "bookmark": "Сохранить цитату",
        "bookmarks": "Поиск по цитатам",
        "unmark": "Удалить цитату",
        "template": "Создать шаблон",
        "templates": "Мои шаблоны",
        "use": "Подставить текст в шаблон",
        "deltemplate": "Удалить шаблон",
        "search": "Поиск в текущем чате",
        "catchup": "Сводка последних входящих",
        "export": "Выгрузить личные записи",
    },
    "ИИ и модели": {
        "ai": "Настройки ИИ и диалоги",
        "ask": "Спросить ИИ",
        "repeat": "Повторить последний вопрос",
        "rel": "Обновить модели",
        "models": "Список моделей",
        "model": "Назначить модель",
        "providers": "Провайдеры ИИ",
        "provider": "Изменить провайдера",
        "dialog": "Управление памятью",
        "params": "Параметры ответов",
        "tr": "Перевод",
        "summary": "Краткий пересказ",
        "suggest": "Варианты ответа",
    },
    "Работа с текстом": {k: v[0] for k, v in WRITING.items()},
    "Файлы и инструменты": {
        "brief": "Короткая выжимка без ИИ",
        "keywords": "Ключевые слова без ИИ",
        "tools": "Панель инструментов",
        "art": "Панель изображений",
        "img": "Создать или изменить фото",
        "voice": "Озвучить текст или аудио",
        "stt": "Расшифровать голосовое",
        "save": "Сохранить файл",
        "audio": "Извлечь аудиодорожку",
        "mp3": "Получить MP3",
        "sticker": "Сделать стикер",
        "nobg": "Убрать фон",
        "compress": "Сжать фото или видео",
        "pdf": "Создать PDF",
        "calc": "Калькулятор",
        "count": "Объём и время чтения",
    },
    "Настройки и стиль": {
        "mimic": "Стиль, черновики и автоответы",
        "pick": "Выбрать личный чат",
        "target": "Работа с конкретным чатом",
        "business": "Telegram Business",
        "settings": "Панель настроек",
        "set": "Изменить параметр",
        "status": "Диагностика",
        "backup": "Копия базы",
        "cancel": "Прервать текущие задания",
    },
}
GROUPS["Файлы и мониторинг"] = {
    "health": "Состояние сервисов и моделей",
    "ping": "Пинг Telegram и время работы бота",
    "file": "Создать файл с ИИ",
    "files": "Форматы и выгрузка ответа",
}
CAT = {k: v for group in GROUPS.values() for k, v in group.items()}
EXAMPLES = {
    "findcmd": "задача",
    "modlink": "https://github.com/user/repo/blob/main/example.py",
    "todo": "Проверить договор",
    "tasks": "договор",
    "task": "1",
    "done": "1",
    "reopen": "1",
    "due": "1 18:00",
    "priority": "1 3",
    "edit": "1 Позвонить в офис",
    "deltask": "1",
    "timer": "10m Проверить духовку",
    "focus": "25",
    "routine": "будни 09:00 Планёрка",
    "unroutine": "1",
    "daily": "08:30",
    "time": "Токио",
    "days": "2027-12-31",
    "bookmark": "Важная мысль",
    "bookmarks": "мысль",
    "unmark": "1",
    "template": "привет Добрый день, {текст}!",
    "use": "привет Анна",
    "deltemplate": "привет",
    "search": "договор",
    "catchup": "20",
    "calc": "(2500 + 320) * 0.85",
    "count": "Твой текст",
    "note": "Купить билеты",
    "notes": "билеты",
    "remind": "30m Проверить почту",
    "schedule": "18:00 Уже выезжаю",
    "drop": "1",
    "ask": "Помоги с планом",
    "img": "Горы на рассвете",
    "tr": "en Привет",
    "summary": "20",
    "target": "123 mimic draft",
    "set": "limit 50",
    "dialog": "new Проект",
    "model": "chat ИМЯ МОДЕЛЬ",
    "provider": "ИМЯ",
    "save": "https://example.org/photo.jpg",
    "voice": "Доброе утро",
}
NEEDS_INPUT = set(EXAMPLES) - {
    "tasks",
    "notes",
    "bookmarks",
    "summary",
    "provider",
    "model",
    "dialog",
    "set",
    "target",
    "schedule",
    "catchup",
}
NEEDS_INPUT.update(WRITING)
NEEDS_INPUT.update({"brief", "keywords"})
NEEDS_INPUT.update(
    ["summary", "suggest", "stt", "audio", "mp3", "sticker", "nobg", "compress", "pdf"]
)
EXTRA = {
    "commands",
    "findcmd",
    "desk",
    "today",
    "week",
    "inbox",
    "tasks",
    "task",
    "todo",
    "done",
    "reopen",
    "due",
    "priority",
    "edit",
    "deltask",
    "completed",
    "overdue",
    "progress",
    "timer",
    "focus",
    "routine",
    "routines",
    "unroutine",
    "daily",
    "dailyoff",
    "time",
    "days",
    "bookmark",
    "bookmarks",
    "unmark",
    "template",
    "templates",
    "use",
    "deltemplate",
    "search",
    "catchup",
    "export",
    "calc",
    "count",
} | {"section", "manual", "confirmtask", "book", "runtemplate", "chatdesk"}


def setup(app):
    app.db.executescript("""
    CREATE TABLE IF NOT EXISTS todo(id INTEGER PRIMARY KEY AUTOINCREMENT,body TEXT,chat INTEGER,created REAL,due REAL,priority INTEGER DEFAULT 2,finished REAL,notified INTEGER DEFAULT 0);
    CREATE INDEX IF NOT EXISTS todo_due ON todo(finished,notified,due);
    CREATE TABLE IF NOT EXISTS routine(id INTEGER PRIMARY KEY AUTOINCREMENT,kind TEXT,clock TEXT,body TEXT,due REAL);
    CREATE TABLE IF NOT EXISTS bookmark(id INTEGER PRIMARY KEY AUTOINCREMENT,chat INTEGER,mid INTEGER,body TEXT,created REAL);
    CREATE TABLE IF NOT EXISTS template(name TEXT PRIMARY KEY,body TEXT);
    """)


def excerpt(obj):
    if isinstance(obj, dict):
        return obj.get("text") or obj.get("caption") or ""
    return getattr(obj, "raw_text", "") or ""


def local(app, ts=None):
    return datetime.fromtimestamp(ts if ts is not None else app.now(), app.TZ)


def number(app, s, limit=2**63 - 1):
    app.check(
        s.isascii() and s.isdigit() and len(s) <= 19 and 0 < int(s) <= limit,
        "Нужно целое число от 1 до " + str(limit),
    )
    return int(s)


def next_time(app, kind, clock):
    app.check(
        re.fullmatch(r"(?:[01]?\d|2[0-3]):[0-5]\d", clock),
        "Укажи время, например 08:30.",
    )
    current = local(app)
    h, m = map(int, clock.split(":"))
    nxt = current.replace(hour=h, minute=m, second=0, microsecond=0)
    if nxt <= current:
        nxt += timedelta(days=1)
    if kind == "будни":
        while nxt.weekday() >= 5:
            nxt += timedelta(days=1)
    if kind == "выходные":
        while nxt.weekday() < 5:
            nxt += timedelta(days=1)
    return nxt.timestamp()


def agenda(app, days=1):
    start = local(app).replace(hour=0, minute=0, second=0, microsecond=0)
    end = (start + timedelta(days=days)).timestamp()
    lines = [
        "План на " + start.strftime("%d.%m") if days == 1 else "Ближайшие семь дней"
    ]
    tasks = list(
        app.sql(
            "select id,body,due,priority from todo where finished is null and (due is null or due<?) order by due is null,due,priority desc limit 16",
            end,
        )
    )
    for i, t, d, p in tasks:
        when = app.stamp(d) if d else "без срока"
        lines.append(
            ("❗" if d and d < app.now() else "★" if p == 3 else "•")
            + f" №{i} · {when} · {t[:75]}"
        )
    slots = list(
        app.sql(
            "select d,t from jobs where d<? and s='ждёт' union all select due,body from routine where due<? and kind!='сводка' order by 1 limit 14",
            end,
            end,
        )
    )
    lines.extend("⏰ " + app.stamp(d) + " · " + t[:70] for d, t in slots)
    if not tasks and not slots:
        lines.append("Задач и ближайших напоминаний нет.")
    return "\n".join(lines)


async def tick(app):
    # Сначала фиксируем срабатывание. При неопределённой доставке повтора не будет.
    for i, t, d in app.sql(
        "select id,body,due from todo where finished is null and notified=0 and due<=? order by due limit 5",
        app.now(),
    ).fetchall():
        if app.sql(
            "update todo set notified=1 where id=? and notified=0 and finished is null and due=?",
            i,
            d,
        ).rowcount:
            await notify(app, f"⏰ Срок задачи №{i}\n{t[:900]}\n.task {i}")
    for i, kind, clock, t, d in app.sql(
        "select * from routine where due<=? order by due limit 5", app.now()
    ).fetchall():
        if app.sql(
            "update routine set due=? where id=? and due=?",
            next_time(app, kind, clock),
            i,
            d,
        ).rowcount:
            await notify(app, agenda(app) if kind == "сводка" else "🔔 " + t)


async def notify(app, text):
    try:
        await app.say(text)
    except (app.Error, OSError, app.aiohttp.ClientError, ValueError, KeyError):
        app.sql(
            "insert into jobs(c,t,d,s) values(?,?,?,'проверить')",
            app.OWNER,
            text,
            app.now(),
        )


def extractive(text, keywords):
    from collections import Counter

    stop = {
        "без",
        "более",
        "был",
        "была",
        "было",
        "были",
        "быть",
        "вот",
        "все",
        "всего",
        "всех",
        "для",
        "его",
        "она",
        "они",
        "оно",
        "ещё",
        "если",
        "есть",
        "или",
        "как",
        "где",
        "когда",
        "мне",
        "мой",
        "нас",
        "нам",
        "него",
        "нет",
        "них",
        "при",
        "под",
        "так",
        "там",
        "тем",
        "то",
        "что",
        "это",
        "этой",
        "этих",
        "этот",
        "уже",
        "тоже",
        "тогда",
        "свои",
        "свой",
        "того",
        "такой",
        "надо",
        "который",
        "чтобы",
        "потому",
        "после",
        "да",
        "вы",
        "он",
        "мы",
        "the",
        "and",
        "for",
        "are",
        "that",
        "with",
        "has",
        "this",
        "but",
        "not",
        "you",
        "your",
        "can",
        "have",
        "was",
        "how",
        "from",
    }

    def words(t):
        return [w for w in re.findall(r"[a-zа-яё]{3,}", t.lower()) if w not in stop]

    sentences = list(
        dict.fromkeys(
            s.strip() for s in re.split(r"(?<=[.!?…])\s+|\n+", text) if s.strip()
        )
    )
    tokens = [words(s) for s in sentences]
    freq = Counter(w for row in tokens for w in row)
    if keywords:
        return "Частые слова · без ИИ\n" + (
            "\n".join(f"{w} · {n}" for w, n in freq.most_common(12))
            or "Недостаточно слов."
        )

    def score(i):
        return sum(1 + math.log(freq[t]) for t in set(tokens[i])) / math.sqrt(
            max(1, len(tokens[i]))
        )

    count = min(5, max(1, math.ceil(len(sentences) * 0.35)))
    selected = sorted(sorted(range(len(sentences)), key=score, reverse=True)[:count])
    return "Выдержки из текста · без ИИ\n" + "\n".join(
        "• " + sentences[i][:700] for i in selected
    )


def calculate(app, s):
    ops = {
        ast.Add: operator.add,
        ast.Sub: operator.sub,
        ast.Mult: operator.mul,
        ast.Div: operator.truediv,
        ast.Mod: operator.mod,
        ast.Pow: operator.pow,
        ast.FloorDiv: operator.floordiv,
    }

    def visit(n):
        if isinstance(n, ast.Constant) and type(n.value) in (int, float):
            v = n.value
        elif isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.UAdd, ast.USub)):
            v = (-1 if isinstance(n.op, ast.USub) else 1) * visit(n.operand)
        elif isinstance(n, ast.BinOp) and type(n.op) in ops:
            l, r = visit(n.left), visit(n.right)
            app.check(
                not isinstance(n.op, ast.Pow) or abs(r) <= 12,
                "Слишком большая степень.",
            )
            v = ops[type(n.op)](l, r)
        else:
            raise app.Error("Только числа, скобки и арифметические операции.")
        app.check(
            type(v) in (int, float) and abs(v) <= 10**30,
            "Слишком большое или комплексное число.",
        )
        return v

    app.check(len(s) <= 150, "Слишком длинный пример.")
    try:
        value = visit(
            ast.parse(
                s.replace(",", ".")
                .replace("^", "**")
                .replace("×", "*")
                .replace("÷", "/"),
                mode="eval",
            ).body
        )
        return str(value) if isinstance(value, int) else f"{value:.12g}"
    except (SyntaxError, ArithmeticError, ValueError) as e:
        raise app.Error("Проверь пример и деление на ноль.") from e


async def catalog(app, cmd, arg):
    names = list(GROUPS)
    if cmd == "commands" and not arg:
        rows = [("", g, "section " + str(i)) for i, g in enumerate(names)]
        return await app.panel(
            "Команды",
            rows + [("", "Найти", "input findcmd")],
            info="",
        )
    if cmd == "section":
        idx, tail = app.parts(arg)
        name = names[int(idx)]
        entries = list(GROUPS[name].items())
        n = max(0, min(int(tail or 0), (len(entries) - 1) // 7))
        nav = []
        if n:
            nav.append(("", "← Раньше", f"section {idx} {n - 1}"))
        if (n + 1) * 7 < len(entries):
            nav.append(("", "Дальше →", f"section {idx} {n + 1}"))
        return await app.panel(
            name + f" · {n + 1}/{(len(entries) + 6) // 7}",
            nav,
            "commands",
            facts=[
                (v, app.ui.InlineAction("." + k, "manual " + k))
                for k, v in entries[7 * n : 7 * n + 7]
            ],
        )
    if cmd == "manual":
        app.check(arg in CAT)
        ex = EXAMPLES.get(arg, "")
        line = "." + arg + (" " + ex if ex else "")
        help_text = (
            "Пример — " + line
            if ex
            else (
                "Отправь текст или вложение."
                if arg in NEEDS_INPUT
                else "Команда " + line
            )
        )
        if arg in WRITING:
            help_text += "\nИспользуется модель ИИ."
        launch = {
            "set": "settings",
            "model": "roles",
            "provider": "providers",
            "target": "pick",
            "dialog": "dialog list",
            "catchup": "inbox",
            "search": "input search",
            "export": "confirmexport",
            "dailyoff": "confirmdaily",
            "backup": "vps backup",
            "cancel": "confirmcancel",
            "stopall": "confirmstop",
            "repeat": "repeatpanel",
            "schedule": "pick 0 schedule",
            "task": "tasks",
            "done": "tasks",
            "reopen": "completed",
            "due": "tasks",
            "priority": "tasks",
            "edit": "tasks",
            "deltask": "tasks",
            "drop": "jobs",
            "unroutine": "routines",
            "unmark": "bookmarks",
            "use": "templates",
            "deltemplate": "templates",
            "file": "files",
            "ask": "askpanel",
            "img": "art",
        }
        action = launch.get(arg, ("input " if arg in NEEDS_INPUT else "") + arg)
        return await app.panel(
            CAT[arg], [("", "Запустить", action)], "commands", info=help_text
        )
    q = arg.lower().strip("./ ")
    app.check(q, "Укажи часть команды или описания.")
    hits = [
        (v, app.ui.InlineAction("." + k, "manual " + k))
        for k, v in CAT.items()
        if q in (k + " " + v).lower()
    ]
    return await app.panel(
        f"Совпадений · {len(hits)}",
        [("", "Другой запрос", "input findcmd")],
        "commands",
        facts=hits[:12],
        info="Показаны первые 12. Уточни запрос." if len(hits) > 12 else "",
    )


async def handle(app, cmd, arg, c, obj):
    a, s = app.parts(arg)
    sql, check, panel, say = app.sql, app.check, app.panel, app.say
    if cmd in ("commands", "findcmd", "section", "manual"):
        return await catalog(app, cmd, arg)
    if cmd == "desk":
        return await panel(
            "Мой день",
            [
                ("", "Сегодня", "today"),
                ("", "Новая задача", "input todo"),
                ("", "Задачи", "tasks"),
                ("", "Расписание", "calendar"),
                ("", "Заметки", "memo"),
                ("", "Личное", "mydata"),
            ],
            info=local(app).strftime("%d.%m.%Y · %H:%M МСК"),
        )
    if cmd in ("today", "week"):
        return await panel(
            "Мой календарь",
            [
                ("Новая задача", "Добавить", "input todo"),
                ("Список", "Задачи", "tasks"),
                ("Сводка по утрам", "Настроить", "input daily"),
                ("Расписание", "Напоминания", "jobs"),
            ],
            "desk",
            info=agenda(app, 1 if cmd == "today" else 7),
        )
    if cmd == "todo":
        body = arg or excerpt(obj)
        check(0 < len(body) <= 3500, "Напиши текст задачи или ответь на сообщение.")
        i = sql(
            "insert into todo(body,chat,created) values(?,?,?)", body, c, app.now()
        ).lastrowid
        return await handle(app, "task", str(i), c, None)
    if cmd in ("tasks", "overdue", "completed"):
        page = 0
        if re.fullmatch(r"#\d+", a):
            page = int(a[1:])
            arg = s
        cond = {
            "tasks": "finished is null",
            "completed": "finished is not null",
            "overdue": "finished is null and due<CAST(strftime('%s','now') AS INTEGER)",
        }[cmd]
        rows = []
        for i, t, d, p in sql(
            "select id,body,due,priority from todo where "
            + cond
            + " order by finished desc,priority desc,due is null,due,id desc"
        ):
            if arg.casefold() in t.casefold():
                rows.append(
                    (
                        ("★ " if p == 3 else "")
                        + f"№{i} · "
                        + (app.stamp(d) if d else "без срока"),
                        t[:50],
                        "task " + str(i),
                    )
                )
        nav = [
            ("Новая", "Добавить", "input todo"),
            ("Список", "Выполненные", "completed"),
            ("Сроки", "Просроченные", "overdue"),
        ]
        if page:
            nav.append(("", "←", f"{cmd} #{page - 1} {arg}"))
        if len(rows) > 8 * page + 8:
            nav.append(("", "→", f"{cmd} #{page + 1} {arg}"))
        return await panel(
            CAT[cmd] + f" · {len(rows)}", rows[page * 8 : page * 8 + 8] + nav, "desk"
        )
    if cmd in (
        "task",
        "done",
        "reopen",
        "due",
        "priority",
        "edit",
        "deltask",
        "confirmtask",
    ):
        i = number(app, a)
        row = sql(
            "select body,due,priority,finished from todo where id=?", i
        ).fetchone()
        check(row, "Задача не найдена.")
        body, d, p, finished = row
        if cmd == "task":
            rows = [
                (
                    "Статус",
                    "Вернуть в работу" if finished else "Выполнить",
                    ("reopen " if finished else "done ") + a,
                ),
                ("Текст", "Изменить", "input edit " + a),
                ("Запись", "Удалить", "deltask " + a),
            ]
            if not finished:
                rows = [
                    ("Срок", app.stamp(d) if d else "Назначить", "input due " + a),
                    (
                        "Приоритет",
                        ["", "Низкий", "Обычный", "Высокий"][p],
                        "input priority " + a,
                    ),
                ] + rows
            return await panel(
                "Задача №" + a + (" · выполнена" if finished else ""),
                rows,
                "tasks",
                info=body,
            )
        if cmd == "deltask":
            return await panel(
                "Удалить задачу №" + a + "?",
                [("Окончательно", "Удалить", "confirmtask " + a)],
                "task " + a,
                info=body,
            )
        if cmd == "confirmtask":
            sql("delete from todo where id=?", i)
            return await handle(app, "tasks", "", c, None)
        if cmd == "done":
            sql(
                "update todo set finished=? where id=? and finished is null",
                app.now(),
                i,
            )
        if cmd == "reopen":
            sql(
                "update todo set finished=null,due=case when due<? then null else due end,notified=0 where id=?",
                app.now(),
                i,
            )
        if cmd == "edit":
            check(0 < len(s) <= 3500)
            sql("update todo set body=? where id=?", s, i)
        if cmd == "priority":
            sql("update todo set priority=? where id=?", number(app, s, 3), i)
        if cmd == "due":
            due = None if s.lower() in ("нет", "off", "-") else app.due(s)
            check(
                not finished and (due is None or due > app.now()),
                "Нужна активная задача и будущий срок.",
            )
            sql("update todo set due=?,notified=0 where id=?", due, i)
        return await handle(app, "task", a, c, None)
    if cmd == "progress":
        total, done, late, week = sql(
            "select count(*),count(finished),count(case when finished is null and due<? then 1 end),count(case when finished>=? then 1 end) from todo",
            app.now(),
            app.now() - 604800,
        ).fetchone()
        return await panel(
            "Прогресс",
            [
                ("В работе", str(total - done), "tasks"),
                ("Просрочено", str(late), "overdue"),
                ("Готово", str(done), "completed"),
            ],
            "desk",
            info=f"За последние 7 дней выполнено: {week}. Всего задач: {total}.",
        )
    if cmd in ("timer", "focus"):
        span = a if cmd == "timer" else str(number(app, a or "25", 240)) + "m"
        check(
            re.fullmatch(r"\d{1,5}[mhdмчд]", span),
            "Интервал в минутах, часах или днях. Например, 15m.",
        )
        return await app.command(
            "remind "
            + span
            + " "
            + (s or ("Пора сделать перерыв." if cmd == "focus" else "Таймер завершён."))
        )
    if cmd in ("daily", "routine"):
        kind = "сводка" if cmd == "daily" else a.lower()
        check(
            kind in ("каждый", "будни", "выходные", "сводка")
            and (cmd == "daily" or kind != "сводка"),
            "Пример: .routine будни 09:00 Планёрка",
        )
        when, body = (arg, "План дня") if cmd == "daily" else app.parts(s)
        check(0 < len(body) <= 1500, "Укажи текст напоминания.")
        nxt = next_time(app, kind, when)
        if (
            kind == "сводка"
            and sql(
                "update routine set clock=?,due=? where kind='сводка'", when, nxt
            ).rowcount
        ):
            pass
        else:
            sql(
                "insert into routine(kind,clock,body,due) values(?,?,?,?)",
                kind,
                when,
                body,
                nxt,
            )
        return await say("Следующее уведомление · " + app.stamp(nxt) + " МСК")
    if cmd == "routines":
        rows = [
            (f"№{i} · {k} {clock} · {t[:45]}", "Отключить", f"unroutine {i}")
            for i, k, clock, t, d in sql("select * from routine order by due")
        ]
        return await panel(
            "Повторения",
            app.pages(rows, int(a or 0), "routines")
            + [
                ("Напоминание", "Создать", "input routine"),
                ("План дня", "Настроить", "input daily"),
            ],
            "desk",
        )
    if cmd in ("dailyoff", "unroutine"):
        if cmd == "dailyoff":
            sql("delete from routine where kind='сводка'")
        else:
            sql("delete from routine where id=?", number(app, a))
        return await say("Повторение отключено.")
    if cmd == "bookmark":
        text = arg or excerpt(obj)
        check(
            text and len(text) <= 4000,
            "Ответь на текстовое сообщение или укажи цитату.",
        )
        mid = (
            obj.get("message_id") if isinstance(obj, dict) else getattr(obj, "id", None)
        )
        sql(
            "insert into bookmark(chat,mid,body,created) values(?,?,?,?)",
            c,
            mid,
            text,
            app.now(),
        )
        return await say("Цитата сохранена в .bookmarks")
    if cmd == "bookmarks":
        n = 0
        if re.fullmatch(r"#\d+", a):
            n = int(a[1:])
            arg = s
        rows = [
            ("№" + str(i) + " · " + app.stamp(d), t[:50], "book " + str(i))
            for i, t, d in sql("select id,body,created from bookmark order by id desc")
            if arg.casefold() in t.casefold()
        ]
        nav = [("По тексту", "Найти", "input bookmarks")]
        if n:
            nav.append(("", "←", f"bookmarks #{n - 1} {arg}"))
        if len(rows) > 8 * n + 8:
            nav.append(("", "→", f"bookmarks #{n + 1} {arg}"))
        return await panel(
            f"Закладки · {len(rows)}", rows[n * 8 : n * 8 + 8] + nav, "desk"
        )
    if cmd == "book":
        row = sql(
            "select chat,body from bookmark where id=?", number(app, a)
        ).fetchone()
        check(row, "Закладка удалена.")
        return await panel(
            f"Цитата №{a} · {row[0]}",
            [("Запись", "Удалить", "unmark " + a)],
            "bookmarks",
            info=row[1],
        )
    if cmd == "unmark":
        sql("delete from bookmark where id=?", number(app, a))
        return await say("Закладка удалена.")
    if cmd == "template":
        body = s or excerpt(obj)
        check(
            re.fullmatch(r"[\w-]{1,30}", a) and 0 < len(body) <= 3000,
            "Пример: .template привет Добрый день, {текст}!",
        )
        sql("replace into template values(?,?)", a.casefold(), body)
        return await say("Шаблон сохранён. Используй .use " + a + " Анна")
    if cmd == "templates":
        rows = [
            (t[:34], name, "runtemplate " + name)
            for name, t in sql("select * from template order by name")
        ]
        return await panel(
            "Шаблоны",
            app.pages(rows, int(a or 0), "templates")
            + [("Текст", "Создать", "input template")],
            "desk",
            info="При использовании текст придёт только тебе.",
        )
    if cmd == "deltemplate":
        sql("delete from template where name=?", a.casefold())
        return await say("Шаблон удалён.")
    if cmd in ("runtemplate", "use"):
        row = sql("select body from template where name=?", a.casefold()).fetchone()
        check(row, "Такого шаблона нет.")
        if cmd == "runtemplate" and "{текст}" in row[0]:
            return await app.command("input use " + a)
        return await say(row[0].replace("{текст}", s or excerpt(obj) or "{текст}"))
    if cmd == "inbox":
        rows = []
        async for dialog in app.user.iter_dialogs(limit=150):
            if (
                dialog.unread_count
                and app.human(dialog)
                and not app.state(dialog.id).get("exclude")
            ):
                rows.append(
                    (
                        str(dialog.unread_count) + " непроч.",
                        dialog.name or str(dialog.id),
                        "chatdesk " + str(dialog.id),
                    )
                )
        return await panel(
            "Непрочитанное · " + str(len(rows)),
            app.pages(rows, int(a or 0), "inbox"),
            "desk",
            info="Личные переписки среди 150 последних диалогов. Содержимое не отправлено в ИИ.",
        )
    if cmd == "chatdesk":
        x = number(app, a)
        return await panel(
            "Личный чат " + a,
            [
                ("Без ИИ", "Поиск", f"input target {x} search"),
                ("Сводка через ИИ", "Последние 20 входящих", f"target {x} catchup 20"),
                ("Запланировать", "Сообщение", f"input target {x} schedule"),
                ("Стиль", "Настроить", f"target {x} mimic"),
            ],
            "inbox",
            info="Для сводки выбранный ИИ получит текст последних входящих сообщений этого чата.",
        )
    if cmd in ("catchup", "search"):
        check(not app.state(c).get("exclude"), "Чат исключён.")
        if cmd == "search":
            check(arg, "Укажи запрос для поиска.")
            found = [
                app.stamp(m.date.timestamp()) + " · " + m.raw_text[:260]
                async for m in app.user.iter_messages(c, search=arg, limit=15)
                if m.raw_text and not m.raw_text.startswith(".search ")
            ]
            return await say("\n\n".join(found) or "Ничего не найдено.")
        check(
            c > 0
            and c not in (app.OWNER, 777000, app.bot_id)
            and not (await app.user.get_entity(c)).bot,
            "Выбери личный чат в .inbox или через .target.",
        )
        count = number(app, a or "20", 50)
        lines = []
        async for m in app.user.iter_messages(c, limit=150):
            if not m.out and app.usable(m):
                lines.append(m.raw_text[:450])
            if len(lines) == count:
                break
        check(lines, "Нет подходящих сообщений.")
        return await app.tool("summary", "\n".join(reversed(lines)), c, None)
    if cmd == "export":
        data = {}
        for table in ["todo", "notes", "bookmark", "template", "routine"]:
            cur = sql("select * from " + table)
            fields = [f[0] for f in cur.description]
            data[table] = [dict(zip(fields, row, strict=True)) for row in cur]
        return await app.file(
            json.dumps(data, ensure_ascii=False, indent=2).encode(), "organizer.json"
        )
    if cmd == "calc":
        return await say("= " + calculate(app, arg))
    if cmd == "count":
        t = arg or excerpt(obj)
        check(t, "Укажи текст или ответь на сообщение.")
        words = len(re.findall(r"\w+", t))
        return await say(
            f"Слов: {words} · знаков с пробелами: {len(t)} · строк: {len(t.splitlines())}\nЧтение: около {math.ceil(words / 200)} мин."
        )
    if cmd == "time":
        zones = {
            "москва": "Europe/Moscow",
            "киев": "Europe/Kyiv",
            "токио": "Asia/Tokyo",
            "дубай": "Asia/Dubai",
            "лондон": "Europe/London",
            "дели": "Asia/Kolkata",
            "нью-йорк": "America/New_York",
            "париж": "Europe/Paris",
        }
        names = (
            [zones.get(arg.casefold(), arg)]
            if arg
            else ["Europe/Moscow", "Europe/Kyiv", "Asia/Kolkata", "UTC"]
        )
        try:
            return await say(
                "\n".join(
                    z
                    + " · "
                    + datetime.fromtimestamp(app.now(), ZoneInfo(z)).strftime(
                        "%d.%m %H:%M"
                    )
                    for z in names
                )
            )
        except (ZoneInfoNotFoundError, ValueError) as e:
            raise app.Error("Укажи город или часовой пояс, например Asia/Tokyo.") from e
    if cmd == "days":
        days = (datetime.strptime(a, "%Y-%m-%d").date() - local(app).date()).days
        return await say(
            ("Дней до даты: " if days >= 0 else "С даты прошло дней: ") + str(abs(days))
        )
    raise app.Error("Команда не найдена. Открой .commands.")
