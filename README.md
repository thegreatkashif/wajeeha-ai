# Wajeeha AI

A personal, self-hosted AI assistant that plans, remembers, controls a
smart home, writes/runs code in a workspace with file-path checks and shell confirmations, and supports
push-to-talk and wake-word conversations on Linux.

## Native Linux quick start

With the native environment and Ollama model installed, run `bin/install-native`
once. It installs a Desktop shortcut and a command in `~/.local/bin`. On KDE
use `bin/install-native --tray` to also start the tray at login. Disable it in
KDE Autostart. The tray leaves the microphone off. Click it for chat or
right-click for voice, Studio and session controls.

| Command | Opens |
| --- | --- |
| `wajeeha` | Private local chat |
| `wajeeha voice` | Hey Wajeeha |
| `wajeeha talk` | Push to talk |
| `wajeeha studio` | Voice Studio |
| `wajeeha web` | Separate shared chat server on loopback |

In chat, type `/help` for controls. Try “My name is Sana”, “I prefer brief
answers”, “اردو میں جواب دیا کرو” or “Actually, my name is Sara”. Names,
favorite colors and foods, preferred answer length and language can persist
in the local user facts database. Use `/memory` to inspect user facts,
`/forget name` to delete a field or `/undo` to reverse the latest edit.
The streaming chat prompt uses approved language and length settings.
These preferences do not retrain model weights. The shared browser chat
has no access to them. Local launchers preload Ollama in the background.
Set `WAJEEHA_PRELOAD=0` to disable this.

### Learning during conversation

Native chat and voice train small local classifiers for preferred language,
reply length and delivery. Each completed streamed conversation turn updates
weights for words in the question. A follow-up such as “Too long”, “In Urdu”,
“مزید بتاؤ” or “Say it gently” teaches Wajeeha how to handle similar questions.
Try asking “What is gravity?”, following up with “Too long”, and asking
“Explain gravity” after a restart. Saved preferences override predictions.
Explicit delivery requests and cues in the reply take priority over a learned
tone. Romantic and Sexy stay outside the learned tone choices.

Type `/learning` to check training counts, `/learning off` to suspend training
and predictions, `/learning on` to resume, or `/learning reset` to clear
learned weights. Reset leaves explicitly saved facts and voice profiles in place.
The model learns response preferences. Qwen and OmniVoice weights stay fixed.
Tool operations and shared browser chat are excluded.

## Architecture

A laptop does the thinking, a small home server does the always-on chores.

```mermaid
flowchart LR
    subgraph Laptop["Laptop (i7-11th gen / 16GB) — brain"]
        Orch[Orchestrator + Planner]
        Router[LLM Router]
        Mem[(Memory)]
        Voice[Voice cloning]
    end
    subgraph Server["Home server (Celeron / 4GB) — edge"]
        HA[Home Assistant]
        MQTT[(Mosquitto)]
    end
    Router -->|local, free| Ollama[(Ollama)]
    Router -->|cloud, one key| OpenRouter[(OpenRouter)]
    Orch <-->|Tailscale| HA
    HA --- MQTT
```

See [`deploy/DEPLOYMENT.md`](deploy/DEPLOYMENT.md) for the full two-node
setup (Tailscale, Docker Compose for the home server, systemd for the
laptop).

## Voice Studio

1. Open **Wajeeha Voice Studio** from KDE or run `bin/wajeeha-studio`.
   Click **Open folder**. The app creates **Desktop → Wajeeha Voice Samples**
   with a recording guide. Put 3–20 second clips of one consenting speaker
   in Natural, Happy, Excited, Caring, Calm, Playful or Serious. Start with
   one Natural clip. For faster speech include a complete 3–4 second take
   in each language for each emotion you want. Keep longer takes too. Listen
   to each preview and remove short takes that sound less like the speaker.
2. Confirm the speaker's permission for both languages. Click **Train voice**.
   Wajeeha checks and transcribes each clip locally, encodes the examples,
   and activates a new profile. Use **Refresh** if the clip count is stale.
   Optional UTF-8 sidecars such as take1.txt supply the words for take1.wav.
3. Click **Listen in both languages**. To try a different set, add more clips
   and train again. **Use** switches profiles. **Delete** removes a profile.
   Desktop originals remain under your control.

**One voice, nine styles.** Train once to combine every usable clip from all
folders. The two optional folders, Romantic and Sexy, require an adult
speaker who agrees to those specific uses. Move any unwanted recordings
outside the sample folder before training. Older profiles remain separate.
Choose **Preview style** to hear an available style without changing the
conversation settings.

Studio processes up to two clips at once, sharing one transcription model.
It saves a bank of speaker references without updating neural weights.
Wajeeha selects one recording per spoken chunk based on delivery cues,
language and transcript similarity. An explicit request such as “Speak
calmly”, “Use a playful voice” or “نرمی سے بولو” sets the style for one
reply. Automatic matching uses keywords and can misread intent. Include a
Natural clip for neutral replies and examples in both languages per style.
Pronunciation and emotional fidelity depend on the source recordings.
Mixed English and Urdu text goes through one synthesis call per spoken chunk.
Use Urdu script for Urdu and Latin letters for English. The wake phrase stays
in English. A single clip can also be recorded or imported directly in Studio.

### Faster voice replies

Studio prepares common English and Urdu replies for the selected voice in
the background. You can start talking while the progress counter fills.
Other repeated lines can replay from memory during the same session.
For streamed answers, Wajeeha can start speaking the first sentence while
the model finishes writing. An exact prepared opening can play while the
rest of a new answer renders. The local worker reuses model weights across
turns and accepts a fresh reference for each chunk through a private pipe.
New speech still takes several seconds. Re-run the voice installer on older
installations to build the worker. Older binaries still work as a fallback.

On Linux with Vulkan development libraries, SPIR-V headers, glslc and a
compatible driver, run `.venv/bin/python -m voice.setup_bilingual --vulkan`
to build CPU and Vulkan versions. The app tries Vulkan0 when installed
and retries failed synthesis on CPU. Set `WAJEEHA_VOICE_DEVICE=cpu` to
force CPU use. Both paths use the same model, reference selection and
step counts. See [local timings](HARDWARE_REQUIREMENTS.md#bilingual-profiles).

### Installation on a fresh Linux host

Install Git, CMake, a C++17 compiler, FFmpeg and ALSA utilities. Install
requirements-voice.txt and requirements-urdu.txt in the project environment.
Set up local Whisper as described below. Then run

```bash
.venv/bin/python -m voice.setup_bilingual
bin/install-wajeeha-studio
bin/wajeeha-studio
```

This downloads about 660 MB of [quantized weights](https://huggingface.co/Serveurperso/OmniVoice-GGUF)
and builds [omnivoice.cpp](https://github.com/ServeurpersoCom/omnivoice.cpp)
for the local CPU. Review the [upstream OmniVoice terms](https://huggingface.co/k2-fsa/OmniVoice)
and tokenizer terms before use. The selected model distribution is marked
noncommercial. Models, runtime binaries and personal recordings stay local.

For the optional English-only engine use `.venv/bin/python -m voice.setup_models --studio`.
Pocket TTS by [Kyutai](https://github.com/kyutai-labs/pocket-tts) uses the
[ONNX conversion](https://github.com/KevinAHM/pocket-tts-onnx-export)
distributed in the [sherpa-onnx model release](https://github.com/k2-fsa/sherpa-onnx/releases/tag/tts-models).
The quantized weights carry the [CC BY 4.0 license](https://creativecommons.org/licenses/by/4.0/).

## Local owner mode

Run `bin/wajeeha-chat --hands-free` or `bin/wajeeha-wake --hands-free` to
announce actions and proceed automatically. This includes window closure,
submissions, workspace deletion and sandboxed shell execution. KDE still
controls desktop input. Anyone within earshot can give commands in voice mode.
To keep this preference for your own launchers, create the local marker
`mkdir -p data && touch data/hands-free`. Remove that marker to reset it,
or use `--review` for a single session. The review behavior documented below
applies when hands-free mode is off. Ctrl+C interrupts a session.

## Share chat with phones and computers

With Ollama and the configured Qwen model already installed, run
`bin/wajeeha-lan --bind 192.168.1.20 --subnet 192.168.1.0/24`, substituting
your trusted Wi-Fi IPv4 address and subnet. Open `http://192.168.1.20:8787/`
on any modern browser on that network. A new chat clears this tab.
Anyone on the allowed subnet can use inference without a password. HTTP is
unencrypted. Do not forward this port to the internet. Guest Wi-Fi isolation
can prevent access. Keep the host awake. Ctrl+C stops a foreground server.

### Docker Compose

From the repository root, run `docker compose up -d --build` with Docker
Compose v2 and Linux containers. The first start downloads the Ollama image
and model into a separate named volume. Follow progress with
`docker compose logs -f model`. Visit `http://127.0.0.1:8787/`. For LAN
access set `WAJEEHA_BIND` to the host's Wi-Fi IPv4 in .env and recreate
the stack. Restrict incoming clients to the trusted subnet on your firewall.
Stop with `docker compose down` to keep the weights. Run either native or
container chat on a given address and port. The container includes shared
chat only. The desktop, owner database, audio and private dashboard stay on
the host. Set WAJEEHA_MODEL to change the Ollama tag.

### Verify a fresh Docker installation

With Docker running, Python test dependencies installed and loopback port
8787 free, run this from the full repository on Linux.

```bash
WAJEEHA_TEST_COMPOSE=1 python -m pytest -q tests/test_compose_live.py
```

The test downloads the default 5.6 GB Qwen model and required images,
checks chat in English and Urdu across a stack restart, then removes its
temporary project and volume. Allow at least 20 GB free disk space.

## Computer control on KDE Wayland

Start `bin/wajeeha-chat` for keyboard commands or `bin/wajeeha-wake` for voice.
Use `/computer` for examples. Commands run directly in the local conversation,
with a status line for each action. Switch with `/chat` and `/voice`.
The web dashboard has no access to this controller.

```text
open calculator then focus KCalc then maximize window
list windows
set volume to 30
open wikipedia.org then browser inspect
browser fill Search Wikipedia = Lahore
browser click English
browser research What dates does this page mention?
/save morning = open calculator then open wikipedia.org
run routine morning
/routines
/forget routine morning
```

Chain up to 12 commands with “then”. Use labels from the current page.
Saved routines live in data/routines.sqlite3. They can include navigation and
ordinary browser clicks. Keep private text out of names, searches and paths.
Typing, form entries, desktop clicks and submissions cannot be saved.

For the keyboard and pointer, enter `/connect` and grant access in KDE.
Wajeeha reuses that session until disconnected, revoked or closed. Use
`focus KCalc then desktop type 123` or `move mouse right 50`.
Input goes to whichever window has focus. Check focus before typing.
Use `/disconnect` to release input, `/pause` to close automated Chromium
and pause direct computer commands, or `/resume` to enable them.
Ctrl+C or `python cli.py stop` interrupts local conversations.

Install requirements-computer.txt in the project environment. Use system
Chromium or run `python -m playwright install chromium`. KDE operations
use KWin, gtk-launch, wpctl and the RemoteDesktop portal. Optional
`bin/wajeeha-tray` uses Konsole and PySide6 in /usr/bin/python3.
It launches sessions on demand and includes a stop action. It does not
enable startup on login. Use `--headless` with chat for invisible Chromium.
See [security notes](SECURITY.md) before enabling hands-free control.

## What's here today

- **Brain** — LLM router (Ollama local + OpenRouter cloud, or Anthropic/
  OpenAI/Gemini directly) + a step-by-step planner + orchestrator
- **Memory** — short-term (in-process), long-term (SQLite), semantic
  (Chroma + sentence-transformers)
- **Coding agent** — workspace file-path checks and approval for shell commands
- **Home agent** — controls lights/switches/scenes and casts TTS
  announcements via Home Assistant (see the note in `agents/home_agent.py`
  on why Home Assistant, not a direct Google Home API)
- **Voice cloning** (`voice/clone.py`) — zero-shot clone from your own
  reference clips using Coqui XTTS-v2, runs on the laptop's CPU

## Talk to Wajeeha on Linux

Install ALSA utilities (arecord), eSpeak NG, and Ollama. Start Ollama
with your preferred model installed. From the repository root with the
virtual environment active, run the following commands once.

```bash
python -m pip install -r requirements-voice.txt
python -m voice.setup_models
mkdir -p data
curl -fL https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip -o data/vosk.zip
echo '30f26242c4eb449f948e42cb302dd7a686cb29a3423a8367f99ff41780942498  data/vosk.zip' | sha256sum -c - && unzip data/vosk.zip -d data
```

With the virtual environment in `.venv`, use `bin/wajeeha` for push-to-talk,
`bin/wajeeha-chat` for silent chat, or `bin/wajeeha-wake` for hands-free use.

To start a session with the configured model, run the following commands.

```bash
ollama pull sachasayan/interimlabs-huihui-qwen3.5-9b-abliterated:q4_k_m
python cli.py talk
```

Press Enter on a blank line and wait for the listening prompt. Speak for
up to six seconds. Recording ends early after about 0.38 seconds of silence
following speech. Set `--pause-ms 750` for longer pauses. Use `--seconds 10` for a longer window. You can also
type a message, use `--mute` for silent replies, or type `/quit` to leave.

For silent text chat, run `python cli.py talk --chat`. In wake mode, say
“Hey Wajeeha, switch to chat” or press Enter while waiting for the wake
phrase. In silent chat, the microphone stays closed and replies are text
only. Type `/voice` to resume wake mode, `/talk` for push-to-talk or `/quit`
to leave. All three modes share one conversation. An explicit `--mute`
continues to suppress playback across mode changes.

Voice setup generates fixed Kokoro responses under `data/voice_out/quick-v1`.
Recognition runs during speech. Wake mode warms the voice engine once.
Newly generated speech is cached in memory only, up to 16 replies.

Common greetings, local time, date, and identity questions have instant
local answers. Talk streams general knowledge replies from Ollama and can
start speech after the first sentence. Requests involving tools go through
the planner. Ollama is asked to keep the model loaded for 15 minutes after
use to reduce startup delays. This uses RAM while idle.

For hands-free use, run `python cli.py talk --wake` and say **“Hey Wajeeha,
what is your name?”** Say the phrase again before each new question. Ctrl+C
stops the session. Wake mode keeps the microphone open while waiting. A local
keyword detector uses phonetic variants in `voice/keywords.txt`. A 550 ms
rolling buffer preserves the start of a command. Only detected turns go to
Vosk. Detection may trigger on similar sounds. The microphone closes during
processing and playback. Review mode prompts in the terminal.

Vosk recognizes English locally. Audio stays in memory. Transcripts go to
the configured Ollama server, which defaults to localhost. Talk uses
SQLite for saved facts and skips semantic indexing. Check the transcript
and review the proposed tools before confirming in the terminal. Existing
agent confirmations still apply. The local Kokoro Heart voice reads conversational answers
aloud, which may include personal information. Raw tool results stay on
screen. eSpeak NG provides fallback speech. Voice cloning is a separate optional feature.

## Local automation and control

Run commands from the repository root on Linux with Python 3.12+ and
a virtual environment named `.venv`. Install `requirements-voice.txt` for
the laptop. The 9B model is text only. See [architecture](ARCHITECTURE.md),
[hardware planning](HARDWARE_REQUIREMENTS.md), [trust and recovery](SECURITY.md)
and [phase verification](DELIVERY.md).

| Command | Behavior |
|---|---|
| `python cli.py doctor` | Check local dependencies and RAM without recording |
| `bin/wajeeha-dashboard` | Print a private token URL for chat, approvals, facts, audit and session stop |
| `bin/wajeeha-chat` | Start silent chat. Type `/voice`, `/chat`, `/undo` or `/quit` |
| `bin/wajeeha-wake --timings` | Show cumulative stage timings. Headphone users may add `--barge-in` |
| `python cli.py reminders` | Run notification delivery. This worker must be running for pop-ups |
| `python cli.py workflow plan.json` | Review and checkpoint a local plan with at most 12 steps |
| `python cli.py evaluate` | Send four synthetic prompts to local Ollama, without executing tools |
| `python cli.py stop` | Interrupt active talk sessions in this checkout |

The console listens on 127.0.0.1 only. Treat the printed link as a password.
Opening the console does not start a microphone. Browser chat uses a separate
session, excludes shell and device adapters, and asks for approval before
tool calls. Dashboard edits to facts are direct local changes.

### Local requests

Try “Add a task review notes”, “Remind me in 10 minutes to stretch”,
“Show my reminders”, “Daily briefing” or “Search workspace for deployment”.
Set `local.timezone` to an IANA name or leave it null to follow Linux local time.
The worker defers alerts between 23:00 and 07:00 by default. The sample
systemd unit in deploy/laptop expects a checkout at %h/wajeeha-ai. Configure
the paths for your installation before enabling it. No service is installed by setup.

Organizer rows persist in SQLite. Example tool instructions include
`expense | lunch | 12.50 | | food`, `budget | food | 100` and
`reminder | call | 2027-01-12T09:00 | weekly`. Drafts stay local.
Search indexes supported workspace files up to 5 MB on demand. It ranks
SQLite FTS5 matches with hashed term vectors. Citations point to chunk starts.
PDF and Office lines refer to extracted text. Use only trusted documents.

Workflow example

```json
{"goal":"Review open tasks","steps":[{"agent":"organizer","tool":"show","instruction":"task"}]}
```

The source file hash identifies the run. Independent reads are batched up
to three at a time. A write interrupted mid-flight requires manual review.

### English and Urdu

Install `requirements-urdu.txt` and put the Systran/faster-whisper-large-v3
CTranslate2 model, vocabulary, config, tokenizer and preprocessor in
`data/whisper-large-v3`. Use `bin/wajeeha-wake --language ur` for Urdu
or `--language auto` for multilingual recognition. The wake phrase stays in
English. Whisper decodes after speech ends. English Vosk streams while
you speak. With a Studio profile, OmniVoice speaks both languages. Otherwise Urdu uses eSpeak NG. Local multilingual recognition is selected automatically when installed. Use --language en to force the faster English listener. Code switching and
recognition can be imperfect. The optional headphone interruption path
uses WebRTC VAD during conversational turns only and has no acoustic
echo cancellation. Keep it off on loudspeakers.

For consented English cloning, install coqui-tts separately and supply
the licensed XTTS model under data/xtts_v2. Use
`python -m voice.prepare voice_samples/clip.wav --speaker-consented`
only with the speaker's explicit permission. Point voice.reference_samples_dir
at voice_samples/prepared and set both voice.enabled and voice.speaker_consented.
Talk requires 4 GiB free NVIDIA memory and a successful render within
voice.clone_timeout seconds. It otherwise uses Kokoro. No raw recordings belong in Git.

### Optional adapters

Configure only what you need. The default external host lists are empty.
An allowlist entry permits egress to that exact host. Keep private domains
and credentials outside published files. Local model selection is under llm.
The optional planner_provider overrides the default for planning only.
Set security.allow_cloud or security.allow_home only when intended.

```yaml
integrations:
  web_hosts: []
  mail_host: ""
  apps: {}
  ocr: false
  screen: false
  camera: false
  ocr_languages: eng
```

The web reader fetches up to three supplied HTTPS URLs. IMAP reads unread
subjects with the OS keyring entries wajeeha/imap_user and wajeeha/imap_password.
App aliases map to absolute executables with no arguments. OCR requires
Tesseract or requirements-ocr.txt and Fedora English tessdata. Screen
capture uses grim on compatible Wayland compositors. Camera capture needs
FFmpeg and /dev/video0. Review mode prompts before capture. No ambient recording.

### Development checks

Install requirements-dev.txt and run `.venv/bin/pre-commit install`.
Run `python -m pytest -q -o asyncio_default_fixture_loop_scope=function`,
`ruff check agents brain cli.py config dashboard memory voice` and
`mypy agents brain cli.py config dashboard memory voice`. Bubblewrap and
util-linux must be available for shell integration tests.

## Quick start (single machine, for development)

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
ollama pull sachasayan/interimlabs-huihui-qwen3.5-9b-abliterated:q4_k_m
cp .env.example .env
```

`llm.default_provider` is `ollama` out of the box — free, local, no key
needed. Explicitly enable security.allow_cloud, configure the provider key and flip `default_provider` to
`openrouter` in `config/config.yaml` for stronger cloud models (any slug
from https://openrouter.ai/models). Home Assistant and voice are optional
and stay disabled until you configure them.

```bash
python cli.py chat                                          # interactive
python cli.py run "list the files in my workspace"          # one-shot
python cli.py speak "hello"                                 # voice (once configured)
pytest                                                       # test suite
```

## Try the offline demo first

No API key, model download, smart home connection or GPU is needed for this
scripted demonstration of the actual planner, orchestrator and structured
memory paths. It uses a temporary SQLite database and deletes it afterwards.
It is not a real LLM session.

```bash
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\Activate.ps1
python -m pip install -r requirements-core.txt
python cli.py demo
```

The full `chat`/`run` modes require your selected model provider. For a
lightweight local Ollama install, install `requirements-core.txt` and `ollama`,
set `memory.semantic.enabled: false` in `config/config.yaml`, and install the
model in your local Ollama runtime. Short-term and SQLite fact memory still
work; fuzzy semantic recall is disabled. Use the full requirements file if
you need the embedding, voice and other optional integrations. In review mode, shell commands require approval.
`safe_shell_commands` remains in older config files for compatibility but
no longer bypasses the prompt. Home Assistant mutations also require explicit
confirmation, and non-interactive sessions decline these prompts. Commands use Bubblewrap. Inspect each preview before approving. Never run Wajeeha as root.

## Offline tests

To run the memory and coding tests without installing model, voice or
home-automation dependencies, use a Python 3.12 virtual environment:

```bash
python -m pip install -r requirements-test.txt
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest -p pytest_asyncio.plugin -o asyncio_default_fixture_loop_scope=function -q
```

The test fixtures use temporary local files and a temporary SQLite database.
No API keys, model downloads, or smart-home connections are required.
The GitHub Actions workflow runs the full offline suite and scripted CLI demo for main and pull requests.

## Full (two-node) deployment

Laptop runs all inference; home server runs Home Assistant, Mosquitto
(MQTT), and file sync, linked over Tailscale. Step-by-step in
[`deploy/DEPLOYMENT.md`](deploy/DEPLOYMENT.md).

## Layout

```
brain/     LLM router, planner, orchestrator
memory/    short-term, long-term (SQLite), semantic (Chroma) memory
agents/    base agent + coding agent + home agent + memory agent
voice/     voice cloning (Coqui XTTS-v2)
config/    config.yaml (behavior) + settings.py (typed loader)
deploy/    Docker Compose for the home server, systemd unit for the laptop,
           DEPLOYMENT.md
tests/     pytest suite
cli.py     entry point
```

## Notes

- **Home agent / Google Home Mini:** Google doesn't expose a general
  local-control API for the Home Mini. This agent talks to Home Assistant
  instead — full explanation in the comment block at the top of
  `agents/home_agent.py`. Disabled until `HOME_ASSISTANT_TOKEN` is set.
- **Local model** — Wajeeha uses the text-only Qwen3.5-9B Abliterated Q4_K_M build. The weights take about 5.63 GB of disk space.
