"""Playwright session owned by one local conversation."""

from __future__ import annotations

import asyncio
import ipaddress
import os
from pathlib import Path
import re
import shutil
from urllib.parse import quote_plus, urlsplit

SENSITIVE = re.compile(
    r"\b(send|submit|confirm|pay|purchase|checkout|buy|order|publish|post|delete|remove|erase|accept|transfer|sign|unlock|authorize|subscribe|invite|withdraw|logout|unsubscribe|upload)\b",
    re.I,
)
SECRET = re.compile(
    r"password|passcode|credit.card|card.number|security.code|verification.code|one.time|otp|cvv|secret|token",
    re.I,
)


def canonical(raw):
    value = raw.strip()
    if not value or re.search(r"[\s\\\x00-\x1f]", value):
        raise ValueError("Use a website address without spaces.")
    if "://" not in value:
        value = "https://" + value
    parsed = urlsplit(value)
    host = (parsed.hostname or "").encode("idna").decode("ascii").lower()
    if (
        parsed.scheme != "https"
        or parsed.username is not None
        or parsed.password is not None
        or parsed.port not in {None, 443}
    ):
        raise ValueError("Use a public HTTPS address without credentials.")
    if not re.fullmatch(r"(?:[a-z0-9-]+\.)+[a-z]{2,63}", host) or host.endswith(
        (".local", ".internal", ".localhost", ".lan", ".home")
    ):
        raise ValueError("Expected a public website name.")
    try:
        ipaddress.ip_address(host)
    except ValueError:
        return parsed._replace(netloc=host).geturl()
    raise ValueError("Use a domain name.")


class Browser:
    def __init__(self, headless=False, hosts=()):
        self.headless = headless
        self.initial_hosts = set(hosts)
        self.allowed = set(hosts)
        self.driver = self.browser = self.ctx = self.page = None
        self.write_origin = None
        self.blocked = None

    async def close(self):
        try:
            if self.browser and self.browser.is_connected():
                await self.browser.close()
        finally:
            if self.driver:
                await self.driver.stop()
            self.driver = self.browser = self.ctx = self.page = None
            self.write_origin = None

    async def route(self, route):
        request = route.request
        u = urlsplit(request.url)
        if u.scheme != "https" or u.hostname not in self.allowed or u.port not in (None, 443):
            if request.is_navigation_request():
                self.blocked = f"Navigation blocked. Open {u.hostname} explicitly first."
            return await route.abort()
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            if self.write_origin != u.hostname:
                if request.is_navigation_request():
                    self.blocked = (
                        "Submission blocked. Use browser submit followed by the button label."
                    )
                return await route.abort()
            self.write_origin = None
        await route.continue_()

    async def start(self):
        if self.ctx and self.browser.is_connected():
            if not self.page or self.page.is_closed():
                self.page = self.ctx.pages[-1] if self.ctx.pages else await self.ctx.new_page()
            return
        from playwright.async_api import async_playwright

        await self.close()
        self.driver = await async_playwright().start()
        try:
            args = ["--disable-background-networking", "--disable-sync", "--disable-extensions"]
            if os.environ.get("WAYLAND_DISPLAY") and not self.headless:
                args.append("--ozone-platform=wayland")
            binary = shutil.which("chromium-browser") or shutil.which("chromium")
            self.browser = await self.driver.chromium.launch(
                executable_path=binary,
                headless=self.headless,
                chromium_sandbox=True,
                args=args,
                handle_sigint=False,
            )
            self.ctx = await self.browser.new_context(
                accept_downloads=False,
                service_workers="block",
                permissions=[],
                viewport={"width": 1280, "height": 850},
            )
            self.ctx.set_default_timeout(6000)
            await self.ctx.route("**/*", self.route)
            await self.ctx.route_web_socket("**/*", lambda ws: ws.close())
            self.page = await self.ctx.new_page()
        except BaseException:
            await self.close()
            raise

    def allow(self, url):
        host = urlsplit(canonical(url)).hostname
        self.allowed.update({host, host[4:] if host.startswith("www.") else "www." + host})

    def check_page(self):
        url = self.page.url
        if url != "about:blank" and urlsplit(canonical(url)).hostname not in self.allowed:
            raise PermissionError("Page left the requested sites. Open its address explicitly.")

    async def summary(self):
        self.check_page()
        page = self.page
        title = await page.title() or "New tab"
        return f"{title[:130]} — {page.url.split('?')[0][:220]}"

    async def locate(self, label, field=False):
        page = self.page
        if field:
            candidates = [
                page.get_by_label(label, exact=True),
                page.get_by_placeholder(label, exact=True),
                page.get_by_role("textbox", name=label, exact=True),
                page.get_by_role("combobox", name=label, exact=True),
            ]
        else:
            candidates = [
                page.get_by_role(role, name=label, exact=True)
                for role in ("link", "button", "tab", "checkbox")
            ]
            candidates.append(page.get_by_text(label, exact=True))
        for item in candidates:
            item = item.filter(visible=True)
            if await item.count() == 1:
                return item
        raise ValueError("Use a unique visible label. Try browser inspect.")

    async def perform(self, action, arg, confirm):
        if action == "close":
            await self.close()
            self.allowed = set(self.initial_hosts)
            return "Browser closed. Temporary site data cleared."
        if action == "open":
            arg = canonical(arg)
            self.allow(arg)
        if action == "search":
            arg = "https://duckduckgo.com/?q=" + quote_plus(arg)
            self.allow(arg)
        self.blocked = None
        await self.start()
        page = self.page
        try:
            if action not in {"open", "search", "close tab", "new", "tab", "tabs"}:
                self.check_page()
            if action in {"open", "search"}:
                response = await page.goto(arg, wait_until="domcontentloaded", timeout=22000)
                if response and response.status >= 400:
                    return f"Page returned HTTP {response.status}."
            elif action == "new":
                self.page = await self.ctx.new_page()
            elif action == "tabs":
                return "\n".join(
                    [f"{n}. {(await p.title())[:100]}" for n, p in enumerate(self.ctx.pages, 1)]
                )
            elif action == "tab":
                index = int(arg) - 1
                if not 0 <= index < len(self.ctx.pages):
                    raise ValueError("Choose an existing tab number.")
                self.page = self.ctx.pages[index]
                await self.page.bring_to_front()
            elif action == "close tab":
                await page.close()
                await self.start()
            elif action in {"back", "forward", "reload"}:
                await {"back": page.go_back, "forward": page.go_forward, "reload": page.reload}[
                    action
                ](wait_until="domcontentloaded")
            elif action == "scroll":
                await page.mouse.wheel(0, 660 if arg == "down" else -660)
            elif action == "research":
                from computer.research import research, local_answer

                return await research(self, arg, local_answer)
            elif action == "read":
                return (
                    await self.summary() + "\n" + (await page.locator("body").inner_text())[:5000]
                )
            elif action == "inspect":
                controls = await page.locator(
                    'a,button,input,textarea,select,[role="button"]'
                ).evaluate_all(
                    """els=>els.filter(e=>e.getClientRects().length).slice(0,60).map(e=>[e.tagName,e.getAttribute('aria-label')||e.labels?.[0]?.innerText||e.placeholder||e.innerText||e.type].join(' ').slice(0,120))"""
                )
                return await self.summary() + "\n" + "\n".join(controls)
            elif action == "find":
                node = page.get_by_text(arg, exact=False).first
                await node.scroll_into_view_if_needed()
                return (await node.inner_text())[:1000]
            elif action in {"fill", "select"}:
                label, separator, value = arg.partition(" = ")
                if not separator:
                    raise ValueError("Use browser fill Label = text")
                field = await self.locate(label, True)
                meta = await field.evaluate(
                    "e=>[e.type,e.autocomplete,e.name,e.id,e.placeholder].join(' ')"
                )
                if SECRET.search(label + " " + meta) or "file" in meta.split():
                    raise ValueError("Enter private or file fields manually in the browser.")
                if action == "fill":
                    await field.fill(value)
                else:
                    await field.select_option(label=value)
                return f"Updated {label}."
            elif action in {"click", "submit"}:
                node = await self.locate(arg)
                kind = await node.evaluate(
                    """e=>{let a=e.closest('button,input,a')||e;return {submit:!!a.form&&a.type==='submit',link:a.href||'',type:a.type||''}}"""
                )
                if kind["type"] in {"file", "password"}:
                    raise ValueError("Handle this field manually.")
                sensitive = (
                    action == "submit"
                    or kind["submit"]
                    or SENSITIVE.search(arg + " " + kind["link"])
                )
                if sensitive:
                    if not await confirm(
                        f"Activate {arg!r} at {urlsplit(page.url).hostname}? This may submit data."
                    ):
                        return "Cancelled."
                    self.write_origin = urlsplit(page.url).hostname
                try:
                    await node.click()
                    await page.wait_for_load_state("domcontentloaded")
                    if sensitive:
                        await asyncio.sleep(0.25)
                finally:
                    self.write_origin = None
            elif action == "screenshot":
                from uuid import uuid4

                folder = Path("data/browser")
                folder.mkdir(parents=True, exist_ok=True, mode=0o700)
                path = folder / f"{uuid4().hex}.png"
                await page.screenshot(
                    path=path, mask=[page.locator("input,textarea,[contenteditable=true]")]
                )
                return f"Saved {path}."
            elif action != "start":
                raise ValueError("Unknown browser action")
            if self.blocked:
                raise ValueError(self.blocked)
            return await self.summary()
        except Exception as exc:
            if self.blocked:
                raise ValueError(self.blocked) from exc
            raise
