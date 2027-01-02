"""Local-only control surface, one random bearer per process, no ambient cookies."""

import asyncio
import json
import secrets
from pathlib import Path
from aiohttp import web

from brain.stop import stop_all
from config.settings import get_config


def application(token: str, build):
    pending = {}
    active: set = set()
    lock = asyncio.Lock()

    @web.middleware
    async def authorize(request, handler):
        if request.path != "/" and not secrets.compare_digest(
            request.headers.get("Authorization", "").encode(), f"Bearer {token}".encode()
        ):
            raise web.HTTPUnauthorized()
        response = await handler(request)
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "Referrer-Policy": "no-referrer",
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
            }
        )
        return response

    app = web.Application(middlewares=[authorize], client_max_size=32000)

    async def approve(text):
        key = secrets.token_hex(16)
        future = asyncio.get_running_loop().create_future()
        pending[key] = (text, future)
        try:
            return await asyncio.wait_for(future, 90)
        except TimeoutError:
            return False
        finally:
            pending.pop(key, None)

    async def startup(app):
        nonlocal brain
        cfg = get_config().model_copy(deep=True)
        cfg.security.automatic_local = False
        cfg.security.allow_cloud = False
        cfg.security.allow_home = False
        from config.settings import IntegrationConfig
        cfg.integrations = IntegrationConfig()
        cfg.llm.default_provider = "ollama"
        cfg.llm.planner_provider = None
        cfg.memory.semantic.enabled = False
        cfg.agents.coding.enabled = False
        brain = await build(cfg, confirm_plan=approve)

    brain = None
    app.on_startup.append(startup)

    async def index(request):
        return web.Response(
            text=Path(__file__).with_name("index.html").read_text(), content_type="text/html"
        )

    async def status(request):
        assert brain
        events = brain._audit.db.execute("SELECT body FROM events ORDER BY id DESC LIMIT 10")
        return web.json_response(
            {
                "pending": [[k, v[0]] for k, v in pending.items()],
                "voice": len(list(Path("data/control").glob("*.sock"))),
                "backups": len(list(Path("backups").glob("*.backup"))),
                "audit": [json.loads(row[0])[1:] for row in events],
                "busy": lock.locked(),
            }
        )

    async def action(request):
        assert brain
        try:
            data = await request.json()
        except (ValueError, LookupError, RecursionError):
            raise web.HTTPBadRequest() from None
        if not isinstance(data, dict):
            raise web.HTTPBadRequest()
        name = request.match_info["action"]
        if name == "stop":
            for task in list(active):
                task.cancel()
            for _, future in pending.values():
                if not future.done():
                    future.set_result(False)
            return web.json_response({"result": f"Stop requested for {stop_all()} voice sessions."})
        if name == "decision":
            key = data.get("id")
            if not isinstance(key, str):
                raise web.HTTPBadRequest()
            item = pending.get(key)
            if not item or item[1].done():
                raise web.HTTPConflict()
            item[1].set_result(data.get("allow") is True)
            return web.json_response({"result": "Decision received"})
        if name == "facts":
            return web.json_response(
                {"facts": [f.model_dump(mode="json") for f in brain._long_term.all()]}
            )
        if lock.locked():
            raise web.HTTPConflict()
        async with lock:
            task = asyncio.current_task()
            active.add(task)
            try:
                if name == "chat" and isinstance(data.get("text"), str) and data["text"].strip():
                    answer = await brain.handle_goal(data["text"][:4096], on_token=lambda _: None)
                elif name == "edit":
                    fact = next((f for f in brain._long_term.all() if f.id == data.get("id")), None)
                    if (
                        not fact
                        or not isinstance(data.get("value"), str)
                        or fact.updated_at.isoformat() != data.get("version")
                    ):
                        raise web.HTTPConflict()
                    brain._long_term.upsert(fact.category, fact.key, data["value"])
                    brain._audit.log("edited", "memory")
                    answer = "Saved"
                else:
                    raise web.HTTPBadRequest()
                return web.json_response({"result": answer})
            except asyncio.CancelledError:
                return web.json_response({"result": "Stopped"})
            finally:
                active.discard(task)

    app.router.add_get("/", index)
    app.router.add_get("/status", status)
    app.router.add_post("/{action}", action)
    return app


def serve(port, build):
    token = secrets.token_urlsafe(32)
    print(f"Open privately on this machine http://127.0.0.1:{port}/#{token}", flush=True)
    web.run_app(application(token, build), host="127.0.0.1", port=port, access_log=None, print=None)
