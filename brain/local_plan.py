"""Fast paths for unambiguous local requests. Dispatch through normal policy."""

import re
from brain import preferences
from brain.planner import Plan, PlanStep


def local_plan(goal, agents):
    def call(agent, tool, instruction):
        if agent in agents:
            return Plan(
                goal=goal, steps=[PlanStep(agent=agent, tool=tool, instruction=instruction)]
            )

    if request := preferences.action(goal):
        return call("memory", *request)
    text = goal.strip().rstrip("?.!")
    if text.lower() in {
        "daily briefing",
        "morning briefing",
        "evening briefing",
        "my briefing",
        "give me a briefing",
        "آج کا خلاصہ",
    }:
        return call("organizer", "briefing", "")
    match = re.fullmatch(r"remind me in (\d{1,5}) (minute|hour|day)s? (?:to )?([^|]+)", text, re.I)
    if match:
        n, unit, title = match.groups()
        minutes = int(n) * {"hour": 60, "day": 1440, "minute": 1}[unit.lower()]
        return call("organizer", "add", f"reminder | {title} | +{minutes}")
    match = re.fullmatch(
        r"(?:add|create) (?:a )?(task|habit|project) (?:called )?([^|]+)", text, re.I
    )
    if match:
        return call("organizer", "add", f"{match[1].lower()} | {match[2]}")
    match = re.fullmatch(
        r"(?:list|show)(?: my)? (tasks|habits|events|projects|expenses|reminders|drafts)",
        text,
        re.I,
    )
    if match:
        return call("organizer", "show", match[1].lower()[:-1])
    match = re.fullmatch(
        r"(?:search|find in) (?:my )?(?:documents|workspace) (?:for )?(.+)", text, re.I
    )
    if match:
        return call("documents", "search", match[1])
    return None
