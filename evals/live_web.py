"""Tries the real internet: search engines, reading pages, tables, a website check."""

import tempfile
import time
import urllib.request
from pathlib import Path

from ddgs import DDGS

from benchmate import sites
from benchmate.web import Web, save_table

QUERY = "ESP32-S3 deep sleep current"

for engine in ("brave", "duckduckgo", "mojeek", "startpage", "wikipedia", "yahoo", "auto"):
    start = time.time()
    try:
        found = DDGS(timeout=15).text(QUERY, max_results=6, backend=engine)
        print(f"{engine:12} {len(found)} {time.time() - start:4.1f}s {found[0]['href'][:90]}")
    except Exception as error:
        print(f"{engine:12} failed {time.time() - start:4.1f}s {type(error).__name__}: {error}"[:200])
for name, url in {
    "bing rss": "https://www.bing.com/search?format=rss&q=ESP32-S3+deep+sleep+current",
    "marginalia": "https://api.marginalia.nu/public/search/ESP32-S3%20deep%20sleep?count=5",
}.items():
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 Benchmate"})
        body = urllib.request.urlopen(request, timeout=15).read().decode(errors="replace")
        print(f"{name:12} {body.count('<item>') or body.count('url')} hits, {body[:300]!r}")
    except Exception as error:
        print(f"{name:12} failed: {error}")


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
