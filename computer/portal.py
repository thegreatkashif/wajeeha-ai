"""One revocable keyboard/pointer session through the Wayland desktop portal."""

import asyncio
import secrets
from dbus_next import Message, MessageType, Variant
from dbus_next.aio import MessageBus

BUS = "org.freedesktop.portal.Desktop"
ROOT = "/org/freedesktop/portal/desktop"
REMOTE = "org.freedesktop.portal.RemoteDesktop"
REQUEST = "org.freedesktop.portal.Request"
SESSION = "org.freedesktop.portal.Session"


async def call(bus, dest, path, interface, member, signature="", body=None):
    reply = await asyncio.wait_for(
        bus.call(
            Message(
                destination=dest,
                path=path,
                interface=interface,
                member=member,
                signature=signature,
                body=body or [],
            )
        ),
        10,
    )
    if not reply or reply.message_type == MessageType.ERROR:
        raise RuntimeError(f"{member} unavailable or refused by the desktop")
    return reply.body


class Portal:
    def __init__(self):
        self.bus = None
        self.session = ""
        self.waiting = {}

    def signal(self, msg):
        if msg.message_type != MessageType.SIGNAL:
            return
        if msg.interface == REQUEST and msg.member == "Response":
            future = self.waiting.get(msg.path)
            if future and not future.done():
                future.set_result(msg.body)
        if msg.interface == SESSION and msg.member == "Closed" and msg.path == self.session:
            self.session = ""

    async def request(self, name, signature, args, options):
        token = "w" + secrets.token_hex(10)
        options["handle_token"] = Variant("s", token)
        owner = self.bus.unique_name.lstrip(":").replace(".", "_")
        path = f"{ROOT}/request/{owner}/{token}"
        future = asyncio.get_running_loop().create_future()
        self.waiting[path] = future
        try:
            (handle,) = await call(
                self.bus, BUS, ROOT, REMOTE, name, signature + "a{sv}", args + [options]
            )
            if handle != path:
                self.waiting[handle] = future
            code, result = await asyncio.wait_for(future, 90)
            if code:
                raise PermissionError("KDE declined the input session.")
            return result
        finally:
            self.waiting = {k: v for k, v in self.waiting.items() if v is not future}

    async def connect(self):
        if self.session:
            return
        await self.close()
        self.bus = await MessageBus().connect()
        self.bus.add_message_handler(self.signal)
        try:
            await call(
                self.bus,
                "org.freedesktop.DBus",
                "/org/freedesktop/DBus",
                "org.freedesktop.DBus",
                "AddMatch",
                "s",
                [f"type='signal',sender='{BUS}',path_namespace='{ROOT}'"],
            )
            session = await self.request(
                "CreateSession",
                "",
                [],
                {"session_handle_token": Variant("s", "w" + secrets.token_hex(10))},
            )
            self.session = session["session_handle"].value
            await self.request("SelectDevices", "o", [self.session], {"types": Variant("u", 3)})
            result = await self.request("Start", "os", [self.session, ""], {})
            if result["devices"].value & 3 != 3:
                raise PermissionError("Keyboard and pointer permission required.")
        except BaseException:
            await self.close()
            raise

    async def close(self):
        if self.bus:
            try:
                if self.session:
                    await call(self.bus, BUS, self.session, SESSION, "Close")
            except (RuntimeError, OSError, TimeoutError):
                pass
            finally:
                self.bus.disconnect()
                self.bus = None
                self.session = ""

    async def notify(self, name, sig, *args):
        if not self.session:
            raise PermissionError("Input session ended. Use /connect to reconnect.")
        await call(
            self.bus, BUS, ROOT, REMOTE, "Notify" + name, "oa{sv}" + sig, [self.session, {}, *args]
        )

    async def click(self, button):
        code = {"left": 272, "right": 273, "middle": 274}[button]
        await self.notify("PointerButton", "iu", code, 1)
        await self.notify("PointerButton", "iu", code, 0)

    async def keys(self, names):
        syms = {
            "ctrl": 0xFFE3,
            "control": 0xFFE3,
            "shift": 0xFFE1,
            "alt": 0xFFE9,
            "super": 0xFFEB,
            "enter": 0xFF0D,
            "return": 0xFF0D,
            "space": 32,
            "tab": 0xFF09,
            "escape": 0xFF1B,
            "esc": 0xFF1B,
            "backspace": 0xFF08,
            "delete": 0xFFFF,
            "home": 0xFF50,
            "end": 0xFF57,
            "left": 0xFF51,
            "right": 0xFF53,
            "up": 0xFF52,
            "down": 0xFF54,
            "pageup": 0xFF55,
            "pagedown": 0xFF56,
            **{f"f{i}": 0xFFBD + i for i in range(1, 13)},
        }
        codes = [ord(n) if len(n) == 1 and n.isascii() else syms.get(n) for n in names]
        if None in codes or not 1 <= len(codes) <= 5:
            raise ValueError("Unknown shortcut. Try ctrl+l or alt+tab.")
        depressed = []
        try:
            for code in codes:
                await self.notify("KeyboardKeysym", "iu", code, 1)
                depressed.append(code)
        finally:
            for code in reversed(depressed):
                await self.notify("KeyboardKeysym", "iu", code, 0)

    async def type_text(self, text):
        if not text.isprintable() or len(text) > 1000:
            raise ValueError("Use one line up to 1000 characters.")
        for ch in text:
            code = ord(ch) if ord(ch) <= 255 else 0x01000000 + ord(ch)
            await self.notify("KeyboardKeysym", "iu", code, 1)
            await self.notify("KeyboardKeysym", "iu", code, 0)
