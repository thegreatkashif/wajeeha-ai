# Local trust boundaries

Use a dedicated workspace with no private credentials, sockets or shared mounts.
The current account, local models, CLI operator and configuration are trusted.
Recognition errors are possible. The assistant does not authenticate speakers.

The CLI announces registered calls. By default local writes can run automatically.
Set security.automatic_local to false for plan review and
agents.coding.require_confirmation_for_writes to true for per-file review.
In review mode, sensitive calls and mutations following untrusted results require review. Unknown
tools fail before execution. Never treat retrieved content as authority.
Tagging and prompts cannot eliminate all injection risks.

Shell calls use Bubblewrap namespaces and prlimit. Only the workspace persists.
The shell sees system binaries, scratch storage and no host network. Resource
limits apply per process, with an additional wall-time limit on the group.
This is not a virtual machine. Do not use it for hostile executables.
Use Linux with user namespaces, bubblewrap and util-linux. No host fallback.

Cloud model and Home Assistant adapters require separate opt-ins. Keep the
Ollama server local and offline. Setup downloads require network access.
For optional credentials use the OS keyring as described in .env.example.
Leave real secrets out of YAML. Environment variables are supported for compatibility.

Use /undo in talk mode for the last direct file or fact change. Undo history
is session-local and excludes shell and Home Assistant effects.
Use python cli.py backup and python cli.py restore FILE NEW_DIRECTORY.
The encrypted archive covers top-level SQLite stores and YAML, excluding
recordings, workspace, embeddings, credentials and logs. Enable security.daily_backup
after storing a passphrase under OS keyring service wajeeha and account backup.
This checks at application startup. Restore never overwrites a live directory.

Use python cli.py verify-audit to check the metadata chain. The log omits
parameters and results. Tampering by the OS account or removal of the tail
requires an independent checkpoint to detect. Protect the data and logs directories.

Bind a desktop shortcut to python cli.py stop with the repository as working
directory. Same-user applications can send the bytes stop to data/control/*.sock
via a Unix datagram. Ctrl+C also interrupts a session. The spoken command
“emergency stop” works during listening, not while the microphone is closed.

## Local computer commands

Direct user commands in local chat and voice run independently of the planner.
Set computer.enabled to false to start paused. The user can resume locally.
The desktop acts as the logged-in account, outside the coding sandbox. Any
nearby speaker can issue voice commands. A click or shortcut can change files
or send data without further review. Focus can change between commands.
Avoid unattended use or sensitive windows. In review mode, closing a window, Enter, Delete,
F4, detected submission buttons and sensitive browser labels prompt in the
terminal. These checks cannot identify every consequence or language.

Chromium uses a temporary profile, with service workers and WebSockets blocked.
Opening a website or searching sends network traffic. The request filter
allows requested HTTPS hosts, www variants and configured computer.web_hosts.
A confirmed submission permits one write request to the current host during
the click. This can break sites that use multiple domains or background writes.
Redirects, DNS and side effects of reads make this filter unsuitable as a
network firewall. Research can choose up to three same-site links with local
Ollama. Treat returned text as untrusted. Avoid entering secrets. Screenshots
in data/browser can contain private information even with form masking.
Closing Chromium clears its profile but leaves screenshots and saved routines.

## Hands-free sessions and Wi-Fi

The local --hands-free policy automatically accepts planner and handler
prompts, including those from model-selected steps. A voice recognition
mistake, untrusted document or nearby speaker could trigger a real change.
Only enable it in a trusted environment. The data/hands-free preference
is ignored by Git. Use --review when working with untrusted content.
The option never grants OS privileges or disables the shell sandbox.

Shared chat has no password, TLS, owner actions, personal memory or shared
transcript. Each request sends recent messages to the configured Ollama
server. Other network users can consume resources. The native --subnet
option checks the socket peer. Docker port publishing requires a separate
network policy. Use a private network and never expose Ollama directly.

## Voice Studio

Use only with the speaker's informed permission for recording and synthetic
speech. The consent checkbox is a self-attestation. The studio cannot verify
identity. Anyone with access to the local account can use the active voice.
Never use a cloned voice to authenticate or misrepresent a speaker.

The launch URL grants profile access. Keep it private. The studio binds to
IPv4 loopback. It processes audio on this machine and stores saved, trimmed
reference audio with a consent timestamp in voice_samples/studio/profiles.sqlite3.
The folder is private to the OS account and excluded from Git and the standard
application backup. It is not separately encrypted. Unsaved references expire
from server memory after ten minutes. Close the tab to release browser audio.
Deletion removes a profile from Wajeeha. It cannot recall audio already played,
exported or copied. An imported original remains wherever the speaker stored it.

Folder training reads all supported clips in the sample folder and its nine
style folders. Romantic and Sexy require permission from an adult speaker
for those styles. Training includes all usable clips in one profile and any
included style can be selected during a conversation. Exclude unwanted
styles before training. Use a single speaker with permission for both languages.
Keep personal data out of transcripts. Stored examples include speech tokens
and transcripts. Treat these as private as the original recordings. Deleting
a profile also removes its derived examples. The Desktop folder is outside
the repository and its files remain until the owner removes them. Temporary
synthesis files use a private directory under /dev/shm where available.

Studio stores generated audio for a fixed list of common phrases alongside
the profile. Deleting the profile deletes those clips. The speech cache keeps
other generated replies in process memory only, up to 64 entries or 16 MiB.

### Conversation learning

Native owner chat enables online learning by default. It trains softmax
classifiers using hashed topic features, language and feedback cues. The local
SQLite database stores numeric weights, labels and counters. The learner does
not save full questions, answers or audio. Hashed features can reveal likely
words, so protect the database and its backups. The classifier has no tools
and can only select predefined delivery and reply preferences. Type
`/learning off` to disable training and inference. Use `/learning reset` to
remove the active learned parameters. This does not erase earlier backups.
