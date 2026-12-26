"""Only registered Python handlers define authority."""

from enum import StrEnum
from agents.base_agent import BaseAgent


class Tier(StrEnum):
    READ_ONLY = "READ_ONLY"
    LOCAL_WRITE = "LOCAL_WRITE"
    HIGH_RISK = "HIGH_RISK"


class Registry:
    def __init__(self, agents: list[BaseAgent]):
        self.agents = {agent.name: agent for agent in agents}
        if len(self.agents) != len(agents):
            raise ValueError("Duplicate agent name")

    def tier(self, agent: str, tool: str) -> Tier:
        spec = self.agents[agent].tools[tool]
        if not spec.destructive:
            return Tier.READ_ONLY
        if agent == "organizer" and tool in {"add","finish","reschedule"}:
            return Tier.LOCAL_WRITE
        if (agent, tool) in {("coding", "write_file"), ("memory", "remember_fact")}:
            return Tier.LOCAL_WRITE
        return Tier.HIGH_RISK
