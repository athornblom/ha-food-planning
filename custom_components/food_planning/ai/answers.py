"""Reading the AI's answers. Malformed lines are skipped."""

from __future__ import annotations

import re
from typing import Any

from ..domain.sections import DEFAULT_SECTION, SECTIONS


def as_minutes(value: Any) -> int | None:
    """A positive number of minutes (up to a week), or None."""
    if isinstance(value, str) and (
        match := re.match(r"\s*(\d+)\s*(?:min\w*)?\s*$", value)
    ):
        value = match.group(1)
    try:
        minutes = round(float(value))
    except (TypeError, ValueError, OverflowError):
        return None
    return minutes if 0 < minutes <= 10080 else None


def as_text_list(value: Any) -> list[str]:
    if isinstance(value, str):
        value = value.splitlines()
    if not isinstance(value, list):
        return []
    return [str(v).strip() for v in value if str(v).strip()]


def as_optional_text(value: Any) -> str | None:
    return str(value).strip() or None if value else None


_NAME_RE = re.compile(r"^\s*(\d+)\s*[|:.)-]\s*(.+?)\s*$")


def parse_names(lines: Any) -> dict[int, str]:
    """Parse '<n> | name' lines into {n-1: name}. Malformed lines are skipped."""
    if isinstance(lines, str):
        lines = lines.splitlines()
    if not isinstance(lines, list):
        return {}
    names: dict[int, str] = {}
    for line in lines:
        if match := _NAME_RE.match(str(line)):
            name = " ".join(match.group(2).casefold().strip(" \"'").split())
            if name:
                names[int(match.group(1)) - 1] = name
    return names


def parse_spellings(lines: Any) -> dict[int, str]:
    """The corrected spelling from '<n> | name | section | spelling' lines.

    As written, not lowercased. Left out when there is none, or it's "=".
    """
    if isinstance(lines, str):
        lines = lines.splitlines()
    if not isinstance(lines, list):
        return {}
    result: dict[int, str] = {}
    for line in lines:
        if not (match := _NAME_RE.match(str(line))):
            continue
        parts = match.group(2).split("|")
        # The number's own "|" is already gone: name | section | spelling.
        if len(parts) < 3:
            continue
        spelling = " ".join(parts[2].strip(" \"'").split())
        if spelling and spelling != "=":
            result[int(match.group(1)) - 1] = spelling
    return result


def parse_named(lines: Any) -> dict[int, tuple[str, str]]:
    """Parse '<n> | name | section' lines into {n-1: (name, section)}.

    An unknown or missing section becomes DEFAULT_SECTION.
    """
    result: dict[int, tuple[str, str]] = {}
    for index, value in parse_names(lines).items():
        name, section = ([*value.split("|"), ""])[:2]
        name = name.strip(" \"'")
        section = section.strip(" \"'")
        if name:
            result[index] = (name, section if section in SECTIONS else DEFAULT_SECTION)
    return result
