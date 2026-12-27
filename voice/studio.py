"""Local-only studio. No microphone access or recording until the speaker opts in."""

import asyncio
import secrets
import time
import webbrowser
from pathlib import Path
from aiohttp import web
from voice import studio_voice as voice, samples, bilingual, speech_cache
import subprocess


def application(token, root=None, *, prewarm=False):
    root = root or samples.folder()
    progress = {}
    pending = {}
    busy = asyncio.Lock()

    @web.middleware
    async def guard(request, handler):
        if request.host.split(":")[0] != "127.0.0.1" or request.headers.get("Origin") not in (
            None,
            "http://" + request.host,
        ):
            raise web.HTTPForbidden()
        if request.path != "/" and not secrets.compare_digest(
            request.headers.get("Authorization", "").encode(), ("Bearer " + token).encode()
        ):
            raise web.HTTPUnauthorized()
        try:
            response = await handler(request)
        except (OSError, RuntimeError, subprocess.SubprocessError, ImportError) as exc:
            raise web.HTTPServiceUnavailable(
                text="Local voice engine unavailable. Check the voice installation."
            ) from exc
        except ValueError as exc:
            raise web.HTTPBadRequest(text=str(exc)) from None
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "Referrer-Policy": "no-referrer",
                "Permissions-Policy": "microphone=(self), camera=()",
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; media-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
            }
        )
        return response

    app = web.Application(client_max_size=1_000_000, middlewares=[guard])

    async def home(request):
        return web.Response(
            text=Path(__file__).with_name("studio.html").read_text(), content_type="text/html"
        )

    async def status(request):
        return web.json_response(
            {
                "profiles": voice.profiles(),
                "styles": voice.active_styles(),
                "ready": (voice.ROOT / "encoder.onnx").is_file() or bilingual.available(),
                "bilingual": bilingual.available(),
                "count": sum(1 for _ in samples.files(root)),
                "progress": dict(progress),
                "speech": speech_cache.progress(),
            }
        )

    async def open_folder(request):
        samples.create(root)
        subprocess.Popen(
            ["xdg-open", str(root)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        return web.json_response({"ok": True})

    async def train(request):
        if request.headers.get("X-Speaker-Consent") != "yes":
            raise web.HTTPForbidden(text="Confirm the speaker's consent first.")
        if busy.locked():
            raise web.HTTPConflict(text="A voice job is already running.")
        async with busy:
            progress.update(done=0, total=0, style="")
            try:
                report = await asyncio.to_thread(samples.train, root, progress)
                if prewarm:
                    speech_cache.start()
                return web.json_response(report)
            finally:
                progress.clear()

    async def listen(request):
        if busy.locked():
            raise web.HTTPConflict(text="A voice job is already running.")
        row = voice.active()
        if row is None:
            raise ValueError("Select a saved profile first.")
        async with busy:
            style = request.query.get("style")
            if style and style not in voice.active_styles():
                raise ValueError("Choose a recorded style for this profile.")
            token = bilingual.turn_style.set(style or None)
            try:
                result = await asyncio.to_thread(voice.profile_audio, row, bilingual.PREVIEW)
            finally:
                bilingual.turn_style.reset(token)
            current = voice.active()
            if not current or current["id"] != row["id"]:
                raise ValueError("Profile changed.")
            return web.Response(body=result, content_type="audio/wav")

    async def preview(request):
        if request.headers.get("X-Speaker-Consent") != "yes":
            raise web.HTTPForbidden(text="The speaker needs to agree first.")
        if busy.locked():
            raise web.HTTPConflict(text="Another preview is running. Try again shortly.")
        async with busy:
            pcm = voice.prepare(await request.read())
            try:
                examples = []
                if bilingual.available():
                    transcript = await asyncio.to_thread(bilingual.transcribe, pcm)
                    example = await asyncio.to_thread(bilingual.encode, pcm, transcript)
                    examples.append(example)
                    result = await asyncio.to_thread(
                        bilingual.synthesize, bilingual.PREVIEW, example
                    )
                else:
                    result = await asyncio.to_thread(voice.render, voice.PREVIEW, pcm)
            except (ImportError, RuntimeError, OSError, subprocess.SubprocessError) as exc:
                raise web.HTTPServiceUnavailable(
                    text="Voice engine unavailable. Check the Studio model installation."
                ) from exc
            key = secrets.token_urlsafe(24)
            pending.clear()
            pending[key] = (time.monotonic() + 600, pcm, examples)
            asyncio.get_running_loop().call_later(600, pending.pop, key, None)
            return web.Response(body=result, content_type="audio/wav", headers={"X-Take": key})

    async def edit(request):
        data = await request.json()
        if not isinstance(data, dict):
            raise web.HTTPBadRequest()
        action = data.get("action")
        if action in ("save", "discard"):
            take = pending.pop(str(data.get("take")), None)
            if action == "save":
                if not take or take[0] < time.monotonic():
                    raise ValueError("Preview expired. Generate a new preview.")
                if data.get("consent") is not True:
                    raise web.HTTPForbidden()
                name = str(data.get("name", "")).strip()[:36] or "Wajeeha"
                voice.change("save", name=name, pcm=take[1], examples=take[2])
        elif action in ("use", "delete") and type(data.get("id")) is int:
            voice.change(action, data["id"])
        else:
            raise web.HTTPBadRequest()
        if prewarm and action in ("save", "use"):
            speech_cache.start()
        return await status(request)

    app.router.add_get("/", home)
    app.router.add_get("/status", status)
    app.router.add_post("/preview", preview)
    app.router.add_post("/folder", open_folder)
    app.router.add_post("/train", train)
    app.router.add_post("/listen", listen)
    app.router.add_post("/profile", edit)
    return app


async def main():
    samples.create(samples.folder())
    token = secrets.token_urlsafe(32)
    speech_cache.start()
    runner = web.AppRunner(application(token, prewarm=True), access_log=None)
    await runner.setup()
    try:
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        url = f"http://127.0.0.1:{runner.addresses[0][1]}/#{token}"
        print(
            "Voice Studio · keep this window open while recording. Ctrl+C closes the studio.",
            flush=True,
        )
        print(url, flush=True)
        await asyncio.to_thread(webbrowser.open, url)
        await asyncio.Event().wait()
    finally:
        await runner.cleanup()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
