"""
Uses Groq (fast + effectively free at this volume) to turn raw Google
search results into structured, qualified leads for CM Art Career
Consulting.

Model: llama-3.1-8b-instant - more than enough quality for extraction/
classification at near-zero cost, and Groq's free tier easily covers
30-100 calls/day.
"""
import json
import os
from groq import Groq

MODEL = "llama-3.1-8b-instant"
REQUIRED_FIELDS = {"identifier", "name_or_org", "reason", "score"}

# Groq's JSON mode requires the top-level response to be an object, not a
# bare array, so we ask for {"leads": [...]} rather than [...] directly.
SYSTEM_PROMPT = """You are a lead-qualification assistant for CM Art Career \
Consulting, an art school admissions/portfolio advisory company. \
Given raw Google search results for one query, identify which results \
represent a genuine potential lead: a prospective art student, parent, \
independent education agent/consultant, school counselor, or partner \
organization who could realistically become a client or referral source.

Ignore: news articles, generic school marketing pages, unrelated \
businesses, and anything with no identifiable person or organization to \
reach out to.

Respond with a JSON object of the exact shape:
{"leads": [{"identifier": "<result URL>", "name_or_org": "<best-guess name>", \
"reason": "<one sentence why this is a good lead>", "score": <integer 1-5, 5=strongest>}]}

If none of the results qualify, respond with {"leads": []}.
"""


def get_client() -> Groq:
    return Groq(api_key=os.environ["GROQ_API_KEY"])


def _call_groq(client: Groq, user_content: str):
    resp = client.chat.completions.create(
        model=MODEL,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_content},
        ],
        temperature=0.2,
        max_tokens=1000,
        response_format={"type": "json_object"},  # forces valid JSON, no markdown fences
    )
    return resp.choices[0].message.content


def _validate_lead(lead: dict) -> bool:
    """Reject anything missing required fields or with a garbage score,
    rather than passing malformed rows through to the client-facing sheet."""
    if not REQUIRED_FIELDS.issubset(lead.keys()):
        return False
    if not isinstance(lead.get("identifier"), str) or not lead["identifier"].startswith("http"):
        return False
    try:
        score = int(lead["score"])
    except (TypeError, ValueError):
        return False
    return 1 <= score <= 5


def extract_leads(client: Groq, query: str, category: str, search_results: list[dict],
                   max_retries: int = 2) -> list[dict]:
    if not search_results:
        return []

    user_content = f"Query: {query}\n\nResults:\n"
    for r in search_results:
        user_content += f"- Title: {r['title']}\n  URL: {r['url']}\n  Snippet: {r['snippet']}\n"

    last_error = None
    for attempt in range(1, max_retries + 1):
        try:
            raw = _call_groq(client, user_content)
            parsed = json.loads(raw)
            leads = parsed.get("leads", [])

            valid_leads = [l for l in leads if _validate_lead(l)]
            dropped = len(leads) - len(valid_leads)
            if dropped:
                print(f"  ! Groq returned {dropped} malformed lead(s) for '{query}' - dropped, not saved.")

            for lead in valid_leads:
                lead["category"] = category
                lead["score"] = int(lead["score"])

            return valid_leads

        except (json.JSONDecodeError, KeyError, AttributeError) as e:
            last_error = e
            if attempt < max_retries:
                print(f"  ! Groq JSON parse failed (attempt {attempt}/{max_retries}): {e}. Retrying...")

    print(f"  ! Groq extraction failed for '{query}' after {max_retries} attempts: {last_error}")
    return []
