
"""
Run this FIRST, before src/main.py, to see exactly what Apify's Google
Search Scraper actually returns for one query. This is how you verify
the schema assumptions in apify_search.py are correct for your account/
region, instead of finding out via a silent zero-results day.

Usage:
    python src/test_apify_actor.py
"""
import json
import os
import sys
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

sys.path.insert(0, str(Path(__file__).resolve().parent))
import apify_search


def main():
    if "APIFY_TOKEN" not in os.environ:
        print("APIFY_TOKEN not set. Run: export APIFY_TOKEN=your_token_here")
        return

    client = apify_search.get_client()
    test_query = "site:reddit.com art school portfolio review help admissions"

    print(f"Running test query: {test_query}")
    print("(This uses a small amount of your Apify free credit - one query only)\n")

    run_input = {
        "queries": test_query,
        "resultsPerPage": 5,
        "maxPagesPerQuery": 1,
        "countryCode": "us",
        "languageCode": "en",
    }
    run = client.actor(apify_search.ACTOR_ID).call(run_input=run_input)
    print(type(run))
    print(run)
    dataset_id = run.default_dataset_id

    items = list(client.dataset(dataset_id).iterate_items())
    print(f"Got {len(items)} top-level item(s). Raw structure of first item:\n")
    print(json.dumps(items[0] if items else {}, indent=2)[:3000])

    print("\n---\n")
    print("Now testing the parser in apify_search.py against this data...")
    parsed = apify_search.run_query(client, test_query, max_results=5)
    print(f"Parsed {len(parsed)} results:")
    for r in parsed:
        print(f"  - {r['title']} | {r['url']}")

    if not parsed:
        print("\n⚠️  PARSER RETURNED 0 RESULTS BUT RAW DATA EXISTS ABOVE.")
        print("This means the field names in apify_search.py's TITLE_KEYS/")
        print("URL_KEYS/SNIPPET_KEYS/ORGANIC_LIST_KEYS don't match what the")
        print("actor actually returns. Compare the raw JSON above to those")
        print("lists and update them to match.")
    else:
        print("\n✅ Parser is correctly reading the actor's output. Safe to")
        print("proceed to python src/main.py.")


if __name__ == "__main__":
    main()
