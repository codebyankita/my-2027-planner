"""Optional Claude summaries. Used only when ANTHROPIC_API_KEY is set.

The model only sees the headlines and snippets we fetched, and is told not to
add outside facts. That keeps the brief grounded in real sources.
"""
from __future__ import annotations

import json
import logging
import os
import re

import requests

log = logging.getLogger(__name__)
API = "https://api.anthropic.com/v1"
HEADERS = {"anthropic-version": "2023-06-01", "content-type": "application/json"}


class Claude:
    def __init__(self, api_key: str, model: str = "", family: str = "sonnet"):
        self.headers = {**HEADERS, "x-api-key": api_key}
        self.model = model or self._newest(family)
        log.info("using model %s", self.model)

    def _newest(self, family: str) -> str:
        """Ask the API for available models (newest first) and pick one of the family."""
        r = requests.get(f"{API}/models?limit=100", headers=self.headers, timeout=30)
        r.raise_for_status()
        ids = [m["id"] for m in r.json().get("data", [])]
        for mid in ids:
            if family in mid:
                return mid
        if not ids:
            raise RuntimeError("no models returned by the API")
        return ids[0]

    def ask_json(self, system: str, prompt: str, max_tokens: int = 2000) -> dict:
        body = {
            "model": self.model,
            "max_tokens": max_tokens,
            "system": system,
            "messages": [{"role": "user", "content": prompt}],
        }
        r = requests.post(f"{API}/messages", headers=self.headers, json=body, timeout=120)
        r.raise_for_status()
        text = "".join(b.get("text", "") for b in r.json()["content"] if b["type"] == "text")
        m = re.search(r"\{.*\}", text, re.S)
        if not m:
            raise ValueError("model did not return JSON")
        return json.loads(m.group(0))


SYSTEM = """You are the editor of a personal daily news brief.
Rules:
- Use ONLY the facts in the provided items. Never add numbers, names or events that are not in them.
- If an item's snippet is thin, keep the summary short rather than guessing.
- Plain, clear English for a non-native professional reader. Short sentences. No hype.
- Do not predict prices or markets. Explain what happened and why, if the item says why.
- Return only valid JSON."""


def summarize_section(claude: Claude, title: str, rule: str, candidates: list[dict], n: int, profile: str) -> list[dict]:
    """Pick at most n stories. An empty list is a valid answer: it means no big news today."""
    listing = "\n".join(
        f"[{i}] {c['title']} | {c['source']}"
        + (f" (+{len(c['also_in'])} other sources)" if c["also_in"] else "")
        + f"\n    {c['snippet']}"
        for i, c in enumerate(candidates)
    )
    prompt = f"""Section: {title}
What belongs here: {rule}
Reader: {profile}

Candidate items:
{listing}

Pick AT MOST {n} stories that truly belong here. Fewer is better. Return an empty list if none is big enough.
Never pick party-against-party politics, gossip or minor local news. For each return:
- idx: the item number
- headline: clear headline, max 12 words
- summary: 1-2 sentences, max 45 words, only from the item
- why: one short line on why it matters (max 20 words)

JSON format: {{"items": [{{"idx": 0, "headline": "", "summary": "", "why": ""}}]}}"""
    data = claude.ask_json(SYSTEM, prompt)
    if not isinstance(data.get("items"), list):
        raise ValueError("no items list in the reply")
    out = []
    for it in data["items"][:n]:
        idx = it.get("idx")
        if isinstance(idx, int) and 0 <= idx < len(candidates):
            c = candidates[idx]
            out.append({**c, "title": it.get("headline") or c["title"],
                        "summary": it.get("summary", ""), "why": it.get("why", "")})
    return out


def from_env(cfg: dict) -> Claude | None:
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not key:
        return None
    ai = cfg.get("ai", {}) or {}
    model = os.environ.get("ANTHROPIC_MODEL") or ai.get("model", "")
    try:
        return Claude(key, model, ai.get("model_family", "sonnet"))
    except Exception as exc:
        log.error("Claude unavailable, using headlines-only mode: %s", exc)
        return None
