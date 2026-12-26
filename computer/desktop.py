"""Desktop actions use KDE services, system application launchers and the portal."""

import asyncio
import configparser
from pathlib import Path
import re

WINDOWS = {
    "maximize": "Window Maximize",
    "minimize": "Window Minimize",
    "restore": "Window Restore",
    "tile left": "Window Quick Tile Left",
    "tile right": "Window Quick Tile Right",
    "move left": "Window to Previous Screen",
    "move right": "Window to Next Screen",
    "fullscreen": "Window Fullscreen",
    "center": "Window Move Center",
    "close": "Window Close",
}
ALIASES = {
    "calculator": "org.kde.kcalc",
    "files": "org.kde.dolphin",
    "file manager": "org.kde.dolphin",
    "firefox": "org.mozilla.firefox",
    "chrome": "chromium-browser",
    "vs code": "com.microsoft.VSCode",
    "terminal": "org.kde.konsole",
    "text editor": "org.kde.kwrite",
}


def applications():
    result = {}
    for entry in sorted(Path("/usr/share/applications").glob("*.desktop")):
        parser = configparser.ConfigParser(interpolation=None, strict=False)
        try:
            parser.read(entry, encoding="utf-8")
            item = parser["Desktop Entry"]
            if (
                item.get("Type") != "Application"
                or item.getboolean("Hidden", False)
                or item.getboolean("NoDisplay", False)
                or not item.get("Name")
            ):
                continue
            result[item["Name"].casefold()] = entry.stem
            result[entry.stem.split(".")[-1].casefold()] = entry.stem
        except (configparser.Error, ValueError, KeyError, OSError):
            continue
    result.update({n: v for n, v in ALIASES.items() if v in result.values()})
    return result


async def run(*args):
    proc = await asyncio.create_subprocess_exec(
        *args,
        stdout=asyncio.subprocess.DEVNULL,
        stderr=asyncio.subprocess.DEVNULL,
        stdin=asyncio.subprocess.DEVNULL,
    )
    try:
        async with asyncio.timeout(10):
            if await proc.wait():
                raise RuntimeError(f"{args[0]} could not complete the action.")
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()


class Desktop:
    def __init__(self):
        self.bus = None
        self.portal = None

    async def kde(self, member, signature="", body=None, target="windows"):
        from dbus_next.aio import MessageBus
        from computer.portal import call

        if not self.bus:
            self.bus = await MessageBus().connect()
        dest, path, iface = {
            "windows": ("org.kde.KWin", "/WindowsRunner", "org.kde.krunner1"),
            "shortcuts": (
                "org.kde.kglobalaccel",
                "/component/kwin",
                "org.kde.kglobalaccel.Component",
            ),
            "kwin": ("org.kde.KWin", "/KWin", "org.kde.KWin"),
        }[target]
        return await call(self.bus, dest, path, iface, member, signature, body)

    async def close(self):
        if self.portal:
            await self.portal.close()
        if self.bus:
            self.bus.disconnect()
            self.bus = None

    async def perform(self, action, arg, confirm):
        if action == "apps":
            return ", ".join(sorted(applications()))
        if action == "launch":
            entry = applications().get(arg.casefold())
            if not entry:
                raise ValueError("No matching system application. Say list apps.")
            await run("gtk-launch", entry)
            return f"Launched {arg}."
        if action == "volume":
            if arg in {"mute", "unmute"}:
                await run(
                    "wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "1" if arg == "mute" else "0"
                )
            else:
                level = int(arg)
                if not 0 <= level <= 100:
                    raise ValueError("Volume must be between 0 and 100.")
                await run("wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{level}%")
            return f"Audio set to {arg}."
        if action in {"windows", "focus"}:
            (matches,) = await self.kde("Match", "s", ["windows " + arg])
            if action == "windows":
                return "\n".join(m[1] for m in matches) or "No matching windows."
            found = [m for m in matches if arg.casefold() in m[1].casefold()]
            for _ in range(15):
                if found:
                    break
                await asyncio.sleep(0.2)
                (matches,) = await self.kde("Match", "s", ["windows " + arg])
                found = [m for m in matches if arg.casefold() in m[1].casefold()]
            if len(found) != 1:
                raise ValueError("Use a unique window title. Say list windows.")
            await self.kde("Run", "ss", [found[0][0], ""])
            return f"Focused {found[0][1]}."
        if action == "window":
            if arg == "close" and not await confirm("Close the focused window?"):
                return "Cancelled."
            await self.kde("invokeShortcut", "s", [WINDOWS[arg]], "shortcuts")
            return f"Requested {arg}."
        if action == "desktop":
            await self.kde("showDesktop", "b", [arg == "show"], "kwin")
            return "Desktop visibility updated."
        if action == "disconnect":
            await self.close()
            return "Desktop input disconnected."
        if not self.portal:
            from computer.portal import Portal

            self.portal = Portal()
        await self.portal.connect()
        if action == "connect":
            return "Desktop input connected."
        if action == "move":
            dx, dy = map(int, arg.split())
            if max(abs(dx), abs(dy)) > 5000:
                raise ValueError("Move up to 5000 pixels at a time.")
            await self.portal.notify("PointerMotion", "dd", float(dx), float(dy))
        elif action == "scroll":
            await self.portal.notify("PointerAxisDiscrete", "ui", 0, 3 if arg == "down" else -3)
        elif action == "click":
            await self.portal.click(arg)
        elif action == "press":
            keys = re.split(r"[ +]+", arg.lower())
            if any(k in keys for k in ("enter", "return", "delete", "f4")):
                if not await confirm(f"Press {arg!r} in the focused app?"):
                    return "Cancelled."
            await self.portal.keys(keys)
        elif action == "type":
            await self.portal.type_text(arg)
        else:
            raise ValueError("Unknown desktop action")
        return f"Desktop {action} complete."
