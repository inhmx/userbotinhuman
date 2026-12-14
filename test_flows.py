"""Изолированные сценарии без сети, доступа к аккаунту и расхода запросов."""

import asyncio as A
import io
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch
from xml.etree import ElementTree

from PIL import Image
from pypdf import PdfReader

import assistant as app


class Flows(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = os.getcwd()
        os.chdir(self.tmp.name)
        app.init()
        app.monitor.views.clear()
        app.modules.drafts.clear()
        app.callbacks.clear()
        app.inlineui.inputs.clear()
        app.inlineui.buttons.clear()
        app.running.clear()
        app.pending.clear()
        app.batches.clear()
        app.dialog_locks.clear()
        app.waiting = None
        app.locks = A.Semaphore(2)
        app.send_lock = A.Lock()
        app.bot_id = 123
        app.token = "unused"
        app.user = NS(
            get_entity=AsyncMock(return_value=NS(bot=False, first_name="Тест")),
            send_message=AsyncMock(return_value=NS(id=55)),
            is_connected=lambda: True,
        )
        self.api = patch.object(app, "http", side_effect=self.transport)
        self.api.start()
        self.addCleanup(self.api.stop)
        self.id = 10
        self.log = []
        self.fail_methods = set()
        self.conn = {
            "id": "biz",
            "user": {"id": app.OWNER},
            "user_chat_id": app.OWNER,
            "is_enabled": True,
            "rights": {"can_reply": True},
        }
        self.html = ""
        self.image = io.BytesIO()
        Image.new("RGB", (180, 90), "blue").save(self.image, "JPEG")
        self.keys = {}
        self.ch = {"id": app.OWNER, "type": "private"}
        app.put(
            "providers",
            {
                "local": {
                    "name": "Тест",
                    "caps": {
                        "test-model": [
                            "chat",
                            "image",
                            "vision",
                            "temp",
                            "edit",
                            "tts",
                            "stt",
                        ]
                    },
                    "enabled": True,
                    "models": ["test-model"],
                    "url": "https://example.org/v1",
                }
            },
        )
        for role in ["chat", "image", "auto", "tts", "stt"]:
            app.put("role" + role, ["local", "test-model"])
        app.put("quiet", "0-0")

    async def asyncTearDown(self):
        await self.idle()
        app.db.close()
        os.chdir(self.old)
        self.tmp.cleanup()

    async def idle(self):
        while app.running:
            await A.gather(*list(app.running), return_exceptions=True)
            await A.sleep(0)

    async def transport(self, url, body=None, form=None, *args, **kwargs):
        method = url.rsplit("/", 1)[1]
        if form is not None:
            fields = {h["name"]: v for h, _, v in form._fields}
            body = {
                k: (json.loads(v) if k == "rich_message" else v)
                for k, v in fields.items()
            }
            form()
        self.log.append((method, body))
        if method in self.fail_methods:
            raise app.Remote(400)
        if method == "getBusinessConnection":
            return {"ok": True, "result": self.conn}
        if method == "getUpdates":
            return {"ok": True, "result": []}
        if method == "sendRichMessage":
            self.id += 1
        if (
            method == "editMessageText"
            and "business_connection_id" in body
            and "text" in body
        ):
            return {"ok": True, "result": {"message_id": body["message_id"]}}
        if method in ("sendRichMessage", "editMessageText"):
            self.panel_id = body.get("message_id", self.id)
            self.html = body["rich_message"]["html"]
            self.assertNotIn("reply_markup", body)
            self.assertNotIn("parse_mode", body)
            root = ElementTree.fromstring("<root>" + self.html + "</root>")
            self.keys = {}
            for tag in root.iter("tg-button"):
                self.assertEqual(tag.get("type"), "callback_data")
                self.assertIn(tag.get("style"), (None, "danger", "primary", "success"))
                self.assertTrue(1 <= len(tag.get("data").encode()) <= 64)
                self.keys[tag.text] = tag.get("data")
            return {
                "ok": True,
                "result": {
                    "message_id": self.panel_id,
                    "rich_message": {"blocks": [{"photo": [{"file_id": "ref"}]}]},
                },
            }
        return {"ok": True, "result": {"message_id": self.id}}

    async def tap(self, name=None, key=None, who=None, mid=None):
        q = {
            "data": key or self.keys[name],
            "id": "query",
            "from": {"id": who or app.OWNER},
            "message": {
                "from": {"id": app.bot_id},
                "message_id": mid or self.panel_id,
                "chat": self.ch,
            },
        }
        await app.update({"callback_query": q})
        await self.idle()

    async def test_rich_roundtrip(self):
        Path("banner.jpg").write_bytes(self.image.getvalue())
        await app.command("start")
        self.assertEqual(len(self.keys), 6)
        method, data = self.log[-1]
        self.assertEqual(method, "sendRichMessage")
        self.assertEqual(
            data["rich_message"]["media"][0]["media"]["media"], "attach://banner"
        )
        self.assertEqual(data["banner"], self.image.getvalue())
        old = self.keys["Спросить"]
        await self.tap("ИИ и модели")
        self.assertEqual(self.log[-2][0], "answerCallbackQuery")
        self.assertEqual(self.log[-1][0], "editMessageText")
        self.assertIn("Сервис", self.html)
        self.assertIn("Модель", self.html)
        self.assertEqual(
            self.log[-1][1]["rich_message"]["media"][0]["media"]["media"], "ref"
        )
        await self.tap(key=old)
        self.assertIn("Обнови", self.log[-1][1]["text"])
        await self.tap("Главная")
        await self.tap("Настройки")
        await self.tap("Система")
        await self.tap("Проверить кнопки")
        self.assertIn("Кнопка работает", self.html)

    async def test_access(self):
        await app.command("menu")
        key = self.keys["ИИ и модели"]
        await self.tap(key=key, who=7)
        await self.tap(key=key, mid=77)
        self.assertIn(key, app.callbacks)
        ttl, *rest = app.callbacks[key]
        app.callbacks[key] = (ttl - 2000, *rest)
        await self.tap(key=key)
        self.assertIsNone(app.get("callback_ok"))
        msg = {"text": ".note лишнее", "chat": self.ch}
        for uid, fields in [
            (4, {}),
            (app.OWNER, {"forward_origin": {}}),
            (app.OWNER, {"via_bot": {}}),
            (app.OWNER, {"business_connection_id": "biz"}),
        ]:
            await app.update({"message": {**msg, "from": {"id": uid}, **fields}})
        await app.update(
            {"inline_query": {"from": {"id": app.OWNER}, "query": ".note лишнее"}}
        )
        await app.update({"business_message": msg})
        await self.idle()
        self.assertEqual(app.sql("select count(*) from notes").fetchone()[0], 0)

    async def test_fallback(self):
        self.fail_methods.add("sendRichMessage")
        await app.command("ai")
        self.assertEqual(self.log[-1][0], "sendMessage")
        self.assertIn(".menu", self.log[-1][1]["text"])
        self.assertNotIn("<tg-button", self.log[-1][1]["text"])

    async def test_escaping(self):
        await app.panel(
            "A < B",
            [("строка", "<кнопка>", "menu")],
            info="</p><tg-button>подмена</tg-button>",
        )
        self.assertEqual(list(self.keys), ["<кнопка>", "Главная"])

    async def test_menu_actions(self):
        for cmd in [
            "status",
            "tools",
            "art",
            "params",
            "memo",
            "business",
            "mimic",
            "target 42 mimic",
            "providers",
            "provider Тест",
            "dialog list",
            "jobs",
            "notes",
            "settings",
            "models image",
        ]:
            await app.command(cmd)
            self.assertTrue(self.keys, cmd)
        await app.command("art")
        await self.tap("Создать картинку")
        self.assertEqual(app.waiting[1], "img")

    async def test_business_owner_rights(self):
        app.change(42, mode="draft", business=True)
        rev = app.state(42)["rev"]
        self.assertFalse(app.accept_connection({**self.conn, "user": {"id": 5}}))
        self.assertTrue(app.accept_connection(self.conn))
        self.conn["rights"] = {}
        with self.assertRaises(app.Error):
            await app.send_as(42, "привет", "draft", rev)
        self.assertEqual(app.user.send_message.await_count, 0)
        self.conn["rights"] = {"can_reply": True}
        self.assertTrue(await app.send_as(42, "привет", "draft", rev))
        self.assertEqual(self.log[-1][1]["business_connection_id"], "biz")
        self.assertEqual(app.user.send_message.await_count, 0)

    async def test_stop_during_business(self):
        app.change(42, mode="on", business=True)

        async def verify():
            app.stopall()
            return "biz"

        with patch.object(app, "verify_business", verify):
            self.assertFalse(await app.send_as(42, "ок", "auto", app.state(42)["rev"]))
        self.assertFalse(self.log)

    async def test_draft_edit_once(self):
        app.change(42, mode="draft")
        await app.draft(42, app.state(42)["rev"], "Привет", "Добрый день")
        await self.tap("Исправить")
        await app.update(
            {
                "message": {
                    "message_id": 23,
                    "from": {"id": app.OWNER},
                    "chat": self.ch,
                    "text": "Как дела?",
                }
            }
        )
        await self.idle()
        self.assertIn("Как дела?", self.html)
        key = self.keys["Отправить"]
        await self.tap(key=key)
        await self.tap(key=key)
        self.assertEqual(app.user.send_message.await_count, 1)
        self.assertEqual(app.user.send_message.call_args.args[1], "Как дела?")

    async def test_stop_invalidates_draft(self):
        app.change(42, mode="on")
        await app.draft(42, app.state(42)["rev"], "вопрос", "ответ")
        await app.dispatch("mimic stopall")
        await self.tap("Отправить")
        app.user.send_message.assert_not_awaited()

    async def test_two_chats_and_erase(self):
        await app.command("dialog new Личное", 42)
        self.assertNotEqual(app.dialog_name(42), app.dialog_name(43))

        async def slow(*args):
            await app.command("dialog erase Личное", 42)
            return "ответ", "модель"

        with patch.object(app, "generate", slow), self.assertRaises(app.Error):
            await app.command("ask тест", 42)
        self.assertEqual(app.get("history:42:Личное"), [])

    async def test_cancel_one(self):
        ready = A.Event()
        gate = A.Event()

        async def slow(prompt, *args):
            if prompt == "долго":
                ready.set()
                await gate.wait()
            return "ответ", "модель"

        with patch.object(app, "generate", slow):
            await app.dispatch("ask долго", 42)
            await A.wait_for(ready.wait(), 2)
            k = self.keys["Отменить ход"]
            old = self.panel_id
            await app.dispatch("ask быстро", 43)
            await self.tap(key=k, mid=old)
        self.assertFalse(app.get("history:42:Основной"))
        self.assertTrue(app.get("history:43:Основной"))

    async def test_schedule(self):
        await app.command("schedule 10m тест", 42)
        self.assertIn("тест", self.html)
        key = self.keys["Запланировать"]
        await self.tap(key=key)
        await self.tap(key=key)
        self.assertEqual(app.sql("select count(*) from jobs").fetchone()[0], 1)
        app.sql("update jobs set d=0")
        app.user.send_message.side_effect = TimeoutError()
        await app.tick()
        app.db.close()
        app.init()
        await app.tick()
        self.assertEqual(app.user.send_message.await_count, 1)
        self.assertEqual(app.sql("select s from jobs").fetchone()[0], "проверить")

    async def test_note_and_reminder(self):
        await app.command("note Раз")
        await app.command("notes")
        await self.tap("Открыть")
        await self.tap("Изменить")
        await app.update(
            {
                "message": {
                    "message_id": 25,
                    "from": {"id": app.OWNER},
                    "chat": self.ch,
                    "text": "Два",
                }
            }
        )
        await self.idle()
        self.assertEqual(app.sql("select t from notes").fetchone()[0], "Два")
        await app.command("remind 1h проверить")
        await app.command("jobs")
        await self.tap("Отменить")
        self.assertEqual(app.sql("select s from jobs").fetchone()[0], "отмена")

    async def test_media(self):
        raw = self.image.getvalue()
        result = app.pdf("Съешь ещё этих мягких французских булок", [raw])
        pdf = PdfReader(io.BytesIO(result))
        self.assertEqual(len(pdf.pages), 2)
        self.assertIn("французских", pdf.pages[1].extract_text())
        await app.command(
            "sticker",
            obj=NS(
                file=NS(size=len(raw), mime_type="image/jpeg"),
                raw_text="",
                download_media=AsyncMock(return_value=raw),
            ),
        )
        sticker = Image.open(io.BytesIO(self.log[-1][1]["sticker"]))
        self.assertEqual(sticker.size, (512, 512))
        self.assertEqual(sticker.format, "WEBP")

    async def test_ffmpeg(self):
        proc = await A.create_subprocess_exec(
            "ffmpeg",
            "-loglevel",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=c=blue:s=160x90:d=1",
            "-f",
            "lavfi",
            "-i",
            "sine=duration=1",
            "-threads",
            "1",
            "-c:v",
            "libx264",
            "-c:a",
            "aac",
            "video.mp4",
        )
        self.assertEqual(await proc.wait(), 0)
        raw = Path("video.mp4").read_bytes()
        self.assertIn(b"ftyp", (await app.convert(raw, "mp4"))[:40])
        self.assertTrue((await app.convert(raw, "mp3")).startswith(b"ID3"))

    async def test_restore_copy(self):
        await app.command("note первый")
        fn = app.backup()
        await app.command("note второй")
        src = sqlite3.connect(fn)
        dest = sqlite3.connect("restore.db")
        src.backup(dest)
        self.assertEqual(dest.execute("pragma integrity_check").fetchone()[0], "ok")
        self.assertEqual(dest.execute("select t from notes").fetchall(), [("первый",)])
        src.close()
        dest.close()

    async def test_provider_model_cache(self):
        ps = app.providers()
        ps["local"]["models"] = [f"model-{n}" for n in range(18)]
        app.put("providers", ps)
        await app.command("models chat")
        await self.tap("→")
        self.assertIn("Страница 2", self.html)
        await app.command("models chat test")
        self.assertIn("✓ test-model", self.keys)

    async def test_unconfigured_model_opens_its_card(self):
        ps = app.providers()
        ps["local"]["models"] = ["fresh-chat"]
        app.put("providers", ps)
        await app.command("models chat")
        await self.tap("fresh-chat")
        self.assertIn("Проверить чат", self.keys)
        self.assertIn("Возможности", self.keys)
        self.assertNotIn("Другой API", self.keys)

    async def test_login_readiness(self):
        async def loop(url, body=None, **kw):
            if body.get("timeout") == 30:
                raise A.CancelledError()
            return {"ok": True, "result": []}

        with patch.object(app, "http", loop), self.assertRaises(A.CancelledError):
            await app.poll()
        self.assertEqual(app.load("ready.json")["pid"], os.getpid())

    async def test_never_retry_chargeable(self):
        app.save("keys.json", {"local": "example"})
        with patch.object(app, "http", side_effect=TimeoutError()) as call:
            with self.assertRaises(TimeoutError):
                await app.generate("тест")
            self.assertEqual(call.await_count, 1)
            self.assertFalse(call.call_args.args[-1])

    async def test_reply_risk(self):
        app.change(42, mode="on")
        app.batches[42] = ["Договор подписан?"]
        with (
            patch.object(app.A, "sleep", AsyncMock()),
            patch.object(app, "imitation", AsyncMock(return_value="Конечно")),
        ):
            await app.respond(42, app.state(42)["rev"])
        self.assertIn("черновик", self.html)
        app.user.send_message.assert_not_awaited()

    async def test_batch_of_messages(self):
        app.change(42, mode="draft")
        mock = AsyncMock(return_value="привет")
        with (
            patch.object(app.A, "sleep", AsyncMock()),
            patch.object(app, "imitation", mock),
        ):
            for i in [1, 1, 2, 3]:
                m = NS(
                    raw_text=f"фраза {i}",
                    id=i,
                    fwd_from=None,
                    via_bot_id=None,
                    reply_to=None,
                )
                await app.event(
                    NS(chat_id=42, out=False, sender_id=42, message=m, is_private=True)
                )
            await self.idle()
        mock.assert_awaited_once_with(42, "фраза 1\nфраза 2\nфраза 3")
        self.assertIn("черновик", self.html)

    async def test_learn_only_my_samples(self):
        async def messages(c, **kw):
            self.assertEqual(kw["from_user"], "me")
            for i, t in enumerate(
                [
                    "привет!)",
                    "пароль 123456",
                    ".ask тест",
                    "цитата",
                    "автоматический ответ",
                    "пересылка",
                    "привет!)",
                ]
            ):
                yield NS(
                    date=app.datetime.now(app.TZ),
                    id=i,
                    raw_text=t,
                    fwd_from=(i == 5),
                    via_bot_id=None,
                    reply_to=NS(quote_text="текст" if i == 3 else None),
                )

        app.user.iter_messages = messages
        app.sql("insert into sent values(42,4,0,'auto')")
        await app.learn(42)
        self.assertEqual(app.state(42)["samples"], ["привет!)", "привет!)"])
        self.assertFalse(app.state(43))

    async def test_disclosure(self):
        app.change(42, mode="on")
        app.batches[42] = ["Ты бот?"]
        with patch.object(app.A, "sleep", AsyncMock()):
            await app.respond(42, app.state(42)["rev"])
        self.assertIn("ИИ-ассистент", app.user.send_message.call_args.args[1])

    async def test_recovery(self):
        await app.command("note миграция")
        app.sql("pragma user_version=1")
        app.db.close()
        app.init()
        self.assertEqual(app.sql("pragma user_version").fetchone()[0], 2)
        self.assertEqual(app.sql("select t from notes").fetchone()[0], "миграция")

    async def test_telegram_rejects_edit(self):
        await app.command("start")
        before = self.panel_id
        self.fail_methods.add("editMessageText")
        await self.tap("ИИ и модели")
        self.assertNotEqual(before, self.panel_id)
        self.assertTrue(all(row[2] != before for row in app.callbacks.values()))

    async def test_provider_setup(self):
        from unittest.mock import Mock

        values = iter(
            ["Новый", "https://example.org/v1", "да", "Example chat vision", ""]
        )
        with (
            patch("builtins.input", side_effect=values),
            patch.object(app.getpass, "getpass", return_value="demo_value"),
            patch("builtins.print", Mock()),
        ):
            app.setup()
        self.assertNotIn("demo_value", json.dumps(app.providers()))
        self.assertEqual(Path("keys.json").stat().st_mode & 0o777, 0o600)
        await app.command("provider Новый rename Второй")
        await app.command("model chat Второй Example")
        self.assertEqual(app.select("chat")[1], "Example")
        await app.command("provider Второй off")
        with self.assertRaises(app.Error):
            app.select("chat")
        await app.command("provider Второй delete")
        await self.tap("Подтвердить")
        self.assertEqual(app.load("keys.json"), {})

    async def test_user_reply_and_vision(self):
        photo = NS(
            raw_text="подпись",
            file=NS(size=len(self.image.getvalue()), mime_type="image/jpeg"),
            download_media=AsyncMock(return_value=self.image.getvalue()),
        )
        with patch.object(
            app,
            "api",
            AsyncMock(
                return_value={
                    "choices": [{"message": {"content": "<текст>"}}],
                    "model": "проверка",
                }
            ),
        ) as llm:
            await app.command("ask опиши", obj=photo)
        payload = llm.call_args.args[2]["messages"][-1]["content"]
        self.assertTrue(
            payload[1]["image_url"]["url"].startswith("data:image/jpeg;base64,")
        )
        self.assertIn("&lt;текст&gt;", self.html)
        self.assertIn("проверка", self.html)

    async def test_quiet_hours(self):
        hour = app.datetime.now(app.TZ).hour
        app.put("quiet", f"{hour}-{(hour + 1) % 24}")
        self.assertFalse(app.permitted(42))
        app.put("quiet", "0-0")
        app.put("replies", 1)
        app.sql("insert into sent values(42,1,?,'auto')", app.now())
        self.assertFalse(app.permitted(43))

    async def test_all_commands(self):
        import desk

        self.assertEqual(len(desk.CAT), 110)
        self.assertEqual(app.COMMANDS, set(desk.CAT))
        for cmd, label in desk.CAT.items():
            self.assertRegex(cmd, "^[a-z0-9_]{1,32}$")
            self.assertTrue(1 <= len(label) <= 256)
            await app.command("manual " + cmd)
            self.assertIn(label.casefold(), self.html.casefold())
        await app.command("commands")
        await self.tap("Задачи")
        await self.tap(".todo")
        await self.tap("Запустить")
        self.assertEqual(app.waiting[1], "todo")

    async def test_tasks_lifecycle(self):
        await app.command("todo Важное дело")
        await app.command("priority 1 3")
        await app.command("due 1 15m")
        await app.command("edit 1 Заказать книгу")
        await app.command("today")
        self.assertIn("Заказать книгу", self.html)
        await app.command("task 1")
        await self.tap("Выполнить")
        await app.command("completed")
        self.assertIn("Заказать книгу", self.html)
        await app.command("reopen 1")
        await app.command("deltask 1")
        await self.tap("Удалить")
        self.assertEqual(app.sql("select count(*) from todo").fetchone()[0], 0)

    async def test_recurring(self):
        import desk

        await app.command("daily 08:00")
        await app.command("daily 09:00")
        await app.command("routine будни 10:00 Прогулка")
        await app.command("todo Сдать отчёт")
        app.sql("update todo set due=1")
        app.sql("update routine set due=1")
        with patch.object(app, "say", AsyncMock()) as notify:
            await desk.tick(app)
            self.assertEqual(notify.await_count, 3)
            app.db.close()
            app.init()
            await desk.tick(app)
            self.assertEqual(notify.await_count, 3)
        await app.command("dailyoff")
        self.assertEqual(app.sql("select count(*) from routine").fetchone()[0], 1)

    async def test_weekend(self):
        from datetime import datetime

        import desk

        fri = datetime(2026, 12, 11, 22, 0, tzinfo=app.TZ)
        with patch.object(app, "now", return_value=fri.timestamp()):
            self.assertEqual(
                desk.local(app, desk.next_time(app, "будни", "09:00")).weekday(), 0
            )
            self.assertEqual(
                desk.local(app, desk.next_time(app, "выходные", "09:00")).weekday(), 5
            )

    async def test_template_export(self):
        await app.command("template офис Здравствуйте, {текст}!")
        await app.command("use офис Иван")
        self.assertEqual(self.log[-1][1]["text"], "Здравствуйте, Иван!")
        await app.command("bookmark", obj={"text": "Цитата", "message_id": 44})
        await app.command("bookmarks")
        self.assertIn("Цитата", self.html)
        await app.command("export")
        data = json.loads(self.log[-1][1]["document"])
        self.assertEqual(data["bookmark"][0]["body"], "Цитата")
        self.assertNotIn("providers", data)
        self.assertNotIn("account", data)

    async def test_calculator(self):
        await app.command("calc 2*(3+4)^2")
        self.assertEqual(self.log[-1][1]["text"], "= 98")
        for expr in ["1/0", "print(5)", "2**1000", "3j+5", "[1,2]"]:
            with self.assertRaises(app.Error):
                await app.command("calc " + expr)

    async def test_new_writing(self):
        import desk

        with patch.object(
            app, "generate", AsyncMock(return_value=("текст", "модель"))
        ) as llm:
            for key in desk.WRITING:
                if key == "ocr":
                    continue
                await app.command(key + " исходный материал")
                self.assertIn(desk.WRITING[key][1], llm.call_args.args[0])
            self.assertEqual(llm.await_count, 13)

    async def test_private_inbox(self):
        async def dialogs(**opts):
            for i in (42, 43):
                yield NS(
                    id=i,
                    name="Диалог" + str(i),
                    unread_count=3,
                    is_user=True,
                    entity=NS(bot=False, deleted=False),
                )

        app.user.iter_dialogs = dialogs
        app.change(43, exclude=True)
        with patch.object(app, "generate", AsyncMock()) as llm:
            await app.command("inbox")
            self.assertIn("Диалог42", self.html)
            self.assertNotIn("Диалог43", self.html)
            await self.tap("Диалог42")
            llm.assert_not_awaited()

    async def test_personal_login(self):
        import base64
        import hmac
        from unittest.mock import Mock

        from telethon.errors import SessionPasswordNeededError

        import bootstrap

        phone = "+10000000000"
        cfg = {
            "owner": app.OWNER,
            "api_id": 12345,
            "api_hash": "a" * 32,
            "token": "123:example",
        }
        iv = os.urandom(16)
        salt = os.urandom(16)
        key, auth = await A.to_thread(bootstrap.keys, phone, salt)
        box = b"DMG3" + salt + iv + bootstrap.crypt(json.dumps(cfg).encode(), key, iv)
        binary = base64.b64encode(box + hmac.digest(auth, box, "sha256"))
        Path("example.bin").write_bytes(binary)
        with self.assertRaises(ValueError):
            await A.to_thread(bootstrap.unlock, "+10000000001", binary, app.OWNER)
        for twofactor in (False, True):
            Path("account.json").unlink(missing_ok=True)
            client = AsyncMock()
            client.get_me.return_value = NS(id=app.OWNER, bot=False)
            client.is_user_authorized.return_value = False
            if twofactor:
                client.sign_in.side_effect = [SessionPasswordNeededError(None), None]
            responses = [phone, "12345"] + (["demo"] if twofactor else [])
            with (
                patch.object(bootstrap, "personal", return_value=Path("example.bin")),
                patch.object(app.getpass, "getpass", side_effect=responses) as prompt,
                patch.object(
                    app,
                    "bot",
                    AsyncMock(
                        side_effect=[{"id": 123, "username": "example"}, {"url": ""}]
                    ),
                ),
                patch("builtins.input", side_effect=AssertionError("лишний ввод")),
                patch("builtins.print", Mock()),
                patch("telethon.TelegramClient", return_value=client),
            ):
                await app.main("login")
                self.assertEqual(prompt.call_count, len(responses))
                client.send_code_request.assert_awaited_once_with(phone)
                self.assertEqual(app.load("account.json")["api_id"], 12345)
                self.assertEqual(Path("account.json").stat().st_mode & 0o777, 0o600)

    async def test_offline_text(self):
        with patch.object(app, "generate", AsyncMock()) as ai:
            for cmd in ("brief", "keywords"):
                await app.command(
                    cmd
                    + " Встреча состоится в среду. Встреча пройдёт онлайн. Возьми документы."
                )
                self.assertIn("без ИИ", self.log[-1][1]["text"])
            self.assertIn("встреча · 2", self.log[-1][1]["text"])
            with self.assertRaises(app.Error):
                await app.command(
                    "brief",
                    obj=NS(
                        raw_text="",
                        file=NS(size=3, mime_type="audio/ogg"),
                        download_media=AsyncMock(return_value=b"abc"),
                    ),
                )
            ai.assert_not_awaited()

    async def test_bot_command_scope(self):
        await app.register_commands()
        method, data = self.log[-1]
        self.assertEqual(method, "setMyCommands")
        self.assertEqual(data["scope"], {"type": "chat", "chat_id": app.OWNER})
        self.assertEqual(len(data["commands"]), 100)
        self.assertEqual(app.get("command_status"), "готово")

    async def test_native_rows_everywhere(self):
        Path("banner.jpg").write_bytes(self.image.getvalue())
        for cmd in [
            "menu",
            "ai",
            "settings",
            "desk",
            "today",
            "commands",
            "models chat",
            "health",
            "providers",
            "provider Тест",
            "files",
            "params",
            "mimic",
            "art",
            "tools",
            "memo",
            "status",
            "business",
            "note тест",
            "notes",
            "jobs",
        ]:
            await app.command(cmd)
            self.assertIn("tg://photo?id=cover", self.html, cmd)
            root = ElementTree.fromstring("<root>" + self.html + "</root>")
            self.assertEqual(
                root.findall(".//tg-button"),
                root.findall("./table/tr/td/tg-button")
                + root.findall("./tg-button-row/tg-button"),
            )
            self.assertTrue(
                all(1 <= len(row) <= 2 for row in root.findall("tg-button-row"))
            )
        await app.command("ai")
        root = ElementTree.fromstring("<root>" + self.html + "</root>")
        self.assertEqual(len(root.findall("table/tr")), 2)
        btn = root.findall(".//tg-button")
        self.assertEqual(sum(x.get("style") == "primary" for x in btn), 2)
        self.assertIn("Тест", self.html)
        self.assertIn("test-model", self.html)
        self.assertNotIn("shell", self.html)

    async def test_reject_broken_picture(self):
        import monitor

        with (
            patch.object(
                app, "api", AsyncMock(return_value={"data": [{"b64_json": "AA=="}]})
            ) as api,
            self.assertRaises(app.Error),
        ):
            await app.command("img Вечер")
        self.assertEqual(api.await_count, 1)
        self.assertIn("ошибка", monitor.status(app, "local", "test-model", "image")[0])

    async def test_compact_sections(self):
        import desk

        seen = []
        for i, group in enumerate(desk.GROUPS.values()):
            await app.command("section " + str(i))
            while True:
                block = [k[1:] for k in self.keys if k.startswith(".")]
                self.assertTrue(1 <= len(block) <= 7)
                seen.extend(block)
                if "Дальше →" not in self.keys:
                    break
                await self.tap("Дальше →")
        self.assertCountEqual(seen, desk.CAT.keys())

    async def test_table_callbacks(self):
        await app.command("ai")
        root = ElementTree.fromstring("<root>" + self.html + "</root>")
        self.assertEqual(
            [x.text for x in root.findall("table/tr/td/tg-button")],
            ["Тест", "test-model"],
        )
        await self.tap("Тест")
        self.assertIn("Переименовать", self.keys)
        await app.command("ai")
        await self.tap("test-model")
        self.assertIn("✓ test-model", self.keys)

    async def test_export_later(self):
        with patch.object(
            app,
            "generate",
            AsyncMock(side_effect=[("Первый", "тест"), ("Второй", "тест")]),
        ) as gen:
            await app.command("ask Привет")
            old = self.keys["Сохранить файлом"]
            panel = self.panel_id
            await app.command("ask Подробнее")
            await self.tap(key=old, mid=panel)
            self.assertIn("Обнови", self.log[-1][1]["text"])
            await app.command("ask скинь это в TXT")
            self.assertEqual(self.log[-1][1]["document"].decode(), "Второй")
            self.assertEqual(gen.await_count, 2)

    async def test_probe_restart_and_disable(self):
        import monitor

        m = "test-model"
        app.sql(
            "insert into probes(provider,model,enabled,last) values(?,?,1,?)",
            "local",
            m,
            app.now() - 601,
        )
        with (
            patch.object(
                app,
                "api",
                AsyncMock(return_value={"choices": [{"message": {"content": "OK"}}]}),
            ) as api,
            patch.object(A, "sleep", AsyncMock(side_effect=A.CancelledError)),
        ):
            with self.assertRaises(A.CancelledError):
                await monitor.probe_timer(app)
            self.assertEqual(api.await_count, 1)
            await app.command("provider Тест off")
            await app.command("provider Тест on")
            self.assertEqual(app.sql("select count(*) from probes").fetchone()[0], 0)

    async def test_docs_roundtrip(self):
        from openpyxl import load_workbook

        import deliverables as d

        for fmt in d.FORMATS:
            content = (
                '[["Название","Код"],["=3+3",12]]'
                if fmt in ("csv", "xlsx", "json")
                else "# План\nПроверить отправку"
            )
            buf = await A.to_thread(d.build, app, fmt, content)
            self.assertTrue(buf)
            if fmt == "xlsx":
                sheet = load_workbook(io.BytesIO(buf)).active
                self.assertEqual(sheet["A2"].data_type, "s")
                self.assertEqual(sheet["B2"].value, 12)
            if fmt in ("xlsx", "docx"):
                mime = next(k for k, v in d.OFFICE.items() if v == fmt)
                self.assertIn(
                    "Проверить" if fmt == "docx" else "Название",
                    d.read_office(buf, mime),
                )
            if fmt == "csv":
                self.assertIn("'=3+3", buf.decode("utf-8-sig"))
            if fmt == "pdf":
                self.assertIn(
                    "Проверить", PdfReader(io.BytesIO(buf)).pages[0].extract_text()
                )
            if fmt == "json":
                self.assertEqual(json.loads(buf)[1][1], 12)

    async def test_natural_file(self):
        with patch.object(
            app, "generate", AsyncMock(return_value=("# Документ\nДанные", "тест"))
        ) as gen:
            await app.command("ask Сделай файл с планом")
            self.assertEqual(gen.await_count, 1)
        upload = next(data for method, data in self.log if method == "sendDocument")
        self.assertTrue(upload["document"].startswith(b"PK"))

    async def test_export_without_payment(self):
        with patch.object(
            app, "generate", AsyncMock(return_value=("Мой ответ", "тест"))
        ) as gen:
            await app.command("ask вопрос")
            await self.tap("Сохранить файлом")
            await self.tap("TXT")
            self.assertEqual(gen.await_count, 1)
        self.assertEqual(self.log[-1][1]["document"].decode(), "Мой ответ")

    async def test_monitor_honesty(self):
        import monitor

        with patch.object(
            app, "api", AsyncMock(return_value={"data": [{"id": "test-model"}]})
        ) as api:
            await app.command("refreshhealth")
            self.assertEqual(api.call_args.args[1], "models")
            self.assertEqual(api.await_count, 1)
            await app.command("modelsview local")
            self.assertIn("нет теста", self.html)
            self.assertEqual(
                app.sql("select count(*) from capability").fetchone()[0], 0
            )
        with patch.object(
            app,
            "api",
            AsyncMock(return_value={"choices": [{"message": {"content": "OK"}}]}),
        ):
            await app.generate("тест")
        self.assertIn("✓", monitor.status(app, "local", "test-model", "chat")[0])
        self.assertNotIn("✓", monitor.status(app, "local", "test-model", "image")[0])
        with (
            patch.object(app, "api", AsyncMock(side_effect=app.Remote(429))),
            self.assertRaises(app.Remote),
        ):
            await app.generate("тест")
        self.assertIn("429", monitor.status(app, "local", "test-model")[1])
        self.assertNotIn("тест", app.sql("select reason from capability").fetchone()[0])

    async def test_auto_probe_off_and_on(self):
        import monitor

        key = "local " + monitor.ident("test-model")
        with patch.object(
            app,
            "api",
            AsyncMock(return_value={"choices": [{"message": {"content": "OK"}}]}),
        ) as api:
            await monitor.run_probes(app)
            api.assert_not_awaited()
            await app.command("watch " + key)
            self.assertIn("144", self.html)
            await self.tap("Каждые 10 минут")
            self.assertEqual(api.await_count, 1)
            self.assertEqual(
                api.call_args.args[2]["messages"],
                [{"role": "user", "content": "Reply only OK"}],
            )
            await monitor.run_probes(app)
            self.assertEqual(api.await_count, 1)
            app.sql("update probes set last=last-601")
            await monitor.run_probes(app)
            self.assertEqual(api.await_count, 2)
            await app.command("teststop " + key)
            app.sql("update probes set last=last-601")
            await monitor.run_probes(app)
            self.assertEqual(api.await_count, 2)

    async def test_poll_interval(self):
        import monitor

        sleep = AsyncMock(side_effect=A.CancelledError)
        with (
            patch.object(app, "refresh", AsyncMock()) as fetch,
            patch.object(A, "sleep", sleep),
            self.assertRaises(A.CancelledError),
        ):
            await monitor.run(app)
        fetch.assert_awaited_once_with("")
        self.assertTrue(599 <= sleep.call_args.args[0] <= 600)
        self.assertTrue(app.get("health_last"))

    async def test_limit_no_paid_ping(self):
        import monitor

        app.put("limit", 0)
        with patch.object(app, "api", AsyncMock()) as api:
            await app.command("testnow local " + monitor.ident("test-model"))
            self.assertIn("лимит", self.html)
            api.assert_not_awaited()

    async def test_import_many(self):
        import monitor

        cfg = {
            "name": "Test",
            "protocol": "openai-bearer",
            "base_url": "https://example.org/v1",
            "key": "demo_value",
            "models": {"m": ["chat"]},
        }
        with self.assertRaises(app.Error):
            monitor.batch(app, [cfg, cfg])
        self.assertEqual(len(app.providers()), 1)
        self.assertFalse(Path("keys.json").exists())
        self.assertEqual(
            monitor.batch(app, [dict(cfg, name="New" + str(i)) for i in range(25)]), 25
        )
        self.assertEqual(len(app.providers()), 26)
        self.assertNotIn("demo_value", json.dumps(app.providers()))
        await app.command("providers")
        await self.tap("Дальше →")
        self.assertNotIn("demo_value", self.html)
        self.assertIn("Раньше", self.html)

    async def test_validate_does_not_prompt(self):
        from unittest.mock import Mock

        app.save(
            "account.json",
            {"api_id": 123, "api_hash": "a" * 32, "token": "123:example"},
        )
        client = AsyncMock()
        client.get_me.return_value = NS(id=app.OWNER, bot=False)
        with (
            patch.object(
                app.getpass, "getpass", side_effect=AssertionError("лишний ввод")
            ),
            patch.object(
                app,
                "bot",
                AsyncMock(
                    side_effect=[{"id": 123, "username": "example"}, {"url": ""}]
                ),
            ),
            patch("builtins.input", side_effect=AssertionError("лишний ввод")),
            patch("builtins.print", Mock()),
            patch("telethon.TelegramClient", return_value=client),
        ):
            await app.main("validate")
        client.sign_in.assert_not_awaited()
        client.send_code_request.assert_not_awaited()

    async def open_here(self, line=".menu", chat=-123, message=101):
        import inlineui

        app.put("inline_name", "example_bot")

        async def inline(name, query, entity):
            self.assertEqual(entity, chat)
            self.assertEqual(name, "@example_bot")
            args = {"id": "Q", "query": query, "from": {"id": app.OWNER}}
            await app.update({"inline_query": {**args, "from": {"id": 22}}})
            self.assertIn(query, inlineui.pending)
            await app.update({"inline_query": args})
            self.assertNotIn(query, inlineui.pending)
            self.assertEqual(self.log[-1][0], "answerInlineQuery")
            response = self.log[-1][1]
            self.assertEqual(response["cache_time"], 0)
            self.assertTrue(response["is_personal"])
            article = response["results"][0]
            self.assertEqual(article["type"], "article")
            self.inline_rich = article["input_message_content"]["rich_message"]
            self.inline_click = AsyncMock(return_value=NS(id=201))
            return [NS(result=NS(id=article["id"]), click=self.inline_click)]

        app.user.inline_query = inline
        await app.event(
            NS(
                out=True,
                is_private=chat > 0,
                chat_id=chat,
                sender_id=app.OWNER,
                is_reply=False,
                message=NS(id=message, raw_text=line, via_bot_id=None, fwd_from=None),
            )
        )
        await self.idle()
        self.inline_click.assert_awaited_once_with(
            entity=chat, reply_to=message, silent=True
        )
        return self.inline_rich

    def inline_keys(self, rich):
        root = ElementTree.fromstring("<root>" + rich["html"] + "</root>")
        return {b.text: b.get("data") for b in root.iter("tg-button")}

    async def inline_tap(self, key, who=None, iid="opaque-id"):
        await app.update(
            {
                "callback_query": {
                    "id": "q",
                    "from": {"id": who or app.OWNER},
                    "inline_message_id": iid,
                    "data": key,
                }
            }
        )
        await self.idle()

    async def test_source_chat(self):
        rich = await self.open_here()
        self.assertIn("🏴‍☠️ Inhuman userbot", rich["html"])
        self.assertFalse(any(x[0] == "sendRichMessage" for x in self.log))
        key = self.inline_keys(rich)["ИИ и модели"]
        count = len(self.log)
        await self.inline_tap(key, who=23)
        self.assertEqual(len(self.log), count)
        await self.inline_tap(key)
        method, body = self.log[-1]
        self.assertEqual(method, "editMessageText")
        self.assertEqual(body["inline_message_id"], "opaque-id")
        self.assertNotIn("chat_id", body)
        self.assertIn("test-model", body["rich_message"]["html"])
        home = self.inline_keys(body["rich_message"])["Главная"]
        await self.inline_tap(key)
        self.assertIn("Обнови", self.log[-1][1]["text"])
        await self.inline_tap(home, iid="different")
        self.assertIn("Обнови", self.log[-1][1]["text"])
        await self.inline_tap(home)
        self.assertIn("Inhuman userbot", self.html)

    async def test_inline_note_scoped(self):
        import inlineui

        keys = self.inline_keys(await self.open_here(".memo", chat=45))
        await self.inline_tap(keys["Записать"])
        self.assertIn("Ответь", self.log[-1][1]["text"])
        for c, i in ((46, 1), (45, 2), (45, 3)):
            await app.event(
                NS(
                    out=True,
                    is_private=True,
                    chat_id=c,
                    sender_id=app.OWNER,
                    is_reply=False,
                    message=NS(
                        id=i, raw_text=".> запись", via_bot_id=None, fwd_from=None
                    ),
                )
            )
            await self.idle()
        self.assertNotIn(45, inlineui.inputs)
        self.assertEqual(app.sql("select t from notes").fetchall(), [("запись",)])

    async def test_inline_cover_and_navigation(self):
        import hashlib

        img = self.image.getvalue()
        Path("banner.jpg").write_bytes(img)
        app.put(f"banner:{app.bot_id}:" + hashlib.sha256(img).hexdigest(), "cached_id")
        rich = await self.open_here(".ask", app.OWNER)
        self.assertEqual(rich["media"][0]["media"]["media"], "cached_id")
        await self.inline_tap(self.inline_keys(rich)["Создать файл"])
        self.assertIn("DOCX", self.html)
        self.assertIn("tg://photo?id=cover", self.html)
        for cmd in (
            "menu",
            "status",
            "ai",
            "files",
            "settings",
            "commands",
            "params",
            "mimic",
            "provider Тест",
            "vps",
        ):
            await app.command(cmd)
            for button in ElementTree.fromstring("<root>" + self.html + "</root>").iter(
                "tg-button"
            ):
                if button.text in ("‹ Назад", "Главная"):
                    self.assertEqual(button.get("style"), "danger")
                else:
                    self.assertIn(button.get("style"), (None, "success", "primary"))

    async def test_auto_setup_inline(self):
        import inlineui

        await inlineui.configure(app, {"username": "example_bot", "id": 123})
        self.assertEqual(self.log[0][0], "setMySettings")
        self.assertTrue(self.log[0][1]["supports_inline_queries"])
        self.assertTrue(
            any(x[0] == "setMyName" and x[1]["name"] == app.ui.BRAND for x in self.log)
        )
        self.assertEqual(app.get("inline_name"), "example_bot")
        self.fail_methods.add("setMySettings")
        await inlineui.configure(app, {"username": "example_bot", "id": 123})
        self.assertIn("setinline", app.get("inline_status"))

    async def test_inline_stale_and_wrong_context(self):
        import inlineui

        rich = await self.open_here(".vps")
        key = self.inline_keys(rich)["Мои данные"]
        await self.tap(key=key, mid=77)
        self.assertIn("Обнови", self.log[-1][1]["text"])
        await self.inline_tap(key)
        self.assertEqual(self.log[-1][0], "answerCallbackQuery")
        self.assertIn("ОЗУ", self.log[-1][1]["text"])
        inlineui.clean(app.now() + 1000)
        await self.inline_tap(key)
        self.assertIn("Обнови", self.log[-1][1]["text"])

    async def test_inline_denied(self):
        app.put("inline_name", "example_bot")
        app.user.inline_query = AsyncMock(side_effect=app.Error("refused"))
        await app.event(
            NS(
                out=True,
                is_private=True,
                chat_id=45,
                sender_id=app.OWNER,
                is_reply=False,
                message=NS(id=3, raw_text=".menu", via_bot_id=None, fwd_from=None),
            )
        )
        await self.idle()
        self.assertEqual(app.user.send_message.await_args.args[0], 45)
        self.assertNotIn("sendRichMessage", [x[0] for x in self.log])

    async def test_vps_prompt_and_backup(self):
        import hostops

        await app.command("vps")
        self.assertIn("ОЗУ", self.html)
        reply = json.dumps({"action": "backup", "text": "Тест"})
        with patch.object(
            app, "generate", AsyncMock(return_value=(reply, "Kaminet"))
        ) as gen:
            await app.command("vps сохрани копию данных")
            self.assertEqual(gen.await_args.kwargs["history"], [])
            self.assertEqual(
                set(json.loads(gen.await_args.args[0])), {"metrics", "question"}
            )
        key = self.keys["Подтвердить"]
        action = app.callbacks[key][1]
        with self.assertRaises(app.Error):
            await app.command(action)
        await self.tap(key=key, who=12)
        self.assertFalse(list(Path(".").glob("backup-*.db")))
        await self.tap(key=key)
        self.assertEqual(len(list(Path(".").glob("backup-*.db"))), 1)
        await self.tap(key=key)
        self.assertEqual(len(list(Path(".").glob("backup-*.db"))), 1)
        self.assertNotIn(action.split()[1], hostops.plans)

    async def test_vps_expiry_and_restart(self):
        import hostops

        with patch.object(hostops, "restart_requested", A.Event()) as flag:
            await app.command("vps restart")
            hostops.cleanup(app.now() + 95)
            await self.tap("Подтвердить")
            self.assertFalse(flag.is_set())
            await app.command("vps restart")
            await self.tap("Подтвердить")
            self.assertTrue(flag.is_set())

    async def test_vps_report_only(self):
        import hostops

        with patch.object(
            app,
            "generate",
            AsyncMock(return_value=('{"action":"other","text":"done"}', "demo")),
        ) as gen:
            await app.command("ask проверь нагрузку на моём VPS")
            self.assertEqual(gen.await_count, 1)
            self.assertNotIn("Подтвердить", self.keys)
            self.assertNotIn("done", self.html)
            self.assertNotIn("history", gen.await_args.args[0])
            self.assertFalse(hostops.restart_requested.is_set())

    async def test_kaminet_setup(self):
        import kaminet

        catalog = {"data": [{"id": "test-image"}, {"id": "sample-mini"}]}
        reply = {"choices": [{"message": {"content": "OK"}}]}
        with (
            patch.object(app, "http", AsyncMock(side_effect=[catalog, reply])) as http,
            patch("builtins.print"),
        ):
            self.assertTrue(await kaminet.connect(app, "sample_fixture"))
        calls = http.await_args_list
        self.assertEqual(calls[0].args[0], kaminet.ROOT + "/models")
        self.assertEqual(calls[1].args[0], kaminet.ROOT + "/chat/completions")
        self.assertEqual(calls[1].args[1]["model"], "sample-mini")
        self.assertEqual(
            calls[1].args[1]["messages"], [{"role": "user", "content": "Reply only OK"}]
        )
        self.assertEqual(app.get("rolechat"), ["local", "test-model"])
        ps = app.providers()
        self.assertNotIn("sample_fixture", str(ps))
        k = next(k for k in ps if k != "local")
        self.assertEqual(ps[k]["caps"], {"sample-mini": ["chat"]})
        self.assertEqual(Path("keys.json").stat().st_mode & 0o777, 0o600)
        self.assertEqual(app.get("calls" + app.stamp(app.now())[:10]), 1)

    async def test_kaminet_error(self):
        import kaminet

        catalog = {"data": [{"id": "sample-chat"}]}
        with (
            patch.object(app, "http", AsyncMock(side_effect=app.Remote(401))),
            self.assertRaises(app.Remote),
        ):
            await kaminet.connect(app, "sample_fixture")
        self.assertFalse(Path("keys.json").exists())
        with (
            patch.object(
                app, "http", AsyncMock(side_effect=[catalog, app.Remote(429)])
            ) as http,
            patch("builtins.print"),
        ):
            self.assertFalse(await kaminet.connect(app, "sample_fixture"))
            self.assertEqual(http.await_count, 2)
        self.assertEqual(
            next(v["caps"] for k, v in app.providers().items() if k != "local"), {}
        )

    async def test_real_telethon_inline_requests(self):
        from telethon import TelegramClient
        from telethon.tl import functions, types
        from telethon.tl.alltlobjects import LAYER
        from telethon.tl.custom.inlineresult import InlineResult

        import inlineui

        self.assertGreaterEqual(LAYER, 233)
        owner = app.OWNER
        seen = []
        case = self

        class LocalClient:
            inline_query = TelegramClient.inline_query

            async def get_input_entity(self, value):
                if value == "@test_bot":
                    return types.InputPeerUser(123, 1)
                if value == owner:
                    return types.InputPeerSelf()
                return types.InputPeerChat(44)

            def _get_response_message(self, req, res, entity):
                return NS(id=112)

            async def __call__(self, r):
                seen.append(r)
                if isinstance(r, functions.messages.GetInlineBotResultsRequest):
                    await app.update(
                        {
                            "inline_query": {
                                "id": "abc",
                                "query": r.query,
                                "from": {"id": owner},
                            }
                        }
                    )
                    article = case.log[-1][1]["results"][0]
                    case.assertIn(
                        "tg-button",
                        article["input_message_content"]["rich_message"]["html"],
                    )
                    result = types.BotInlineResult(
                        article["id"],
                        "article",
                        types.BotInlineMessageRichMessage(
                            types.RichMessage([], [], [])
                        ),
                    )
                    return types.messages.BotResults(72, [result], 0, [])
                case.assertIsInstance(r, functions.messages.SendInlineBotResultRequest)
                case.assertTrue(bytes(r))
                return []

        app.user = LocalClient()
        app.put("inline_name", "test_bot")
        await app.mark_ready()
        self.assertTrue(app.load("ready.json")["inline"])
        self.assertEqual(len(seen), 1)
        await inlineui.send(app, -44, 27, "menu")
        self.assertEqual(len(seen), 3)
        self.assertTrue(seen[-1].silent)
        self.assertEqual(seen[-1].peer.chat_id, 44)
        self.assertEqual(seen[-1].reply_to.reply_to_msg_id, 27)
        self.assertTrue(InlineResult.click)

    async def test_full_inline_navigation(self):
        rich = await self.open_here(chat=app.OWNER)
        for label in [
            "Настройки",
            "Провайдеры",
            "Добавить",
            "Главная",
            "ИИ и модели",
            "Параметры",
            "Цены",
            "‹ Назад",
            "Главная",
            "Настройки",
            "VPS",
            "Обслуживание",
            "Копия базы",
            "Отмена",
            "Главная",
            "Инструменты",
            "Команды",
            "Задачи",
            ".todo",
        ]:
            keys = self.inline_keys(rich)
            self.assertIn(label, keys)
            await self.inline_tap(keys[label])
            method, body = self.log[-1]
            self.assertEqual(method, "editMessageText")
            self.assertEqual(body["inline_message_id"], "opaque-id")
            self.assertNotIn("chat_id", body)
            rich = body["rich_message"]
        self.assertNotIn("sendRichMessage", [x[0] for x in self.log])
        self.assertFalse(
            any(m == "answerCallbackQuery" and d.get("text") for m, d in self.log)
        )

    async def test_ordinary_ack_is_silent(self):
        await app.command("menu")
        self.assertNotIn("<p>", self.html)
        await self.tap("ИИ и модели")
        body = next(x for method, x in self.log if method == "answerCallbackQuery")
        self.assertNotIn("text", body)

    async def test_inline_redaction(self):
        await app.command("note hidden_value_789")
        self.log.clear()
        rich = await self.open_here(".notes")
        self.assertNotIn("hidden_value_789", rich["html"])
        key = self.inline_keys(rich)["Мои данные"]
        await self.inline_tap(key)
        self.assertIn("hidden_value_789", self.log[-1][1]["text"])
        self.assertTrue(self.log[-1][1]["show_alert"])

    def seal_example(self, rid, priv, value):
        import base64

        from Crypto.Cipher import AES, PKCS1_OAEP
        from Crypto.Hash import SHA256

        aes = os.urandom(32)
        iv = os.urandom(12)
        cipher, tag = AES.new(aes, AES.MODE_GCM, nonce=iv).encrypt_and_digest(
            value.encode()
        )
        wrapped = PKCS1_OAEP.new(priv.public_key(), hashAlgo=SHA256).encrypt(aes)
        return (
            "IH1."
            + rid
            + "."
            + ".".join(
                base64.b64encode(x).decode() for x in (wrapped, iv, cipher + tag)
            )
        )

    async def test_encrypted_setup_from_chat(self):
        import manager

        manager.forms.clear()
        rich = await self.open_here(".providers", chat=app.OWNER)
        await self.inline_tap(self.inline_keys(rich)["Добавить"])
        await self.inline_tap(self.keys["Kaminet"])
        self.assertIn("безопасный ввод", self.html)
        rid = next(iter(manager.forms))
        _, priv, p, _, _, _, _ = manager.forms[rid]
        value = "example_local_key_987"
        encrypted = self.seal_example(rid, priv, value)
        msg = {
            "text": encrypted,
            "from": {"id": app.OWNER},
            "chat": self.ch,
            "message_id": 661,
        }
        await app.update({"message": {**msg, "from": {"id": 7}}})
        self.assertIn(rid, manager.forms)

        async def route(url, *args, **kw):
            if url.endswith("/models"):
                self.assertEqual(kw["key"], value)
                return {"data": [{"id": "sample-chat"}]}
            return await self.transport(url, *args, **kw)

        with (
            patch.object(app, "http", side_effect=route),
            patch.object(app, "generate", AsyncMock()) as gen,
        ):
            await app.update({"message": msg})
            await self.idle()
            self.assertIn("ключ сохранён", self.html)
            self.assertEqual(self.log[-1][1]["inline_message_id"], "opaque-id")
            self.assertNotIn("sendRichMessage", [m for m, _ in self.log])
            self.assertNotIn(rid, manager.forms)
            self.assertNotIn(value, str(self.log))
            self.assertNotIn(value, str(app.providers()))
            self.assertEqual(app.load("keys.json")[p], value)
            await app.update({"message": {**msg, "message_id": 662}})
            await self.idle()
            gen.assert_not_awaited()
        self.assertEqual(app.providers()[p]["caps"], {})
        self.assertNotIn(value, Path("data.db").read_bytes().decode("latin-1"))

    async def test_key_expiry_and_failure(self):
        import manager

        manager.forms.clear()
        app.save("keys.json", {"local": "old_fixture"})
        await app.command("connect local")
        rid = next(iter(manager.forms))
        good = self.seal_example(rid, manager.forms[rid][1], "new_fixture_456")

        async def bad(url, *args, **kw):
            if url.endswith("/models"):
                raise app.Remote(401)
            return await self.transport(url, *args, **kw)

        with patch.object(app, "http", side_effect=bad):
            await manager.receive(app, good, 111)
        self.assertEqual(app.load("keys.json")["local"], "old_fixture")
        self.assertIn("401", self.html)
        await app.command("connect local")
        manager.clean(app.now() + 610)
        self.assertFalse(manager.forms)

    async def test_model_controls(self):
        import monitor

        ps = app.providers()
        ps["local"]["caps"] = {}
        app.put("providers", ps)
        slug = monitor.ident("test-model")
        await app.command("modelinfo local " + slug)
        await self.tap("Возможности")
        await self.tap("Фото")
        self.assertIn("chat", app.providers()["local"]["caps"]["test-model"])
        await self.tap("✓ Диалог")
        self.assertEqual(app.providers()["local"]["caps"], {})
        await self.tap("Готово")
        with patch.object(
            app,
            "api",
            AsyncMock(return_value={"choices": [{"message": {"content": "OK"}}]}),
        ) as api:
            await self.tap("Проверить чат")
            api.assert_not_awaited()
            await self.tap("Один запрос")
            self.assertEqual(api.await_count, 1)
        self.assertEqual(app.providers()["local"]["caps"]["test-model"], ["chat"])
        self.assertIn("Выбрать · Диалог", self.keys)

    async def test_inline_continued_private_input(self):
        rich = await self.open_here(".params")
        key = self.inline_keys(rich)["Контекст"]
        await self.inline_tap(key)
        await self.inline_tap(self.keys["Своё значение"])
        await app.update(
            {
                "message": {
                    "message_id": 12,
                    "from": {"id": app.OWNER},
                    "chat": self.ch,
                    "text": ".> 14",
                }
            }
        )
        await self.idle()
        self.assertEqual(app.get("context"), 14)
        self.assertEqual(self.log[-1][1]["inline_message_id"], "opaque-id")

    async def test_rolling_catalog_update(self):
        import monitor

        entries = [
            {
                "name": "Sample" + str(n),
                "base_url": "https://example.org/v1",
                "key": "demo_value",
                "protocol": "openai-bearer",
                "models": {"m": ["chat"]},
            }
            for n in range(25)
        ]
        monitor.batch(app, entries)
        with (
            patch.object(
                app, "api", AsyncMock(return_value={"data": [{"id": "new-model"}]})
            ),
            patch.object(app, "put", wraps=app.put) as store,
        ):
            await app.refresh("")
            self.assertEqual(
                len([c for c in store.call_args_list if c.args[0] == "providers"]), 3
            )
            self.assertTrue(
                all(v["models"] == ["new-model"] for v in app.providers().values())
            )

    async def test_group_every_main_route(self):
        rich = await self.open_here(chat=-123)
        for label, _ in app.ui.HOME:
            keys = self.inline_keys(rich)
            await self.inline_tap(keys[label])
            method, body = self.log[-1]
            self.assertEqual(method, "editMessageText", label)
            self.assertEqual(body["inline_message_id"], "opaque-id")
            self.assertIn("Главная", self.keys)
            self.assertEqual("test-model" in self.html, label == "ИИ и модели")
            self.assertNotIn(
                "Выбери личный чат",
                app.inlineui.buttons[self.keys["Главная"]][0].detail,
            )
            await self.inline_tap(self.keys["Главная"])
            rich = self.log[-1][1]["rich_message"]
        self.assertNotIn("sendRichMessage", [m for m, _ in self.log])

    async def test_private_callback_never_binds_inline(self):
        await app.command("menu")
        key = self.keys["ИИ и модели"]
        await self.inline_tap(key)
        self.assertIn("Обнови", self.log[-1][1]["text"])
        self.assertIn(key, app.callbacks)
        await self.tap(key=key)
        self.assertIn("Модель", self.html)

    async def test_freshness_declined_when_no_inline_result(self):
        import inlineui

        app.put("inline_name", "test_bot")
        app.user.inline_query = AsyncMock(return_value=[])
        with patch.object(A, "sleep", AsyncMock()), patch("builtins.print"):
            await app.mark_ready()
        self.assertEqual(app.user.inline_query.await_count, 2)
        self.assertFalse(Path("ready.json").exists())
        self.assertFalse(inlineui.pending)

    async def test_custom_key_clear(self):
        app.save("keys.json", {"local": "fixture"})
        await app.command("provider Тест")
        await self.tap("Удалить ключ")
        self.assertIn("local", app.load("keys.json"))
        await self.tap("Подтвердить")
        self.assertNotIn("local", app.load("keys.json"))
        self.assertFalse(app.providers()["local"]["enabled"])
        self.assertTrue(app.providers()["local"]["caps"])

    async def outgoing(
        self,
        text,
        chat=-700,
        num=44,
        sender=None,
        reply=None,
        topic=0,
        quoted=None,
        file=None,
    ):
        msg = NS(
            id=num,
            raw_text=text,
            via_bot_id=None,
            fwd_from=None,
            file=file,
            reply_to_msg_id=reply,
            reply_to=NS(forum_topic=bool(topic), reply_to_top_id=topic),
            download_media=AsyncMock(return_value=b"demo"),
        )
        await app.event(
            NS(
                out=True,
                is_private=chat > 0,
                chat_id=chat,
                sender_id=sender or app.OWNER,
                message=msg,
                is_reply=bool(reply),
                get_reply_message=AsyncMock(return_value=quoted),
            )
        )
        await self.idle()

    async def test_source_answer(self):
        app.put("history:-700:Основной", [{"role": "user", "content": "SECRET"}])
        with patch.object(
            app, "generate", AsyncMock(return_value=("Прямой ответ", "HiddenProvider"))
        ) as g:
            await self.outgoing(".ask вопрос", topic=92)
            app.user.send_message.assert_awaited_once_with(
                -700,
                "Прямой ответ",
                reply_to=44,
                parse_mode=None,
                link_preview=False,
                silent=True,
            )
            self.assertEqual(g.await_args.args[2], [])
            self.assertEqual(
                app.get("public:-700:92:Основной")[-1]["content"], "Прямой ответ"
            )
            self.assertFalse(self.log)
            await self.outgoing(".ask другой вопрос", num=46, topic=93)
            self.assertEqual(g.await_args.args[2], [])
            await self.outgoing(".ask и ещё", num=47, topic=92)
            self.assertEqual(len(g.await_args.args[2]), 2)
            await self.outgoing(".ask ещё", chat=-701, num=48, topic=92)
            self.assertEqual(g.await_args.args[2], [])
            await self.outgoing(".ask другой", chat=app.OWNER, num=49)
            self.assertEqual(app.user.send_message.await_args.args[0], app.OWNER)
            self.assertFalse(self.log)

    async def test_direct_isolated_concurrent(self):
        async def generate(prompt, *rest):
            await A.sleep(0.02 if prompt == "раз" else 0)
            return "от " + prompt, "скрытая модель"

        with patch.object(app, "generate", generate):
            await A.gather(
                self.outgoing(".ask раз", -88, 120), self.outgoing(".ask два", -99, 121)
            )
        self.assertCountEqual(
            [
                (call.args[0], call.args[1], call.kwargs["reply_to"])
                for call in app.user.send_message.await_args_list
            ],
            [(-88, "от раз", 120), (-99, "от два", 121)],
        )
        self.assertIsNone(app.replyhub.route.get())
        await app.say("личное")
        self.assertEqual(self.log[-1][1]["chat_id"], app.OWNER)

    async def test_group_foreign_and_sensitive(self):
        with patch.object(app, "generate", AsyncMock()) as gen:
            await self.outgoing(".ask чужая команда", sender=5)
            await self.outgoing(".ask чужая команда", chat=46, sender=7)
            gen.assert_not_awaited()
            app.user.send_message.assert_not_awaited()
            await self.outgoing(
                ".ask вопрос",
                num=51,
                reply=21,
                quoted=NS(raw_text="api_key=" + "fake" * 8, file=None),
            )
            gen.assert_not_awaited()
            self.assertNotIn("fake", str(app.user.send_message.await_args))
            self.assertEqual(app.user.send_message.await_args.args[0], -700)
            self.assertFalse(self.log)

    async def test_reply_quote_editor_and_error(self):
        with patch.object(
            app,
            "generate",
            AsyncMock(side_effect=[("перевод", "скрыто"), app.Remote(429, "hidden")]),
        ) as g:
            await self.outgoing(
                ".tr ru", reply=44, num=45, quoted=NS(raw_text="hello", file=None)
            )
            self.assertIn("hello", g.await_args.args[0])
            self.assertEqual(app.user.send_message.await_args.args[1], "перевод")
            await self.outgoing(".ask вопрос", num=47)
            self.assertIn("429", app.user.send_message.await_args.args[1])
            self.assertNotIn("hidden", app.user.send_message.await_args.args[1])
            self.assertFalse(self.log)

    async def test_reply_no_loop_split(self):
        with (
            patch.object(
                app,
                "generate",
                AsyncMock(return_value=(".menu " + "🧊" * 6200, "private")),
            ),
            patch.object(app.replyhub.asyncio, "sleep", AsyncMock()),
        ):
            await self.outgoing(".ask вопрос")
        calls = app.user.send_message.await_args_list
        self.assertGreater(len(calls), 2)
        for call in calls:
            self.assertLessEqual(len(call.args[1].encode("utf-16-le")), 8192)
            self.assertFalse(call.args[1].startswith("."))
            self.assertEqual(call.kwargs["reply_to"], 44)
            self.assertIsNone(call.kwargs["parse_mode"])
        self.assertEqual("".join(c.args[1] for c in calls).count("🧊"), 6200)
        self.assertFalse(self.log)

    async def test_group_delivery_failure_no_dm(self):
        app.user.send_message.side_effect = OSError("offline")
        with patch.object(app, "generate", AsyncMock(return_value=("ответ", "hidden"))):
            await self.outgoing(".ask проверь")
        self.assertFalse(self.log)

    async def test_group_file_only_explicit(self):
        app.user.send_file = AsyncMock(return_value=NS(id=55))
        app.put("history:-700:Основной", [{"role": "assistant", "content": "скрыто"}])
        with patch.object(
            app, "generate", AsyncMock(return_value=("документ", "скрыто"))
        ) as g:
            await self.outgoing(".file txt отчёт")
            self.assertEqual(g.await_args.args[2], [])
            call = app.user.send_file.await_args
            self.assertEqual(call.args[0], -700)
            self.assertEqual(call.args[1].getvalue().decode(), "документ")
            self.assertEqual(call.kwargs["reply_to"], 44)
            self.assertFalse(self.log)
            await self.outgoing(".export", num=45)
            self.assertEqual(app.user.send_file.await_count, 1)
            self.assertIn("document", self.log[-1][1])
            self.assertEqual(self.log[-1][1]["chat_id"], str(app.OWNER))

    async def test_ask_form_by_reply(self):
        rich = await self.open_here(".ask", chat=-700)
        key = self.inline_keys(rich)["Задать вопрос"]
        sess = app.inlineui.buttons[key][0]
        self.assertEqual(sess.posted_id, 201)
        await self.inline_tap(key)
        self.assertIn("весь чат", self.log[-1][1]["text"])
        with patch.object(
            app, "generate", AsyncMock(return_value=("ответ", "скрыто"))
        ) as g:
            await self.outgoing("не этот текст", num=220, reply=77)
            await self.outgoing("моя фраза", num=221, reply=201)
            g.assert_awaited_once()
            self.assertEqual(g.await_args.args[0], "моя фраза")
            app.user.send_message.assert_awaited_once()
            self.assertEqual(app.user.send_message.await_args.kwargs["reply_to"], 221)
            await self.outgoing("без формы", num=222, reply=201)
            g.assert_awaited_once()

    async def test_ask_private_input_and_switch(self):
        rich = await self.open_here(".ask", chat=-700)
        await self.inline_tap(self.inline_keys(rich)["Задать вопрос"])
        with patch.object(
            app, "generate", AsyncMock(return_value=("закрытый ответ", "private"))
        ):
            await app.update(
                {
                    "message": {
                        "text": ".> приватный ввод",
                        "from": {"id": app.OWNER},
                        "chat": self.ch,
                        "message_id": 32,
                    }
                }
            )
            await self.idle()
            app.user.send_message.assert_not_awaited()
            self.assertNotIn("закрытый ответ", self.html)
            self.assertIsNone(app.get("public:-700:0:Основной"))
            rich = await self.open_here(".settings", chat=-700, message=102)
            await self.inline_tap(self.inline_keys(rich)["Ответы в чате"])
            await self.inline_tap(self.keys["В личку бота"])
            self.assertTrue(app.get("reply_private:-700"))
            await self.outgoing(".ask снова", num=52)
            app.user.send_message.assert_not_awaited()
            self.assertIn("закрытый ответ", self.html)
            await self.outgoing(".ask снова", -701, num=53)
            self.assertEqual(app.user.send_message.await_args.args[0], -701)

    async def test_group_reset_and_repeat(self):
        with patch.object(
            app, "generate", AsyncMock(return_value=("ответ", "скрыто"))
        ) as gen:
            await self.outgoing(".ask пример")
            rich = await self.open_here(".ask", chat=-700)
            await self.inline_tap(self.inline_keys(rich)["Повторить"])
            self.assertEqual(gen.await_count, 2)
            self.assertEqual(gen.await_args.args[0], "пример")
            await self.inline_tap(self.keys["Очистить контекст"])
            await self.inline_tap(self.keys["Подтвердить"])
            self.assertEqual(app.get("public:-700:0:Основной"), [])
            await self.outgoing(".repeat", num=45)
            self.assertEqual(gen.await_count, 2)

    async def test_manual_launch_every_action(self):
        for cmd in app.desk.CAT:
            await app.command("manual " + cmd)
            self.assertIn("Запустить", self.keys, cmd)
            self.assertNotIn("вручную", self.html)
            self.assertTrue(app.callbacks[self.keys["Запустить"]][1].strip())
        await app.command("manual model")
        await self.tap("Запустить")
        self.assertIn("Диалог", self.keys)

    async def test_modules_lifecycle(self):
        await app.command("menu")
        await self.tap("Инструменты")
        await self.tap("Модули")
        await self.tap("Библиотека")
        await self.tap("Чистый список")
        key = self.keys["Установить"]
        await self.tap(key=key, who=7)
        self.assertFalse(app.modules.installed(app))
        await self.tap(key=key)
        self.assertIn("x_lines", app.modules.installed(app))
        await self.tap("Экспорт JSON")
        doc = next(d["document"] for _, d in self.log if "document" in d)
        self.assertEqual(app.modules.decode(app, doc), app.modules.DEMOS[0])
        await self.outgoing(".x_lines в\n б\n в")
        self.assertEqual(app.user.send_message.await_args.args[1], "• б\n• в")
        await self.tap("Отключить")
        with self.assertRaises(app.Error):
            await app.command("x_lines в")
        await self.tap("Включить")
        await self.tap("Удалить")
        self.assertTrue(app.modules.installed(app))
        await self.tap("Удалить")
        self.assertFalse(app.modules.installed(app))

    async def test_module_builder(self):
        await app.command("modules")
        await self.tap("Создать")
        await self.tap("Задать имя")
        await app.update(
            {
                "message": {
                    "text": "demo Образец",
                    "from": {"id": app.OWNER},
                    "chat": self.ch,
                    "message_id": 91,
                }
            }
        )
        await self.idle()
        await self.tap("Убрать пробелы")
        await self.tap("Прописные")
        await self.tap("Отменить шаг")
        await self.tap("Строчные")
        await self.tap("К установке")
        self.assertFalse(app.modules.installed(app))
        await self.tap("Установить")
        self.assertIn("Запустить", self.keys)
        await app.command("x_demo ПРИВЕТ    МИР ")
        self.assertEqual(self.log[-1][1]["text"], "привет мир")

    async def test_module_upload(self):
        blob = json.dumps(app.modules.DEMOS[1]).encode()
        rich = await self.open_here(".modules", chat=app.OWNER)
        await self.inline_tap(self.inline_keys(rich)["Файл .py или JSON"])
        msg = {
            "document": {
                "file_name": "links.json",
                "file_size": len(blob),
                "file_id": "fixture",
            },
            "from": {"id": app.OWNER},
            "chat": self.ch,
            "message_id": 3,
        }
        with patch.object(
            app, "media", AsyncMock(return_value=("", blob, "application/json"))
        ):
            await app.update({"message": msg})
            await self.idle()
        self.assertIn("Установить", self.keys)
        self.assertFalse(app.modules.installed(app))
        await self.inline_tap(self.keys["Установить"])
        self.assertIn("x_links", app.modules.installed(app))
        await app.command("x_links https://example.org/a?utm_source=x&search=test#frag")
        self.assertEqual(
            self.log[-1][1]["text"], "https://example.org/a?search=test#frag"
        )

    async def test_module_reject(self):
        m = app.modules
        for changes in (
            {"steps": ["shell"]},
            {"steps": ["ai", "trim"]},
            {"steps": ["trim"] * 7},
            {"id": "ask"},
            {"id": "x_/tmp"},
            {"file": "x"},
            {"version": True},
            {"steps": ["ai"]},
            {"name": "x\u202e"},
        ):
            with self.assertRaises(app.Error):
                m.validate(app, {**m.DEMOS[1], **changes})
        for blob in (b"{}", b'{"id":"a","id":"b"}', b"0" * 18000, b"\xff", b"[" * 2000):
            with self.assertRaises(app.Error):
                m.decode(app, blob)
        with self.assertRaises(app.Error):
            await app.command("modupload", obj=NS(file=NS(name="evil.py", size=5)))
        self.assertFalse(m.installed(app))

    async def test_module_draft_stale(self):
        m = app.modules
        await app.command("moddemo 0")
        token = next(iter(app.callbacks[self.keys["Установить"]][1].split()[1:]))
        m.clean(app.now() + 800)
        await self.tap("Установить")
        self.assertFalse(m.installed(app))
        self.assertNotIn(token, m.drafts)

    async def test_module_ai_has_no_history(self):
        m = app.modules
        app.put("history:-700:Основной", [{"role": "user", "content": "hidden"}])
        with patch.object(
            app, "generate", AsyncMock(return_value=("итог", "скрыто"))
        ) as g:
            await m.execute(app, m.DEMOS[-1], -700, "вход")
            self.assertEqual(g.await_args.args[2], [])
            self.assertNotIn("hidden", str(g.await_args))
            await m.execute(app, m.DEMOS[0], -700, "вход")
            g.assert_awaited_once()

    async def test_catalog_real_list_and_diff(self):
        app.sql(
            "insert into probes(provider,model,enabled) values('local','test-model',1)"
        )
        with patch.object(
            app,
            "api",
            AsyncMock(
                return_value={
                    "data": [{"id": "alpha"}, {"id": "alpha"}, {"id": "beta"}]
                }
            ),
        ):
            await app.refresh("")
        self.assertEqual(
            app.monitor.available(app.providers()["local"]), ["alpha", "beta"]
        )
        self.assertEqual(app.sql("select count(*) from probes").fetchone()[0], 0)
        await app.command("modelsview local")
        self.assertNotIn("test-model", self.html)
        await self.tap("Изменения")
        self.assertIn("+ alpha", self.html)
        self.assertIn("− test-model", self.html)
        await self.tap("Модели")
        await self.tap("Вне каталога")
        self.assertIn("test-model", self.html)
        self.assertIn("test-model", app.providers()["local"]["caps"])
        with patch.object(app, "api", AsyncMock(side_effect=app.Remote(429))):
            await app.refresh("")
        self.assertEqual(app.providers()["local"]["models"], ["alpha", "beta"])
        self.assertIn("429", app.providers()["local"]["error"])

    async def test_catalog_coalescing(self):
        async def respond(*args):
            await A.sleep(0.01)
            return {"data": [{"id": "ok"}]}

        with patch.object(app, "api", AsyncMock(side_effect=respond)) as api:
            await A.gather(app.refresh(""), app.refresh(""), app.refresh("Тест"))
            self.assertEqual(api.await_count, 1)
        self.assertFalse(app.monitor.syncing)

    async def test_catalog_live_view(self):
        rich = await self.open_here(".providers", chat=app.OWNER)
        await self.inline_tap(next(iter(self.inline_keys(rich).values())))
        await self.inline_tap(self.keys["Модели"])
        key = self.keys["Обновить"]
        sess = app.inlineui.buttons[key][0]
        until = sess.until
        with patch.object(
            app, "api", AsyncMock(return_value={"data": [{"id": "fresh"}]})
        ):
            await app.refresh("")
            await app.monitor.redraw(app)
        self.assertEqual(sess.until, until)
        self.assertNotIn(key, app.inlineui.buttons)
        self.assertIn("fresh", self.html)
        self.assertNotIn("test-model", self.html)
        self.assertEqual(self.log[-1][1]["inline_message_id"], "opaque-id")
        await self.inline_tap(self.keys["Главная"])
        count = len(self.log)
        await app.monitor.redraw(app)
        self.assertEqual(count, len(self.log))

    async def test_catalog_actual_cadence(self):
        with (
            patch.object(app, "refresh", AsyncMock()) as rf,
            patch.object(
                app.monitor.asyncio, "sleep", AsyncMock(side_effect=A.CancelledError())
            ) as sleep,
        ):
            with self.assertRaises(A.CancelledError):
                await app.monitor.run(app)
            rf.assert_awaited_once_with("")
            self.assertLessEqual(sleep.await_args.args[0], 600)
            self.assertGreater(sleep.await_args.args[0], 595)

    async def test_preset_buttons(self):
        rich = await self.open_here(".params", chat=-700)
        await self.inline_tap(self.inline_keys(rich)["Контекст"])
        await self.inline_tap(self.keys["10"])
        self.assertEqual(app.get("context"), 10)
        self.assertIn("Температура", self.keys)
        await self.inline_tap(self.keys["Температура"])
        await self.inline_tap(self.keys["0.2"])
        self.assertEqual(app.get("temperature"), 0.2)
        self.assertNotIn("0.2", self.html)
        self.assertNotIn("sendRichMessage", [k for k, d in self.log])

    async def test_inline_ask_continuation_after_input(self):
        rich = await self.open_here(".ask", chat=-700)
        keys = self.inline_keys(rich)
        await self.inline_tap(keys["Задать вопрос"])
        with patch.object(
            app, "generate", AsyncMock(return_value=("прямой ответ", "private"))
        ) as gen:
            await self.outgoing(".> вопрос", num=1003)
            await self.inline_tap(keys["Продолжить"])
            self.assertEqual(gen.await_count, 2)
            self.assertEqual(gen.await_args.args[0], "Продолжай")
            self.assertEqual(app.user.send_message.await_count, 2)
            self.assertNotIn("sendRichMessage", [k for k, d in self.log])

    async def test_persistence_module_and_settings(self):
        await app.command("moddemo 2")
        await self.tap("Установить")
        app.put("reply_private:-700", True)
        app.db.close()
        app.init()
        self.assertTrue(app.get("reply_private:-700"))
        self.assertEqual(
            app.modules.installed(app)["x_topics"]["spec"], app.modules.DEMOS[2]
        )

    async def test_provider_private_redraw_failure(self):
        await app.command("providers")
        self.fail_methods.add("editMessageText")
        self.log.clear()
        await app.monitor.redraw(app)
        self.assertEqual([x[0] for x in self.log], ["editMessageText"])
        self.assertFalse(app.monitor.views)

    async def test_provider_id_validation(self):
        data = {
            "data": [
                {"id": "a"},
                {"id": "a"},
                {"id": "b"},
                {"id": 3},
                {"id": "line\nline"},
                {"id": "a\ud800"},
                {"id": "x\u202e"},
            ]
        }
        self.assertEqual(app.monitor.catalog_ids(data), ["a", "b"])
        with patch.object(app, "api", AsyncMock(return_value={"data": []})):
            await app.refresh("")
        self.assertEqual(app.providers()["local"]["models"], ["test-model"])

    async def test_group_data_not_rendered(self):
        rich = await self.open_here(".providers", chat=-700)
        self.assertNotIn("Тест", rich["html"])
        self.assertIn("Сервис № 1", rich["html"])
        await self.inline_tap(self.inline_keys(rich)["Сервис № 1"])
        self.assertNotIn("Тест", self.html)
        await self.inline_tap(self.keys["Модели"])
        self.assertIn("test-model", self.html)
        await self.inline_tap(self.keys["Мои данные"])
        self.assertTrue(self.log[-1][1]["show_alert"])
        self.assertIn("test-model", self.log[-1][1]["text"])

    async def test_home_and_paths(self):
        await app.command("menu")
        root = ElementTree.fromstring("<root>" + self.html + "</root>")
        self.assertEqual([len(x) for x in root.findall("tg-button-row")], [2] * 3)
        self.assertEqual(len(root.findall(".//tg-button[@style='primary']")), 2)
        self.assertNotIn("Принято", self.html)
        await self.tap("Инструменты")
        await self.tap("Модули")
        self.assertIn("<code>~/modules</code>", self.html)
        self.assertNotIn("shell", self.html)

    def incoming(self, c=-45, uid=42, mid=200, text="пример", **data):
        msg = NS(
            id=mid,
            raw_text=text,
            entities=[],
            mentioned=False,
            reply_to=None,
            reply_to_msg_id=None,
            fwd_from=None,
            via_bot_id=None,
        )
        for k, v in data.items():
            setattr(msg, k, v)
        return NS(
            chat_id=c,
            sender_id=uid,
            chat=NS(title="Тестовая группа"),
            sender=NS(first_name="Иван"),
            out=False,
            is_private=c > 0,
            is_channel=c < -1000000000000,
            message=msg,
            is_reply=bool(msg.reply_to_msg_id),
            get_reply_message=AsyncMock(return_value=NS(sender_id=app.OWNER)),
        )

    async def test_real_mention_entity_and_delivery(self):
        from telethon.tl.types import MessageEntityMention, MessageEntityMentionName

        a = app.alerts
        a.username(NS(username="Example"))
        e = self.incoming(
            text="📢 @example Привет", entities=[MessageEntityMention(3, 8)]
        )
        await app.event(e)
        await app.event(e)
        self.assertTrue(a.queue.empty())
        self.assertFalse(self.log)
        await app.event(
            self.incoming(mid=40, entities=[MessageEntityMentionName(0, 2, app.OWNER)])
        )
        self.assertTrue(a.queue.empty())
        await app.event(
            self.incoming(mid=41, entities=[MessageEntityMentionName(0, 2, 400)])
        )
        self.assertTrue(a.queue.empty())

    async def test_reply_only_to_owner(self):
        a = app.alerts
        await self.outgoing("моё", chat=-45, num=95)
        event = self.incoming(mid=21, reply_to_msg_id=95, mentioned=True)
        await app.event(event)
        event.get_reply_message.assert_not_awaited()
        self.assertTrue(a.queue.empty())
        await app.event(self.incoming(mid=24, reply_to_msg_id=21))
        self.assertTrue(a.queue.empty())
        event = self.incoming(c=42, mid=51, reply_to_msg_id=50)
        await app.event(event)
        self.assertTrue(a.queue.empty())
        event.get_reply_message.assert_not_awaited()

    async def test_edit_deleted_private_mute_restart(self):
        from telethon import events, types

        a = app.alerts
        e = self.incoming(c=42, text="первый текст")
        await app.event(e)
        e.message.raw_text = "новая версия"
        await a.observe(app, e, edited=True)
        de = events.MessageDeleted.build(types.UpdateDeleteMessages([200], 1, 1))
        await a.deleted(app, de)
        await a.deleted(app, de)
        self.assertEqual(a.queue.qsize(), 1)
        kind, n = a.queue.get_nowait()
        with patch.object(a, "outside_archive", AsyncMock(return_value=True)):
            await a.deliver(app, kind, n)
        self.assertIn("новая версия", self.html)
        self.assertNotIn("первый текст", self.html)
        key = self.keys["Скрыть удаления автора"]
        app.callbacks.clear()
        app.db.close()
        app.init()
        await self.tap(key=key, who=7)
        self.assertFalse(app.get("muted:v1"))
        await self.tap(key=key)
        self.assertIn("42", app.get("muted:v1", {}))
        await app.event(self.incoming(mid=201, mentioned=True))
        self.assertTrue(a.queue.empty())
        await a.deleted(app, NS(chat_id=None, deleted_ids=[201]))
        self.assertTrue(a.queue.empty())
        await self.tap("Вернуть")
        self.assertFalse(app.get("muted:v1"))
        self.assertNotIn("новая версия", " ".join(app.db.iterdump()))

    async def test_supergroup_delete_id_not_confused(self):
        from telethon import events, types

        a = app.alerts
        await app.event(self.incoming(-1000000000123, mid=37, text="первая"))
        await app.event(self.incoming(-1000000000124, mid=37, text="вторая"))
        await app.event(self.incoming(44, uid=44, mid=37, text="личка"))
        de = events.MessageDeleted.build(
            types.UpdateDeleteChannelMessages(124, [37], 1, 1)
        )
        await a.deleted(app, de)
        self.assertEqual(a.queue.get_nowait()[1].text, "вторая")
        await a.deleted(app, NS(chat_id=None, deleted_ids=[37]))
        self.assertEqual(a.queue.get_nowait()[1].text, "личка")
        self.assertIn((-1000000000123, 37), a.cache)

    async def test_cache_protection_and_ttl(self):
        a = app.alerts
        for i, k in enumerate(
            [
                {"noforwards": True},
                {"ttl_period": 50},
                {"media": NS(ttl_seconds=6)},
                {"text": "api_key=" + "dummy" * 8},
            ]
        ):
            await app.event(self.incoming(mid=i + 12, **k))
        e = self.incoming(mid=16)
        e.chat.noforwards = True
        await app.event(e)
        self.assertFalse(a.cache)
        with patch.object(a, "MAX", 2):
            for i in [31, 32, 33]:
                await app.event(self.incoming(mid=i))
            self.assertEqual(len(a.cache), 2)
        with patch.object(app, "now", return_value=app.now() + a.TTL + 1):
            await a.deleted(app, NS(chat_id=None, deleted_ids=[32, 33]))
            self.assertFalse(a.cache)
            self.assertTrue(a.queue.empty())

    async def test_off_drops_queued(self):
        a = app.alerts
        await app.event(self.incoming())
        await a.deleted(app, NS(chat_id=None, deleted_ids=[200]))
        await app.command("notify")
        await self.tap("● Удаления")
        self.assertIn("○ Удаления", self.keys)
        count = len(self.log)
        await a.deliver(app, *a.queue.get_nowait())
        self.assertEqual(len(self.log), count)
        await app.event(self.incoming(mid=300))
        self.assertFalse(a.cache)

    async def test_bot_dot(self):
        with (
            patch.object(app.alerts, "admin_group", AsyncMock(return_value=True)),
            patch.object(app, "bot", AsyncMock(return_value={"message_id": 88})) as bot,
        ):
            await self.outgoing(".antimute once", num=15)
            await self.outgoing(".helpnever", num=17)
            await self.outgoing("другой", sender=77, num=18)
            await self.outgoing("текст", num=19)
            await self.outgoing("дальше", num=20)
            self.assertEqual(
                [x.args[0] for x in bot.await_args_list],
                ["sendMessage", "editMessageText"],
            )
            self.assertEqual(bot.await_args.kwargs["message_id"], 88)
            self.assertEqual(bot.await_args.kwargs["text"], "текст.")
            self.assertEqual(app.get("dot:-700"), "off")

    async def test_dot_echo_prevented(self):
        with (
            patch.object(app.alerts, "admin_group", AsyncMock(return_value=True)),
            patch.object(app, "bot", AsyncMock(return_value={"message_id": 88})) as bot,
        ):
            app.alerts.set_dot(app, -700, "on")
            await self.outgoing("есть.", num=11)
            await self.outgoing("есть.", num=11)
            self.assertEqual(bot.await_count, 1)
            bot.side_effect = OSError()
            with patch.object(app, "plain", AsyncMock()):
                await self.outgoing("текст", num=12)
            self.assertEqual(app.get("dot:-700"), "off")

    async def test_groupmoderation(self):
        async def api(method, **kw):
            if method == "getChatMember":
                return {"status": "member" if kw["user_id"] == 77 else "creator"}
            return True

        with patch.object(app, "bot", AsyncMock(side_effect=api)) as bot:
            await self.outgoing(".mute", reply=11, quoted=NS(sender_id=77))
            m = {
                "chat": {"type": "supergroup", "id": -700},
                "message_id": 123,
                "from": {"id": 77},
                "date": int(app.now()),
            }
            await app.update({"message": m})
            bot.assert_awaited_with("deleteMessage", chat_id=-700, message_id=123)
            bot.reset_mock()
            await app.update({"message": {**m, "chat": {"type": "group", "id": -701}}})
            await self.outgoing(".unmute 77", num=47)
            await app.update({"message": m})
            bot.assert_not_awaited()

    async def test_no_group_rights(self):
        with patch.object(app, "bot", AsyncMock(return_value={"status": "member"})):
            await self.outgoing(".mute 77")
            await self.outgoing(".antimute on", num=48)
            self.assertFalse(app.get("groupmute:-700"))
            self.assertFalse(app.get("dot:-700"))

    async def test_rich_response_same_chat(self):
        import hashlib

        img = self.image.getvalue()
        Path("banner.jpg").write_bytes(img)
        app.put(f"banner:{app.bot_id}:" + hashlib.sha256(img).hexdigest(), "original")
        await self.open_here(".menu", chat=-700)
        self.log.clear()
        with patch.object(
            app,
            "generate",
            AsyncMock(
                return_value=(
                    "**Решение**\n<tg-button>нет</tg-button>",
                    "my-private-provider / model-x · токенов 23",
                )
            ),
        ):
            await self.outgoing(".ask вопрос", num=338)
        self.inline_click.assert_awaited_once_with(
            entity=-700, reply_to=338, silent=True
        )
        body = self.inline_rich["html"]
        self.assertIn("<b>model-x</b>", body)
        self.assertNotIn("my-private-provider", body)
        self.assertIn("<b>Решение</b>", body)
        self.assertNotIn("<tg-button>", body)
        self.assertEqual(self.inline_rich["media"][0]["media"]["media"], "original")
        app.user.send_message.assert_not_awaited()
        self.assertNotIn("sendRichMessage", [k for k, d in self.log])

    async def test_ask_rich_fallback(self):
        app.put("inline_name", "example")
        app.user.inline_query = AsyncMock(return_value=[])
        app.user.send_file = AsyncMock(return_value=NS(id=32))
        Path("banner.jpg").write_bytes(self.image.getvalue())
        with (
            patch.object(app.inlineui, "cover_id", AsyncMock(return_value="photo")),
            patch.object(
                app, "generate", AsyncMock(return_value=("ответ", "Сервис / gpt-demo"))
            ),
        ):
            await self.outgoing(".ask проба", num=6)
        self.assertEqual(app.user.send_file.await_args.args[0], -700)
        self.assertEqual(
            app.user.send_file.await_args.kwargs["caption"], "gpt-demo\n\nответ"
        )
        self.assertEqual(app.user.send_file.await_args.kwargs["reply_to"], 6)
        self.assertFalse(self.log)

    async def test_proxy_real_route_no_fake_headers(self):
        app.save("keys.json", {"local": "fixture"})
        fake = AsyncMock(return_value={"choices": [{"message": {"content": "yes"}}]})

        async def run(data, forward):
            return await forward(data, "actual-cli-from-test")

        with (
            patch.object(app.bridge, "ready", return_value=True),
            patch.object(app.bridge, "run", run),
            patch.object(app, "http", fake),
        ):
            await app.generate("тест")
            self.assertEqual(fake.await_args.kwargs["agent"], "actual-cli-from-test")
            await app.api("local", "models")
            self.assertNotIn("agent", fake.await_args.kwargs)
        with patch.object(app.bridge, "ready", return_value=True):
            await app.command("codex")
            await self.tap("Напрямую")
            self.assertFalse(app.bridge.enabled(app))

    async def test_no_retry_after_proxy_error(self):
        app.save("keys.json", {"local": "fixture"})
        with (
            patch.object(app.bridge, "ready", return_value=True),
            patch.object(app.bridge, "run", AsyncMock(side_effect=RuntimeError())),
            patch.object(app, "http", AsyncMock()) as http,
        ):
            with self.assertRaises(app.Error):
                await app.generate("тест")
            http.assert_not_awaited()

    async def test_inline_flags_dot(self):
        rich = await self.open_here(".settings", chat=-700)
        await self.inline_tap(self.inline_keys(rich)["Антимут"])
        with patch.object(app.alerts, "admin_group", AsyncMock(return_value=True)):
            await self.inline_tap(self.keys["Один раз"])
        self.assertEqual(app.get("dot:-700"), "once")
        self.assertIn("✓ Один раз", self.keys)

    async def test_sse_driven_text_only(self):
        payload = app.bridge.sse('a\n"b"', "m")
        parsed = [
            json.loads(line[6:])
            for line in payload.splitlines()
            if line.startswith("data: ")
        ]
        self.assertEqual(parsed[-1]["type"], "response.completed")
        self.assertEqual(
            parsed[-1]["response"]["output"][0]["content"][0]["text"], 'a\n"b"'
        )
        self.assertTrue(all("function_call" not in p["type"] for p in parsed))

    async def test_ping_mtproto_here(self):
        from telethon.extensions import html
        from telethon.tl.functions import PingRequest
        from telethon.tl.types import Pong

        async def call(req):
            self.assertIsInstance(req, PingRequest)
            return Pong(12, req.ping_id)

        client = AsyncMock(side_effect=call)
        client.send_message = app.user.send_message
        app.put("reply_private:-700", True)
        with patch.object(app, "user", client):
            await self.outgoing(".ping", topic=3)
        sent = client.send_message.await_args
        self.assertEqual((sent.args[0], sent.kwargs["reply_to"]), (-700, 44))
        msg, entities = html.parse(sent.args[1])
        self.assertRegex(msg, r"𝙿𝚒𝚗𝚐: [0-9]+\.[0-9]{3} 𝚖𝚜")
        self.assertIn("𝚄𝚙𝚝𝚒𝚖𝚎", msg)
        self.assertEqual(len(entities), 5)
        self.assertFalse(self.log)

    async def test_ping_error_local(self):
        client = AsyncMock(side_effect=TimeoutError())
        client.send_message = app.user.send_message
        with patch.object(app, "user", client):
            await self.outgoing(".ping")
        self.assertIn("не подтвердил", client.send_message.await_args.args[1])
        self.assertFalse(self.log)

    async def test_question_plain_reply(self):
        await self.open_here(".ask", chat=-700)
        with patch.object(
            app, "generate", AsyncMock(return_value=("Ответ", "demo / demo-model"))
        ) as ask:
            await self.outgoing("не вопрос", num=112)
            ask.assert_not_awaited()
            await self.outgoing("один вопрос", num=113, reply=201)
            ask.assert_awaited_once()
        self.assertIn("Ответ", self.inline_rich["html"])
        self.assertIn("demo-model", self.inline_rich["html"])
        self.assertNotIn(-700, app.inlineui.inputs)

    async def test_turn_metrics_names(self):
        data = {"data": [{"id": "19", "name": "astra-text", "context_window": 200000}]}
        with patch.object(app, "api", AsyncMock(return_value=data)):
            await app.refresh("")
        ps = app.providers()
        ps["local"]["caps"]["19"] = ["chat"]
        app.put("providers", ps)
        app.put("rolechat", ["local", "19"])
        rich = await self.open_here(".models", chat=-700)
        self.assertIn("astra-text", rich["html"])
        self.assertNotIn("Модель 1", rich["html"])
        self.assertNotIn("example.org", rich["html"])
        result = {
            "model": "19",
            "choices": [{"message": {"content": "meow 🐱"}}],
            "usage": {"total_tokens": 16700, "completion_tokens": 9},
        }
        with patch.object(app, "api", AsyncMock(return_value=result)):
            await self.outgoing(".ask say <meow>")
            html = self.inline_rich["html"]
            ElementTree.fromstring("<root>" + html + "</root>")
            for s in (
                "astra-text",
                "[1]",
                "≈16.7k/200k",
                "AVG",
                "say &lt;meow&gt;",
                "meow 🐱",
            ):
                self.assertIn(s, html)
            self.assertNotIn("TTFT", html)
            await self.outgoing(".ask опять", num=45)
            self.assertIn("[2]", self.inline_rich["html"])

    async def test_response_sse_metrics(self):
        from turns import Turn, current, read_sse

        async def chunks():
            for chunk in [
                {"choices": [{"delta": {"role": "assistant"}}]},
                {"model": "x", "choices": [{"delta": {"content": "ку"}}]},
                {"choices": [{"delta": {"content": "ку"}, "finish_reason": "stop"}]},
                {"choices": [], "usage": {"total_tokens": 22, "completion_tokens": 2}},
            ]:
                yield b"data: " + json.dumps(chunk).encode() + b"\n"
                yield b"\n"
            yield b"data: [DONE]\n"
            yield b"\n"

        turn = Turn("привет", 1)
        token = current.set(turn)
        try:
            out = await read_sse(app, chunks())
        finally:
            current.reset(token)
        self.assertEqual(out["choices"][0]["message"]["content"], "куку")
        turn.finish(out, 0)
        self.assertIn("TTFT", turn.format("x"))
        self.assertIn("AVG", turn.format("x"))

    async def test_incomplete_sse(self):
        async def chunks():
            yield b'data: {"choices":[{"delta":{"content":"partial"}}]}\n'
            yield b"\n"

        with self.assertRaises(app.Error):
            await app.turns.read_sse(app, chunks())

    async def test_fleet_lifecycle(self):
        ps = app.providers()
        ps["local"]["models"] += ["new-chat", "embed-small", "demo-image"]
        app.put("providers", ps)
        await app.command("health")
        await self.tap("Автотесты")
        self.assertIn("288", self.html)
        await self.tap("Проверять все")
        self.assertTrue(app.get("auto8:local"))
        result = {"choices": [{"message": {"content": "OK"}}]}
        with patch.object(app, "api", AsyncMock(return_value=result)) as calls:
            await app.monitor.run_probes(app)
            self.assertEqual(calls.await_count, 2)
            await app.monitor.run_probes(app)
            self.assertEqual(calls.await_count, 2)
        with patch.object(
            app, "api", AsyncMock(return_value={"data": [{"id": "next-chat"}]})
        ):
            await app.refresh("")
        self.assertEqual(
            app.sql("SELECT model FROM probes").fetchall(), [("next-chat",)]
        )
        with patch.object(app, "api", AsyncMock(side_effect=app.Remote(429))):
            await app.monitor.run_probes(app)
        self.assertIn("429", app.monitor.status(app, "local", "next-chat")[1])
        await app.command("fleet")
        await self.tap("Выключить все")
        self.assertEqual(app.sql("SELECT * FROM probes").fetchall(), [])

    async def test_probe_budget_keeps_dialog(self):
        app.put("limit", 2)
        app.put("auto8:local", True)
        app.monitor.sync_catalog(app, "local", app.providers()["local"])
        with patch.object(
            app,
            "api",
            AsyncMock(return_value={"choices": [{"message": {"content": "OK"}}]}),
        ) as api:
            await app.monitor.run_probes(app)
            app.sql("UPDATE probes SET last=0")
            await app.monitor.run_probes(app)
            self.assertEqual(api.await_count, 1)
            await app.generate("текст")
            self.assertEqual(api.await_count, 2)

    async def test_fleet_new_credentials_invalidate_confirmation(self):
        await app.command("fleet")
        ps = app.providers()
        ps["local"]["key_version"] = "changed"
        app.put("providers", ps)
        await self.tap("Проверять все")
        self.assertFalse(app.get("auto8:local"))

    async def test_stream_preferences(self):
        await app.command("modelsview local")
        await self.tap("Автотесты")
        await self.tap("Поток · выкл.")
        with patch.object(
            app,
            "api",
            AsyncMock(return_value={"choices": [{"message": {"content": "OK"}}]}),
        ) as api:
            await self.outgoing(".ask тест")
            self.assertTrue(api.await_args.args[2].get("stream"))
            self.assertNotIn("TTFT", app.user.send_message.await_args.args[1])
            await app.monitor.test_chat(app, "local", "test-model")
            self.assertNotIn("stream", api.await_args.args[2])

    async def test_install_python(self):
        src = b'COMMAND="x_short"\nNAME="Short"\ndef transform(text):\n    return unique(trim(text)).upper()\n'
        obj = NS(
            file=NS(name="short.py", size=len(src), mime_type="text/x-python"),
            raw_text="",
            download_media=AsyncMock(return_value=src),
        )
        await app.command("modupload", obj=obj)
        self.assertIn("SHA-256", self.html)
        self.assertFalse(app.modules.installed(app))
        await self.tap("Установить")
        await app.command("x_short one   two\none two ")
        self.assertEqual(self.log[-1][1]["text"], "ONE TWO")

    async def test_python_module_unsupported(self):
        for src in (
            "import os",
            "print('hi')",
            "MODULE=dict(id='empty')",
            "MODULE={'name':'a','name':'b'}",
            "COMMAND='x_a'\nNAME='A'\ndef transform(text): return text.lower() + text",
        ):
            with self.assertRaises(app.Error):
                app.modules.python_recipe(app, src.encode())

    async def test_github_import(self):
        from unittest.mock import MagicMock

        url = "https://github.com/demo/repo/blob/main/examples/list.py"
        self.assertEqual(
            app.modules.github_raw(app, url),
            "https://raw.githubusercontent.com/demo/repo/main/examples/list.py",
        )
        for bad in (
            "http://github.com/a/b/blob/main/file.py",
            "https://example.org/a/b/file.py",
            url + "?token=hidden",
            url.replace("main", ".."),
            url + ".zip",
        ):
            with self.assertRaises(app.Error):
                app.modules.github_raw(app, bad)

        async def blocks(size):
            yield ("MODULE=" + repr(app.modules.DEMOS[0])).encode()

        web = MagicMock()
        web.get.return_value.__aenter__.return_value = NS(
            status=200, content=NS(iter_chunked=blocks)
        )
        with patch.object(app, "web", web, create=True):
            await app.command("modlink " + url)
        self.assertFalse(web.get.call_args.kwargs["allow_redirects"])
        await self.tap("Установить")
        self.assertIn("x_lines", app.modules.installed(app))

    async def test_host_allowlist(self):
        await app.command("ask vps проверь базу")
        self.assertIn("Проверка пройдена", self.html)
        await app.command("ask vps сожми журнал")
        self.assertIn("Подтвердить", self.keys)
        await self.tap("Подтвердить")
        self.assertIn("Журнал обработан", self.html)
        with patch.object(
            app,
            "generate",
            AsyncMock(return_value=('{"action":"unsupported","text":"done"}', "demo")),
        ):
            await app.command("ask vps измени что-то")
        self.assertNotIn("done", self.html)
        self.assertNotIn("Подтвердить", self.keys)

    async def test_cancel_group_turn(self):
        await self.open_here(".menu", chat=-700)
        app.user.delete_messages = AsyncMock()

        async def long(*args):
            await A.sleep(20)

        dst = app.replyhub.Destination(-700, 900)
        token = app.replyhub.route.set(dst)
        try:
            with patch.object(app, "generate", long):
                await app.dispatch("ask долго", -700)
                async with A.timeout(6):
                    while "Отменить ход" not in self.inline_rich["html"]:
                        await A.sleep(0.05)
                    key = self.inline_keys(self.inline_rich)["Отменить ход"]
                    await app.inlineui.callback(
                        app,
                        {
                            "data": key,
                            "id": "CB",
                            "from": {"id": app.OWNER},
                            "inline_message_id": "M",
                            "chat_instance": "test",
                        },
                    )
                    await self.idle()
        finally:
            app.replyhub.route.reset(token)
        self.assertNotIn(key, app.inlineui.buttons)
        self.assertFalse(app.get("public:-700:0:Основной"))
        app.user.delete_messages.assert_awaited_once_with(-700, [201])

    async def test_private_card_usage(self):
        result = {
            "model": "demo-model",
            "choices": [{"message": {"content": "**ответ**"}}],
            "usage": {"total_tokens": 18},
        }
        with patch.object(app, "api", AsyncMock(return_value=result)):
            await app.command("ask <test>")
        self.assertIn("<b>demo-model</b>", self.html)
        self.assertIn("<b>ответ</b>", self.html)
        self.assertIn("&lt;test&gt;", self.html)
        self.assertIn("Сохранить файлом", self.keys)
        self.assertNotIn("TTFT", self.html)

    async def test_mtproto_reply_stays_in_forum(self):
        await self.open_here(".ask", chat=-700)
        with patch.object(
            app, "generate", AsyncMock(return_value=("ok", "example / model"))
        ) as gen:
            await self.outgoing("не та тема", num=339, reply=201, topic=8)
            gen.assert_not_awaited()
            await self.outgoing(".ask новый вопрос", num=340, topic=8)
            gen.assert_awaited_once()
            self.assertEqual(self.inline_click.await_args.kwargs["reply_to"], 340)

    async def test_pause_no_reenable_after_disable(self):
        app.put("auto8:local", True)
        app.monitor.sync_catalog(app, "local", app.providers()["local"])
        await app.command("provider Тест off")
        await app.command("provider Тест on")
        app.monitor.sync_catalog(app, "local", app.providers()["local"])
        self.assertFalse(app.get("auto8:local"))
        self.assertFalse(app.sql("SELECT * FROM probes").fetchall())

    async def test_archive_on_delivery(self):
        from telethon import types

        client = AsyncMock()
        client.get_input_entity.return_value = types.InputPeerUser(42, 0)
        n = app.alerts.Notice(42, 4, 42, "Автор", "Чат", "Текст", app.now())
        with patch.object(app, "user", client):
            for folder in (1, None):
                client.return_value = NS(
                    dialogs=[NS(peer=types.PeerUser(42), folder_id=folder)]
                )
                await app.alerts.deliver(app, "deleted", n)
                self.assertEqual(bool(self.log), folder is None)
            client.side_effect = TimeoutError()
            self.assertFalse(await app.alerts.outside_archive(app, 42))
            count = len(self.log)
            await app.alerts.deliver(app, "mention", n)
            self.assertEqual(len(self.log), count)

    async def test_closed_query(self):
        q = "Вопрос <x>" * 80
        turn = app.turns.Turn(q, 1)
        rich = app.replyhub.answer_html("Ответ", "demo", None, turn)
        root = ElementTree.fromstring("<root>" + rich["html"] + "</root>")
        self.assertEqual(root.find("details").attrib, {})
        self.assertEqual(root.findtext("details/summary"), "Запрос")
        self.assertEqual(root.findtext("details/p"), q)
        self.assertEqual(root[-1].text, "Ответ")
        self.assertNotIn("Вопрос", turn.format("demo", False))

    async def test_business_copy_peer(self):
        app.accept_connection(self.conn)
        await self.outgoing(".antimute once", chat=42)
        await self.outgoing("пример", chat=42, num=47)
        sent = [
            (method, body)
            for method, body in self.log
            if method in ("sendMessage", "editMessageText")
        ]
        self.assertEqual([x[0] for x in sent], ["sendMessage", "editMessageText"])
        for _, body in sent:
            self.assertEqual(body["business_connection_id"], "biz")
            self.assertEqual(body["chat_id"], 42)
        self.assertEqual(sent[-1][1]["text"], "пример.")

    async def test_private_mute_scope(self):
        self.conn["rights"] = {"can_delete_all_messages": True}
        app.accept_connection(self.conn)
        await self.outgoing(".mute", chat=42)
        data = {
            "chat": {"type": "private", "id": 42},
            "from": {"id": 42},
            "message_id": 111,
            "business_connection_id": "biz",
            "date": int(app.now()),
        }
        for change in (
            {"from": {"id": app.OWNER}},
            {"business_connection_id": "wrong"},
            {"date": 1},
            {"chat": {"type": "private", "id": 43}, "from": {"id": 43}},
            {},
        ):
            await app.update({"business_message": {**data, **change}})
        await self.outgoing(".unmute", chat=42, num=48)
        await app.update({"business_message": {**data, "message_id": 112}})
        self.assertEqual(
            [b for m, b in self.log if m == "deleteBusinessMessages"],
            [{"business_connection_id": "biz", "message_ids": [111]}],
        )

    async def test_no_business_delete_permission(self):
        app.accept_connection(self.conn)
        await self.outgoing(".mute", chat=42)
        self.assertFalse(app.get("private_mute:42"))

    async def test_private_switches(self):
        self.conn["rights"]["can_delete_all_messages"] = True
        app.accept_connection(self.conn)
        rich = await self.open_here(".mute", chat=42)
        self.assertIn('style="danger"', rich["html"])
        key = self.inline_keys(rich)["Выключить мут"]
        await self.inline_tap(key, who=23)
        self.assertTrue(app.get("private_mute:42"))
        await self.inline_tap(key)
        self.assertFalse(app.get("private_mute:42"))
        self.assertIn("Включить мут", self.keys)
        await self.inline_tap(self.keys["Включить антимут"])
        self.assertIn("Выключить антимут", self.keys)
        await self.inline_tap(self.keys["Выключить антимут"])
        self.assertEqual(app.get("dot:42"), "off")
        await self.inline_tap(self.keys["Включить мут"])
        self.assertTrue(app.get("private_mute:42"))

    async def test_group_panel_scope(self):
        app.put("groupmute:-700", {"77": 1, "78": 2})
        rich = await self.open_here(".mutes", chat=-700)
        await self.inline_tap(self.inline_keys(rich)["Участник · 77"])
        await self.inline_tap(self.keys["Выключить мут · 77"])
        self.assertEqual(app.get("groupmute:-700"), {"78": 2})
        self.assertIn("Включить мут · 77", self.keys)
        self.assertEqual(self.log[-1][1]["inline_message_id"], "opaque-id")


if __name__ == "__main__":
    unittest.main(verbosity=1)
