"""Only explicit user instructions enter this parser. Never parse page or model text."""

from dataclasses import dataclass
import re
from computer.browser import canonical
from computer.desktop import WINDOWS, applications


@dataclass(frozen=True)
class Action:
    target: str
    name: str
    value: str = ""


SITES = {
    "youtube": "www.youtube.com",
    "google": "www.google.com",
    "github": "github.com",
    "wikipedia": "www.wikipedia.org",
    "gmail": "mail.google.com",
    "reddit": "www.reddit.com",
    "you tube": "www.youtube.com",
    "git hub": "github.com",
}
ALIASES = {
    "کیلکولیٹر کھولو": "open calculator",
    "براؤزر کھولو": "browser start",
    "ٹیب دکھاؤ": "browser tabs",
    "ونڈوز دکھاؤ": "list windows",
    "آواز بند کرو": "mute volume",
    "open the browser": "browser start",
    "open web browser": "browser start",
    "show tabs": "browser tabs",
    "new tab": "browser new",
    "close tab": "browser close tab",
    "read the page": "browser read",
    "read this page": "browser read",
    "go back": "browser back",
    "go forward": "browser forward",
    "refresh page": "browser reload",
    "close browser": "browser close",
    "open browser": "browser start",
    "list tabs": "browser tabs",
    "show windows": "list windows",
    "/connect": "desktop connect",
    "/disconnect": "desktop disconnect",
    "click": "desktop click left",
    "right click": "desktop click right",
    "left click": "desktop click left",
    "mute volume": "desktop volume mute",
    "unmute volume": "desktop volume unmute",
}


def parse_one(raw):
    raw = re.sub(r"^(?:please |can you |could you )", "", raw.strip(), flags=re.I)
    lower = raw.casefold().rstrip(".!?۔")
    raw = ALIASES.get(lower, raw)
    lower = raw.casefold()
    web = "browser"
    desk = "desktop"

    def match(pattern):
        return re.fullmatch(pattern, raw, re.I)

    if lower in {"list apps", "list windows", "show desktop", "hide desktop"}:
        verb, obj = lower.split()
        return Action(desk, obj, "" if verb == "list" else verb)
    if m := match(r"(?:open|launch|start) (?:the )?(.+)"):
        target = m[1].casefold().rstrip(".")
        if target in applications():
            return Action(desk, "launch", target)
    if m := match(r"(?:open|visit|go to|browser open|browse to) (.+)"):
        name = re.sub(r" dot ", ".", m[1].casefold().rstrip("."))
        if name in SITES or "." in name or "://" in name or lower.startswith("browser "):
            return Action(
                web, "open", canonical(SITES.get(name, re.sub(r" dot ", ".", m[1].rstrip("."))))
            )
    if m := match(r"(?:search (?:the )?web for|web search|google|search for|browser search) (.+)"):
        return Action(web, "search", m[1])
    if m := match(r"(?:focus|switch to)(?: window)? (.+)"):
        return Action(desk, "focus", m[1])
    if m := match(
        r"(?:desktop )?(maximize|minimize|restore|fullscreen|center|close|tile left|tile right|move left|move right)(?: (?:the )?(?:current )?window)"
    ):
        return Action(desk, "window", m[1].lower())
    if m := match(
        r"(?:set (?:the )?volume (?:to )?|volume |desktop volume )(\d{1,3}|mute|unmute)(?:%| percent)?"
    ):
        return Action(desk, "volume", m[1].lower())
    if m := match(
        r"(?:desktop )?move (?:the )?(?:mouse|pointer) (left|right|up|down) (\d+)(?: pixels)?"
    ):
        dx, dy = {"left": (-1, 0), "right": (1, 0), "up": (0, -1), "down": (0, 1)}[m[1].lower()]
        return Action(desk, "move", f"{dx * int(m[2])} {dy * int(m[2])}")
    if m := match(r"desktop (connect|disconnect)"):
        return Action(desk, m[1].lower())
    if m := match(r"desktop window (.+)"):
        if m[1].lower() in WINDOWS:
            return Action(desk, "window", m[1].lower())
    if m := match(r"desktop (type|press|click|move|scroll|launch) (.+)"):
        name = m[1].lower()
        value = m[2] if name == "type" else m[2].lower()
        if name == "click" and value not in {"left", "right", "middle"}:
            raise ValueError("Use desktop click left, right or middle.")
        if name == "scroll" and value not in {"up", "down"}:
            raise ValueError("Choose up or down.")
        return Action(desk, name, value)
    if m := match(r"(?:browser )?scroll (up|down)"):
        return Action(web, "scroll", m[1].lower())
    if m := match(
        r"browser (start|tabs|read|inspect|back|forward|reload|new|close tab|close|screenshot)"
    ):
        return Action(web, m[1].lower())
    if m := match(r"browser (?:research|answer) (.+)"):
        return Action(web, "research", m[1])
    if m := match(r"(?:browser )?fill (.+?) with (.+)"):
        return Action(web, "fill", f"{m[1]} = {m[2]}")
    if m := match(r"(?:browser )?(click|submit|find|fill|select|tab) (.+)"):
        if not lower.startswith("browser ") and m[1].lower() not in {"click", "tab"}:
            return None
        return Action(web, m[1].lower(), m[2])
    return None


def parse(raw):
    explicit = raw.startswith("/computer ")
    if explicit:
        raw = raw[10:]
    parts = re.split(r"\s+(?:and then|then|&&)\s+", raw, flags=re.I)
    first = parse_one(parts[0])
    if not first:
        if explicit or raw.lower().startswith(("desktop ", "browser ")):
            raise ValueError("Unknown computer command. Type /computer for examples.")
        return []
    if len(parts) > 12:
        raise ValueError("Limit a sequence to 12 actions.")
    actions = [first]
    for part in parts[1:]:
        action = parse_one(part)
        if not action:
            raise ValueError("Unrecognized step. Nothing ran. Type /computer for examples.")
        actions.append(action)
    return actions
