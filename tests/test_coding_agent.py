import tempfile

import pytest

from agents.coding_agent import CodingAgent, PathEscapesWorkspaceError


async def _always_confirm(_prompt: str) -> bool:
    return True


async def _always_deny(_prompt: str) -> bool:
    return False


@pytest.mark.asyncio
async def test_read_write_roundtrip():
    with tempfile.TemporaryDirectory() as tmp:
        agent = CodingAgent(
            workspace_root=tmp,
            safe_shell_commands=["git status"],
            require_confirmation_for_writes=False,
            confirm_fn=_always_confirm,
        )
        result = await agent.write_file("notes.txt ||| hello world")
        assert "Wrote notes.txt" in result
        content = await agent.read_file("notes.txt")
        assert content.strip() == "hello world"


@pytest.mark.asyncio
async def test_write_blocked_without_confirmation():
    with tempfile.TemporaryDirectory() as tmp:
        agent = CodingAgent(
            workspace_root=tmp,
            safe_shell_commands=[],
            require_confirmation_for_writes=True,
            confirm_fn=_always_deny,
        )
        result = await agent.write_file("notes.txt ||| hello world")
        assert "cancelled" in result.lower()


@pytest.mark.asyncio
async def test_path_traversal_is_blocked():
    with tempfile.TemporaryDirectory() as tmp:
        agent = CodingAgent(
            workspace_root=tmp,
            safe_shell_commands=[],
            require_confirmation_for_writes=False,
            confirm_fn=_always_confirm,
        )
        with pytest.raises(PathEscapesWorkspaceError):
            agent._resolve("../../etc/passwd")


@pytest.mark.asyncio
async def test_previously_allowlisted_shell_command_requires_confirmation():
    with tempfile.TemporaryDirectory() as tmp:
        agent = CodingAgent(
            workspace_root=tmp,
            safe_shell_commands=["echo"],
            require_confirmation_for_writes=False,
            confirm_fn=_always_deny,
        )
        result = await agent.run_shell("echo hi")
        assert "cancelled" in result.lower()


@pytest.mark.asyncio
async def test_git_status_and_command_prefix_never_bypass_confirmation(tmp_path):
    agent = CodingAgent(str(tmp_path), ["git status", "echo"], True, _always_deny)
    assert "cancelled" in (await agent.run_tool("git_status", "")).lower()
    assert "cancelled" in (await agent.run_shell("echo demo; echo second")).lower()


@pytest.mark.asyncio
async def test_approved_shell_command_still_runs(tmp_path):
    agent = CodingAgent(str(tmp_path), [], True, _always_confirm)
    assert "hi" in await agent.run_shell("echo hi")