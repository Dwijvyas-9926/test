"""Web search and page reading without any API key."""

from __future__ import annotations

import csv
import ipaddress
import queue
import re
import socket
import ssl
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote_plus, urljoin, urlsplit

import lxml.html
import trafilatura
from ddgs import DDGS
from lxml import etree

from . import stopping
from .documents import Unreadable, pdf_pages

AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Benchmate"
MAX_PAGE = 5_000_000
MAX_DOWNLOAD = 200_000_000
URL = re.compile(r"https?://[^\s<>\"'\])}]+")


class WebError(Exception):
    """The page or search did not work. The message says why."""


@dataclass
class Page:
    url: str
    title: str
    text: str
    links: list[str] = field(default_factory=list)


def clean(url: str) -> str:
    """Check that this is a web address on the public internet, not the router or this laptop."""
    try:
        parts = urlsplit(url)
        host, port = parts.hostname, parts.port
    except ValueError:
        raise WebError("That is not a valid web address.") from None
    if parts.scheme not in ("http", "https") or not host or any(c.isspace() for c in url):
        raise WebError("Only http and https addresses work.")
    try:
        found = socket.getaddrinfo(host, port or 443, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        raise WebError(f"{host} could not be found.") from None
    if not all(ipaddress.ip_address(item[4][0].split("%")[0]).is_global for item in found):
        raise WebError("Addresses on the local network are not allowed.")
    return url


class _CheckedRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, newurl):
        clean(newurl)
        return super().redirect_request(request, fp, code, message, headers, newurl)


_opener = urllib.request.build_opener(_CheckedRedirects)


# Asked at the same time, as any of them may be slow, blocked here or refuse for a while. The
# others are asked too when these are silent.
ENGINES = ("duckduckgo", "brave", "feed")
MORE_ENGINES = ("google", "yahoo", "startpage", "mojeek")
SILENT, LONGEST = 2.5, 12  # seconds


COMMON = set(
    "the and for with from that this which what how are was were you your best most more than "
    "about into can could should would does who where when why will has have had not new find "
    "show get pdf datasheet compare list free online"
    .split())


def _about(query: str, found: list[dict]) -> bool:
    """Whether these results have to do with the question. Now and then an engine that does not
    want to answer gives pages about something else altogether."""
    words = {w for w in re.findall(r"\w{3,}", query.lower()) if w not in COMMON}
    texts = [re.sub(r"[^\w ]", "", f"{r['title']} {r['text']} {r['url']}".lower()) for r in found]
    if exact := [w[:max(5, len(w) - 3)] for w in words if re.search(r"\d", w)
                 and re.search(r"[^\W\d]", w) and len(w) > 4]:  # a part number is in it or not
        return any(w in text for text in texts for w in exact)
    stems = {w[:5] for w in words}
    return not stems or any(
        sum(w in text for w in stems) >= min(2, len(stems)) for text in texts)


def _engine(name: str, query: str, limit: int) -> list[dict]:
    if name == "feed":
        return _bing_feed(query, limit)
    results = DDGS(timeout=6).text(query, max_results=limit, backend=name)
    return [
        {"title": r["title"], "url": r.get("href") or "", "text": r["body"]} for r in results
    ]


def _bing_feed(query: str, limit: int) -> list[dict]:
    body, _, _ = fetch(f"https://www.bing.com/search?format=rss&q={quote_plus(query)}", timeout=6)
    items = etree.fromstring(body, etree.XMLParser(resolve_entities=False)).iter("item")
    return [
        {
            "title": item.findtext("title") or "", "url": item.findtext("link") or "",
            "text": item.findtext("description") or "",
        } for item in items
    ][:limit]


def fetch(url: str, limit: int = MAX_PAGE, timeout: float = 10,
          most: float = 25) -> tuple[bytes, str, str]:
    """Returns the body, its content type and the final address. timeout is for a server that
    says nothing, most for one that sends a page drop by drop."""
    try:
        return stopping.unless(_fetch, url, limit, timeout, most=most)
    except TimeoutError as error:
        raise WebError(f"{urlsplit(url).hostname} is too slow right now.") from error


def _fetch(url: str, limit: int, timeout: float) -> tuple[bytes, str, str]:
    request = urllib.request.Request(clean(url), headers={"User-Agent": AGENT})
    try:
        with _opener.open(request, timeout=timeout) as response:
            body = response.read(limit + 1)
            kind = response.headers.get_content_type()
            final = response.geturl()
    except urllib.error.HTTPError as error:
        raise WebError(f"{urlsplit(url).hostname} answered with error {error.code}.") from error
    except (OSError, ssl.SSLError, ValueError) as error:
        raise WebError(f"Could not load {url}: {getattr(error, 'reason', error)}") from error
    except Exception as error:  # http.client raises several unrelated types on broken servers
        raise WebError(f"Could not load {url}: {type(error).__name__}") from error
    if len(body) > limit:
        raise WebError(f"{url} is larger than {limit // 1_000_000} MB.")
    return body, kind, final


class Web:
    """Search and reading. Only opens addresses the user gave or that came up while searching.

    Without that rule, a malicious page could tell the AI to load an address that has the user's
    private data written into it.
    """

    def __init__(self):
        self.known: set[str] = set()
        self.last: list[str] = []

    def learn(self, text: str) -> None:
        self.known.update(u.rstrip(".,;:!?") for u in URL.findall(text))

    def search(self, query: str, limit: int = 6) -> list[dict]:
        found = self._first_answer(query, limit)
        if not found:
            # Refusing and finding nothing look the same from here, so don't claim either.
            raise WebError("Web search gave no results. Try other words, or again in a minute.")
        self.last = [r["url"] for r in found]
        self.known.update(self.last)
        return found

    @staticmethod
    def _first_answer(query: str, limit: int) -> list[dict]:
        answers, start = queue.SimpleQueue(), time.monotonic()

        def ask(name: str) -> None:
            found = []
            try:
                found = [r for r in _engine(name, query, limit) if r["url"].startswith("http")]
            except Exception:  # refused, or nothing found: another one will answer
                pass
            finally:
                answers.put((name, found))

        def ask_all(names) -> int:
            for name in names:
                threading.Thread(target=ask, args=(name,), daemon=True, name=name).start()
            return len(names)
        out, more, spare, until = ask_all(ENGINES), True, [], LONGEST
        odd: list[list[dict]] = []
        while (now := time.monotonic() - start) < until:
            if more and (not out or now > SILENT):
                out, more = out + ask_all(MORE_ENGINES), False
            if not out:
                break
            try:
                name, found = answers.get(timeout=stopping.LOOK)
            except queue.Empty:
                stopping.check()
                continue
            out -= 1
            if found and not _about(query, found):
                sites = {urlsplit(r["url"]).hostname for r in found}
                if any(sites & {urlsplit(r["url"]).hostname for r in o} for o in odd):
                    return found  # two of them agree, so it is what the words mean
                odd.append(found)
                found = []
            if found and name != "feed":
                return found
            if found:  # good enough, but the others order their results better
                spare, until = found, min(until, now + 1)
        return spare

    def allow(self, url: str) -> str:
        if url not in self.known:
            raise WebError(
                "That address did not come from the user or a search, so it was not opened. "
                + ("Take one of these from the last search: " + " ".join(self.last[:5])
                   if self.last else "Search for the page first."))
        return url

    def read(self, url: str) -> Page:
        body, kind, final = fetch(self.allow(url), limit=30_000_000 if ".pdf" in url else MAX_PAGE)
        if kind == "application/pdf" or body[:5] == b"%PDF-":
            try:
                pages = pdf_pages(body)
            except Unreadable as error:
                raise WebError(str(error)) from error
            text = "\n\n".join(f"[page {n}]\n{t}" for n, t in enumerate(pages, 1))
            return Page(final, final.rsplit("/", 1)[-1], text)
        if not kind.startswith("text/") and "json" not in kind and "xml" not in kind:
            raise WebError(f"{url} is a {kind} file, not a page.")
        if "html" not in kind:
            return Page(final, final, body.decode("utf-8", "replace"))
        try:
            tree = lxml.html.fromstring(body)
        except (lxml.etree.LxmlError, ValueError):
            raise WebError(f"{url} is empty or broken.") from None
        links = []
        for link in tree.iter("a"):
            try:
                target = urljoin(final, link.get("href") or "")
            except ValueError:
                continue
            if target.startswith("http"):
                links.append(target)
        self.known.update(links)
        text = trafilatura.extract(body, url=final, include_tables=True, favor_recall=True)
        text = text or "\n".join(t.strip() for t in tree.itertext() if t.strip())
        return Page(final, (tree.findtext(".//title") or final).strip(), text, links)

    def tables(self, url: str) -> list[list[list[str]]]:
        body, _, _ = fetch(self.allow(url))
        try:
            tree = lxml.html.fromstring(body)
        except (lxml.etree.LxmlError, ValueError):
            raise WebError(f"{url} is empty or broken.") from None
        tables = []
        for table in tree.iter("table"):
            rows = [
                [" ".join(cell.text_content().split()) for cell in row.xpath("./td|./th")]
                for row in table.iter("tr")
            ]
            rows = [r for r in rows if any(r)]
            if len(rows) > 1 and max(map(len, rows)) > 1:
                tables.append(rows)
        return tables


def save_table(rows: list[list[str]], path: Path) -> None:
    with path.open("x", newline="", encoding="utf-8-sig") as f:
        csv.writer(f).writerows([_safe(cell) for cell in row] for row in rows)


def _safe(cell: str) -> str:
    """Stop Excel from running a cell from a web page as a formula."""
    is_number = re.fullmatch(r"[+-]?[\d.,]+%?", cell)
    return f"'{cell}" if cell[:1] in ("=", "+", "-", "@") and not is_number else cell
