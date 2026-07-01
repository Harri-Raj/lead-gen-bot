"""
Lightweight, free liveness check for lead URLs. Catches the "LinkedIn
profile got deleted/renamed" and "Reddit thread got removed" cases before
a dead link reaches the client-facing sheet.

This is deliberately simple (a HEAD request with a short timeout) rather
than a full scrape - it costs nothing, adds only ~1-2 seconds per lead,
and answers one narrow question: does this URL still resolve?

It cannot tell you if the CONTENT is still relevant (e.g. a LinkedIn
profile that's alive but the person changed jobs) - that's still a
human-review job. It only catches outright-dead links.
"""
import requests

TIMEOUT_SECONDS = 5
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; LeadGenBot/1.0)"}


def is_url_alive(url: str) -> bool:
    if not url or not url.startswith("http"):
        return False
    try:
        resp = requests.head(url, timeout=TIMEOUT_SECONDS, headers=HEADERS, allow_redirects=True)
        if resp.status_code == 405:  # some sites reject HEAD, fall back to GET
            resp = requests.get(url, timeout=TIMEOUT_SECONDS, headers=HEADERS, stream=True)
        return resp.status_code < 400
    except requests.RequestException:
        return False


def tag_dead_links(leads: list[dict]) -> list[dict]:
    """Adds a 'link_alive' bool field to each lead. Doesn't drop dead
    links - keeps them visible with a clear status instead, since a dead
    link is still useful evidence the lead pool/category exists, and
    silently dropping data makes debugging harder."""
    for lead in leads:
        lead["link_alive"] = is_url_alive(lead.get("identifier", ""))
    return leads
