"""Tries the real internet: search, reading a page, tables, a website check. Not part of pytest."""

import tempfile
from pathlib import Path

from benchmate import sites
from benchmate.web import Web, save_table

web = Web()
results = web.search("ESP32-S3 deep sleep current")
print(f"search: {len(results)} results, first {results[0]['url']}")
page = web.read(results[0]["url"])
print(f"read: {page.title!r}, {len(page.text)} characters")
url = "https://en.wikipedia.org/wiki/ESP32"
web.learn(url)
tables = web.tables(url)
file = Path(tempfile.mkdtemp()) / "t.csv"
save_table(tables[0], file)
print(f"tables: {len(tables)}, first has {len(tables[0])} rows, {file.stat().st_size} bytes")
print("website:", sites.check("https://example.com"))
