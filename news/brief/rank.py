"""Choose only the big stories, without any AI.

1. Drop what the reader does not want (party politics, gossip, sport, shopping).
2. Merge the same story from different news sites.
3. Keep a story only if it passes the "big news" gate of its section.
Showing nothing is better than filling the page with small news.
"""
from __future__ import annotations

import re
import time
from difflib import SequenceMatcher

from .fetch import Item

_STOP = set("""a an the of to in on for and or with by at from as is are was were be
after over amid new says say said will could may into about up out its his her their
how why what who this that than more""".split())


def _stem(w: str) -> str:
    for end in ("ing", "ed", "es", "s"):
        if w.endswith(end) and len(w) - len(end) >= 4:
            return w[: -len(end)]
    return w


def _tokens(title: str) -> set[str]:
    words = re.findall(r"[a-z0-9]+", title.lower())
    return {_stem(w) for w in words if w not in _STOP and len(w) > 2}


def same_story(a: str, b: str) -> bool:
    ta, tb = _tokens(a), _tokens(b)
    shared = len(ta & tb)
    if ta and tb and shared >= 3 and shared / min(len(ta), len(tb)) >= 0.5:
        return True
    return SequenceMatcher(None, a.lower(), b.lower()).ratio() >= 0.75


def words_pattern(words: list[str]) -> re.Pattern | None:
    """Match whole words. A trailing * matches any ending: sanction* -> sanctions, sanctioned."""
    if not words:
        return None
    parts = [re.escape(w.strip().lower()).replace(r"\*", r"\w*") for w in words]
    return re.compile(r"\b(?:" + "|".join(parts) + r")(?!\w)", re.I)


def hits(pattern: re.Pattern | None, text: str) -> int:
    return len({m.group(0).lower() for m in pattern.finditer(text)}) if pattern else 0


def cluster(items: list[Item]) -> list[Item]:
    """Merge duplicates. The newest item of each cluster is kept as the representative."""
    reps: list[Item] = []
    for it in sorted(items, key=lambda i: i.published, reverse=True):
        for rep in reps:
            if same_story(it.title, rep.title):
                if it.source != rep.source and it.source not in rep.also_in:
                    rep.also_in.append(it.source)
                if not rep.snippet and it.snippet:
                    rep.snippet = it.snippet
                break
        else:
            reps.append(it)
    return reps


def select(items: list[Item], rules: dict, blocked: list[str], max_age_hours: int,
           already_shown: list[str]) -> list[Item]:
    """Return the big stories of one section, best first. May be empty."""
    now = time.time()
    block = words_pattern(blocked + (rules.get("block") or []))
    must = words_pattern(rules.get("must") or [])        # at least one is required
    also = words_pattern(rules.get("must_also") or [])   # and at least one of these
    big = words_pattern(rules.get("big") or [])          # signs of a big story
    min_sources = rules.get("min_sources", 2)
    min_big = rules.get("min_big", 2)

    fresh = [i for i in items if i.published and 0 <= now - i.published + 3600 <= (max_age_hours + 1) * 3600]
    fresh = [i for i in fresh if not hits(block, i.title)]
    ranked = []
    for it in cluster(fresh):
        if must and not hits(must, it.title):
            continue
        if also and not hits(also, it.title):
            continue
        if any(same_story(it.title, old) for old in already_shown):
            continue
        n_big = hits(big, it.title)
        sources = 1 + len(it.also_in)
        if not ((sources >= min_sources and n_big >= rules.get("min_big_shared", 0)) or n_big >= min_big):
            continue
        age_h = max(0.0, (now - it.published) / 3600)
        ranked.append((sources * 1.5 + n_big + max(0.0, 1 - age_h / max_age_hours), it))
    ranked.sort(key=lambda t: t[0], reverse=True)
    return [it for _, it in ranked]
