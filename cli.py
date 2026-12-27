from __future__ import annotations

import asyncio
import os
import logging
import json
import sys
import subprocess
import signal
from pathlib import Path

import typer
from rich.console import Console

from rich.prompt import Confirm
from rich.text import Text

from agents.base_agent import BaseAgent
from agents.coding_agent import CodingAgent
from agents.home_agent import HomeAgent
from brain.audit import Audit
from brain.llm_router import LLMRouter
from brain.orchestrator import ConfirmFn, Orchestrator
from config.settings import AppConfig, ensure_runtime_dirs, get_config, get_secrets
from memory.long_term import LongTermMemory
from memory.semantic import DisabledSemanticMemory, SemanticMemory
from memory.short_term import ShortTermMemory
from agents.memory_agent import MemoryAgent
from agents.organizer import Organizer
from agents.documents import Documents

app = typer.Typer(add_completion=False)
console = Console()


class EventFormatter(logging.Formatter):
    def format(self, record):
        return json.dumps({"time": record.created, "level": record.levelname,
                           "source": record.name, "event": str(record.msg)[:120]})


def _setup_logging(level: str) -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(EventFormatter())
    logging.basicConfig(level=level, handlers=[handler])


async def _confirm(prompt: str) -> bool:
    # Keep stdin on the interruptible main thread.
    if not sys.stdin.isatty():
        return False
    return Confirm.ask(Text(prompt, style="yellow"), default=False)


async def _announce_local(prompt: str) -> bool:
    """Session policy for the local owner only. Never used by web handlers."""
    console.print(Text("Automatic local action · " + prompt, style="yellow"))
    return True


async def _build_orchestrator(
    config: AppConfig | None = None, confirm_plan: ConfirmFn | None = None,
) -> Orchestrator:
    config = config or get_config()
    secrets = get_secrets()
    ensure_runtime_dirs(config)
    if config.security.daily_backup:
        from brain.recovery import daily
        from config.settings import CONFIG_PATH
        daily(Path(config.memory.long_term.db_path), CONFIG_PATH, Path("backups"))
    _setup_logging(config.logging.level)

    llm_router = LLMRouter(config, secrets)
    short_term = ShortTermMemory(max_turns=config.memory.short_term.max_turns)
    long_term = LongTermMemory(db_path=config.memory.long_term.db_path)
    semantic = (SemanticMemory(
        chroma_path=config.memory.semantic.chroma_path,
        collection_name=config.memory.semantic.collection_name,
        embedding_model=config.memory.semantic.embedding_model,
    ) if config.memory.semantic.enabled else DisabledSemanticMemory())

    audit = Audit(Path(config.logging.log_dir))
    async def approve(prompt):
        decision = await (confirm_plan or _confirm)(prompt)
        audit.log("approved" if decision else "denied")
        return decision
    agents: list[BaseAgent] = []
    
    agents.append(MemoryAgent(long_term, confirm_fn=approve))

    storage = Path(config.memory.long_term.db_path).parent
    if config.local.organizer:
        agents.append(Organizer(storage / "organizer.sqlite3",config.local.timezone))
    if config.local.documents:
        agents.append(Documents(Path(config.agents.coding.workspace_root),storage / "documents.sqlite3"))

    if config.agents.coding.enabled:
        agents.append(
            CodingAgent(
                workspace_root=config.agents.coding.workspace_root,
                memory_mb=config.agents.coding.memory_mb,
                timeout=config.agents.coding.timeout_seconds,
                output_limit=config.agents.coding.output_bytes,
                safe_shell_commands=config.agents.coding.safe_shell_commands,
                require_confirmation_for_writes=config.agents.coding.require_confirmation_for_writes,
                confirm_fn=approve,
            )
        )

    from agents.integrations import Integrations
    optional = Integrations(config.integrations, config.agents.coding.workspace_root, approve)
    if optional.tools:
        agents.append(optional)

    if config.security.allow_home and config.agents.home.enabled:
        if not secrets.home_assistant_token:
            console.print(
                "[yellow]HOME_ASSISTANT_TOKEN not set — home agent disabled for this session.[/yellow]"
            )
        else:
            agents.append(
                HomeAgent(
                    base_url=config.agents.home.home_assistant.base_url,
                    token=secrets.home_assistant_token,
                    default_room=config.agents.home.default_room,
                    confirm_fn=approve,
                )
            )

    return Orchestrator(
        confirm_plan=approve,
        automatic_local=config.security.automatic_local,
        announce=lambda name: console.print(Text(f"Running {name}", style="cyan")),
        audit=audit,
        llm_router=llm_router,
        short_term=short_term,
        long_term=long_term,
        semantic=semantic,
        agents=agents,
        max_retries_per_step=config.planner.max_retries_per_step,
        max_plan_steps=config.planner.max_plan_steps,
    )


@app.command()
def doctor():
    """Check local models, audio dependencies, system resources and Ollama."""
    from brain.diagnostics import health
    for name, status in health(get_config()).items():
        console.print(Text(f"{name:26} {status}"))


@app.command()
def evaluate():
    """Measure synthetic plan selection without executing tools."""
    from brain.evaluate import evaluate as cases
    async def run_cases():
        failures = 0
        async for goal, passed in cases():
            console.print(Text(f"{'PASS' if passed else 'FAIL'}  {goal}"))
            failures += int(not passed)
        return failures
    if asyncio.run(run_cases()):
        raise typer.Exit(1)


@app.command()
def workflow(source: Path, seconds: int = typer.Option(120,min=1,max=900)):
    """Approve and run or resume a local JSON plan."""
    from brain.workflow import run_file
    async def execute():
        brain=await _build_orchestrator()
        folder=Path(get_config().memory.long_term.db_path).parent
        result=await run_file(brain,source,folder/"workflows.sqlite3",seconds)
        console.print(Text(result))
    asyncio.run(execute())


@app.command()
def dashboard(port: int = typer.Option(8765, min=1024, max=65535)):
    """Open the loopback-only web console using its private link."""
    from dashboard.server import serve
    serve(port, _build_orchestrator)


@app.command()
def reminders(once: bool = False):
    """Run local notification delivery. Use --once for a periodic systemd job."""
    import time
    from datetime import datetime
    cfg = get_config()
    if not cfg.local.organizer:
        raise typer.Exit(1)
    store=Organizer(Path(cfg.memory.long_term.db_path).parent/"organizer.sqlite3",cfg.local.timezone)
    while True:
        hour=datetime.now(store.zone).hour
        start,end=cfg.local.quiet_start,cfg.local.quiet_end
        quiet=start<=hour<end if start<=end else hour>=start or hour<end
        if not quiet:
            for item in store.due(time.time()):
                subprocess.run(["notify-send","--","Wajeeha",item["label"]],check=True,timeout=5)
                store.delivered(item,time.time())
        if once:
            return
        time.sleep(30)


@app.command()
def stop():
    """Signal every local talk session to stop."""
    from brain.stop import stop_all
    console.print(f"Signalled {stop_all()} sessions.")


@app.command()
def backup():
    """Create a versioned encrypted snapshot of the configuration and SQLite data."""
    from getpass import getpass
    from brain.recovery import snapshot
    from config.settings import CONFIG_PATH
    password = getpass("Backup passphrase: ")
    if password != getpass("Confirm passphrase: "):
        raise typer.BadParameter("Passphrases differ")
    db = Path(get_config().memory.long_term.db_path)
    console.print(str(snapshot(db, CONFIG_PATH, Path("backups"), password)))


@app.command()
def restore(archive: Path, destination: Path):
    """Validate and restore to a new directory without replacing live data."""
    from getpass import getpass
    from brain.recovery import restore as recover
    recover(archive, destination, getpass("Backup passphrase: "))
    console.print("Snapshot verified and restored.")


@app.command()
def verify_audit():
    """Verify local audit record integrity."""
    if not Audit(Path(get_config().logging.log_dir)).verify():
        raise typer.Exit(1)
    console.print("Audit chain verified.")


@app.command()
def talk(
    model: str = typer.Option(None, help="Override the configured Ollama model."),
    speech_model: Path = Path("data/vosk-model-small-en-us-0.15"),
    seconds: int = typer.Option(6, min=1, max=30),
    mute: bool = False,
    timings: bool = typer.Option(False, "--timings", help="Show cumulative local stage timings."),
    barge_in: bool = typer.Option(False, "--barge-in", help="Headphones only. Listen during streamed replies."),
    headless: bool = typer.Option(False, "--headless", help="Use an invisible Chromium window."),
    hands_free: bool = typer.Option(False, "--hands-free/--review", help="Announce local actions and proceed without interactive confirmation."),
    chat_only: bool = typer.Option(False, "--chat", help="Start in silent text chat."),
    language: str = typer.Option("", "--language", help="en, ur or auto. Defaults to auto with local Whisper."),
    pause_ms: int = typer.Option(380, min=200, max=2000, help="Silence before ending a turn."),
    wake: bool = typer.Option(False, "--wake", help="Listen locally for Hey Wajeeha until Ctrl+C."),
) -> None:
    """Press Enter to record or type a message. Uses Ollama and SQLite."""
    from voice.session import Listener, speak as read_aloud
    from voice.reply import Reply

    async def session():
        from computer.session import Computer
        config = get_config().model_copy(deep=True)
        config.computer.headless = headless or config.computer.headless
        config.memory.semantic.enabled = False
        config.logging.level = "WARNING"
        config.llm.default_provider = "ollama"
        if model:
            config.llm.providers["ollama"].model = model
        decide = _announce_local if hands_free else _confirm
        if hands_free:
            console.print("Automatic local actions enabled. Commands can change data without review. Ctrl+C stops this session.")
        if os.getenv("WAJEEHA_PRELOAD") == "1":
            from brain.warmup import start
            start(config.llm.providers["ollama"])
        brain = await _build_orchestrator(config, confirm_plan=decide)
        computer = Computer(decide, getattr(brain, "_audit", None), config.computer)
        try:
            await dialog(brain, computer)
        finally:
            await computer.close()

    async def dialog(brain, computer):
        console.print("Type /help for commands, /memory for saved preferences, /pause to disable computer controls.")
        listener = detector = None
        warmed = False
        voice_prepared = False
        pending = ""
        mode = "wake" if wake else "chat" if chat_only else "talk"
        if mode == "talk":
            console.print("Enter to record, type a message, /chat for silent chat, /voice for wake mode.")
        elif mode == "chat":
            console.print("Silent chat. Microphone off. Type /voice to resume voice or /quit to exit.")
        while True:
            from brain.diagnostics import Timing, clock, mark
            timer = Timing()
            clock.set(timer if timings else None)
            goal, pending = pending, ""
            if goal.lower() in {"emergency stop", "shut down wajeeha"}:
                return
            if goal.lower() in {"switch to chat", "stop listening", "chat mode"}:
                goal = ""
                mode = "chat"
                console.print("Silent chat. Type /voice to resume.")
            if not voice_prepared and not mute and mode != "chat":
                from voice import speech_cache, resident, studio_voice
                if studio_voice.active() is not None:
                    resident.preload()
                speech_cache.start()
                voice_prepared = True
            if mode != "wake":
                try:
                    goal = console.input("you> ").strip()
                except EOFError:
                    return
                if goal.split(maxsplit=1)[:1] == ["/learning"]:
                    console.print(Text(brain.learning().control(goal[len("/learning"):].strip())))
                    continue
                if goal.startswith("/forget"):
                    from brain.preferences import action, FIELDS
                    if not action(goal):
                        console.print(Text("Use /forget followed by one of " + ", ".join(FIELDS)))
                        continue
                if goal == "/help":
                    console.print(Text(
                        "/chat  Silent chat     /voice  Hey Wajeeha     /talk  Push to talk\n"
                        "/learning [on|off|reset]  Local training status and controls\n"
                        "/memory  Saved preferences     /forget name  Remove name     /undo  Undo last change\n"
                        "/computer  Controls     /pause  Disable controls     /quit  Exit\n"
                        "Try ‘My name is Sam’, ‘I prefer short answers’, or ‘اردو میں جواب دیا کرو’."
                    ))
                    continue
                if goal in {"/quit", "/exit"}:
                    return
                if goal in {"/chat", "/voice", "/talk"}:
                    mode = {"/chat": "chat", "/voice": "wake", "/talk": "talk"}[goal]
                    if mode == "chat":
                        console.print("Silent chat. Microphone off. Type /voice to resume voice.")
                    elif mode == "talk":
                        console.print("Push-to-talk. Press Enter to record.")
                    continue
                if mode == "chat" and not goal:
                    continue
            if not goal:
                try:
                    if listener is None:
                        if language in {"ur", "auto"}:
                            from voice.multilingual import WhisperListener
                            listener = WhisperListener(Path("data/whisper-large-v3"), language)
                        else:
                            listener = Listener(speech_model)
                        listener.pause_ms = pause_ms
                    if mode == "wake":
                        from voice.wake import WakeWord
                        if detector is None:
                            detector = WakeWord()
                        if not mute and not warmed:
                            from voice.neural import warm_up
                            asyncio.get_running_loop().run_in_executor(None, warm_up)
                            warmed = True
                        console.print("Listening for ‘Hey Wajeeha’. Enter for silent chat. Ctrl+C to stop.")
                        def awake():
                            if timings:
                                timer.__init__()
                            console.print("Listening…")
                        goal = detector.listen(seconds, awake, listener)
                    else:
                        console.print(f"Listening for up to {seconds} seconds…")
                        goal = listener.listen(seconds)
                except Exception as exc:
                    if mode == "wake":
                        mode = "chat"
                        console.print(Text(f"Wake mode unavailable. Switched to silent chat. {exc}"))
                    else:
                        console.print(Text(f"Recording unavailable. Type instead. {exc}"))
                    continue
                if goal.lower() in {"/quit", "emergency stop", "shut down wajeeha"}:
                    return
                if goal.lower().strip().rstrip(".!?۔") in {
                    "چیٹ موڈ", "چیٹ پر جاؤ", "سننا بند کرو",
                    "/chat", "chat mode", "switch to chat", "switch to chat mode",
                    "switch to text", "switch to text mode", "text mode", "stop listening",
                }:
                    mode = "chat"
                    console.print("Silent chat. Microphone off. Type /voice to resume voice.")
                    continue
                if not goal:
                    console.print("No speech recognized. Try again.")
                    continue
                mark("transcript")
                console.print(Text(f"Heard: {goal}"))
            elif timings:
                timer.__init__()

            result = await computer.execute(goal, lambda action: console.print(Text(f"Running {action}", style="cyan")))
            if result is not None:
                if isinstance(brain, Orchestrator):
                    brain.learning().previous = None
                console.print(Text(result))
                if not mute and mode != "chat":
                    if "Stopped at " in result or "Cancelled." in result:
                        summary = "I stopped. Check the terminal for details."
                    elif result.startswith(("Launched ", "Requested ", "Audio set", "Computer controls", "Desktop ")):
                        summary = result.splitlines()[0]
                    elif goal.casefold() in {"read the page", "browser read", "read this page"}:
                        summary = result[:500]
                    else:
                        summary = "Check the details on screen."
                    try:
                        await asyncio.to_thread(read_aloud, summary)
                    except (OSError, RuntimeError, subprocess.SubprocessError):
                        console.print("Playback unavailable.")
                continue

            if goal.lower() in {"/undo", "undo last change"}:
                try:
                    console.print(Text(await brain.undo_last()))
                except (ValueError, OSError) as exc:
                    console.print(Text(str(exc)))
                continue
            async def respond():
                from voice.bilingual import requested_style, turn_style, suggested_style
                delivery = None
                if mode != "chat" and not mute and isinstance(brain, Orchestrator) and conversational(goal):
                    delivery = brain.learning().predict(goal).get("delivery")
                suggestion = suggested_style.set(delivery)
                token = turn_style.set(requested_style(goal))
                try:
                    await deliver()
                finally:
                    turn_style.reset(token)
                    suggested_style.reset(suggestion)

            async def deliver():
                from voice.studio_voice import prefetch
                reply = Reply(console, None if mute or mode == "chat" else read_aloud, prepare=prefetch)
                answer = None
                try:
                    answer = await brain.handle_goal(goal, on_token=reply.token, native_chat=True)
                except Exception as exc:
                    console.print(Text(f"Turn failed. Check Ollama and the selected model. {exc}"))
                try:
                    await reply.finish(answer)
                except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
                    console.print(Text(f"Playback unavailable. {exc}"))

            from brain.quick import conversational
            if barge_in and mode == "wake" and not mute and conversational(goal):
                from voice.interrupt import run_interruptible
                console.print("Headphone mode. Listening during reply.")
                pending = await run_interruptible(respond(), listener, seconds)
            else:
                await respond()
            if timings:
                timer.mark("turn")
                console.print(Text(timer.report(),style="dim"))

    # A blocking microphone read cannot observe asyncio task cancellation.
    # Let Ctrl+C interrupt it immediately, so the recorder closes in finally.
    if not language:
        from importlib.util import find_spec
        language = "auto" if Path("data/whisper-large-v3/model.bin").is_file() and find_spec("faster_whisper") else "en"
    if language not in {"en","ur","auto"}:
        raise typer.BadParameter("Choose en, ur or auto.")
    if wake and chat_only:
        raise typer.BadParameter("Choose --wake or --chat.")
    def interrupt(signum, frame):
        raise KeyboardInterrupt

    previous = signal.signal(signal.SIGINT, interrupt)
    try:
        from brain.stop import endpoint
        with endpoint():
            asyncio.run(session())
    except KeyboardInterrupt:
        console.print("Session stopped.")
    finally:
        signal.signal(signal.SIGINT, previous)


@app.command()
def chat() -> None:
    """Start an interactive session with Wajeeha."""

    async def _run() -> None:
        orchestrator = await _build_orchestrator()
        console.print("[bold cyan]Wajeeha AI[/bold cyan] — type 'exit' to quit.\n")
        while True:
            goal = console.input("[bold green]you>[/bold green] ").strip()
            if goal.lower() in {"exit", "quit"}:
                break
            if not goal:
                continue
            console.print("[cyan]thinking...[/cyan]")
            answer = await orchestrator.handle_goal(goal)
            console.print(Text("wajeeha> ", style="bold magenta"), Text(answer))

    asyncio.run(_run())


@app.command()
def run(goal: str) -> None:
    """Run a single goal non-interactively, e.g.:
    python cli.py run "turn off the living room lights"
    """

    async def _run() -> None:
        orchestrator = await _build_orchestrator()
        answer = await orchestrator.handle_goal(goal)
        console.print(Text(answer))

    asyncio.run(_run())


@app.command()
def speak(text: str, out: str = "output.wav") -> None:
    """Synthesize `text` in the cloned voice (needs voice.enabled: true and
    reference clips in voice.reference_samples_dir), e.g.:
    python cli.py speak "Good morning, lights are on in the living room."
    """
    config = get_config()
    if not config.voice.enabled or not config.voice.speaker_consented:
        console.print(
            "[yellow]Consent and voice activation required in "
            "config.yaml and add reference clips first.[/yellow]"
        )
        raise typer.Exit(1)

    from voice.clone import VoiceCloner

    cloner = VoiceCloner(
        reference_samples_dir=config.voice.reference_samples_dir,
        output_dir=config.voice.output_dir,
        language=config.voice.language,
    )
    console.print("[cyan]synthesizing...[/cyan]")
    path = cloner.synthesize(text, out_filename=out)
    console.print(f"[bold green]saved:[/bold green] {path}")


@app.command()
def demo() -> None:
    """Run a deterministic offline demo using synthetic data and no API keys."""
    from brain.demo import run_demo

    console.print("Wajeeha AI demo (scripted model; no real inference or network).")
    for prompt, answer in asyncio.run(run_demo()):
        console.print(Text(f"you> {prompt}"))
        console.print(Text(f"wajeeha> {answer}"))
    console.print("Demo complete. Temporary memory removed.")


if __name__ == "__main__":
    app()