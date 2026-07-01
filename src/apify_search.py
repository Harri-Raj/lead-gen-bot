"""
Thin wrapper around Apify's Google Search Results Scraper.

Uses apify/google-search-scraper, one of the cheapest actors on the
platform (roughly $0.05-0.15 per 1,000 results as of mid-2026). One
call = one query = ~1 SERP page (~10 organic results).

If you swap in a different actor (e.g. a dedicated LinkedIn scraper),
just change ACTOR_ID and adjust how you read `item` in run_query().
"""
import os
import time
from apify_client import ApifyClient

ACTOR_ID = "apify/google-search-scraper"

# Apify actors occasionally rename fields between versions. Rather than
# assuming one exact schema, we try each of these key names in order and
# use whichever one is present. This is what keeps a schema change from
# silently producing zero results.
TITLE_KEYS = ["title"]
URL_KEYS = ["url", "link"]
SNIPPET_KEYS = ["description", "snippet", "text"]
ORGANIC_LIST_KEYS = ["organicResults", "results", "items"]


def get_client() -> ApifyClient:
    token = os.environ["APIFY_TOKEN"]
    return ApifyClient(token)


def _first_present(d: dict, keys: list[str], default=""):
    for k in keys:
        if k in d and d[k]:
            return d[k]
    return default


def run_query(client: ApifyClient, query: str, max_results: int = 10,
              max_retries: int = 3) -> list[dict]:
    """
    Runs one search query and returns a list of dicts with title/url/snippet.
    Retries on transient failures (timeouts, rate limits) with backoff.
    Raises the last exception if all retries fail, so main.py's
    try/except can skip just this one query instead of crashing the run.
    """
    run_input = {
        "queries": query,
        "resultsPerPage": max_results,
        "maxPagesPerQuery": 1,
        "countryCode": "us",
        "languageCode": "en",
    }

    last_error = None
    for attempt in range(1, max_retries + 1):
        try:
            run = client.actor(ACTOR_ID).call(run_input=run_input)
            dataset_id = run.default_dataset_id

            results = []
            last_item_keys = []
            for item in client.dataset(dataset_id).iterate_items():
                last_item_keys = list(item.keys())
                organic_list = _first_present(item, ORGANIC_LIST_KEYS, [])
                for r in organic_list:
                    results.append({
                        "title": _first_present(r, TITLE_KEYS),
                        "url": _first_present(r, URL_KEYS),
                        "snippet": _first_present(r, SNIPPET_KEYS),
                    })

            if not results and attempt == 1:
                # Zero results on the first try is suspicious - could be a
                # genuinely empty search, or could mean the schema doesn't
                # match what we're looking for. Log the raw shape so it's
                # debuggable from the Actions log instead of a silent miss.
                print(f"  ! Warning: 0 results parsed for '{query}'. "
                      f"Raw item keys seen: {last_item_keys}")

            return results

        except Exception as e:
            last_error = e
            if attempt < max_retries:
                wait = 2 ** attempt  # 2s, 4s, 8s
                print(f"  ! Apify error (attempt {attempt}/{max_retries}): {e}. Retrying in {wait}s...")
                time.sleep(wait)

    raise last_error
