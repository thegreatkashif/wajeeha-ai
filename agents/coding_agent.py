from __future__ import annotations

import difflib
import math
from agents import sandbox
import os
import tempfile
from agents.process import bounded
from pathlib import Path
from typing import Awaitable, Callable

from agents.base_agent import BaseAgent

ConfirmFn = Callable[[str], Awaitable[bool]]


class PathEscapesWorkspaceError(Exception):
    pass


class CodingAgent(BaseAgent):
    """Reads, writes, and runs code inside a single workspace root. Every
    path is resolved and checked against that root before touching disk —
    this is the one guard that matters most here, since a coding agent
    with unrestricted filesystem access is the whole ballgame if the
    planner ever hallucinates a path.

    Shell commands always require confirmation: a working directory is not an
    OS sandbox, and prefixes cannot prove that shell commands are safe. Writes
    go through the same gate when require_confirmation_for_writes is set.
    """

    name = "coding"
    description = (
        "Reads and writes files, runs shell commands, and works with git — "
        "file operations use the configured workspace; shell commands need approval."
    )

    def __init__(
        self,
        workspace_root: str,
        safe_shell_commands: list[str],
        require_confirmation_for_writes: bool,
        confirm_fn: ConfirmFn,
        timeout: float = 30,
        output_limit: int = 65536,
        memory_mb: int = 1024,
    ) -> None:
        self._memory_mb = memory_mb
        self._timeout = timeout
        self._output_limit = output_limit
        self._root = Path(workspace_root).resolve()
        self._root.mkdir(parents=True, exist_ok=True)
        # Kept in the constructor for backward-compatible configuration.
        # It is no longer used to bypass confirmation.
        self._require_confirmation_for_writes = require_confirmation_for_writes
        self._confirm_fn = confirm_fn
        super().__init__()

    def register_tools(self) -> None:
        self.add_tool("read_file", "Read a text file. Instruction: relative path.", self.read_file)
        self.add_tool(
            "write_file",
            "Write/overwrite a text file. Instruction: '<relative path>|||<exact content>'.",
            self.write_file,
            destructive=True,
        )
        self.add_tool("list_files", "List files under a relative directory (default: root).", self.list_files)
        self.add_tool(
            "run_shell",
            "Run a shell command inside the workspace. Instruction: the command itself.",
            self.run_shell,
            destructive=True,
        )
        self.add_tool(
            "git_status",
            "Show 'git status' for the workspace repo.",
            lambda _instruction: self.run_shell("git status"),
            destructive=True,
        )

    def _resolve(self, relative_path: str) -> Path:
        candidate = (self._root / relative_path.strip()).resolve()
        if self._root not in candidate.parents and candidate != self._root:
            raise PathEscapesWorkspaceError(
                f"'{relative_path}' resolves outside the workspace root ({self._root})"
            )
        return candidate

    async def read_file(self, instruction: str) -> str:
        path = self._resolve(instruction)
        if not path.exists():
            return f"File not found: {path.relative_to(self._root)}"
        return path.read_bytes().decode("utf-8", errors="replace")

    async def write_file(self, instruction: str) -> str:
        if "|||" not in instruction:
            return "write_file expects '<relative path>|||<exact content>'"
        rel_path, content = instruction.split("|||", 1)
        path = self._resolve(rel_path)

        old = path.read_bytes() if path.exists() else None
        if self._require_confirmation_for_writes:
            name = str(path.relative_to(self._root))
            diff = ""
            if old is not None:
                diff = "\n".join(difflib.unified_diff(
                    old.decode().splitlines(), content.splitlines(),
                    fromfile=name, tofile=name, lineterm=""))
            if not await self._confirm_fn(
                f"Write {name!r}?\n{content}\nExact representation {content!r}\n{diff}"
            ):
                return "Write cancelled by user."

        if self._resolve(rel_path) != path or (path.read_bytes() if path.exists() else None) != old:
            return "Write cancelled. Target changed."
        path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
            tmp.write(content.encode())
        try:
            if old is not None:
                os.chmod(tmp.name, path.stat().st_mode & 0o777)
            os.replace(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
        return f"Wrote {path.relative_to(self._root)}"

    async def list_files(self, instruction: str) -> str:
        rel_dir = instruction.strip() or "."
        path = self._resolve(rel_dir)
        if not path.exists():
            return f"Directory not found: {rel_dir}"
        entries = sorted(p.relative_to(self._root).as_posix() for p in path.rglob("*"))
        return "\n".join(entries) if entries else "(empty)"

    async def run_shell(self, instruction: str) -> str:
        command = instruction.strip()
        if not command:
            return "No command provided."
        approved = await self._confirm_fn(f"Run shell command: `{command}` ?")
        if not approved:
            return "Command cancelled by user."
        return await self._run_raw(command)

    async def _run_raw(self, command: str) -> str:
        argv = sandbox.command(self._root, command, self._memory_mb, math.ceil(self._timeout))
        return await bounded(argv, self._root, self._timeout, self._output_limit)
