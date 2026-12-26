"""A dedicated event loop keeps browser routes alive while the CLI waits for speech."""

import asyncio
import threading
from computer.browser import Browser
from computer.commands import parse
from computer.desktop import Desktop
from computer.routines import Routines

HELP = """Computer controls  ·  /pause disables them, /resume restores them
open calculator  ·  list apps  ·  list windows  ·  focus KCalc  ·  minimize window
set volume to 30  ·  show desktop  ·  hide desktop
/connect  ·  move mouse right 40  ·  desktop click left  ·  desktop type hello
desktop press ctrl+l  ·  desktop scroll down  ·  /disconnect
open wikipedia.org  ·  search the web for local weather  ·  browser inspect
browser click About  ·  browser fill Search = trees  ·  browser select Language = English
browser submit Search  ·  browser read  ·  browser find History  ·  browser screenshot
browser tabs  ·  browser new  ·  browser tab 1  ·  browser close tab  ·  browser close
browser research What does the documentation recommend?
/save morning = open calculator then open wikipedia.org
run routine morning  ·  /routines  ·  /forget routine morning
Chain steps with “then”. Keyboard input goes to the focused window."""


class Computer:
    def __init__(self, confirm, audit, options):
        self.routines = Routines()
        self.confirm = confirm
        self.audit = audit
        self.options = options
        self.desktop = Desktop()
        self.browser = Browser(options.headless, options.web_hosts)
        self.enabled = options.enabled
        self.thread = None
        self.loop = None

    def start(self):
        if self.thread:
            return
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(
            target=self.loop.run_forever, name="wajeeha-computer", daemon=True
        )
        self.thread.start()

    async def close(self):
        if self.thread:

            async def release():
                try:
                    await self.desktop.close()
                finally:
                    await self.browser.close()

            try:
                await asyncio.wait_for(
                    asyncio.wrap_future(asyncio.run_coroutine_threadsafe(release(), self.loop)), 12
                )
            finally:
                self.loop.call_soon_threadsafe(self.loop.stop)
                self.thread.join(2)
                if not self.thread.is_alive():
                    self.loop.close()
                self.loop = self.thread = None

    def log(self, event, tool):
        if self.audit:
            self.audit.log(event, tool)

    async def execute(self, goal, announce):
        if goal in {"/computer", "/help"}:
            return HELP
        if goal in {"/pause", "pause computer control"}:
            self.enabled = False
            self.browser.allowed = set(self.browser.initial_hosts)
            await self.close()
            return "Computer controls paused. Use /resume."
        if goal == "/resume":
            self.enabled = True
            return "Computer controls resumed."
        try:
            message, goal = self.routines.handle(goal)
            if message:
                return message
            actions = parse(goal)
        except ValueError as exc:
            return str(exc)
        if not actions:
            return None
        if not self.enabled:
            return "Computer controls are paused. Use /resume."
        owner = asyncio.get_running_loop()
        self.start()
        answers = []
        for action in actions:
            name = action.target + "." + action.name

            async def confirm(prompt):
                async def review():
                    accepted = await self.confirm(prompt)
                    self.log("approved" if accepted else "denied", name)
                    return accepted

                return await asyncio.wrap_future(asyncio.run_coroutine_threadsafe(review(), owner))

            worker = self.desktop if action.target == "desktop" else self.browser
            self.log("attempt", name)
            announce(name)
            try:
                pending = asyncio.run_coroutine_threadsafe(
                    worker.perform(action.name, action.value, confirm), self.loop
                )
                result = await asyncio.wait_for(
                    asyncio.wrap_future(pending), 300 if action.name == "research" else 110
                )
                self.log("returned", name)
                answers.append(result)
                if result.startswith(("Cancelled.", "Page returned HTTP")):
                    break
            except Exception as exc:
                self.log("failed", name)
                if isinstance(exc, (ValueError, PermissionError, RuntimeError)):
                    msg = str(exc)[:240]
                elif isinstance(exc, ImportError):
                    msg = "Install requirements-computer.txt to enable this action."
                else:
                    msg = (
                        f"{type(exc).__name__}. Check the session, site access and visible target."
                    )
                answers.append(f"Stopped at {name}. {msg}")
                break
        return "\n".join(answers)
