# Wajeeha AI

A personal, self-hosted AI assistant that plans, remembers, controls a
smart home, writes/runs code in a workspace with file-path checks and shell confirmations, and supports
push-to-talk and wake-word conversations on Linux.

Runs across two machines you already own instead of a single server:
a laptop does the thinking, a small home server does the always-on chores.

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
Listen to the [Kokoro preview](examples/voice/Wajeeha-neural.wav) or
[original eSpeak preview](examples/voice/Wajeeha.wav).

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
processing and playback. Tool actions still require terminal confirmation.

Vosk recognizes English locally. Audio stays in memory. Transcripts go to
the configured Ollama server, which defaults to localhost. Talk uses
SQLite for saved facts and skips semantic indexing. Check the transcript
and review the proposed tools before confirming in the terminal. Existing
agent confirmations still apply. The local Kokoro Heart voice reads conversational answers
aloud, which may include personal information. Raw tool results stay on
screen. eSpeak NG provides fallback speech. Voice cloning is a separate optional feature.

## Not here yet

Vision, desktop control, a
mobile app, and a real UI. The plan is to keep adding these as agents
behind the same orchestrator/tool-call interface the coding and home
agents already use.

## Quick start (single machine, for development)

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
ollama pull sachasayan/interimlabs-huihui-qwen3.5-9b-abliterated:q4_k_m
cp .env.example .env
```

`llm.default_provider` is `ollama` out of the box — free, local, no key
needed. Add `OPENROUTER_API_KEY` to `.env` and flip `default_provider` to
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
you need the embedding, voice and other optional integrations. Shell commands now always require approval;
`safe_shell_commands` remains in older config files for compatibility but
no longer bypasses the prompt. Home Assistant mutations also require explicit
confirmation, and non-interactive sessions decline these prompts. A workspace working directory is not an OS
sandbox, so inspect commands before approving. Never run Wajeeha as root.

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
