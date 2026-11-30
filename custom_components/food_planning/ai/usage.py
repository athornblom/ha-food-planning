"""Counts the AI calls the integration makes, per kind of task.

In memory only: starts from zero when Home Assistant restarts. Shown in the
integration's downloadable diagnostics. Never holds prompts or answers.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

from ..const import DOMAIN

DATA_KEY = f"{DOMAIN}_ai_usage"


@dataclass
class TaskUsage:
    """The calls made for one kind of task."""

    calls: int = 0
    failures: int = 0
    prompt_chars: int = 0


class AiUsage:
    """The calls made since Home Assistant started."""

    def __init__(self) -> None:
        """Start from zero."""
        self.tasks: dict[str, TaskUsage] = {}

    def started(self, task_name: str, instructions: str) -> TaskUsage:
        """Count a call that is about to be made."""
        usage = self.tasks.setdefault(task_name, TaskUsage())
        usage.calls += 1
        usage.prompt_chars += len(instructions)
        return usage

    def as_dict(self) -> dict[str, dict[str, int]]:
        """For the diagnostics."""
        return {name: asdict(usage) for name, usage in sorted(self.tasks.items())}


def get_usage(data: dict) -> AiUsage:
    """The counter kept in hass.data, so it survives reloads."""
    return data.setdefault(DATA_KEY, AiUsage())
