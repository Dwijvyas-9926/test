"""The companion's own memory: to-dos, notes, reminders, and what you were working on.

It learns only from the user's own words, never from files, emails or web pages, so nothing the
AI reads can plant a false memory. Everything stays in the local database.
"""

from __future__ import annotations

import re
import time
from datetime import datetime, timedelta

from .memory import Memory
from .store import Store

UNITS = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
         "fifteen sixteen seventeen eighteen nineteen").split()
TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70,
        "eighty": 80, "ninety": 90}
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
SPAN = {"second": 1, "sec": 1, "minute": 60, "min": 60, "hour": 3600, "hr": 3600, "day": 86400}

IN = re.compile(r"\b(?:in|after) (?:about )?(\d+|an?|half an?)(?: and a half)? "
                r"(second|sec|minute|min|hour|hr|day)s?\b(?: and a half)?", re.I)
AT = re.compile(r"\bat (\d{1,2})(?:[:.](\d{2}))?\s*(?:([ap])\.?m\.?)?(?=\W|$)"
                r"|\bat (noon|midnight)\b", re.I)
DAY = re.compile(rf"\b(?:on |by |this |next )*(today|tonight|tomorrow|{'|'.join(WEEKDAYS)})"
                 r"(?: (morning|afternoon|evening|night))?\b", re.I)
PART = {"morning": 9, "afternoon": 14, "evening": 18, "night": 21}
MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()
DATE = re.compile(r"\b(?:on |by |the )*(\d{1,2})(?:st|nd|rd|th)?(?: of)? "
                  r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b", re.I)

FACTS = (  # what people say about themselves that is worth keeping
    r"my ((?!list|to-?do|notes?|screen|laptop is slow)[\w' -]{2,40}?) (?:is|are) (?!not\b|on\b|in\b"
    r"|down\b|up\b|slow\b|broken\b)[^?]{2,120}",
    r"(?:i am|i'm) (?:working on|building|studying|learning|preparing for) [^?]{3,120}",
    r"i (?:prefer|always use|usually use|like to use|live in|work at|study at) [^?]{2,120}",
    r"(?:call me|my name is) [\w' -]{2,30}",
)
DO = "Do: "  # in front of what is to be done, not told, when its time comes
PRIVATE = re.compile(r"password|passcode|\bpin\b|otp|cvv|card number|account number|secret|api key",
                     re.I)
HIDDEN = re.compile(r"inprivate|incognito|private browsing|password|bank", re.I)


def numbers(text: str) -> str:
    """'twenty five minutes' -> '25 minutes'. Speech often comes back as words."""
    out: list[str] = []
    ten = 0
    for word in re.split(r"(\s+)", text):
        low = word.lower().strip(" ,.")
        parts = low.split("-")
        if len(parts) == 2 and parts[0] in TENS and parts[1] in UNITS[1:10]:
            out.append(str(TENS[parts[0]] + UNITS.index(parts[1])))
            ten = 0
        elif low in TENS:
            ten = TENS[low]
            out.append(str(ten))
        elif ten and low in UNITS[1:10]:
            while out and not out[-1].strip():
                out.pop()
            out[-1] = str(ten + UNITS.index(low))
            ten = 0
        elif low in UNITS and low != "one":
            out.append(word.lower().replace(low, str(UNITS.index(low))))
            ten = 0
        else:
            out.append(word)
            if low:
                ten = 0
    text = "".join(out)
    text = re.sub(r"\b(?:one|a) (?=(?:hundred|thousand|lakh)\b)", "1 ", text, flags=re.I)
    for name, size in (("hundred", 100), ("thousand", 1000), ("lakh", 100_000)):
        text = re.sub(rf"\b(\d+) {name}\b(?:(?: and)? (\d+)\b(?! (?:hundred|thousand)))?",
                      lambda m, size=size: str(int(m[1]) * size + int(m[2] or 0)), text, flags=re.I)
    return re.sub(r"\b(\d+) point (\d+)\b", r"\1.\2", text, flags=re.I)


def parse_when(text: str, now: datetime | None = None) -> tuple[datetime, str] | None:
    """Find a time in what was said. Returns it with the rest of the sentence."""
    now = now or datetime.now()
    text = numbers(text)
    if found := IN.search(text):
        amount, unit = found[1].lower(), SPAN[found[2].lower()]
        count = 0.5 if amount.startswith("half") else 1 if amount in ("a", "an") else int(amount)
        if "and a half" in found[0].lower():
            count += 0.5
        return now + timedelta(seconds=count * unit), _without(text, found)

    day, clock, rest = DAY.search(text), AT.search(text), text
    date = None if day else DATE.search(text)
    if not (day or clock or date):
        return None
    when, hour, minute = now, None, 0
    if day:
        word = day[1].lower()
        if word == "tomorrow":
            when = now + timedelta(days=1)
        elif word in WEEKDAYS:
            when = now + timedelta(days=(WEEKDAYS.index(word) - now.weekday() - 1) % 7 + 1)
        hour = PART.get((day[2] or ("night" if word == "tonight" else "")).lower())
    elif date:
        month = MONTHS.index(date[2].lower()) + 1
        try:
            when = now.replace(month=month, day=int(date[1]))
        except ValueError:
            return None
        if when.date() < now.date():
            when = when.replace(year=now.year + 1)
    if clock:
        if clock[4]:
            hour = 12 if clock[4].lower() == "noon" else 0
        else:
            hour, minute = int(clock[1]), int(clock[2] or 0)
            half = (clock[3] or "").lower()
            if hour > 23 or minute > 59:
                return None
            if half:
                hour = hour % 12 + (12 if half == "p" else 0)
            elif hour < 12 and (day and (day[2] or day[1]).lower() in
                                ("afternoon", "evening", "night", "tonight")):
                hour += 12
            elif hour < 12 and when.date() == now.date() and hour * 60 + minute <= (
                    now.hour * 60 + now.minute) and hour + 12 > now.hour:
                hour += 12  # "at 5", said at 2 in the afternoon
    when = when.replace(hour=9 if hour is None else hour, minute=minute, second=0, microsecond=0)
    if when <= now:
        when = now + timedelta(hours=1) if day and day[1].lower() == "today" and not clock else (
            when + timedelta(days=1))
    for match in sorted((m for m in (day, clock, date) if m), key=lambda m: -m.start()):
        rest = rest[:match.start()] + rest[match.end():]
    return when, _tidy(rest)


def _without(text: str, match: re.Match) -> str:
    return _tidy(text[:match.start()] + text[match.end():])


def _tidy(text: str) -> str:
    text = re.sub(r"\s+", " ", text).strip(" ,.")
    return re.sub(r"^(?:to|that|about)\s+|\s+(?:by|on|at)$", "", text, flags=re.I)


def said(when: datetime, now: datetime | None = None) -> str:
    """A time the way a person says it."""
    now = now or datetime.now()
    clock = when.strftime("%I:%M %p").lstrip("0").replace(":00", "")
    days = (when.date() - now.date()).days
    if days == 0:
        return f"at {clock}"
    if days == 1:
        return f"tomorrow at {clock}"
    if days < 7:
        return f"on {when:%A} at {clock}"
    return f"on {when.day} {when:%B} at {clock}"


def _length(seconds: float) -> str:
    if seconds < 3600 and seconds % 60:
        return f"{seconds // 60:.0f} min {seconds % 60:.0f} s"
    minutes = round(seconds / 60)
    if minutes < 60:
        return f"{minutes} min"
    return f"{minutes // 60} h {minutes % 60:02} min"


def _exactly(seconds: float) -> str:
    """With the seconds, and tenths below a minute, as a stopwatch says it."""
    if seconds < 60:
        return f"{seconds:.1f} seconds"
    hours, seconds = divmod(round(seconds), 3600)
    start = f"{hours} h " if hours else ""
    return f"{start}{seconds // 60} min {seconds % 60} s"


class Companion:
    def __init__(self, store: Store, memory: Memory):
        self.store, self.memory = store, memory
        self.watch: list[float] = []  # when it started, and each lap

    # Learning

    def learn(self, text: str) -> str:
        """Keep a lasting fact the user stated about themselves. Returns it, or ''."""
        text = " ".join(text.split()).rstrip(".!")
        if len(text) > 200 or PRIVATE.search(text) or "?" in text:
            return ""
        for pattern in FACTS:
            if found := re.search(rf"(?:^|[.,;] |\band |\bbecause )({pattern})$", text, re.I):
                fact = found[1]
                if any(fact.lower() == known.lower() for _, known in self.memory.facts()):
                    return ""
                self.memory.remember(fact[:1].upper() + fact[1:])
                return fact
        return ""

    # To-dos

    def add_todo(self, text: str) -> str:
        due = parse_when(text)
        when, text = due if due else (None, text.strip(" ."))
        if not text:
            return "What should I add?"
        text = text[:1].upper() + text[1:]
        self.store.run(
            "INSERT INTO todos(text, due, done, time) VALUES (?,?,NULL,?)",
            text, when.timestamp() if when else None, time.time(),
        )
        return f"Added: {text}" + (f", due {said(when).removeprefix('at ')}." if when else ".")

    def todos(self) -> list[tuple[int, str, float | None]]:
        return self.store.rows(
            "SELECT id, text, due FROM todos WHERE done IS NULL ORDER BY due IS NULL, due, id"
        )

    def finish_todo(self, which: str) -> str:
        rows = self.todos()
        if which.isdigit():
            found = [r for r in rows if r[0] == int(which)]
        else:
            words = _words(which)
            scored = [(len(words & _words(r[1])), r) for r in rows]
            best = max((s for s, _ in scored), default=0)
            found = [r for s, r in scored if s == best and s >= max(1, len(words) / 2)]
        if not found:
            return ""
        self.store.run("UPDATE todos SET done=? WHERE id=?", time.time(), found[0][0])
        left = len(rows) - 1
        return f"Done: {found[0][1]}. " + (f"{left} left." if left else "Your list is clear.")

    def remove_todo(self, number: int) -> None:
        self.store.run("DELETE FROM todos WHERE id=?", number)

    def describe_todos(self) -> str:
        rows = self.todos()
        if not rows:
            return "Your list is clear."
        return "\n".join(f"- {t}" + (f" ({_due(d)})" if d else "") for _, t, d in rows)

    # Notes

    def add_note(self, text: str) -> str:
        self.store.run("INSERT INTO notes(text, time) VALUES (?,?)", text.strip(), time.time())
        return "Noted."

    def notes(self, query: str = "", limit: int = 30) -> list[tuple[int, str, float]]:
        rows = self.store.rows("SELECT id, text, time FROM notes ORDER BY id DESC LIMIT 1000")
        words = _words(query)
        if words:
            scored = [(len(words & _words(r[1])), r) for r in rows]
            rows = [r for s, r in sorted(scored, key=lambda x: -x[0]) if s]
        return rows[:limit]

    def forget_note(self, number: int) -> None:
        self.store.run("DELETE FROM notes WHERE id=?", number)

    # Reminders and timers

    def remind(self, when: datetime, text: str) -> str:
        self.store.run("INSERT INTO reminders(at, text) VALUES (?,?)", when.timestamp(), text)
        return f"I'll remind you {said(when)}: {text}"

    def timer(self, seconds: float) -> str:
        length = _length(seconds) if seconds >= 60 else f"{seconds:.0f} seconds"
        self.store.run(
            "INSERT INTO reminders(at, text) VALUES (?,?)", time.time() + seconds,
            f"Your {length} timer is done.",
        )
        return f"{length}, starting now."

    def reminders(self) -> list[tuple[int, float, str]]:
        return self.store.rows("SELECT id, at, text FROM reminders ORDER BY at")

    def cancel_reminder(self, number: int) -> None:
        self.store.run("DELETE FROM reminders WHERE id=?", number)

    def cancel_timers(self) -> str:
        found = [r for r in self.reminders() if re.fullmatch(r"Your .+ timer is done\.", r[2])]
        for number, _, _ in found:
            self.cancel_reminder(number)
        return "The timer is off." if found else "No timer is running."

    def start_watch(self) -> str:
        self.watch = [time.time()]
        return "Running."

    def watch_says(self, stop: bool = False) -> str:
        if not self.watch:
            return "The stopwatch is not running. Say \"start the stopwatch\"."
        now = time.time()
        said = f"{_exactly(now - self.watch[0])}{'.' if stop else ' so far.'}"
        if len(self.watch) > 1 and not stop:
            said += f" This lap: {_exactly(now - self.watch[-1])}."
        self.watch = [] if stop else [*self.watch, now]
        return said

    def due(self) -> list[str]:
        out = []
        for number, at, text in self.reminders():
            if at <= time.time():
                self.cancel_reminder(number)
                late = time.time() - at > 300
                if late and text.startswith(DO):  # not hours later, when nobody expects it
                    text = f"I did not {text.removeprefix(DO)}, as I was not running then."
                out.append(text + (f" (this was for {said(datetime.fromtimestamp(at))})"
                                   if late else ""))
        return out

    # What the user was working on

    def saw(self, program: str, title: str, seconds: float) -> None:
        """Called every few seconds with the window in front. Private windows are skipped."""
        if not title or HIDDEN.search(title):
            return
        now = time.time()
        last = self.store.rows("SELECT id, program, title, until FROM activity ORDER BY id DESC "
                               "LIMIT 1")
        if last and last[0][1:3] == (program, title) and now - last[0][3] < seconds * 3:
            self.store.run("UPDATE activity SET until=? WHERE id=?", now, last[0][0])
        else:
            self.store.run(
                "INSERT INTO activity(program, title, since, until) VALUES (?,?,?,?)",
                program, title[:200], now - seconds, now,
            )

    def forget_old(self, days: int = 30) -> None:
        self.store.run("DELETE FROM activity WHERE until < ?", time.time() - days * 86400)

    def forget_activity(self) -> None:
        self.store.run("DELETE FROM activity")
        self.store.run("DELETE FROM links")

    def day(self, date: datetime | None = None) -> str:
        """How one day went: time in each program, and what got finished."""
        date = (date or datetime.now()).replace(hour=0, minute=0, second=0, microsecond=0)
        start, end = date.timestamp(), (date + timedelta(days=1)).timestamp()
        rows = self.store.rows(
            "SELECT program, title, since, until FROM activity WHERE until>=? AND since<?",
            start, end,
        )
        spent: dict[str, float] = {}
        for program, _, since, until in rows:
            name = _program(program)
            spent[name] = spent.get(name, 0) + min(until, end) - max(since, start)
        out = []
        if spent:
            top = sorted(spent.items(), key=lambda item: -item[1])[:5]
            out.append(f"{_length(sum(spent.values()))} at the laptop: "
                       + ", ".join(f"{n} {_length(s)}" for n, s in top) + ".")
        done = self.store.rows("SELECT text FROM todos WHERE done>=? AND done<?", start, end)
        if done:
            out.append("Finished: " + "; ".join(t for (t,) in done) + ".")
        return "\n".join(out)

    def strip(self) -> dict:
        """Today as blocks of time, for the drawing on the Today page."""
        start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0).timestamp()
        blocks, spent = [], {}
        for program, since, until in self.store.rows(
                "SELECT program, since, until FROM activity WHERE until>=? ORDER BY since", start):
            name, since = _program(program), max(since, start)
            spent[name] = spent.get(name, 0) + until - since
            if blocks and blocks[-1][0] == name and since - blocks[-1][2] < 180:
                blocks[-1][2] = max(until, blocks[-1][2])
            else:
                blocks.append([name, since, until])
        blocks = [b for b in blocks if b[2] - b[1] >= 60]
        return {"blocks": blocks, "spent": {
            n: _length(s) for n, s in sorted(spent.items(), key=lambda item: -item[1])}}

    def last_worked_on(self, limit: int = 4) -> list[str]:
        """The windows most time went to in the last day of use, before the past few minutes."""
        rows = self.store.rows(
            "SELECT program, title, until - since, until FROM activity WHERE until<? "
            "ORDER BY id DESC LIMIT 400", time.time() - 180,
        )
        if not rows:
            return []
        newest, total = rows[0][3], {}
        for program, title, length, until in rows:
            if newest - until < 6 * 3600:
                key = (_program(program), re.sub(r"^[*●] ?|\s+[-–—|] [^-–—|]{1,30}$", "", title))
                total[key] = total.get(key, 0) + length
        top = sorted(total.items(), key=lambda item: -item[1])[:limit]
        return [f"{title} in {program} ({_length(s)})" for (program, title), s in top if s >= 30]


def _program(name: str) -> str:
    known = {"msedge": "Edge", "chrome": "Chrome", "code": "VS Code", "explorer": "File Explorer",
             "winword": "Word", "excel": "Excel", "powerpnt": "PowerPoint"}
    name = re.sub(r"\.exe$", "", name, flags=re.I)
    return known.get(name.lower(), name)


def _due(stamp: float) -> str:
    when = datetime.fromtimestamp(stamp)
    return "overdue" if when < datetime.now() else said(when).removeprefix("at ")


def _words(text: str) -> set[str]:
    return {w for w in re.findall(r"\w+", text.lower()) if len(w) > 2} - {"the", "and", "for"}
