"""The forecast is made up here. evals/live_web.py asks the real service."""

import json

import pytest

from benchmate import weather


def forecast(chance=0, gusts=20, warm=24, hour=10, **at):
    """at: h15=dict(gusts=50) changes one hour of today."""
    days = ["2026-12-24", "2026-12-25"]
    rows = [{"time": f"{d}T{h:02}:00", "warm": warm + (h in (13, 14)) * 4, "chance": chance,
             "rain": 0, "sky": 1, "wind": 9, "gusts": gusts} for d in days for h in range(24)]
    for name, change in at.items():
        rows[int(name[1:])].update(change)
    names = {"warm": "temperature_2m", "chance": "precipitation_probability",
             "rain": "precipitation", "sky": "weather_code", "wind": "wind_speed_10m",
             "gusts": "wind_gusts_10m", "time": "time"}
    return {"current": {"time": f"2026-12-24T{hour:02}:15", "temperature_2m": warm,
                        "weather_code": 0, "wind_speed_10m": 9.4, "wind_gusts_10m": gusts},
            "hourly": {new: [r[old] for r in rows] for old, new in names.items()},
            "daily": {"sunrise": [f"{d}T07:16" for d in days],
                      "sunset": [f"{d}T18:01" for d in days]}}


def seen(data, asked=None):
    def fetch(url):
        if asked is not None:
            asked.append(url)
        if "geocoding" in url:
            found = [{"name": "Bangalore", "latitude": 23.0258, "longitude": 72.5873}]
            return json.dumps({"results": found} if "Nowhere" not in url else {}).encode()
        return json.dumps(data).encode()
    return fetch


def test_telling():
    w = weather.read("bangalore", seen(forecast()))
    assert weather.tell(w) == ("Bangalore, now: 24 °C, clear, wind 9 km/h. 24 to 28 °C in the rest "
                               "of the day. It stays dry.")
    wet = {f"h{h}": {"chance": 70, "rain": 1.5} for h in (15, 16, 17)}
    w = weather.read("bangalore", seen(forecast(**wet)))
    assert "Rain is likely from 3 PM to 6 PM, 70 percent and about 4 mm." in weather.tell(w)
    assert "It stays dry." in weather.tell(w, 1)
    with pytest.raises(weather.NoWeather, match="Nowhere"):
        weather.read("Nowhere", seen({}))


def test_flying():
    def said(**given):
        return weather.flying(weather.read("bangalore", seen(forecast(**given))))
    assert said().startswith("Yes. In Bangalore it is dry today and gusts stay below 20 km/h.")
    assert "airspace" in said()
    storm = {f"h{h}": {"gusts": 52} for h in range(14, 24)}
    assert said(**storm).startswith("Yes, today from 10 AM to 2 PM in Bangalore. At other times "
                                    "gusts reach 52 km/h.")
    assert said(gusts=36).startswith("Better not with a small drone.")
    assert said(gusts=60).startswith("No. In Bangalore gusts reach 60 km/h today.")
    assert said(chance=80).startswith("No. In Bangalore rain is likely from 10 AM to 6 PM, 80 perc")
    assert said(hour=20).startswith("Not any more today")
    assert "LiPo" in said(warm=2)


@pytest.mark.parametrize("text, want", [
    ("weather", ("tell", "", 0)), ("what's the weather today", ("tell", "", 0)),
    ("what is the weather in Pune tomorrow", ("tell", "Pune", 1)),
    ("how is the weather tomorrow in New Delhi", ("tell", "New Delhi", 1)),
    ("what is the temperature in bangalore", ("tell", "bangalore", 0)),
    ("will it rain tomorrow", ("tell", "", 1)), ("do i need an umbrella today", ("tell", "", 0)),
    ("can i fly my drone today", ("flying", "", 0)), ("can we fly tomorrow", ("flying", "", 1)),
    ("is the weather good for flying in Surat", ("flying", "Surat", 0)),
    ("is it too windy to fly", ("flying", "", 0)), ("when can i fly", ("flying", "", 0)),
    ("what is the temperature", None), ("what is the temperature of my cpu", None),
    ("what is the temperature in the heatbed", None), ("can i fly to Delhi", None),
    ("can i fly without a license", None), ("weather sensor for esp32", None),
    ("what's the weather and open chrome", None), ("is it hot", ("tell", "", 0)),
])
def test_understood(text, want):
    assert weather.asked(text) == want


def test_it_asks_for_the_town_once(make_brain, monkeypatch):
    urls = []
    monkeypatch.setattr("benchmate.brain.fetch", lambda url: (seen(forecast(), urls)(url), "", ""))
    brain = make_brain()
    before = brain.emit
    brain.emit = lambda kind, task_id, value: (before(kind, task_id, value), kind == "choice" and (
        value.say("I am in Bangalore.")))
    assert "24 °C" in brain.run("what's the weather")[1]
    assert brain.config.place == "Bangalore" and "name=Bangalore" in urls[0]
    assert brain.run("can I fly my drone today")[1].startswith("Yes.")
    assert "tomorrow" in brain.run("what is the weather in Pune tomorrow")[1]
    assert brain.config.place == "Bangalore" and "name=Pune" in urls[-2]
