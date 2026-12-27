from __future__ import annotations

import logging
from typing import Awaitable, Callable

from agents.base_agent import BaseAgent
from brain.llm_router import LLMRouter
from brain.local_plan import local_plan
from brain.planner import Plan, Planner
from brain.audit import Audit
from brain.undo import Undo
from brain import preferences
from brain.registry import Registry, Tier
from brain.quick import conversational, quick_answer, greeting_answer
from memory.long_term import LongTermMemory
from memory.learning import Learner, correction, LABELS
from memory.semantic import DisabledSemanticMemory, SemanticMemory
from memory.short_term import ShortTermMemory

logger = logging.getLogger("wajeeha.orchestrator")

ConfirmFn = Callable[[str], Awaitable[bool]]


class Orchestrator:
    """The brain's execution loop: take a user goal, ask the Planner to
    decompose it against the currently registered agents, run each step
    against the right agent/tool, reflect on failures and retry, and write
    the outcome back into memory.

    This is intentionally the only place that both (a) knows about every
    agent and (b) is allowed to execute plan steps — agents don't call each
    other directly, which keeps the "who did what" trail auditable in the
    logs and in long-term memory.
    """

    def __init__(
        self,
        llm_router: LLMRouter,
        short_term: ShortTermMemory,
        long_term: LongTermMemory,
        semantic: SemanticMemory | DisabledSemanticMemory,
        agents: list[BaseAgent],
        max_retries_per_step: int = 2,
        max_plan_steps: int = 12,
        confirm_plan: ConfirmFn | None = None,
        audit: Audit | None = None,
        automatic_local: bool = False,
        announce: Callable[[str], None] | None = None,
    ) -> None:
        self._undo = Undo()
        self._audit = audit
        self._automatic_local = automatic_local
        self._announce = announce
        self._confirm_plan = confirm_plan
        self._llm = llm_router
        self._planner = Planner(llm_router, max_plan_steps=max_plan_steps)
        self._short_term = short_term
        self._long_term = long_term
        self._learner: Learner | None = None
        self._semantic = semantic
        self.registry = Registry(agents)
        self._agents = self.registry.agents
        self._max_retries = max_retries_per_step

    def learning(self) -> Learner:
        # Initialized only for native owner chat. Web and automation routes do not train.
        if self._learner is None:
            self._learner = Learner(self._long_term._conn)
        return self._learner

    async def undo_last(self):
        result = await self._undo.pop()
        if self._audit:
            self._audit.log("undo")
        return result

    def _describe_all_tools(self) -> str:
        return "\n".join(agent.describe_tools() for agent in self._agents.values())

    def _gather_memory_context(self, goal: str) -> str:
        hits = self._semantic.search(goal, n_results=3)
        if not hits:
            return ""
        return "\n".join(f"- {h.text} (score={h.score:.2f})" for h in hits)

    async def handle_goal(
        self, goal: str, *, on_token: Callable[[str], None] | None = None,
        native_chat: bool = False,
    ) -> str:
        learner = self.learning() if native_chat and on_token and "memory" in self._agents else None
        feedback = correction(goal)
        if learner and feedback in LABELS["delivery"] and learner.previous and len(self._short_term):
            # Reuse only the preceding conversational reply, never a tool output.
            previous = self._short_term.as_llm_messages(limit=1)[0]
            if previous["role"] == "assistant" and not previous["content"].startswith("["):
                learner.observe(goal)
                return previous["content"]
        if learner and not feedback:
            learner.previous = None
        answer = quick_answer(goal, set(self._agents))
        if on_token and not answer:
            answer = greeting_answer(goal)
        if answer:
            self._short_term.add_user(goal)
            self._short_term.add_assistant(answer)
            return answer

        history = self._short_term.as_llm_messages(limit=6)

        direct = local_plan(goal, self._agents)
        followup = goal.casefold().strip(" !?.؟۔") in {
            "tell me more", "go on", "explain more", "why", "give me an example",
            "make it shorter", "in urdu", "in english", "مزید بتاؤ", "کیوں", "مثال دو",
        }
        if not direct and on_token and (conversational(goal) or ((feedback or followup) and history)):
            provider = self._llm.get()
            if hasattr(provider, "stream_reply"):
                parts = []
                inferred = learner.predict(goal) if learner and not feedback else {}
                style = (
                    preferences.guidance(self._long_term, inferred, feedback)
                    if "memory" in self._agents else ""
                )
                stream = provider.stream_reply(goal, history, preferences=style) if style else provider.stream_reply(goal, history)
                async for token in stream:
                    parts.append(token)
                    on_token(token)
                answer = "".join(parts).strip()
                if not answer:
                    raise ValueError("Empty model reply")
                if learner and (feedback or not followup):
                    learner.observe(goal)
                self._short_term.add_user(goal)
                self._short_term.add_assistant(answer)
                return answer

        memory_context = self._gather_memory_context(goal)
        plan = direct or await self._planner.create_plan(
            goal=goal,
            available_tools_description=self._describe_all_tools(),
            memory_context=memory_context,
            conversation_history=history,
        )
        private_memory = bool(direct and direct.steps[0].agent == "memory")
        if not private_memory:
            self._short_term.add_user(goal)
        logger.info("Prepared plan with %d steps", len(plan.steps))

        if not plan.steps:
            answer = plan.direct_response or (
                "Hi! I'm here — ask me to do something (control a device, "
                "look something up, work on code) or just chat."
            )
            self._short_term.add_assistant(answer)
            return answer

        for step in plan.steps:
            agent = self._agents.get(step.agent)
            if agent is None or step.tool not in agent.tools:
                answer = f"[{step.agent}.{step.tool}] FAILED: unavailable tool. No steps ran."
                self._short_term.add_assistant(answer)
                return answer

        sensitive = any(self.registry.tier(s.agent,s.tool) == Tier.HIGH_RISK for s in plan.steps)
        tainted = bool(memory_context) or any("[untrusted tool result]" in t["content"] for t in history)
        mutating = any(self.registry.tier(s.agent,s.tool) != Tier.READ_ONLY for s in plan.steps)
        if self._confirm_plan and (not self._automatic_local or sensitive or (not direct and tainted and mutating)):
            preview = "\n".join(f"{s.agent}.{s.tool} {s.instruction!r}" for s in plan.steps)
            if not await self._confirm_plan(f"Run these steps?\n{preview}"):
                if self._audit:
                    self._audit.log("denied")
                answer = "Cancelled. No steps ran."
                if not private_memory:
                    self._short_term.add_assistant(answer)
                return answer

        step_summary = await self._execute_plan(plan)
        # A plan is a prediction, not evidence. Report actual tool results
        # rather than letting a pre-execution response claim success.
        final_summary = step_summary
        if private_memory:
            return preferences.display(goal, final_summary) if on_token else final_summary
        self._short_term.add_assistant("[untrusted tool result] " + final_summary[:1800])
        self._semantic.add(f"Goal: {goal}", metadata={"kind": "goal_log"})
        return final_summary

    async def _execute_plan(self, plan: Plan) -> str:
        results: list[str] = []
        for step in plan.steps:
            agent = self._agents[step.agent]
            spec = agent.tools[step.tool]
            name = f"{step.agent}.{step.tool}"
            if self._announce:
                self._announce(name)
            # Do not repeat a side-effecting call after an uncertain failure.
            max_attempts = 1 if spec.destructive else self._max_retries + 1
            for attempt in range(1, max_attempts + 1):
                step._attempts = attempt
                try:
                    if self._audit:
                        self._audit.log("attempt",name)
                    rollback = self._undo.capture(agent, step.tool, step.instruction)
                    from brain.diagnostics import mark
                    mark(name+" start")
                    step._result = await agent.run_tool(step.tool, step.instruction)
                    mark(name+" done")
                    if rollback and step._result.startswith(("Wrote ", "Remembered:", "Forgotten.")):
                        self._undo.stack.append(rollback)
                        self._undo.stack = self._undo.stack[-20:]
                    cancelled = step._result.startswith(("Cancelled.", "Command cancelled", "Home action cancelled", "Deletion cancelled", "Write cancelled"))
                    if self._audit:
                        self._audit.log("cancelled" if cancelled else "returned",name)
                    failed = step._result.endswith(("Command timed out.","Command stopped.")) or "(command exited " in step._result and "(command exited 0)" not in step._result
                    step._error = "cancelled" if cancelled else "command failed" if failed else None
                    results.append(f"[{step.agent}.{step.tool}] {step._result}")
                    break
                except Exception as exc:  # noqa: BLE001 — deliberately broad: any
                    # tool failure should be caught, logged, and retried/reported
                    # rather than crashing the whole plan.
                    if self._audit:
                        self._audit.log("failed",name)
                    step._error = type(exc).__name__
                    logger.warning(
                        "Step %s.%s failed (attempt %d): %s",
                        step.agent, step.tool, attempt, exc,
                    )
                    if attempt == max_attempts:
                        results.append(
                            f"[{step.agent}.{step.tool}] FAILED after {attempt} attempts: {step._error}"
                        )

            if step._error is not None:
                if len(results) < len(plan.steps):
                    results.append("Remaining steps skipped.")
                break

        return "\n".join(results)