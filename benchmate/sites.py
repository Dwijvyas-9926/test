"""Checks that the user's own websites are up and their links work."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urldefrag, urljoin

import lxml.html

from .web import WebError, fetch

MAX_LINKS = 25


def check(url: str) -> tuple[bool, str]:
    """Returns whether the site is healthy, and a line or more describing it."""
    if "://" not in url:
        url = f"https://{url}"
    start = time.monotonic()
    try:
        body, kind, final = fetch(url)
    except WebError as error:
        return False, f"{url} is DOWN. {error}"
    took = time.monotonic() - start
    links = []
    if "html" in kind and body.strip():
        for link in lxml.html.fromstring(body).iter("a"):
            target = urldefrag(urljoin(final, link.get("href") or ""))[0]
            if target.startswith("http") and target != final and target not in links:
                links.append(target)
    with ThreadPoolExecutor(6) as pool:
        broken = [b for b in pool.map(_broken, links[:MAX_LINKS]) if b]
    summary = f"{url} is up ({took:.1f} s, {len(body) // 1024} KB)"
    if broken:
        return False, f"{summary}, but these links are broken:\n" + "\n".join(broken)
    return True, f"{summary}. {min(len(links), MAX_LINKS)} links checked."


def _broken(url: str) -> str | None:
    try:
        fetch(url, timeout=10)
    except WebError as error:
        # Only "not found" is certain. Many sites refuse automated visitors but work for people.
        if "error 404" in str(error) or "error 410" in str(error) or "not be found" in str(error):
            return f"  {url}"
    return None
