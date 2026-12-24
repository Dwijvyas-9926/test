"""Weather now, today and tomorrow, and whether a small drone can fly. From Open-Meteo, which needs
no key and no account. Only the name of the place goes out."""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

GUSTS, TOO_MUCH = 30, 40  # km/h, for a drone below a kilogram
RAIN = 40  # percent, from here on it counts as rain
SKY = {0: "clear", 1: "mostly clear", 2: "partly cloudy", 3: "cloudy", 45: "foggy", 48: "foggy",
       51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 56: "freezing drizzle",
       57: "freezing drizzle", 61: "light rain", 63: "rain", 65: "heavy rain", 66: "freezing rain",
       67: "freezing rain", 71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains",
       80: "light showers", 81: "showers", 82: "heavy showers", 85: "snow showers",
       86: "heavy snow showers", 95: "a thunderstorm", 96: "a thunderstorm with hail",
       99: "a thunderstorm with hail"}
PLACES = "https://geocoding-api.open-meteo.com/v1/search?count=1&language=en&format=json&name="
FORECAST = ("https://api.open-meteo.com/v1/forecast?latitude={0:.2f}&longitude={1:.2f}"
            "&current=temperature_2m,weather_code,wind_speed_10m,wind_gusts_10m"
            "&hourly=temperature_2m,precipitation_probability,precipitation,weather_code,"
            "wind_speed_10m,wind_gusts_10m&daily=sunrise,sunset&timezone=auto&forecast_days=2")


CLOCK = ("https://api.open-meteo.com/v1/forecast?latitude={0:.2f}&longitude={1:.2f}"
         "&current=temperature_2m&timezone=auto")
CLOCK_ASKED = re.compile(
    r"(?:(?:what(?:'s| is) )?(?:the )?(?:current |local )?time(?: is it)?|what time is it"
    r"|what's the clock)(?: right)?(?: now)? in "
    r"(?P<place>(?!the\b|my\b|\w+ minutes)[^\W\d][^\d]{1,40}?)"
    r"(?: right now| now)?", re.I)


class NoWeather(Exception):
    """The message says why."""


@dataclass
class Hour:
    at: int  # hour of the day
    warm: float
    chance: float  # of rain, percent
    rain: float  # mm
    sky: int
    wind: float
    gusts: float

    @property
    def wet(self) -> bool:
        return self.chance >= RAIN or self.rain >= .3


@dataclass
class Weather:
    place: str
    now: dict
    hour: int
    days: list[list[Hour]]
    light: list[tuple[int, int]]  # the first and the last full hour with daylight


def _place(place: str, fetch: Callable[[str], bytes]) -> dict:
    found = json.loads(fetch(PLACES + quote(place))).get("results")
    if not found:
        raise NoWeather(f"I don't know a place called {place}.")
    return found[0]


def read(place: str, fetch: Callable[[str], bytes]) -> Weather:
    there = _place(place, fetch)
    data = json.loads(fetch(FORECAST.format(there["latitude"], there["longitude"])))
    hourly, now = data["hourly"], data["current"]
    hours = [Hour(int(t[11:13]), *(v if v is not None else 0 for v in rest)) for t, *rest in zip(
        hourly["time"], hourly["temperature_2m"], hourly["precipitation_probability"],
        hourly["precipitation"], hourly["weather_code"], hourly["wind_speed_10m"],
        hourly["wind_gusts_10m"], strict=True)]
    light = [(int(up[11:13]) + 1, int(down[11:13]) - 1) for up, down in zip(
        data["daily"]["sunrise"], data["daily"]["sunset"], strict=True)]
    return Weather(there["name"], now, int(now["time"][11:13]),
                   [hours[:24], hours[24:48]], light)


def time_in(place: str, fetch: Callable[[str], bytes], now: datetime | None = None) -> str:
    there = _place(place, fetch)
    data = json.loads(fetch(CLOCK.format(there["latitude"], there["longitude"])))
    here = now or datetime.now(timezone.utc)
    clock = here + timedelta(seconds=data["utc_offset_seconds"])
    mine = (here.astimezone().utcoffset() or timedelta()).total_seconds()
    gap = data["utc_offset_seconds"] - mine
    hours, minutes = divmod(round(abs(gap) / 60), 60)
    apart = "the same time as here" if not gap else (
        f"{hours} h{f' {minutes} min' if minutes else ''} "
        f"{'ahead of' if gap > 0 else 'behind'} you")
    said = f"It's {clock:%I:%M %p} on {clock:%A} in {there['name']}, {apart}."
    return said.replace("'s 0", "'s ")


def clock_asked(text: str) -> str:
    """The place in "what time is it in New York", or nothing."""
    match = CLOCK_ASKED.fullmatch(text)
    return match["place"] if match else ""


def town(said: str) -> str:
    """"I live in Bangalore." is Bangalore."""
    return re.sub(r"^(?:(?:i|we)(?:'m| am| are| live)?(?: living)? ?in|it's|it is|in|my (?:town"
                  r"|city) is) ", "", said.strip(" ."), flags=re.I)


def clock(hour: int) -> str:
    return f"{(hour - 1) % 12 + 1} {'AM' if hour % 24 < 12 else 'PM'}"


def _spans(hours: list[Hour]) -> list[tuple[int, int]]:
    """Hours that follow each other, as (first, end)."""
    out: list[tuple[int, int]] = []
    for h in hours:
        if out and out[-1][1] == h.at:
            out[-1] = (out[-1][0], h.at + 1)
        else:
            out.append((h.at, h.at + 1))
    return out


def _said(spans: list[tuple[int, int]]) -> str:
    return " and ".join(f"from {clock(a)} to {clock(b)}" for a, b in spans[:2])


def rain(hours: list[Hour]) -> str:
    wet = [h for h in hours if h.wet]
    if not wet:
        return "It stays dry."
    most = max(h.chance for h in wet)
    amount = sum(h.rain for h in wet)
    return (f"Rain is likely {_said(_spans(wet))}, {most:.0f} percent"
            + (f" and about {amount:.0f} mm" if amount >= 1 else "") + ".")


def tell(w: Weather, day: int = 0) -> str:
    hours = [h for h in w.days[day] if day or h.at >= w.hour] or w.days[day][-1:]
    low, high = min(h.warm for h in hours), max(h.warm for h in hours)
    out = [f"{w.place}, {'tomorrow' if day else 'now'}:"]
    if day:
        noon = w.days[1][12]
        out.append(f"{low:.0f} to {high:.0f} °C, {SKY.get(noon.sky, 'mixed')} at noon.")
    else:
        out.append(f"{w.now['temperature_2m']:.0f} °C, {SKY.get(w.now['weather_code'], 'mixed')}, "
                   f"wind {w.now['wind_speed_10m']:.0f} km/h.")
        if len(hours) > 2:
            out.append(f"{low:.0f} to {high:.0f} °C in the rest of the day.")
    out.append(rain(hours))
    if (gusts := max(h.gusts for h in hours)) >= 40:
        out.append(f"Gusts up to {gusts:.0f} km/h.")
    return " ".join(out)


def flying(w: Weather, day: int = 0) -> str:
    """Whether a small drone can fly, and when."""
    first, last = w.light[day]
    hours = [h for h in w.days[day] if max(first, w.hour if not day else 0) <= h.at <= last]
    when = "tomorrow" if day else "today"
    if not hours:
        return (f"Not any more today: it is getting dark in {w.place}. Tomorrow: "
                + flying(w, 1) if not day else "There is no daylight then.")

    def fine(h: Hour) -> bool:
        return not h.wet and h.gusts <= GUSTS and h.sky < 45

    good = _spans([h for h in hours if fine(h)])
    careful = _spans([h for h in hours if not h.wet and h.sky < 45 and h.gusts <= TOO_MUCH])
    gusts = max(h.gusts for h in hours)
    calm = min(hours, key=lambda h: h.gusts)
    if good and good[0] == (hours[0].at, hours[-1].at + 1):
        out = f"Yes. In {w.place} it is dry {when} and gusts stay below {max(gusts, 5):.0f} km/h."
    elif good:
        best = sorted(good, key=lambda s: s[0] - s[1])[:2]
        why = (f"gusts reach {gusts:.0f} km/h" if gusts > GUSTS else
               "rain is likely" if any(h.wet for h in hours) else "it is foggy")
        out = f"Yes, {when} {_said(sorted(best))} in {w.place}. At other times {why}."
    elif careful:
        out = (f"Better not with a small drone. In {w.place} gusts reach {gusts:.0f} km/h {when}. "
               f"The calmest is {clock(calm.at)}, with {calm.gusts:.0f} km/h.")
    else:
        why = (f"gusts reach {gusts:.0f} km/h" if gusts > TOO_MUCH else rain(hours)[0].lower()
               + rain(hours)[1:-1] if any(h.wet for h in hours) else "it is foggy")
        out = f"No. In {w.place} {why} {when}."
    cold = min(h.warm for h in hours)
    if cold < 8:
        out += f" At {cold:.0f} °C a LiPo gives less, so warm it first and fly shorter."
    return (f"{out}\nBasis: the forecast, and limits for a drone below 1 kg: dry, daylight, gusts "
            f"up to {GUSTS} km/h. Check the airspace map of your area too.")


WHEN = r"(?P<{0}>today|tonight|now|right now|outside|this (?:morning|afternoon|evening)|tomorrow)"
PLACE = r"(?:in|at|for) (?!the\b|my\b|this\b|that\b|it\b)(?P<{0}>[^\W\d][\w .'-]{{1,40}}?)"
TAIL = (rf"(?: {WHEN.format('w1')})?(?: outside)?(?: {PLACE.format('p1')})?"
        rf"(?: {WHEN.format('w2')})?")
CRAFT = r"(?: (?:my |a |the |our )?(?:drone|quad|quadcopter|plane|uav|fpv|it))?"
ASKED = [(re.compile(pattern + TAIL, re.I), do) for pattern, do in (
    (r"(?:(?:what(?:'s| is| will)?|how(?:'s| is| will)?|tell me|show(?: me)?|check|get)(?: be)? )?"
     r"(?:the |today's |tomorrow's )?(?:current )?(?:weather(?: forecast| report)?|forecast)"
     r"(?: (?:be|look|looking|like|going to be))*", "tell"),
    (r"(?:what(?:'s| is| will)?|how(?:'s| is)?) (?:the )?(?:current )?temperature(?: be)?"
     r"(?=.* (?:today|now|outside|tomorrow|tonight|in|at)\b)", "tell"),
    (r"(?:will|is) it (?:going to |gonna )?(?:rain(?:ing)?|be (?:hot|cold|windy|sunny|dry|warm)"
     r"|hot|cold|windy|sunny|warm)", "tell"),
    (r"how (?:hot|cold|warm|windy) (?:is it|will it be|is it going to be)", "tell"),
    (r"(?:do|will) i need (?:an umbrella|a raincoat|a jacket)", "tell"),
    (rf"(?:can|could|should|may) (?:i|we) (?:go )?fly(?:ing)?{CRAFT}", "flying"),
    (rf"when (?:can|should) (?:i|we) fly{CRAFT}", "flying"),
    (r"(?:is it|is the weather|is the wind)(?: (?:good|safe|ok|okay|fine|too windy|too strong"
     rf"|calm|calm enough|right))(?: weather| enough)? (?:to fly|for flying|to go flying){CRAFT}",
     "flying"),
)]


def asked(text: str) -> tuple[str, str, int] | None:
    """(tell or flying, the place or nothing, 0 for today and 1 for tomorrow)"""
    for pattern, do in ASKED:
        if match := pattern.fullmatch(text):
            when = f"{match['w1'] or ''} {match['w2'] or ''} {text}".lower()
            return do, (match["p1"] or "").strip(), int("tomorrow" in when)
    return None
