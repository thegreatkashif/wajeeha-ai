import asyncio
from datetime import datetime
from io import BytesIO, StringIO

import pytest
from rich.console import Console

from brain.quick import conversational, quick_answer
from voice.capture import FRAME, utterance
from voice.reply import Reply


def test_local_answers_use_device_time_and_enabled_tools():
    now = datetime(2026, 12, 26, 0, 5)
    assert quick_answer("What time is it?", set(), now) == "It's 12:05 AM."
    assert "December 26, 2026" in quick_answer("What's the date?", set(), now)
    assert "smart home" not in quick_answer("What can you do?", {"coding"})
    assert quick_answer("What time is it in Paris?", set(), now) is None


@pytest.mark.parametrize("goal", [
    "What is my name?", "What is stored in memory?", "What is the weather?",
    "Open the file", "Explain my project", "Remember this", "What is the password?",
])
def test_tools_stay_on_planner(goal):
    assert not conversational(goal)


def test_capture_stops_on_silence_after_speech_only():
    class Voice:
        def is_speech(self, frame, rate):
            assert rate == 16000
            return bool(frame[0])

    quiet = bytes(FRAME)
    voice = bytes([1]) * FRAME
    data = quiet * 50 + voice * 15 + quiet * 12 + voice * 10
    result = utterance(BytesIO(data + quiet * 200), 6, vad=Voice())
    assert result == data + quiet * 19
    assert len(utterance(BytesIO(voice * 100), 1, vad=Voice())) == FRAME * 50


@pytest.mark.asyncio
async def test_first_sentence_plays_once_before_generation_finishes():
    spoken = []
    output = StringIO()
    reply = Reply(Console(file=output), spoken.append)
    reply.token("Ice floats.")
    reply.token(" It is")
    await asyncio.wait_for(reply.playback, timeout=3)
    assert spoken == ["Ice floats."]
    reply.token(" less dense.")
    await reply.finish("Ice floats. It is less dense.")
    assert spoken == ["Ice floats.", "It is less dense."]
    assert output.getvalue().strip() == "wajeeha> Ice floats. It is less dense."
