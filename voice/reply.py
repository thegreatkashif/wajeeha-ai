"""Show text as it arrives and overlap first-sentence speech with generation."""

import asyncio
import re
from rich.text import Text


class Reply:
    def __init__(self, console, speak=None, prepare=None):
        self.prepare = prepare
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
            text = self.text.lstrip()
            sentence = re.match(r"^([^\n`\[\]<>:/]{3,}?(?:[!?۔؟](?=\s|$)|\.(?=\s)))", text)
            # A complete clause can be synthesized while the model is still
            # writing a long sentence. Wait for a word after the separator.
            if self.prepare and not sentence:
                clause = re.match(r"^([^\n`\[\]<>:/.!?۔؟]{10,100}?[،,;؛])\s+\S", text)
                if clause and len(clause[1].split()) >= 5:
                    sentence = clause
            if sentence:
                self.first = sentence[1]
                self.playback = asyncio.create_task(asyncio.to_thread(self.speak, self.first))

    async def finish(self, answer=None):
        if self.text:
            self.console.print()
        elif answer:
            self.console.print(Text(f"wajeeha> {answer}"))
        if self.speak and self.prepare and answer and not self.playback:
            from voice.speech_cache import ready_opening

            self.first = ready_opening(answer)
            if self.first:
                self.playback = asyncio.create_task(asyncio.to_thread(self.speak, self.first))
        rest = answer.removeprefix(self.first).strip() if answer else ""
        if self.playback:
            if self.prepare and rest and not self.playback.done():
                # Render the next part while the first part is actually playing.
                await asyncio.gather(self.playback, asyncio.to_thread(self.prepare, rest))
            else:
                await self.playback
        if self.speak and rest:
            await asyncio.to_thread(self.speak, rest)
