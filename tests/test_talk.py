import subprocess
import pytest
from types import SimpleNamespace

from typer.testing import CliRunner

import cli
from voice import session, multilingual, studio_voice


@pytest.fixture(autouse=True)
def isolated_speech(monkeypatch, tmp_path):
    # Tests stub the listener regardless of which local models are installed.
    monkeypatch.setattr(multilingual, "WhisperListener", lambda path, language: session.Listener(path))
    monkeypatch.setattr(studio_voice, "STORE", tmp_path / "studio")

    def forbid_audio(*args, **kwargs):
        raise AssertionError("Live microphone in a unit test")

    monkeypatch.setattr(session, "microphone", forbid_audio)
    monkeypatch.setattr(multilingual, "microphone", forbid_audio)



def test_talk_skips_silence_and_shares_context(monkeypatch):
    goals = []
    replies = []
    phrases = iter(["", "hello"])

    async def respond(goal, **kwargs):
        goals.append(goal)
        return f"Reply {len(goals)}"

    async def build(config, confirm_plan):
        assert confirm_plan is cli._confirm
        assert config.llm.providers["ollama"].model == "test"
        assert not config.memory.semantic.enabled
        return SimpleNamespace(handle_goal=respond)

    monkeypatch.setattr(cli, "_build_orchestrator", build)
    monkeypatch.setattr(session, "Listener", lambda _: SimpleNamespace(listen=lambda _: next(phrases)))
    monkeypatch.setattr(session, "speak", replies.append)
    result = CliRunner().invoke(cli.app, ["talk", "--model", "test"], input="\n\nfollow up\n/quit\n")
    assert result.exit_code == 0, result.exception
    assert goals == ["hello", "follow up"]
    assert replies == ["Reply 1", "Reply 2"]
    assert "Heard: hello" in result.output


def test_voice_uses_stdin_and_keeps_tool_output_on_screen(monkeypatch):
    monkeypatch.setattr("voice.neural.play", lambda text: (_ for _ in ()).throw(FileNotFoundError()))
    calls = []
    monkeypatch.setattr(subprocess, "run", lambda args, **kw: calls.append((args, kw)))
    session.speak("--help")
    session.speak("[coding.read_file] secret")
    assert "--help" not in calls[0][0]
    assert calls[0][1]["input"] == "--help"
    assert "secret" not in calls[1][1]["input"]


def test_mic_failure_allows_typed_chat(monkeypatch):
    async def reply(goal, **kwargs):
        return "typed reply"

    async def build(*args, **kwargs):
        return SimpleNamespace(handle_goal=reply)

    def missing(*args):
        raise FileNotFoundError("missing model")

    monkeypatch.setattr(cli, "_build_orchestrator", build)
    monkeypatch.setattr(session, "Listener", missing)
    result = CliRunner().invoke(cli.app, ["talk", "--mute"], input="\nhello\n/quit\n")
    assert result.exit_code == 0
    assert "missing model" in result.output and "typed reply" in result.output


def test_wake_rearms_after_silence_and_reply(monkeypatch):
    monkeypatch.setattr("voice.neural.warm_up", lambda: None)
    events = []
    captures = iter([b"", b"command", None])

    class FakeWake:
        def listen(self, seconds, on_wake, listener):
            events.append("listen")
            data = next(captures)
            if data is None:
                raise OSError("device removed")
            on_wake()
            return listener.transcribe(data)

    async def respond(goal, **kwargs):
        events.append(goal)
        return "reply"

    async def build(config, confirm_plan):
        assert confirm_plan is cli._confirm
        return SimpleNamespace(handle_goal=respond)

    monkeypatch.setattr(cli, "_build_orchestrator", build)
    monkeypatch.setattr("voice.wake.WakeWord", FakeWake)
    monkeypatch.setattr(session, "Listener", lambda _: SimpleNamespace(transcribe=bytes.decode))
    monkeypatch.setattr("voice.neural.play", events.append)
    result = CliRunner().invoke(cli.app, ["talk", "--wake"])
    assert "device removed" in result.output
    assert events == ["listen", "listen", "command", "reply", "listen"]


def test_neural_playback_uses_screen_safe_text(monkeypatch):
    replies = []
    monkeypatch.setattr("voice.neural.play", replies.append)
    session.speak("[coding.read_file] secret")
    session.speak("Hello **there**")
    assert replies == ["I've put the result on screen.", "Hello there"]


def test_voice_chat_switch_keeps_one_brain_and_silences_chat(monkeypatch):
    turns, audio, builds = [], [], []
    heard = iter(["switch to chat", "follow up", "/chat"])

    class Detector:
        def listen(self, seconds, on_wake, listener):
            return next(heard)

    async def respond(goal, **kwargs):
        turns.append(goal)
        return f"Turn {len(turns)}"

    async def build(*args, **kwargs):
        builds.append(True)
        return SimpleNamespace(handle_goal=respond)

    monkeypatch.setattr(cli, "_build_orchestrator", build)
    monkeypatch.setattr(session, "Listener", lambda _: SimpleNamespace())
    monkeypatch.setattr("voice.wake.WakeWord", Detector)
    monkeypatch.setattr("voice.neural.warm_up", lambda: None)
    monkeypatch.setattr(session, "speak", audio.append)
    result = CliRunner().invoke(cli.app, ["talk", "--wake"],
                                input="first question\n/voice\nlast question\n/quit\n")
    assert result.exit_code == 0, result.exception
    assert turns == ["first question", "follow up", "last question"]
    assert builds == [True]
    assert audio == ["Turn 2"]


def test_chat_never_opens_microphone_on_empty_line(monkeypatch):
    async def build(*args, **kwargs):
        return SimpleNamespace()

    def forbidden(*args):
        raise AssertionError("Microphone opened")

    monkeypatch.setattr(cli, "_build_orchestrator", build)
    monkeypatch.setattr(session, "Listener", forbidden)
    result = CliRunner().invoke(cli.app, ["talk", "--chat"], input="\n/quit\n")
    assert result.exit_code == 0
    assert "Recording unavailable" not in result.output
