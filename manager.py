"""Настройки провайдеров. Приватный ключ одноразовой формы существует только в памяти."""

import asyncio
import base64
import html
import re
import secrets
import time
from pathlib import Path

from Crypto.Cipher import AES, PKCS1_OAEP
from Crypto.Hash import SHA256
from Crypto.PublicKey import RSA

import inlineui
import kaminet
import monitor

ACTIONS = {
    "wizard",
    "connect",
    "newapi",
    "newurl",
    "capset",
    "caps",
    "trial",
    "trychat",
    "roles",
    "prices",
    "apikeys",
    "wipe",
    "wipeok",
    "keyreset",
    "keycancel",
    "configextra",
}
forms = {}
progress = set()


def clean(t):
    for k, item in list(forms.items()):
        if item[0] < t:
            forms.pop(k, None)


def template(name, url):
    rid = secrets.token_urlsafe(15)
    secret = RSA.generate(2048)
    page = Path(__file__).with_name("keyform.html").read_text()
    page = page.replace(
        "{{PUBLIC}}", base64.b64encode(secret.public_key().export_key("DER")).decode()
    ).replace("{{ID}}", rid)
    page = page.replace("{{NAME}}", html.escape(name)).replace(
        "{{URL}}", html.escape(url)
    )
    return rid, secret, page.encode()


def unseal(secret, rest):
    enc, iv, cipher = [base64.b64decode(v, validate=True) for v in rest]
    if len(iv) != 12 or not 22 <= len(cipher) <= 528:
        raise ValueError()
    aes = PKCS1_OAEP.new(secret, hashAlgo=SHA256).decrypt(enc)
    value = (
        AES.new(aes, AES.MODE_GCM, nonce=iv)
        .decrypt_and_verify(cipher[:-16], cipher[-16:])
        .decode("ascii")
    )
    if not re.fullmatch(r"[!-~]{6,512}", value):
        raise ValueError()
    return value


def find(app, p):
    v = app.providers().get(p)
    app.check(v, "Сервис больше не существует.")
    return v


def version(v):
    return (v.get("name"), v.get("url"), v.get("key_version", "")) if v else None


def address(app, base):
    u = app.URL(base.strip().rstrip("/"))
    app.check(
        u.scheme == "https"
        and u.host
        and not u.user
        and not u.password
        and not u.query
        and not u.fragment
        and not u.path.endswith("/models")
        and len(str(u)) <= 400,
        "Нужен базовый HTTPS-адрес без логина, ключа и /models.",
    )
    return str(u).rstrip("/")


async def issue(app, p, name, url):
    url = address(app, url)
    clean(app.now())
    app.check(
        len(forms) < 4, "Есть незавершённые формы. Отмени их или подожди 10 минут."
    )
    prev = app.providers().get(p)
    app.check(
        not any(
            k != p and v["name"].casefold() == name.casefold()
            for k, v in app.providers().items()
        ),
        "Имя уже занято.",
    )
    rid, secret, page = await asyncio.to_thread(template, name, url)
    sess = inlineui.active.get()
    forms[rid] = (app.now() + 600, secret, p, name, url, version(prev), sess)
    try:
        await app.file(page, "Inhuman-Key.html")
    except Exception:
        forms.pop(rid, None)
        raise
    return await app.panel(
        "Безопасный ввод",
        [("", "Отмена", "keycancel " + rid)],
        "providers",
        info="Форма Inhuman-Key.html отправлена тебе файлом. Скачай её, открой в браузере, проверь адрес и зашифруй ключ. Пришли код IH1 в личный чат бота за 10 минут. Открытый ключ в чат не отправляй.",
    )


async def receive(app, s, mid):
    # Запускается только после проверки прямого личного сообщения владельца.
    clean(app.now())
    parts = s.split(".")
    ticket = forms.pop(parts[1], None) if len(parts) == 5 and len(s) <= 1600 else None
    if not ticket:
        return await app.say("Код недействителен или просрочен. Открой новую форму.")
    _, secret, p, name, url, prev, sess = ticket
    if mid:
        try:
            await asyncio.wait_for(
                app.bot("deleteMessage", chat_id=app.OWNER, message_id=mid), 4
            )
        except (app.Error, app.aiohttp.ClientError, OSError):
            pass
    if sess and (sess.busy or sess.until < app.now()):
        return await app.say("Панель устарела или занята. Создай форму ещё раз.")
    if sess:
        sess.busy = True
    ctx = inlineui.active.set(sess)
    try:
        try:
            key = await asyncio.to_thread(unseal, secret, parts[2:])
        except (ValueError, TypeError, IndexError):
            return await app.panel(
                "Код повреждён", [], "providers", info="Сформируй новый код."
            )
        if p == "_bg":
            keys = app.load("keys.json")
            keys[p] = key
            app.save("keys.json", keys)
            return await app.panel(
                "Ключ сохранён",
                [],
                "apikeys",
                info="remove.bg · проверка при первом использовании.",
            )
        if p in progress:
            raise app.Error("Проверка уже выполняется.")
        progress.add(p)
        try:
            app.check(
                version(app.providers().get(p)) == prev,
                "Настройки уже изменились. Открой новую форму.",
            )
            start = time.monotonic()
            async with asyncio.timeout(35):
                result = await app.http(url + "/models", key=key, retry=True)
            ids = monitor.catalog_ids(result)
            app.check(ids, "Каталог пуст. Старые настройки сохранены.")
            providers = app.providers()
            old = providers.get(p)
            app.check(
                version(old) == prev
                and not any(
                    k != p and v["name"].casefold() == name.casefold()
                    for k, v in providers.items()
                ),
                "Настройки изменились. Повтори ввод.",
            )
            same = bool(old and old["url"] == url)
            ms = round(1000 * (time.monotonic() - start))
            providers[p] = {
                "name": name,
                "url": url,
                "caps": old["caps"] if same else {},
                "models": ids,
                **monitor.metadata(result, ids),
                "enabled": old["enabled"] if same else True,
                "date": app.now(),
                "checked": app.now(),
                "ms": ms,
                "error": "",
                "key_version": secrets.token_hex(8),
            }
            keys = app.load("keys.json")
            keys[p] = key
            app.save("keys.json", keys)
            monitor.forget(app, p)
            app.put("providers", providers)
            monitor.provider_check(app, p, True, ms)
        finally:
            progress.discard(p)
        rows = [
            ("", "Настроить модели", "modelsview " + p),
            ("", "Роли моделей", "roles"),
        ]
        choice = kaminet.candidate(ids)
        if choice and providers[p]["enabled"]:
            rows.insert(
                0, ("", "Проверить чат", "trychat " + p + " " + monitor.ident(choice))
            )
        return await app.panel(
            "Ключ сохранён",
            rows,
            "providers",
            info=f"{name} · моделей в каталоге — {len(ids)}. Выбери модель или подтверди пробу чата.",
        )
    except Exception as exc:  # noqa: BLE001 — секрет и сырой ответ не отправляются
        return await app.panel(
            "Проверка не завершена",
            [("", "Провайдеры", "providers")],
            "settings",
            info=app.explain(exc),
        )
    finally:
        if sess:
            sess.busy = False
        inlineui.active.reset(ctx)


async def handle(app, cmd, arg, c):
    p, tail = app.parts(arg)
    if cmd == "wizard":
        return await app.panel(
            "Подключить провайдера",
            [
                ("", "Kaminet", "connect kaminet"),
                ("", "Другой API", "input newapi"),
                ("", "Ключи API", "apikeys"),
            ],
            "providers",
            info="Поддерживается OpenAI-совместимый API с авторизацией Bearer.",
        )
    if cmd == "keycancel":
        forms.pop(arg, None)
        return await app.command("providers")
    if cmd == "connect":
        if p == "_bg":
            return await issue(app, p, "remove.bg", "https://api.remove.bg/v1.0")
        if p == "kaminet":
            match = next(
                (
                    k
                    for k, v in app.providers().items()
                    if v["name"].casefold() == "kaminet"
                ),
                None,
            )
            if match:
                v = find(app, match)
                app.check(
                    v["url"].rstrip("/") == kaminet.ROOT,
                    "Имя Kaminet занято другим адресом.",
                )
                return await app.command("provider " + v["name"])
            return await issue(app, secrets.token_hex(6), kaminet.NAME, kaminet.ROOT)
        v = find(app, p)
        return await issue(app, p, v["name"], v["url"])
    if cmd == "newapi":
        app.check(
            re.fullmatch(r"[\w-]{1,40}", p)
            and tail
            and not any(x.isspace() for x in tail),
            "Формат — Имя https://example.org/v1",
        )
        return await issue(app, secrets.token_hex(6), p, tail)
    if cmd == "newurl":
        v = find(app, p)
        app.check(
            v["name"].casefold() != "kaminet",
            "Для другого адреса добавь отдельный сервис.",
        )
        return await issue(app, p, v["name"], tail)
    if cmd in ("wipe", "wipeok"):
        name = "remove.bg" if p == "_bg" else find(app, p)["name"]
        if cmd == "wipe":
            return await app.panel(
                "Удалить ключ " + name + "?",
                [("", "Подтвердить", "wipeok " + p)],
                "apikeys",
                info="Провайдер останется в списке. Повторное подключение потребует ключ.",
            )
        app.check(app.ui.origin.get(), "Нужно подтверждение кнопкой.")
        keys = app.load("keys.json")
        keys.pop(p, None)
        app.save("keys.json", keys)
        if p != "_bg":
            ps = app.providers()
            ps[p].update(enabled=False, key_version=secrets.token_hex(8))
            app.put("providers", ps)
            monitor.forget(app, p)
        forms.clear()
        return await handle(app, "apikeys", "", c)
    if cmd == "apikeys":
        return await app.panel(
            "Ключи API",
            [
                ("", "Провайдеры", "providers"),
                ("", "Kaminet", "connect kaminet"),
                ("", "Другой API", "input newapi"),
                ("", "Удаление фона", "connect _bg"),
            ]
            + (
                [("", "Удалить ключ", "wipe _bg")]
                if app.load("keys.json").get("_bg")
                else []
            ),
            "settings",
            info="Для смены или удаления ключа выбери провайдера.",
        )
    if cmd == "roles":
        roles = list(app.ui.ROLES.items()) + (
            [(str(c), "Этот чат")] if c != app.OWNER else []
        )
        return await app.panel(
            "Модели по назначению",
            [("", label, "models " + role) for role, label in roles],
            "ai",
        )
    if cmd == "prices":
        return await app.panel(
            "Цены",
            [],
            "params",
            facts=[
                (
                    label,
                    app.ui.InlineAction(
                        str(app.get("cost" + role, 0)), "input set cost" + role
                    ),
                )
                for role, label in [
                    ("chat", "Текст"),
                    ("image", "Картинки"),
                    ("tts", "Озвучка"),
                    ("stt", "Речь"),
                    ("bg", "Удаление фона"),
                ]
            ],
            info="Верхняя цена запроса в тех же целых единицах, что бюджет.",
        )
    if cmd == "configextra":
        return await app.panel(
            "Автоответы",
            [],
            "settings",
            facts=[
                (
                    label,
                    app.ui.InlineAction(str(app.get(key, default)), "input set " + key),
                )
                for key, label, default in [
                    ("quiet", "Тихие часы", "23-8"),
                    ("replies", "Ответов в час", 10),
                    ("cooldown", "Пауза", 30),
                    ("depth", "Глубина", 200),
                    ("days", "Дней", 60),
                ]
            ],
        )
    slug, cap = app.parts(tail)
    v, m = monitor.model_from(app, p, slug)
    path = p + " " + slug
    if cmd in ("trychat", "trial"):
        app.check(m in monitor.available(v), "Модели уже нет в каталоге.")
    if cmd == "trychat":
        return await app.panel(
            "Проверить модель?",
            [("", "Один запрос", "trial " + path)],
            "modelinfo " + path,
            info=f"{v['name']} · {m}\nЗапрос без истории, возможна тарификация. После успеха назначу модель диалога, только если ещё нет выбранной.",
        )
    if cmd == "trial":
        app.check(
            app.ui.origin.get() and v["enabled"],
            "Подтверди проверку в карточке активного сервиса.",
        )
        app.charge()
        async with asyncio.timeout(35):
            await monitor.call(
                app,
                p,
                m,
                "chat",
                "chat/completions",
                {
                    "model": m,
                    "messages": [{"role": "user", "content": "Reply only OK"}],
                    "max_tokens": 24,
                },
                origin="проверка",
            )
        ps = app.providers()
        app.check(
            version(ps.get(p)) == version(v) and ps[p]["enabled"], "Сервис изменился."
        )
        cs = ps[p]["caps"].setdefault(m, [])
        if "chat" not in cs:
            cs.append("chat")
        app.put("providers", ps)
        if not app.get("rolechat"):
            app.put("rolechat", [p, m])
        return await monitor.details(app, p, slug)
    ps = app.providers()
    caps = set(v["caps"].get(m, []))
    allowed = ["chat", "vision", "temp", "image", "edit", "stt", "tts"]
    if cmd == "capset":
        app.check(cap in allowed)
        if cap in caps:
            caps.remove(cap)
            if cap == "chat":
                caps -= {"vision", "temp"}
                app.sql("delete from probes where provider=? and model=?", p, m)
            if cap == "image":
                caps.discard("edit")
        else:
            caps.add(cap)
            if cap in ["vision", "temp"]:
                caps.add("chat")
            if cap == "edit":
                caps.add("image")
        if caps:
            ps[p]["caps"][m] = sorted(caps)
        else:
            ps[p]["caps"].pop(m, None)
        app.put("providers", ps)
    return await app.panel(
        "Возможности",
        [
            (
                "",
                ("✓ " if k in caps else "") + app.ui.CAPS[k],
                "capset " + path + " " + k,
            )
            for k in allowed
        ]
        + [("", "Готово", "modelinfo " + path)],
        "modelinfo " + path,
        info=f"{v['name']} · {m}\nОтмечай только функции, подтверждённые провайдером.",
    )
