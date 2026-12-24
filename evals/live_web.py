"""Tries the real internet: search engines, reading pages, tables, a website check."""

import tempfile
import time
from pathlib import Path

from ddgs import DDGS

from benchmate import sites, weather
from benchmate.web import Web, _bing_feed, fetch, save_table

QUERY = "ESP32-S3 deep sleep current"

for engine in ("brave", "duckduckgo", "mojeek", "startpage", "wikipedia", "yahoo", "auto"):
    start = time.time()
    try:
        found = DDGS(timeout=15).text(QUERY, max_results=6, backend=engine)
        print(f"{engine:12} {len(found)} {time.time() - start:4.1f}s {found[0]['href'][:90]}")
    except Exception as error:
        print(f"{engine:12} failed {time.time() - start:4.1f}s {error}"[:200])
try:
    found = _bing_feed(QUERY, 6)
    print(f"{'bing feed':12} {len(found)} {found[0]['url'][:90]}")
except Exception as error:
    print(f"{'bing feed':12} failed: {error}")


def check(name, action):
    try:
        print(f"{name:12} {action()}")
    except Exception as error:
        print(f"{name:12} FAILED {type(error).__name__}: {error}")


def tables():
    url = "https://en.wikipedia.org/wiki/ESP32"
    web.learn(url)
    found = web.tables(url)
    file = Path(tempfile.mkdtemp()) / "t.csv"
    save_table(found[0], file)
    return f"{len(found)} tables, first has {len(found[0])} rows"


def read():
    page = web.read(web.search(QUERY)[0]["url"])
    return f"{page.title!r}, {len(page.text)} characters"


web = Web()
check("search+read", read)
check("tables", tables)
check("website", lambda: sites.check("https://example.com"))
for tell in (weather.tell, weather.flying):
    for day in (0, 1):
        check("weather", lambda t=tell, d=day: t(weather.read(
            "Delhi", lambda url: fetch(url)[0]), d))
