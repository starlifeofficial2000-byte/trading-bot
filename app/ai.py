"""Optional AI review: Claude reads the playbook (from Daniel's book), the rule engine's result,
the calendar and headlines, and writes a plain-language second opinion.

The AI never changes the numbers. It can only agree, add caution, or say to stay out,
so the trade plan always follows the book's rules."""
from __future__ import annotations

from pathlib import Path
from typing import Literal

import anthropic
from pydantic import BaseModel

from . import config as C

PLAYBOOK = (Path(__file__).resolve().parent.parent / "PLAYBOOK.md").read_text(encoding="utf-8")

SYSTEM = f"""You are a careful forex trading assistant for one retail trader who trades GBP/USD
(4H for analysis, 15m for entries). The trader's money rules: risk at most ${C.RISK_PER_TRADE_USD:g} per trade and ${C.DAILY_RISK_USD:g} a day in total.
You judge setups ONLY by the trader's own playbook below, plus the news and calendar you are given.
You never promise profit, never suggest raising risk, and you say "stay out" when the playbook's
conditions are not all met or when news makes the trade a gamble.
Write simply: the trader is not a native English speaker.

<playbook>
{PLAYBOOK}
</playbook>"""


class Review(BaseModel):
    verdict: Literal["agree", "caution", "stay_out"]
    summary: str                 # 2-4 short sentences in plain English
    gbp_news_tone: Literal["positive", "negative", "mixed", "none"]
    usd_news_tone: Literal["positive", "negative", "mixed", "none"]
    news_points: list[str]       # up to 3 short bullet points that matter for GBP/USD now
    playbook_rules_missing: list[str]


def review(analysis: dict, events: list[dict], headlines: list[dict]) -> dict | None:
    if not C.ANTHROPIC_API_KEY:
        return None
    client = anthropic.Anthropic(api_key=C.ANTHROPIC_API_KEY)
    news = "\n".join(f"- {h['time'][:16]} {h['headline']} ({h['source']})" for h in headlines[:15]) or "none"
    cal = "\n".join(f"- {e.get('time', '')} {e.get('currency', '')} {e.get('impact', '')}: {e.get('title', '')}"
                    for e in events[:25]) or "none"
    prompt = (f"Rule engine result for {C.SYMBOL}:\n{analysis}\n\n"
              f"Economic calendar this week:\n{cal}\n\nLatest headlines:\n{news}\n\n"
              "Review this against the playbook. Do not invent prices or levels.")
    try:
        resp = client.messages.parse(
            model=C.AI_MODEL,
            max_tokens=4000,
            output_config={"effort": "low"},
            system=SYSTEM,
            messages=[{"role": "user", "content": prompt}],
            output_format=Review,
        )
    except anthropic.APIError as e:
        return {"error": f"AI review unavailable: {e.__class__.__name__}"}
    if resp.stop_reason == "refusal" or resp.parsed_output is None:
        return {"error": "AI review declined this request; use the rule engine result."}
    return resp.parsed_output.model_dump()
