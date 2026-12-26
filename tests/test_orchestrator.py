import json

import pytest

from agents.memory_agent import MemoryAgent
from brain.llm_router import LLMResponse
from brain.orchestrator import Orchestrator
from memory.long_term import LongTermMemory
from memory.short_term import ShortTermMemory


class ScriptedRouter:
    def __init__(self, *plans):
        self.plans = iter(plans)
        self.requests = []

    async def complete(self, messages, **kwargs):
        self.requests.append(messages)
        return LLMResponse(json.dumps(next(self.plans)), 'test', 'scripted')


class NoSemantic:
    def search(self, *_args, **_kwargs):
        return []

    def add(self, *_args, **_kwargs):
        pass


@pytest.mark.asyncio
async def test_real_orchestrator_passes_prior_context_and_executes_tool(tmp_path):
    router = ScriptedRouter(
        {'goal': 'hello', 'direct_response': 'Hello', 'steps': []},
        {'goal': 'remember', 'direct_response': None, 'steps': [
            {'agent': 'memory', 'tool': 'remember_fact', 'instruction': 'project | color | blue'}]},
        {'goal': 'recall', 'direct_response': None, 'steps': [
            {'agent': 'memory', 'tool': 'recall_fact', 'instruction': 'project | color'}]},
    )
    storage = LongTermMemory(str(tmp_path / 'facts.sqlite'))
    try:
        orch = Orchestrator(router, ShortTermMemory(), storage, NoSemantic(), [MemoryAgent(storage)])
        assert await orch.handle_goal('hello') == 'Hello'
        assert 'Remembered:' in await orch.handle_goal('Remember that color')
        assert 'project.color = blue' in await orch.handle_goal('What color?')
        second_prompt = router.requests[1][-1]['content']
        assert 'hello' in second_prompt and 'Hello' in second_prompt
        assert second_prompt.count('Remember that color') == 1
    finally:
        storage.close()


@pytest.mark.asyncio
async def test_failed_tool_does_not_report_planner_success(tmp_path):
    router = ScriptedRouter({'goal':'invalid', 'direct_response':'Done!', 'steps':[
        {'agent':'unknown','tool':'thing','instruction':'noop'}]})
    storage=LongTermMemory(str(tmp_path/'facts.sqlite'))
    try:
        orch=Orchestrator(router,ShortTermMemory(),storage,NoSemantic(),[],max_retries_per_step=0)
        assert 'FAILED' in await orch.handle_goal('Do thing')
    finally:
        storage.close()


@pytest.mark.asyncio
async def test_uncertain_side_effect_not_retried(tmp_path):
    from agents.base_agent import BaseAgent
    class SideEffect(BaseAgent):
        name = 'fake'
        description = 'Test-only side effect'
        calls = 0
        def register_tools(self):
            self.add_tool('perform', 'test', self.perform, destructive=True)
        async def perform(self, _):
            self.calls += 1
            raise TimeoutError('response unavailable')
    agent = SideEffect()
    router = ScriptedRouter({'goal':'test', 'steps':[{'agent':'fake','tool':'perform','instruction':'test'}]})
    storage = LongTermMemory(str(tmp_path/'facts.sqlite'))
    try:
        orch = Orchestrator(router, ShortTermMemory(), storage, NoSemantic(), [agent], max_retries_per_step=2)
        assert 'FAILED after 1 attempts' in await orch.handle_goal('test')
        assert agent.calls == 1
    finally:
        storage.close()


@pytest.mark.asyncio
async def test_invalid_plan_repaired_before_execution():
    from brain.planner import Planner
    router = ScriptedRouter(["invalid"], {"goal": "hi", "direct_response": "Hi!"})
    plan = await Planner(router).create_plan("hi", "")
    assert plan.direct_response == "Hi!"
    assert len(router.requests) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize("invalid_last", [True, False])
async def test_check_entire_plan_before_writes(tmp_path, invalid_last):
    prompts = []

    async def decline(prompt):
        prompts.append(prompt)
        return False

    steps = [{"agent": "memory", "tool": "remember_fact", "instruction": "user | color | red"}]
    if invalid_last:
        steps.append({"agent": "memory", "tool": "unknown", "instruction": "x"})
    router = ScriptedRouter({"goal": "test", "steps": steps})
    storage = LongTermMemory(str(tmp_path / "test.sqlite"))
    try:
        brain = Orchestrator(router, ShortTermMemory(), storage, NoSemantic(),
                             [MemoryAgent(storage)], confirm_plan=decline)
        assert "No steps ran" in await brain.handle_goal("test")
        assert storage.get("user", "color") is None
        assert len(prompts) == (0 if invalid_last else 1)
    finally:
        storage.close()
