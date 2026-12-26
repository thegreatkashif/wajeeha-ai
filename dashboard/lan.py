"""Shared chat with no owner tools, credentials, files or server-side history."""

import argparse
import asyncio
import ipaddress
import json
import os
from pathlib import Path

import aiohttp
from aiohttp import web

MODEL = "sachasayan/interimlabs-huihui-qwen3.5-9b-abliterated:q4_k_m"
SYSTEM = (
    "You are Wajeeha, a friendly, concise personal assistant. Match the user's language, including Urdu. "
    "This shared chat has no tools, desktop control, personal memory or external access. Never claim to perform actions."
)


def messages(data):
    history = data.get("messages") if isinstance(data, dict) else None
    if not isinstance(history, list) or not 1 <= len(history) <= 11 or len(history) % 2 != 1:
        raise web.HTTPBadRequest()
    result = [{"role": "system", "content": SYSTEM}]
    for i, item in enumerate(history):
        role = "assistant" if i % 2 else "user"
        content = item.get("content") if isinstance(item, dict) else None
        if (
            not isinstance(content, str)
            or not content.strip()
            or len(content) > 4096
            or item.get("role") != role
        ):
            raise web.HTTPBadRequest()
        result.append({"role": role, "content": content})
    if sum(len(m["content"]) for m in result) > 16000:
        raise web.HTTPBadRequest()
    return result


def application(upstream, model=MODEL, subnet=None, host=None):
    network = ipaddress.ip_network(subnet) if subnet else None
    active = asyncio.Semaphore(2)

    @web.middleware
    async def guard(request, handler):
        if network and ipaddress.ip_address(request.remote) not in network:
            raise web.HTTPForbidden()
        name = request.host.split(":")[0].lower()
        if host and name != host:
            raise web.HTTPForbidden()
        if name != "localhost":
            try:
                ipaddress.IPv4Address(name)
            except ValueError:
                raise web.HTTPForbidden() from None
        if request.headers.get("Origin") not in (
            None,
            "http://" + request.host,
            "https://" + request.host,
        ):
            raise web.HTTPForbidden()
        return await handler(request)

    app = web.Application(client_max_size=65536, middlewares=[guard])

    async def headers(request, response):
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
                "Content-Security-Policy": "default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
            }
        )

    app.on_response_prepare.append(headers)

    async def client(app):
        nonlocal session
        async with aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=180, sock_connect=5)
        ) as session:
            yield

    session = None
    app.cleanup_ctx.append(client)

    async def home(request):
        return web.Response(
            text=Path(__file__).with_name("lan.html").read_text(), content_type="text/html"
        )

    async def health(request):
        return web.json_response({"status": "ok"})

    async def chat(request):
        if request.content_type != "application/json":
            raise web.HTTPUnsupportedMediaType()
        try:
            history = messages(await request.json())
        except (ValueError, RecursionError):
            raise web.HTTPBadRequest() from None
        if active.locked():
            raise web.HTTPTooManyRequests(text="Wajeeha is busy. Try again shortly.")
        payload = {
            "messages": history,
            "model": model,
            "stream": True,
            "think": False,
            "options": {"num_predict": 512, "num_ctx": 4096},
        }
        reply = web.StreamResponse(headers={"Content-Type": "text/plain; charset=utf-8"})
        async with active:
            try:
                async with session.post(
                    upstream + "/api/chat", json=payload, allow_redirects=False
                ) as response:
                    if response.status != 200:
                        raise web.HTTPServiceUnavailable(
                            text="Check Ollama and the installed model."
                        )
                    await reply.prepare(request)
                    async for line in response.content:
                        chunk = json.loads(line)
                        if "error" in chunk:
                            raise ValueError()
                        text = chunk.get("message", {}).get("content", "")
                        if text:
                            await reply.write(text.encode())
                        if chunk.get("done"):
                            return reply
                    raise ValueError()
            except (aiohttp.ClientError, TimeoutError, ValueError):
                if not reply.prepared:
                    raise web.HTTPServiceUnavailable(text="Ollama is unavailable.") from None
                await reply.write(b"\n[Reply interrupted]")
        return reply

    app.router.add_get("/", home)
    app.router.add_get("/healthz", health)
    app.router.add_post("/chat", chat)
    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--bind", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument("--subnet")
    args = parser.parse_args()
    upstream = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
    app = application(
        upstream,
        os.getenv("WAJEEHA_MODEL", MODEL),
        args.subnet,
        None if args.bind == "0.0.0.0" else args.bind,
    )
    web.run_app(app, host=args.bind, port=args.port, access_log=None, handler_cancellation=True)
