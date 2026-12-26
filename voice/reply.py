"""Show text as it arrives and overlap first-sentence speech with generation."""
import asyncio
import re
from rich.text import Text


class Reply:
    def __init__(self, console, speak=None):
        self.console = console
        self.speak = speak
        self.text = ""
        self.first = ""
        self.playback = None

    def token(self, token):
        if not self.text:
            from brain.diagnostics import mark
            mark("first token")
            self.console.print(Text("wajeeha> ", style="bold magenta"), end="")
        self.console.print(Text(token), end="", soft_wrap=True)
        self.text += token
        if self.speak and not self.playback and len(self.text) < 300:
            sentence = re.match(r"^([^\n`\[\]<>:/]{4,}?[.!?۔؟])\s+\S", self.text.strip())
            if sentence:
                self.first = sentence[1]
                self.playback = asyncio.create_task(asyncio.to_thread(self.speak, self.first))

    async def finish(self, answer=None):
        if self.text:
            self.console.print()
        elif answer:
            self.console.print(Text(f"wajeeha> {answer}"))
        if self.playback:
            await self.playback
        if self.speak and answer:
            rest = answer.removeprefix(self.first).strip()
            if rest:
                await asyncio.to_thread(self.speak, rest)
