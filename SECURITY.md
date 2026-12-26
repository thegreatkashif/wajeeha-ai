# Local trust boundaries

Use a dedicated workspace with no private credentials, sockets or shared mounts.
The current account, local models, CLI operator and configuration are trusted.
Recognition errors are possible. The assistant does not authenticate speakers.

The CLI announces registered calls. By default local writes can run automatically.
Set security.automatic_local to false for plan review and
agents.coding.require_confirmation_for_writes to true for per-file review.
Sensitive calls and mutations following untrusted results require review. Unknown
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
