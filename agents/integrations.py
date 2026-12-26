"""Explicitly enabled external and device adapters. No session cookies or redirects."""

import asyncio
from email import policy
from email.parser import BytesParser
from html.parser import HTMLParser
import imaplib
from pathlib import Path
import subprocess
import sys
import shutil
import tempfile
from urllib.parse import urlsplit

import httpx
from agents.base_agent import BaseAgent


class VisibleText(HTMLParser):
    def __init__(self):
        super().__init__()
        self.hidden = 0
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "noscript"}:
            self.hidden += 1

    def handle_endtag(self, tag):
        if tag in {"script", "style", "noscript"}:
            self.hidden = max(0, self.hidden - 1)

    def handle_data(self, data):
        if not self.hidden and data.strip():
            self.parts.append(data.strip())


class Integrations(BaseAgent):
    name = "integrations"
    description = "Optional user-configured sources, devices and apps."

    def __init__(self, options, workspace, confirm):
        self.options = options
        self.root = Path(workspace).resolve()
        self.confirm = confirm
        super().__init__()

    def register_tools(self):
        if self.options.web_hosts:
            self.add_tool(
                "research",
                "One to three HTTPS URLs separated by spaces. Cite each page.",
                self.research,
                True,
            )
        if self.options.mail_host:
            self.add_tool(
                "inbox",
                "Read recent unread subjects via IMAP. No credentials in the instruction.",
                self.inbox,
                True,
            )
        if self.options.ocr:
            self.add_tool(
                "ocr", "Read text in a local image by workspace-relative filename.", self.ocr
            )
        if self.options.screen:
            self.add_tool(
                "screen",
                "Read visible desktop text from one Wayland screenshot.",
                self.screen,
                True,
            )
        if self.options.camera:
            self.add_tool("camera", "Read text from one camera snapshot.", self.camera, True)
        if self.options.apps:
            self.add_tool(
                "launch",
                "Launch one application by its configured alias. No extra arguments.",
                self.launch,
                True,
            )

    def check_url(self, url):
        u = urlsplit(url)
        if (
            u.scheme != "https"
            or u.hostname not in self.options.web_hosts
            or u.port not in {None, 443}
            or u.username is not None
            or u.password is not None
        ):
            raise PermissionError("Only explicitly listed HTTPS hosts may be visited")

    async def research(self, instruction):
        urls = instruction.split()
        if not 1 <= len(urls) <= 3:
            raise ValueError("Expected one to three URLs")
        for url in urls:
            self.check_url(url)
        if not await self.confirm(f"Fetch these pages? {urls!r}"):
            return "Cancelled."
        results = []
        async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=10) as client:
            for url in urls:
                async with client.stream(
                    "GET", url, headers={"Accept-Encoding": "identity"}
                ) as response:
                    response.raise_for_status()
                    if not response.headers.get("content-type", "").startswith(
                        ("text/html", "text/plain")
                    ):
                        raise ValueError("Unsupported page")
                    text = bytearray()
                    async for chunk in response.aiter_raw():
                        text.extend(chunk)
                        if len(text) > 1_000_000:
                            raise ValueError("Page too large")
                    parser = VisibleText()
                    parser.feed(text.decode(errors="replace"))
                    results.append(f"[{url}] " + " ".join(parser.parts)[:1600])
        return "\n".join(results)

    async def inbox(self, instruction):
        host = self.options.mail_host
        if not await self.confirm(f"Read up to ten unread subjects at {host!r}?"):
            return "Cancelled."

        def read():
            import keyring

            user = keyring.get_password("wajeeha", "imap_user")
            password = keyring.get_password("wajeeha", "imap_password")
            if not user or not password:
                raise RuntimeError("IMAP credentials missing")
            import ssl

            with imaplib.IMAP4_SSL(
                host, ssl_context=ssl.create_default_context(), timeout=12
            ) as mail:
                mail.login(user, password)
                mail.select("INBOX", readonly=True)
                results = []
                for key in mail.search(None, "UNSEEN")[1][0].split()[-10:]:
                    status, rows = mail.fetch(key, "(BODY.PEEK[HEADER.FIELDS (SUBJECT FROM)])")
                    if status == "OK" and rows and isinstance(rows[0], tuple):
                        msg = BytesParser(policy=policy.default).parsebytes(rows[0][1])
                        results.append(str(msg["subject"])[:160])
                return "\n".join(results) or "No unread messages."

        return await asyncio.to_thread(read)

    async def launch(self, instruction):
        command = self.options.apps.get(instruction.strip())
        if not command or not Path(command).is_absolute():
            raise ValueError("Choose an approved app alias")
        if not await self.confirm(f"Launch {command!r} with no arguments?"):
            return "Cancelled."
        await asyncio.create_subprocess_exec(
            command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        return "Application started."

    async def ocr(self, instruction):
        path = (self.root / instruction).resolve(strict=True)
        if (
            not path.is_relative_to(self.root)
            or path.suffix.lower() not in {".jpg", ".jpeg", ".png"}
            or path.stat().st_size > 10000000
        ):
            raise ValueError("Select a workspace PNG or JPEG up to 10 MB")
        return await self._read(path)

    async def _read(self, path):
        argv = ["tesseract", str(path), "stdout", "-l", self.options.ocr_languages]
        if not shutil.which("tesseract"):
            argv = [sys.executable, "-m", "agents.ocr", str(path), self.options.ocr_languages]
        result = await asyncio.to_thread(
            subprocess.run,
            argv,
            capture_output=True,
            check=True,
            timeout=20,
        )
        return result.stdout[:8000].decode(errors="replace")

    async def screen(self, instruction):
        return await self._capture("screen")

    async def camera(self, instruction):
        return await self._capture("camera")

    async def _capture(self, kind):
        if not await self.confirm(f"Capture one {kind} image and extract text locally?"):
            return "Cancelled."
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "frame.png"
            print(f"CAPTURE ACTIVE — {kind}", flush=True)
            try:
                argv = (
                    ["grim", str(path)]
                    if kind == "screen"
                    else [
                        "ffmpeg",
                        "-nostdin",
                        "-f",
                        "video4linux2",
                        "-i",
                        "/dev/video0",
                        "-frames:v",
                        "1",
                        str(path),
                    ]
                )
                await asyncio.to_thread(
                    subprocess.run, argv, check=True, timeout=10, capture_output=True
                )
            finally:
                print("CAPTURE ENDED", flush=True)
            return await self._read(path)
