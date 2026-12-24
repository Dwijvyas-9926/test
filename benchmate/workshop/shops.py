"""What shops say about a part: the price, whether it is in stock, and the exact number. Read from
the product data that shops put into their pages for search engines. Nothing is ever ordered."""

from __future__ import annotations

import html
import json
import re
import threading
from contextvars import copy_context
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import urlsplit

from .. import stopping
from ..web import Web, WebError, fetch
from .kicad import Line
from .stock import package, value

SHOPS = {
    "IN": ("robu.in", "evelta.com", "electronicscomp.com", "robocraze.com", "quartzcomponents.com",
           "mouser.in", "digikey.in", "in.element14.com", "probots.co.in", "tomsonelectronics.com",
           "flyrobo.in", "thinkrobotics.com", "sunrom.com", "makerbazar.in", "hubtronics.in"),
    "": ("mouser.com", "digikey.com", "lcsc.com", "adafruit.com", "sparkfun.com", "pololu.com",
         "farnell.com", "rs-online.com", "tme.eu", "reichelt.de", "arrow.com"),
}
CURRENCY = {"₹": "INR", "rs": "INR", "rs.": "INR", "inr": "INR", "$": "USD", "€": "EUR", "£": "GBP"}
MOST = 40  # parts of one list that are looked up


@dataclass
class Offer:
    name: str
    price: float
    currency: str
    url: str
    stock: str = "not stated"  # in stock, out of stock, on backorder, discontinued
    number: str = ""
    pack: int = 1  # pieces for that price
    exact: bool = False  # the page names exactly what is asked for
    at: str = ""

    @property
    def shop(self) -> str:
        return (urlsplit(self.url).hostname or "").removeprefix("www.")

    @property
    def life(self) -> str:
        return "discontinued" if self.stock == "discontinued" else "not stated"


def offers(page: str, url: str) -> list[Offer]:
    """The products a page describes in its own data (schema.org), with a price."""
    found: list[Offer] = []
    for block in re.findall(r"<script[^>]*application/ld\+json[^>]*>(.*?)</script>", page,
                            re.S | re.I):
        try:
            data = json.loads(re.sub(r"[\x00-\x1f]+", " ", block).strip().rstrip(";"))
        except ValueError:
            continue
        found += _products(data, url)
    if not found and (name := _meta(page, "og:title")) and (
            price := _price(_meta(page, "product:price:amount") or _meta(page,
                                                                         "og:price:amount"))):
        found.append(Offer(name, price, (_meta(page, "product:price:currency") or _meta(
            page, "og:price:currency") or "").upper(), url, _stock(_meta(
                page, "product:availability") or _meta(page, "og:availability"))))
    now = f"{datetime.now():%Y-%m-%d %H:%M}"
    for offer in found:
        offer.name = " ".join(html.unescape(re.sub(r"<[^>]+>", " ", offer.name)).split())[:160]
        offer.at = now
        pack = re.search(r"\b(?:pack|set|lot|bag|reel|strip) of (\d+)|\b(\d+) ?(?:pcs|pieces"
                         r"|nos)\b",
                         offer.name, re.I)
        offer.pack = max(1, int(pack[1] or pack[2])) if pack else 1
    return found


def _meta(page: str, name: str) -> str:
    match = re.search(rf"<meta[^>]+(?:property|name)=[\"']{re.escape(name)}[\"'][^>]*>", page, re.I)
    said = re.search(r"content=[\"']([^\"']*)", match[0], re.I) if match else None
    return said[1] if said else ""


def _price(text) -> float:
    digits = re.sub(r"[^\d.]", "", str(text or "").replace(",", ""))
    try:
        return float(digits)
    except ValueError:
        return 0.0


def _stock(text) -> str:
    low = re.sub(r"[^a-z]", "", str(text or "").lower().rsplit("/", 1)[-1])
    for ours, words in (("out of stock", ("outofstock", "oos", "soldout")),
                        ("discontinued", ("discontinued",)),
                        ("on backorder", ("backorder", "preorder", "madetoorder")),
                        ("in stock", ("instock", "limitedavailability", "onlineonly",
                                      "instoreonly", "availablefororder"))):
        if low in words:
            return ours
    return "not stated"


def _products(data, url: str, depth: int = 0) -> list[Offer]:
    if depth > 6:
        return []
    if isinstance(data, list):
        return [o for d in data[:60] for o in _products(d, url, depth + 1)]
    if not isinstance(data, dict):
        return []
    kinds = data.get("@type")
    if "Product" not in (kinds if isinstance(kinds, list) else [kinds]):
        inside = [data.get(k) for k in ("@graph", "mainEntity", "hasVariant", "itemListElement",
                                        "item")]
        return [o for d in inside if d for o in _products(d, url, depth + 1)]
    terms = data.get("offers") or {}
    terms = [t for t in (terms if isinstance(terms, list) else [terms]) if isinstance(t, dict)]
    if not terms:
        return [o for o in _products(data.get("hasVariant") or [], url, depth + 1)]
    best = terms[0]
    spec = best.get("priceSpecification")
    spec = (spec[0] if isinstance(spec, list) and spec else spec) or {}
    price = _price(best.get("price") or best.get("lowPrice") or (
        spec.get("price") if isinstance(spec, dict) else 0))
    if not price:
        return []
    currency = best.get("priceCurrency") or (
        spec.get("priceCurrency") if isinstance(spec, dict) else "") or ""
    link = data.get("url") if isinstance(data.get("url"), str) else ""
    if urlsplit(link).hostname != urlsplit(url).hostname:
        link = url
    number = next((str(data[k]) for k in ("mpn", "sku", "productID") if data.get(k)), "")
    return [Offer(str(data.get("name") or ""), price, str(currency).upper(), link,
                  _stock(best.get("availability")), number)]


def plain(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def fits(line: Line, offer: Offer) -> bool:
    """Whether a page names exactly this part. A price for something similar helps nobody."""
    said = f"{offer.name} {offer.number}"
    if line.number:
        return plain(line.number) in plain(said)
    size, wanted = package(line.footprint) or package(line.value), value(line.value)
    if wanted:
        if size and not re.search(rf"(?<!\d){size}(?!\d)", said):
            return False
        low = said.lower().replace("ohms", "ohm")
        for match in re.finditer(r"(?<![\w.])\d+(?:[.,]\d+)?\s?(?:pf|nf|uf|µf|μf|mf|ph|nh|uh|µh"
                                 r"|mh|k"
                                 r"|m|r|meg)?(?:\s?(?:ohm|ω))?(?![\w.])|(?<![\w.])\d+[kr]\d+", low):
            if value(match[0]) == wanted:
                return True
        return False
    name = plain(line.value)
    return len(name) >= 3 and name in plain(said)


def wanted(line: Line) -> str:
    """What to type into a search field."""
    if line.number:
        return line.number
    if pins := re.search(r"Pin(Header|Socket)_(\d+)x0?(\d+)_P([\d.]+)mm", line.footprint):
        return f"{pins[4]}mm {int(pins[2])}x{pins[3]} pin {pins[1].lower()}"
    found, size = value(line.value), package(line.footprint)
    kind = {"R": "resistor", "C": "capacitor", "L": "inductor"}.get(found[0], "") if found else ""
    if kind == "resistor" and re.fullmatch(r"[\d.]+", line.value):
        return f"{line.value} ohm resistor {size}".strip()
    return " ".join(f"{line.value} {kind} {size}".split())


def look(line: Line, web: Web, country: str = "IN") -> list[Offer]:
    """What shops ask for one part, the best offer first."""
    shops = SHOPS.get(country, SHOPS[""])
    query, found, seen = wanted(line), [], set()
    where = "India" if country == "IN" else ""
    results: list[dict] = []
    for text in (f"{query} buy online {where} {shops[0]}", f"{query} price {where} in stock"):
        try:
            results += web.search(" ".join(text.split()), 8)
        except WebError:
            continue
        if sum(_shop(r["url"], shops) for r in results) >= 3:
            break
    results.sort(key=lambda r: not _shop(r["url"], shops))
    for result in results:
        url = result["url"]
        if url in seen or len(seen) >= 6 or url.lower().endswith(".pdf"):
            continue
        seen.add(url)
        try:
            body, kind, final = fetch(url, timeout=8, most=12)
        except WebError:
            continue
        if "html" not in kind:
            continue
        for offer in offers(body.decode("utf-8", errors="replace"), final):
            offer.exact = fits(line, offer)
            if offer.exact:
                found.append(offer)
        if any(o.exact and o.stock == "in stock" for o in found) and len(found) > 1:
            break
    return sorted(found, key=lambda o: (o.stock != "in stock", o.price / o.pack))


def _shop(url: str, shops: tuple) -> bool:
    host = (urlsplit(url).hostname or "").removeprefix("www.")
    return any(host == s or host.endswith(f".{s}") for s in shops)


def look_all(lines: list[Line], web: Web, country: str, step) -> list[list[Offer]]:
    """Several parts at the same time. The rest is not looked up if somebody presses Stop."""
    found: list[list[Offer]] = [[] for _ in lines]
    todo = list(enumerate(lines[:MOST]))
    lock, done = threading.Lock(), [0]

    def work():
        while not stopping.asked():
            with lock:
                if not todo:
                    return
                n, line = todo.pop(0)
            try:
                found[n] = look(line, web, country)
            except Exception:  # one odd page must not cost the other parts
                found[n] = []
            with lock:
                done[0] += 1
                step(f"looking up prices: {done[0]} of {min(len(lines), MOST)} parts")
    threads = [threading.Thread(target=copy_context().run, args=(work,), daemon=True)
               for _ in range(min(5, len(todo)))]
    for t in threads:
        t.start()
    for t in threads:
        while t.is_alive():
            stopping.sleep(0.05)
    stopping.check()
    return found
