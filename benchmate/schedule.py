"""Jobs that run at a set time each day while Benchmate is open."""

from __future__ import annotations

import re
from datetime import datetime

from .store import Store

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
PHRASE = re.compile(
    r"every\s+(day|weekday|weekend|morning|evening|night"
    r"|(?:mon|tues|wednes|thurs|fri|satur|sun)day)"
    r"(?:\s+at\s+(\d{1,2})(?:[:.](\d{2}))?\s*(am|pm)?)?\s*[,:]?\s+(.+)", re.I | re.S,
)
DEFAULT_TIMES = {"morning": "08:00", "evening": "19:00", "night": "22:00"}


class ScheduleError(Exception):
    pass


def parse(text: str) -> tuple[str, str, str] | None:
    """'every weekday at 7:30 briefing' -> ('07:30', 'mon,tue,wed,thu,fri', 'briefing')"""
    match = PHRASE.fullmatch(text.strip())
    if not match:
        return None
    when, hour, minute, half, request = match.groups()
    when = when.lower()
    if hour is None:
        if when not in DEFAULT_TIMES:
            return None
        at = DEFAULT_TIMES[when]
    else:
        number = int(hour)
        if half:
            number = number % 12 + (12 if half.lower() == "pm" else 0)
        elif when in ("evening", "night") and number < 12:
            number += 12
        at = f"{number:02}:{minute or '00'}"
    if when == "weekday":
        days = DAYS[:5]
    elif when == "weekend":
        days = DAYS[5:]
    elif when.endswith("day") and when != "day":
        days = (when[:3],)
    else:
        days = DAYS
    return at, ",".join(days), request.strip()


class Schedule:
    def __init__(self, store: Store):
        self.store = store

    def add(self, at: str, days: str, request: str, now: datetime | None = None) -> str:
        now = now or datetime.now()
        try:
            at = datetime.strptime(at, "%H:%M").strftime("%H:%M")
        except ValueError:
            raise ScheduleError("The time must look like 07:30.") from None
        names = [d.strip().lower()[:3] for d in days.split(",") if d.strip()] or list(DAYS)
        if any(d not in DAYS for d in names):
            raise ScheduleError(f"Days must be from {', '.join(DAYS)}.")
        # If today's time has already passed, the first run is next time and not right now.
        last = now.date().isoformat() if at <= now.strftime("%H:%M") else ""
        self.store.run(
            "INSERT INTO jobs(at, days, request, last_run) VALUES (?,?,?,?)",
            at, ",".join(names), request, last,
        )
        return f"Scheduled at {at} ({_days(names)}): {request}"

    def due(self, now: datetime) -> list[str]:
        """Requests whose time has come. One missed while the laptop slept runs once, late."""
        today, out = now.date().isoformat(), []
        for number, at, days, request, last in self.store.rows(
            "SELECT id, at, days, request, last_run FROM jobs"
        ):
            is_day = DAYS[now.weekday()] in days.split(",")
            if is_day and last != today and at <= now.strftime("%H:%M"):
                self.store.run("UPDATE jobs SET last_run=? WHERE id=?", today, number)
                out.append(request)
        return out

    def remove(self, number: int) -> str:
        found = self.store.run("DELETE FROM jobs WHERE id=?", number)
        return "Removed." if found else f"There is no scheduled job number {number}."

    def describe(self) -> str:
        rows = self.store.rows("SELECT id, at, days, request FROM jobs ORDER BY at")
        if not rows:
            return "Nothing is scheduled."
        return "\n".join(f"{n}. {at} ({_days(d.split(','))}): {r}" for n, at, d, r in rows)


def _days(names: list[str]) -> str:
    return "every day" if len(set(names)) == 7 else ", ".join(names)
