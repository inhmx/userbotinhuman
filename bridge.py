"""Одноразовый локальный адаптер Codex CLI. Снаружи доступен только API провайдера."""

import asyncio
import json
import os
import secrets
import tempfile
from pathlib import Path

from aiohttp import web

binary = Path(__file__).resolve().with_name("codex")
slots = asyncio.Semaphore(1)


def sse(text, model):
    rid = "resp_" + secrets.token_hex(10)
    mid = "msg_" + secrets.token_hex(10)
    base = {
        "id": rid,
        "object": "response",
        "model": model,
        "status": "in_progress",
        "output": [],
    }
    part = {"type": "output_text", "text": text, "annotations": []}
    item = {
        "id": mid,
        "type": "message",
        "role": "assistant",
        "status": "completed",
        "content": [part],
    }
    events = [
        ("response.created", {"response": base}),
        (
            "response.output_item.added",
            {
                "output_index": 0,
                "item": {**item, "status": "in_progress", "content": []},
            },
        ),
        (
            "response.content_part.added",
            {
                "item_id": mid,
                "output_index": 0,
                "content_index": 0,
                "part": {**part, "text": ""},
            },
        ),
        (
            "response.output_text.delta",
            {"item_id": mid, "output_index": 0, "content_index": 0, "delta": text},
        ),
        (
            "response.output_text.done",
            {"item_id": mid, "output_index": 0, "content_index": 0, "text": text},
        ),
        (
            "response.content_part.done",
            {"item_id": mid, "output_index": 0, "content_index": 0, "part": part},
        ),
        ("response.output_item.done", {"output_index": 0, "item": item}),
        (
            "response.completed",
            {"response": {**base, "status": "completed", "output": [item]}},
        ),
    ]
    return "".join(
        "event: "
        + event
        + "\ndata: "
        + json.dumps(dict(data, type=event, sequence_number=i), ensure_ascii=False)
        + "\n\n"
        for i, (event, data) in enumerate(events)
    )


async def run(data, forward, executable=None):
    async with slots, asyncio.timeout(155):
        return await exchange(data, forward, executable or binary)


async def exchange(data, forward, executable):
    """CLI не получает ключей, системной инструкции, истории, доступа к функциям провайдера."""
    ticket = secrets.token_urlsafe(32)
    used = False
    errors = []
    response = None
    last = data["messages"][-1]["content"]
    prompt = (
        last
        if isinstance(last, str)
        else next((v["text"] for v in last if v.get("type") == "text"), "")
    )
    prompt = prompt.strip() or "Опиши вложение."

    async def proxy(req):
        nonlocal used, response
        if not secrets.compare_digest(
            req.headers.get("Authorization", "").encode(), ("Bearer " + ticket).encode()
        ):
            raise web.HTTPUnauthorized()
        if used:
            raise web.HTTPConflict()
        body = await req.json()
        messages = [m for m in body.get("input", []) if m.get("role") == "user"]
        if not messages or not any(
            p.get("type") == "input_text" and p.get("text", "").strip() == prompt
            for p in messages[-1].get("content", [])
        ):
            raise web.HTTPBadRequest()
        used = True
        try:
            # Принимаем только ввод реального процесса. Все настройки и вложения остаются на стороне сервера.
            result = await forward(data, req.headers.get("User-Agent", ""))
            text = result["choices"][0]["message"]["content"]
            if not isinstance(text, str) or not text.strip() or len(text) > 120000:
                raise ValueError("Нет текстового ответа")
            response = result
            return web.Response(
                text=sse(text, body.get("model", "")), content_type="text/event-stream"
            )
        except Exception as exc:  # noqa: BLE001 — исключение возвращается вызывающему коду
            errors.append(exc)
            raise web.HTTPBadGateway() from None

    local = web.Application(client_max_size=4 * 1024**2)
    local.router.add_post("/v1/responses", proxy)
    runner = web.AppRunner(
        local, access_log=None, shutdown_timeout=1, handler_cancellation=True
    )
    await runner.setup()
    try:
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = runner.addresses[0][1]
        with tempfile.TemporaryDirectory(prefix="ih-cli-") as work:
            env = {
                "HOME": work,
                "CODEX_HOME": work,
                "TMPDIR": work,
                "PATH": "/usr/bin:/bin",
                "LANG": "C.UTF-8",
                "IH_LOCAL_TICKET": ticket,
                "NO_PROXY": "127.0.0.1",
            }
            config = {
                "project_doc_max_bytes": 0,
                "model_provider": "inhuman",
                "model_providers.inhuman.name": "Inhuman",
                "model_providers.inhuman.base_url": f"http://127.0.0.1:{port}/v1",
                "model_providers.inhuman.wire_api": "responses",
                "model_providers.inhuman.env_key": "IH_LOCAL_TICKET",
                "model_providers.inhuman.request_max_retries": 0,
                "model_providers.inhuman.stream_max_retries": 0,
                "model_providers.inhuman.stream_idle_timeout_ms": 135000,
                "model_providers.inhuman.supports_websockets": False,
                "approval_policy": "never",
                "web_search": "disabled",
                "analytics.enabled": False,
                "features.shell_tool": False,
            }
            args = [
                "exec",
                "--ephemeral",
                "--skip-git-repo-check",
                "--sandbox",
                "read-only",
                "--color",
                "never",
                "-m",
                data["model"],
            ]
            for k, v in config.items():
                args.extend(["-c", k + "=" + json.dumps(v)])
            proc = await asyncio.create_subprocess_exec(
                os.fspath(executable),
                *args,
                "-",
                env=env,
                cwd=work,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
            try:
                output, _ = await proc.communicate(prompt.encode())
            finally:
                if proc.returncode is None:
                    proc.kill()
                    await proc.wait()
            if errors:
                raise errors[0]
            if not response or proc.returncode or not output.strip():
                raise RuntimeError("Codex не завершил запрос")
            return response
    finally:
        await runner.cleanup()


async def check(executable):
    seen = []

    async def offline(body, agent):
        seen.append(agent)
        return {"choices": [{"message": {"content": "Проверка успешна"}}]}

    result = await run(
        {
            "model": "demo-model",
            "messages": [{"role": "user", "content": "Проба\nпроверки"}],
        },
        offline,
        executable,
    )
    if len(seen) != 1 or not seen[0] or not result["choices"]:
        raise RuntimeError("Не удалось проверить локальное соединение")
    print("OK · Codex CLI · 127.0.0.1 · SSE · один запрос")


if __name__ == "__main__":
    import sys

    asyncio.run(check(sys.argv[1] if len(sys.argv) > 1 else binary))


def ready():
    return binary.is_file() and binary.with_name("codex-ready").is_file()


def enabled(app):
    return app.get("codex_mode", True) and ready()


async def panel(app, arg):
    if arg:
        app.check(arg in ("on", "off") and app.ui.origin.get(), "Выбери режим кнопкой.")
        app.check(arg == "off" or ready(), "Проверка CLI не пройдена.")
        app.put("codex_mode", arg == "on")
    status = enabled(app)
    return await app.panel(
        "Codex",
        [
            (
                "",
                "Напрямую" if status else "Через Codex",
                "codex off" if status else "codex on",
            )
        ]
        if ready()
        else [],
        "systemmenu",
        facts=[
            ("Маршрут", "Codex CLI" if status else "Напрямую"),
            ("Прокси", "127.0.0.1 · по запросу" if ready() else "CLI недоступен"),
            ("Ответ", app.stamp(app.get("codex_last"))),
        ],
        info="Текстовые запросы · через локальный адаптер. Модели и медиа используют API поставщика.",
    )
