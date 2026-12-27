# Wajeeha architecture and delivery plan

## Baseline audit at 90cc096

The 46 local tests include offline model fixtures, SQLite, HTTP mocks and synthetic
audio. Voice integration skips when models are missing. The laptop runs Linux
on four CPU cores and 16 GB RAM. Bubblewrap and Podman are available. No
reference recordings were found. The offline Hermes profile is a separate app.

| Entry | Calls | Storage or external boundary |
|---|---|---|
| bin wrappers | cli.py talk, wake, silent chat | ALSA, sherpa-onnx, WebRTC, Vosk, Kokoro |
| chat, run, talk | orchestrator → quick answers or router → planner → agents | Ollama, optional providers |
| memory | short-term deque, SQLite facts, optional Chroma | local data directory |
| coding | file operations, subprocess | workspace, originally unrestricted host shell |
| home | HTTPX | Home Assistant, optional edge deployment via Compose |
| speak, demo | XTTS or scripted planner | local samples or temporary test storage |

The original planner allowed free-form calls, including execution-state fields.
Shell children inherited credentials and lacked resource bounds. File writes
normalized whitespace and memory deletion lacked a dedicated approval.
The systemd sample runs an interactive command without an interactive terminal.

## Ordered milestones

0. Record dependencies and baseline, add development checks, typed tool dispatch and routing.
1. Test and correct file fidelity, deletion, package naming and process limits.
2. Apply deterministic permission gates, isolate execution, limit egress, protect state and verify recovery.
3. Add optional voice adapters, consent checks and interruption tests without breaking push-to-talk.
4. Add local capabilities first, then opt-in integrations behind the same registry.
5. Measure real paths and test recovery, diagnostic output and offline operation.

Run the entire suite at each boundary. Keep later capabilities disabled until
their prerequisites are present. See HARDWARE_REQUIREMENTS.md for sizing.

## Separate entry points

Local talk sessions inject either an interactive decision callback or the
owner's automatic policy into the orchestrator and computer controller.
The private dashboard keeps its own approval flow. The shared aiohttp server
imports neither. It streams text from one configured Ollama chat endpoint,
accepts up to two active requests and limits message size and history.
Docker packages only that server and its single-page client. Compose
adds an internal Ollama service and one model initialization job.

## Voice Studio

The loopback studio accepts consenting single takes or imports a fixed set of
Desktop folders. The folder importer decodes local media with FFmpeg, checks
levels and duration, transcribes with local Whisper or reads supplied text,
and encodes reference tokens with the OmniVoice codec. Successful examples
are saved together with a new active profile. Failed batches keep the previous
voice. One profile can supply English, Urdu and mixed-script utterances.
Simple phrase rules guide emotion selection. A multilingual synthesis call
handles code switching within the utterance. Before playing audio the speech
session rechecks the active profile. The default speech engines remain available.
