"""Finds the datasheet of a part, on the laptop first and then on the web, and the pages in it that
answer a question."""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path

from ..documents import Unreadable, pdf_pages
from ..web import Web, WebError, fetch

MOST = 40_000_000
MANUFACTURERS = re.compile(
    r"(?:^|\.)(?:ti|st|analog|microchip|nxp|infineon|onsemi|bosch-sensortec|espressif|invensense"
    r"|tdk|maximintegrated|renesas|vishay|diodes|nordicsemi|raspberrypi|allegromicro|honeywell"
    r"|melexis|ams|sensirion|adafruit|sparkfun|arduino|mouser|digikey|farnell|alldatasheet"
    r"|datasheetspdf|handsontec|components101|pololu)\.(?:com|cc|org|net)$")
SHOPS = re.compile(r"adafruit|sparkfun|arduino|mouser|digikey|farnell|alldatasheet|datasheetspdf"
                   r"|handsontec|components101|pololu")
DIRECT = ((re.compile(r"stm32[a-z]\w{5}", re.I),  # where a maker keeps them, by the part's name
           "https://www.st.com/resource/en/datasheet/{}.pdf"),)
STOP = set("the a an of what is are in for to on how much many does do can its it max maximum min "
           "minimum tell me".split())
# Words people use, and what datasheets call the same thing
ALSO = {
    "maximum": "absolute maximum ratings", "max": "absolute maximum ratings",
    "supply": "supply voltage vdd vcc", "voltage": "voltage vdd vcc vin", "pinout": "pin "
    "configuration description", "pins": "pin configuration description", "pin": "pin",
    "current": "current consumption supply idd icc", "power": "power dissipation consumption",
    "address": "address i2c slave sdo ad0", "temperature": "temperature operating range",
    "size": "package dimensions outline", "dimensions": "package dimensions outline",
    "registers": "register map", "register": "register map",
}


def key(part: str) -> str:
    return re.sub(r"[^a-z0-9]", "", part.lower())


def on_laptop(part: str, search: Callable[[str], list[dict]]) -> Path | None:
    """A PDF with the part in its name. Its contents do not count: a report mentions parts too."""
    wanted = key(part)
    for found in search(part) + search(re.sub(r"(?<=[a-z])(?=\d)", " ", part.lower())):
        path = Path(found["path"])
        if path.suffix.lower() == ".pdf" and wanted in key(path.stem) and path.is_file():
            return path
    return None


def save(part: str, web: Web, path: Path, step: Callable[[str], None],
         official: bool = False) -> str:
    """Saves the datasheet of a part under this name. Returns where it came from."""
    for pattern, address in DIRECT:
        if not pattern.fullmatch(part):
            continue
        url = address.format(part.lower())
        step(f"getting the datasheet of {part}")
        try:
            body, _, final = fetch(url, MOST, timeout=10, most=40)
            if body[:5] == b"%PDF-" and key(part)[:9] in key(" ".join(pdf_pages(body, 3))):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(body)
                return final
        except (WebError, Unreadable):
            pass  # the search may know another place
    found, final = from_web(part, web, path.parent, step, path.name, official)
    return final


def _host(url: str) -> str:
    return re.sub(r"^https?://([^/]+).*", r"\1", url).lower()


def _official(url: str) -> bool:
    return bool(MANUFACTURERS.search(_host(url)) and not SHOPS.search(_host(url)))


def from_web(part: str, web: Web, folder: Path, step: Callable[[str], None],
             called: str = "", official: bool = False) -> tuple[Path, str]:
    """Downloads it. Returns the file and where it came from. official: only from its maker."""
    step(f"looking for the datasheet of {part}")
    results = web.search(f"{part} datasheet pdf", 12)

    def rank(url: str) -> tuple:
        host = re.sub(r"^https?://([^/]+).*", r"\1", url).lower()
        return (key(part) not in key(url), ".pdf" not in url.lower(),
                not MANUFACTURERS.search(host))
    wanted = key(part)
    tried = 0
    for result in sorted(results, key=lambda r: rank(r["url"])):
        url = result["url"]
        if official and not _official(url):
            continue
        if ".pdf" not in url.lower() and not MANUFACTURERS.search(
                re.sub(r"^https?://([^/]+).*", r"\1", url).lower()):
            continue
        if tried >= 5:
            break
        tried += 1
        try:
            body, _, final = fetch(web.allow(url), MOST, timeout=8, most=25)
            if body[:5] != b"%PDF-":
                links = [u for u in web.read(url).links if ".pdf" in u.lower() and (
                    wanted in key(u) or "datasheet" in u.lower())]
                if not links:
                    continue
                body, _, final = fetch(links[0], MOST, timeout=8, most=25)
            if body[:5] != b"%PDF-":
                continue
            start = key(" ".join(pdf_pages(body, 3)))
        except (WebError, Unreadable):
            continue
        if wanted[:6] not in start and wanted not in key(final):
            continue  # the datasheet of something else
        folder.mkdir(parents=True, exist_ok=True)
        name = re.sub(r"[^\w-]+", "-", part).strip("-") or "part"
        path = folder / (called or f"{name} datasheet.pdf")
        path.write_bytes(body)
        return path, final
    raise WebError(f"I found no datasheet for {part} that I could open.")


def pages_for(path: Path, question: str, space: int = 6000) -> list[tuple[int, str]]:
    """The pages that say most about the question, as (page, text)."""
    pages = pdf_pages(path, 120)
    words = {w for w in re.findall(r"[a-z0-9]+", question.lower()) if w not in STOP}
    more = {m for w in re.findall(r"[a-z]+", question.lower()) for m in ALSO.get(w, "").split()}
    scores = []
    for number, text in enumerate(pages, 1):
        low = text.lower()
        if not low.strip():
            continue
        found = sum(min(low.count(w), 6) * 2 for w in words) + sum(
            min(low.count(w), 6) for w in more - words)
        if re.search(r"\.{8,}|table of contents|revision history", low):
            found *= 0.3
        scores.append((found * (1 + 0.5 * len(re.findall(r"\d", low)) / max(len(low), 1)),
                       number, text))
    if not scores:
        raise Unreadable(f"{path.name} is made of pictures, so I can't search in it.")
    best, left = [], space
    for score, number, text in sorted(scores, key=lambda s: (-s[0], s[1])):
        if score <= 0 or left < 400 or len(best) == 4:
            break
        best.append((number, text[:left]))
        left -= len(text[:left])
    return sorted(best or [(scores[0][1], scores[0][2][:space])])
