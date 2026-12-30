"""Build today's brief.

    python -m brief.build                 # real run (needs internet)
    python -m brief.build --if-needed     # only if today's brief is missing or older than 6 hours
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import logging
import sys
import time
from pathlib import Path
from zoneinfo import ZoneInfo

import yaml

from . import history, lessons, llm, rank
from .fetch import expand_feed, fetch_all

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT.parent / "news-data"
log = logging.getLogger("brief")


class NoNews(RuntimeError):
    """No source could be reached."""


def load_config() -> dict:
    return yaml.safe_load((ROOT / "config" / "sections.yaml").read_text(encoding="utf-8"))


def local_now(cfg: dict) -> dt.datetime:
    return dt.datetime.now(ZoneInfo(cfg.get("timezone", "UTC")))


def build(cfg: dict, fetcher=fetch_all, db: Path = history.DB) -> dict:
    now = local_now(cfg)
    day = now.date().isoformat()
    urls = {s["id"]: [expand_feed(f, max(1, round(s["max_age_hours"] / 24))) for f in s["feeds"]] for s in cfg["sections"]}
    all_urls = sorted({u for us in urls.values() for u in us})
    fetched = fetcher(all_urls)
    feeds_ok = sum(1 for _, err in fetched.values() if not err)
    if feeds_ok == 0:
        raise NoNews("No news source could be reached. Check your internet and try again.")

    claude = llm.from_env(cfg)
    shown = history.titles_before(day, cfg.get("remember_days", 14), db)
    sections, flat, seen_items = [], [], 0
    for s in cfg["sections"]:
        items = [i for u in urls[s["id"]] for i in fetched.get(u, ([], None))[0]]
        seen_items += len(items)
        used = shown + [x["original_title"] for x in flat]      # no repeats across sections either
        # copy: clustering adds sources to items, and one feed can serve two sections
        items = [type(i)(**{**i.__dict__, "also_in": []}) for i in items]
        ranked = [i.to_dict() for i in rank.select(items, s, cfg.get("blocked", []), s["max_age_hours"], used)]
        for r in ranked:
            r["original_title"] = r["title"]
        chosen = None
        if claude and ranked:
            try:
                chosen = llm.summarize_section(claude, s["title"], s["rule"], ranked[:12], s["max"], cfg.get("reader_profile", ""))
            except Exception as exc:
                log.warning("AI failed for %s, using headlines: %s", s["id"], exc)
        if chosen is None:
            chosen = [{**r, "summary": r["snippet"], "why": ""} for r in ranked[:s["max"]]]
        for c in chosen:
            c.pop("snippet", None)
            c["section"] = s["id"]
            flat.append(c)
        ok = sum(1 for u in urls[s["id"]] if not fetched.get(u, ([], "missing"))[1])
        sections.append({"id": s["id"], "title": s["title"], "items": chosen, "links": s.get("links", []),
                         "empty": s["empty"] if ok else "These news sources could not be reached today.",
                         "sources_ok": ok, "sources_total": len(urls[s["id"]])})

    history.save(day, flat, db)
    return {
        "date": day,
        "generated_at": now.isoformat(timespec="minutes"),
        "mode": "ai" if claude else "headlines",
        "sections": sections,
        "speak": lessons.for_day(now.date()),
        "stats": {"feeds_ok": feeds_ok, "feeds_total": len(all_urls), "items_seen": seen_items, "shown": len(flat)},
    }


def save(brief: dict, folder: Path = DATA) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{brief['date']}.json"
    path.write_text(json.dumps(brief, ensure_ascii=False, indent=1), encoding="utf-8")
    dates = sorted((p.stem for p in folder.glob("20??-??-??.json")), reverse=True)
    (folder / "index.json").write_text(json.dumps({"dates": dates}), encoding="utf-8")
    return path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--if-needed", action="store_true")
    args = ap.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    cfg = load_config()
    today = DATA / f"{local_now(cfg).date().isoformat()}.json"
    if args.if_needed and today.exists() and time.time() - today.stat().st_mtime < 6 * 3600:
        print("Today's brief is ready.")
        return 0
    try:
        brief = build(cfg)
    except NoNews as exc:
        print(exc)
        return 1
    save(brief)
    st = brief["stats"]
    print(f"Done: {st['shown']} big stories from {st['items_seen']} headlines ({st['feeds_ok']}/{st['feeds_total']} sources reached).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
