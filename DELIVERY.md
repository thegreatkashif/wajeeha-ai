# Wajeeha v2 verification report

Base commit 90cc096. Work is on feat/wajeeha-v2-architecture in
[PR 4](https://github.com/thegreatkashif/wajeeha-ai/pull/4).
The tracked file list below is generated from each implementation commit.
The release documentation commit supplements the guide and launchers.

## Local phase gates

Each phase ran `python -m pytest -q -o asyncio_default_fixture_loop_scope=function`.
All counts are successful tests. Model downloads and real audio capture are
not part of the suite. Synthetic voice fixtures use installed local models.

| Gate | Passed | Additional checks and setup |
|---|---:|---|
| Baseline | 46 | Existing local voice and Ollama fixtures |
| 0 | 48 | Ruff, mypy, pre-commit, detect-secrets |
| 1 | 51 | Whitespace round-trip, denied writes, deadline, changed memory |
| 2 | 55 | Bubblewrap and prlimit on Linux, encrypted restore, denial and audit integrity |
| 3 | 58 | CPU int8 Whisper large-v3, synthetic English and Urdu, simulated interruption |
| 4 | 67 | Timezone change, restart, search invalidation, authenticated HTTP, checkpoint replay |
| 5 | 70 | OCR, untrusted content checks, timing markers and live local evaluation |

`python cli.py evaluate` passed all four synthetic requests using local Qwen.
It checks tool selection, not general agent accuracy. No tools were executed.
`python cli.py doctor` found 8 logical CPUs, 15.4 GiB of RAM, no NVIDIA
runtime and English OCR via the Python backend. The 2.9 GiB Whisper model
loaded in 4.4 s. Short Urdu and English synthetic requests took 5.7 and
5.8 s respectively. Urdu split one word. See HARDWARE_REQUIREMENTS.md for
module estimates. No user speech, camera, mail or home devices were tested.

## Computer and browser verification

86 local tests passed. A disposable KWin session exercised KCalc launch,
focus and window shortcuts. Visible Chromium filled a test form, navigated
tabs, saved a screenshot and exercised approval and refusal on a mock form.
The chat launcher read example.org. Local Qwen answered a synthetic museum
question across two pages with sources. The tray menu loaded offscreen.
Real keyboard and pointer delivery requires the user's KDE grant and remains
untested. No personal login, live form submission or microphone was used.

## Remaining scope and risks

- This branch is a working subset of the brief. No unrestricted host agent.
  Review mode prompts for shell, deletion and external effects. High-risk
  steps can trigger both plan and handler review. Spoken commands do not
  identify the speaker. Automatic writes should use a dedicated workspace.
- The registry validates a strict step envelope. Several tool inputs remain
  delimited strings validated inside handlers. Some semantic checks are
  deferred to execution. No general MCP bridge or separate vision router.
- No independent audit anchoring, distributed transaction or full rollback
  of arbitrary shell actions. Backups need a passphrase and a configured
  keyring for automatic mode. Stop handling is cooperative during model work.
  The local socket is available for a user-defined hotkey. No global shortcut
  was installed. Security controls have not undergone independent review.
- Full-duplex audio, acoustic echo cancellation, uninterrupted recognition
  across long turns, and reliable code switching remain experimental or
  absent. No cloned identity was trained or activated. The optional XTTS
  path needs consent, samples, licensed weights, sufficient VRAM and testing.
- Calendar and drafts are local. No outbound mail, Google or CalDAV sync,
  purchase flow, weather provider, receipt extraction, or cross-device bridge.
  Reminder notifications require the worker. No background service was enabled.
- Search uses lexical feature vectors with BM25 reranking, not trained dense
  document embeddings. Memory confidence and provenance have local defaults.
  No automatic semantic consolidation or cloud indexing.
- Computer control uses specific commands, KDE and a separate Chromium
  session. Rich visual reasoning, a remote PWA and MQTT streaming remain
  outside the implementation. The console
  controls its own approvals and can signal local voice sessions, but does not
  mirror their chats. No internet service was deployed.
- The scripted tests do not certify full prompt-injection resistance, live
  hardware interruption, network services, or production reliability.

## Implementation commits and file paths

### Phase 0 · Architecture audit and hardware estimates

[a081c80](https://github.com/thegreatkashif/wajeeha-ai/commit/a081c80)

```text
A	ARCHITECTURE.md
A	HARDWARE_REQUIREMENTS.md
```

### Phase 0 · Registry, typed validation, developer checks and public file safeguards

[811ab7d](https://github.com/thegreatkashif/wajeeha-ai/commit/811ab7d)

```text
M	.gitignore
A	.pre-commit-config.yaml
M	README.md
M	brain/demo.py
M	brain/llm_router.py
M	brain/orchestrator.py
M	brain/planner.py
A	brain/registry.py
M	cli.py
M	config/settings.py
D	examples/voice/Wajeeha-neural.wav
D	examples/voice/Wajeeha.wav
A	pyproject.toml
A	requirements-dev.txt
A	tests/test_registry.py
M	voice/clone.py
```

### Phase 1 · Exact file writes, preview, bounded execution and memory deletion

[28a3e4f](https://github.com/thegreatkashif/wajeeha-ai/commit/28a3e4f)

```text
M	agents/coding_agent.py
M	agents/memory_agent.py
A	agents/process.py
M	cli.py
M	config/settings.py
R100	memory/__init___.py	memory/__init__.py
M	memory/long_term.py
A	tests/test_stability.py
```

### Phase 2 · Isolation, audit, restore, stop, permissions and session undo

[1905151](https://github.com/thegreatkashif/wajeeha-ai/commit/1905151)

```text
M	.env.example
A	SECURITY.md
M	agents/coding_agent.py
A	agents/sandbox.py
A	brain/audit.py
M	brain/llm_router.py
M	brain/orchestrator.py
M	brain/planner.py
A	brain/recovery.py
A	brain/stop.py
A	brain/undo.py
M	cli.py
M	config/config.yaml
M	config/settings.py
M	requirements-core.txt
M	requirements.txt
A	tests/test_privacy.py
```

### Phase 3 · English and Urdu voice, opt-in interruption and reference validation

[3c7dd3e](https://github.com/thegreatkashif/wajeeha-ai/commit/3c7dd3e)

```text
M	brain/llm_router.py
M	cli.py
M	config/settings.py
A	requirements-urdu.txt
M	requirements.txt
A	tests/test_languages.py
M	voice/clone.py
A	voice/interrupt.py
A	voice/multilingual.py
M	voice/neural.py
A	voice/optional_clone.py
A	voice/prepare.py
M	voice/reply.py
M	voice/session.py
```

### Phase 4 · Organizer, alerts and workspace search

[4e68fac](https://github.com/thegreatkashif/wajeeha-ai/commit/4e68fac)

```text
A	agents/documents.py
A	agents/organizer.py
A	brain/local_plan.py
M	brain/orchestrator.py
M	brain/registry.py
M	cli.py
M	config/config.yaml
M	config/settings.py
A	deploy/laptop/wajeeha-reminders.service
M	requirements-core.txt
A	tests/test_local.py
M	voice/session.py
```

### Phase 4 · Local console and review queue

[71486e1](https://github.com/thegreatkashif/wajeeha-ai/commit/71486e1)

```text
A	bin/wajeeha-dashboard
M	cli.py
A	dashboard/__init__.py
A	dashboard/index.html
A	dashboard/server.py
M	requirements-core.txt
A	tests/test_dashboard.py
```

### Phase 4 · Optional web, mail, app and capture adapters

[8a910bf](https://github.com/thegreatkashif/wajeeha-ai/commit/8a910bf)

```text
A	agents/integrations.py
M	cli.py
M	config/settings.py
M	dashboard/server.py
A	tests/test_integrations.py
```

### Phase 4 · Workflow checkpoints and editable fact metadata

[ca1c3c2](https://github.com/thegreatkashif/wajeeha-ai/commit/ca1c3c2)

```text
M	agents/memory_agent.py
M	brain/orchestrator.py
A	brain/workflow.py
M	cli.py
M	memory/long_term.py
M	tests/test_local.py
```

### Phase 5 · Diagnostics, timings, OCR adapter and model evaluation

[3f885c1](https://github.com/thegreatkashif/wajeeha-ai/commit/3f885c1)

```text
M	agents/integrations.py
A	agents/ocr.py
A	brain/diagnostics.py
A	brain/evaluate.py
M	brain/orchestrator.py
M	cli.py
A	requirements-ocr.txt
A	tests/test_diagnostics.py
M	voice/capture.py
M	voice/interrupt.py
M	voice/reply.py
```

### Computer control and browser automation

[a278f7d](https://github.com/thegreatkashif/wajeeha-ai/commit/a278f7d)

```text
M	cli.py
A	computer/__init__.py
A	computer/browser.py
A	computer/commands.py
A	computer/desktop.py
A	computer/portal.py
A	computer/session.py
M	config/config.yaml
M	config/settings.py
A	requirements-computer.txt
M	requirements-voice.txt
M	requirements.txt
A	tests/test_computer.py
```

[1218f58](https://github.com/thegreatkashif/wajeeha-ai/commit/1218f58)

```text
A	bin/wajeeha-tray
M	cli.py
M	computer/browser.py
M	computer/commands.py
M	computer/desktop.py
A	computer/research.py
A	computer/routines.py
M	computer/session.py
M	tests/test_computer.py
```

## Owner automation and shared chat release

- 96e103b enabled local --hands-free and --review. 87 tests passed.
- 563cd9f added a separate Wi-Fi chat service, mobile page and isolation tests.
  88 tests passed. Native Chromium at 390 by 844 pixels received the expected
  arithmetic answer from local Qwen and cleared the conversation.
- 606091d added Docker packaging, Compose and container smoke coverage.
  Local pytest reported 88 passed and one Docker skip. The GitHub Linux run
  reported 85 passed and four optional platform skips, including successful
  Docker build, health, page and non-root checks. Compose configuration was
  validated. The complete containerized model pull was not exercised.
- Ruff and mypy passed. Shared chat runs without credentials over HTTP.
  No second physical Wi-Fi device, cross-platform desktop port, public
  internet deployment or automatic boot service was tested or installed.

Reproduce with the phase test command above and docker compose up -d --build.
The app uses the existing model on the native host or a separate model volume
in Compose. See HARDWARE_REQUIREMENTS.md and the README for details.

[96e103b](https://github.com/thegreatkashif/wajeeha-ai/commit/96e103b)

```text
M	bin/wajeeha
M	cli.py
M	tests/test_computer.py
```

[563cd9f](https://github.com/thegreatkashif/wajeeha-ai/commit/563cd9f)

```text
A	bin/wajeeha-lan
A	dashboard/lan.html
A	dashboard/lan.py
A	tests/test_lan.py
```

[606091d](https://github.com/thegreatkashif/wajeeha-ai/commit/606091d)

```text
A	.dockerignore
A	Dockerfile
A	compose.yaml
A	tests/test_container.py
```

## Full Docker Compose verification

[GitHub Linux run 51954037301](https://github.com/thegreatkashif/wajeeha-ai/actions/runs/51954037301)
tested commit 9fab555 with 86 passes and four optional hardware or dependency
skips. The live test built the chat image in a fresh Compose project, verified
successful download of the configured Qwen 3.5 9B Q4_K_M model and checked
the model listing and HTTP health. It received 17 for 8 plus 9, brought down
the stack, started it again with the retained volume and received an Urdu
reply. It then deleted the temporary test project and volume. The second
startup retained network access. Offline startup was not tested.

The live test is now opt-in to avoid repeated multi-gigabyte downloads.
The local host had no Docker daemon. Its suite passed 88 tests with the two
Docker tests skipped. See README.md for reproduction instructions.
