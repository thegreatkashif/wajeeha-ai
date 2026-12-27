# Hardware planning

Estimates for individual modules on Linux. CPU figures are cores, RAM and
VRAM are GiB, disk is approximate GB. Rows are incremental except the model.
Concurrent models and larger contexts need extra memory. Targets are planning
estimates, not guarantees. Future modules are included for sizing only.

| Module | Minimum CPU / RAM / VRAM | Recommended CPU / RAM / VRAM | Disk | Latency or fallback |
|---|---|---|---|---|
| CLI, SQLite, reminders, habits, budgets | 1 / 1 / 0 | 2 / 2 / 0 | 0.2 + data | milliseconds locally |
| Qwen 3.5 9B Q4 | 4 / 12 / 0 | 8 / 24 / 12 | 5.63 weights | CPU seconds, local shortcuts without inference |
| Optional routing model | 2 / 4 / 0 | 4 / 8 / 4 | 1–4 | additional cold load |
| Wake, VAD, Vosk | 2 / 1 / 0 | 4 / 2 / 0 | 0.3 | 380 ms pause plus decoding, text fallback |
| Kokoro | 2 / 1 / 0 | 4 / 2 / 0 | 0.5 | cached clips or seconds on CPU, eSpeak fallback |
| XTTS, Whisper | 4 / 8 / 0 | 8 / 16 / 8 | 3–10 | seconds on CPU, prefer Kokoro and Vosk |
| Embeddings, hybrid document search | 2 / 4 / 0 | 8 / 8 / 4 | 1 + index | initial indexing minutes |
| Shell sandbox, tests | 1 / 1 / 0 | 4 / 4 / 0 | workspace dependent | bounded by timeout |
| Audit, backups | 1 / 1 / 0 | 2 / 4 / 0 | allow twice data per snapshot | size dependent |
| Home Assistant, MQTT | 2 / 2 / 0 | 4 / 4 / 0 | 4 | network dependent |
| Mail, calendar, mobile, alerts | 1 / 1 / 0 | 2 / 2 / 0 | 1 + cache | remote sync seconds |
| Browser, desktop, research | 2 / 2 / 0 | 4 / 8 / 0 | 2 | page dependent |
| Vision, camera, OCR | 4 / 8 / 0 | 8 / 24 / 12 | 1–10 | OCR or dedicated vision model required |
| Dashboard, tray, workflows, diagnostics | 1 / 1 / 0 | 4 / 4 / 0 | 0.5 + logs | local UI, model costs separate |

## Computer control

For native window control use KDE Plasma on Wayland with KWin and the KDE
portal backend. The optional tray needs Konsole and system PySide6. Browser
automation requires sandboxed Chromium and Playwright. Each open tab consumes
additional memory alongside Ollama and speech recognition. Close unused tabs
on memory-constrained systems. No GPU is required for desktop actions.

## Shared chat estimates

| Module | Minimum setup | Recommended |
|---|---|---|
| Client | Modern browser with streaming fetch | Current mobile or desktop browser on trusted Wi-Fi |
| Chat service | Python 3.12 and aiohttp or Docker with Compose v2 | Linux container, dedicated LAN IP |
| Qwen 9B inference | CPU, about 5.6 GB for weights plus runtime and context | 16 GB or more system RAM, 12 GB free disk, optional GPU |
| Desktop automation | Native KDE Wayland and portal | KDE with system Chromium and Konsole |

Compose runs CPU inference by default. It stores its own copy of the model.

## Voice Studio

The English Pocket TTS model downloads about 98 MB and runs on CPU using
sherpa-onnx. No NVIDIA runtime or XTTS installation is needed for this path.
Use the host voice environment, a current browser with MediaRecorder and a
microphone or a short local recording. Each stored mono reference uses
less than 1 MB. The studio is independent of the Docker chat service.

### Bilingual profiles

OmniVoice Q4_K_M and its codec use about 660 MB of weights. Allow 2 GB free
for download and native builds, plus 3 GB for local Whisper large-v3.
16 GB RAM is recommended with local chat. On the i7-1165G7 test host,
short CPU English synthesis took about 15 seconds and Urdu or mixed speech about
24–27 seconds with a synthetic reference. Timing depends on clip length and
system load. Automatic transcription adds work during profile creation.

On the same host with Intel Iris Xe and a warm Vulkan driver cache, a
short English test using the original CLI took 7.2 seconds and Urdu took 12.5 seconds. Cold English
took 14.7 seconds. Urdu and mixed speech disable Vulkan FP16 because the
Urdu sample transcribed more accurately at higher precision. With synthetic
references and prepared greetings, median time from text to player handoff
was about 1 ms across 15 trials per language. This excludes recording,
transcription, reasoning, initial preparation and hardware playback latency.

The resident Vulkan worker measured 5.4 seconds for the same new English
line and 10.2 seconds for Urdu in one warm run. It keeps model weights in
memory, disables flash attention and FP16 on this path, and retains the same
reference, seed, 8 English steps and 12 Urdu or mixed steps. The worker exits
when its parent closes the input pipe. Background preparation can compete
for compute during the first few minutes after training.

In a separate uncached test with a synthetic voice on this host, a 7.63 s
reference took 6.16 s in English and 9.51 s in Urdu. Using a complete 3.28 s
take from the same speaker reduced generation to 2.98 s and 4.50 s. The same
texts were used in both trials. Whisper transcribed both variants correctly.
These are single warm synthesis trials, excluding speech recognition, Qwen
response time and playback. They do not measure voice similarity or emotion.
The selector prefers short recordings for interactive lines only after matching
delivery and language. It never cuts a longer recording to meet a time target.
