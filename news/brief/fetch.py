"""Fetch RSS/Atom feeds and normalize them into simple dicts."""
from __future__ import annotations

import calendar
import html
import logging
import re
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

import feedparser
import requests

log = logging.getLogger(__name__)

USER_AGENT = "Mozilla/5.0 (compatible; DailyBrief/1.0; +https://github.com)"
TIMEOUT = 20
_GNEWS = re.compile(r'^gnews\("(.+)"\)$')


def expand_feed(spec: str, days: int = 2) -> str:
    """Turn gnews("query") into a Google News RSS search URL for the last `days` days."""
    m = _GNEWS.match(spec.strip())
    if not m:
        return spec.strip()
    q = urllib.parse.quote_plus(m.group(1) + f" when:{days}d")
    return f"https://news.google.com/rss/search?q={q}&hl=en-US&gl=US&ceid=US:en"


@dataclass
class Item:
    title: str
    url: str
    source: str
    published: float          # unix timestamp (0 if unknown)
    snippet: str = ""
    section: str = ""
    also_in: list[str] = field(default_factory=list)  # other sources with the same story

    def to_dict(self) -> dict:
        return {
            "title": self.title,
            "url": self.url,
            "source": self.source,
            "published": int(self.published) or None,
            "snippet": self.snippet,
            "also_in": self.also_in,
        }


def _clean(text: str, limit: int = 400) -> str:
    text = re.sub(r"<[^>]+>", " ", text or "")
    text = html.unescape(text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit].rsplit(" ", 1)[0] + "..." if len(text) > limit else text


def _timestamp(entry) -> float:
    for key in ("published_parsed", "updated_parsed"):
        t = entry.get(key)
        if t:
            return float(calendar.timegm(t))
    return 0.0


def _source_name(feed, url: str, entry) -> str:
    # Google News puts the real publisher in entry.source.title
    src = entry.get("source") or {}
    if isinstance(src, dict) and src.get("title"):
        return src["title"]
    title = (feed.feed.get("title") or "").strip()
    if title:
        return re.split(r"\s[-|:]\s", title)[0][:40]
    return urllib.parse.urlparse(url).netloc.replace("www.", "")


def fetch_feed(url: str) -> tuple[str, list[Item], str | None]:
    """Return (url, items, error)."""
    try:
        r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT)
        r.raise_for_status()
        feed = feedparser.parse(r.content)
    except Exception as exc:  # network errors, HTTP errors
        return url, [], f"{type(exc).__name__}: {exc}"[:200]

    items = []
    for e in feed.entries[:40]:
        title = _clean(e.get("title", ""), 200)
        link = e.get("link", "")
        if not title or not link:
            continue
        source = _source_name(feed, url, e)
        # Google News titles end with " - Publisher"
        if source and title.endswith(" - " + source):
            title = title[: -len(source) - 3]
        snippet = _clean(e.get("summary", "") or e.get("description", ""))
        if snippet.lower().startswith(title.lower()[:60]):
            snippet = ""      # Google News repeats the headline instead of a summary
        items.append(Item(title=title, url=link, source=source,
                          published=_timestamp(e), snippet=snippet))
    if not items and feed.bozo:
        return url, [], f"parse error: {feed.bozo_exception}"[:200]
    return url, items, None


def fetch_all(urls: list[str], workers: int = 12) -> dict[str, tuple[list[Item], str | None]]:
    start = time.time()
    out: dict[str, tuple[list[Item], str | None]] = {}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for url, items, err in pool.map(fetch_feed, urls):
            out[url] = (items, err)
            if err:
                log.warning("feed failed: %s (%s)", url, err)
    log.info("fetched %d feeds in %.1fs", len(urls), time.time() - start)
    return out
