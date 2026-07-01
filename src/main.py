"""
Daily lead-gen pipeline for CM Art Career Consulting.

Flow:
  1. Pick N least-recently-used queries from config/queries.json
  2. Run each through Apify's Google Search Scraper
  3. Send raw results to Groq to extract + qualify leads
  4. Drop anything already seen before (dedup_store)
  5. Save new leads to Google Sheet (if configured) and a local CSV backup
  6. Record what ran today, so tomorrow picks different queries

Run manually with:  python src/main.py
Or scheduled daily via .github/workflows/daily_leads.yml
"""
import csv
import json
import os
import sys
import time
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

sys.path.insert(0, str(Path(__file__).resolve().parent))

import apify_search
import dedup_store
import groq_extractor
import link_checker
import run_log

QUERIES_PER_DAY = int(os.environ.get("QUERIES_PER_DAY", "8"))
CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "queries.json"
CSV_BACKUP_PATH = Path(__file__).resolve().parent.parent / "data" / "leads_export.csv"


def load_queries():
    with open(CONFIG_PATH) as f:
        return json.load(f)["queries"]


def append_csv_backup(leads: list[dict], query_map: dict):
    import datetime
    CSV_BACKUP_PATH.parent.mkdir(parents=True, exist_ok=True)
    file_exists = CSV_BACKUP_PATH.exists()
    with open(CSV_BACKUP_PATH, "a", newline="") as f:
        writer = csv.writer(f)
        if not file_exists:
            writer.writerow(["Date Found", "Status", "Category", "Name/Org", "URL", "Reason", "Score", "Source Query"])
        today = datetime.date.today().isoformat()
        for lead in leads:
            if not lead.get("link_alive", True):
                status = "Dead Link - Skip"
            elif lead.get("score", 0) >= 5:
                status = "Needs Review (High Confidence)"
            else:
                status = "Needs Review"
            writer.writerow([
                today,
                status,
                lead.get("category", ""),
                lead.get("name_or_org", ""),
                lead.get("identifier", ""),
                lead.get("reason", ""),
                lead.get("score", ""),
                query_map.get(lead.get("source_query_id", ""), ""),
            ])


def main():
    all_queries = load_queries()
    todays_queries = dedup_store.pick_queries(all_queries, QUERIES_PER_DAY)
    query_map = {q["id"]: q["text"] for q in all_queries}

    print(f"Running {len(todays_queries)} queries today:")
    for q in todays_queries:
        print(f"  - [{q['category']}] {q['text']}")

    apify_client = apify_search.get_client()
    groq_client = groq_extractor.get_client()

    all_new_leads = []
    total_raw_results = 0
    total_leads_extracted = 0

    for q in todays_queries:
        print(f"\nSearching: {q['text']}")
        try:
            results = apify_search.run_query(apify_client, q["text"])
        except Exception as e:
            print(f"  ! Apify error, skipping this query: {e}")
            continue

        total_raw_results += len(results)
        print(f"  Got {len(results)} raw results, extracting leads with Groq...")
        try:
            leads = groq_extractor.extract_leads(groq_client, q["text"], q["category"], results)
        except Exception as e:
            print(f"  ! Groq error, skipping extraction for this query: {e}")
            continue

        total_leads_extracted += len(leads)
        for lead in leads:
            lead["source_query_id"] = q["id"]

        new_leads = dedup_store.filter_new_leads(leads)
        print(f"  {len(leads)} candidate leads -> {len(new_leads)} new after dedup")
        all_new_leads.extend(new_leads)

        time.sleep(1)  # be polite to APIs

    dead_link_count = 0
    if all_new_leads:
        print(f"\nChecking {len(all_new_leads)} lead URLs are still live...")
        all_new_leads = link_checker.tag_dead_links(all_new_leads)
        dead_link_count = sum(1 for l in all_new_leads if not l["link_alive"])
        if dead_link_count:
            print(f"  {dead_link_count} dead link(s) found - flagged, not dropped.")

        dedup_store.save_leads(all_new_leads)
        append_csv_backup(all_new_leads, query_map)
        print(f"\nSaved {len(all_new_leads)} new leads to CSV backup.")

        if os.environ.get("SHEET_ID") and os.environ.get("GOOGLE_SHEETS_CREDS_JSON"):
            import sheets_writer
            ws = sheets_writer.get_sheet()
            sheets_writer.append_leads(ws, all_new_leads, query_map)
            print("Saved to Google Sheet.")
        else:
            print("(Google Sheet not configured - leads are in data/leads_export.csv only)")
    else:
        print("\nNo new leads found today.")

    run_log.log_run(
        queries_run=len(todays_queries),
        raw_results=total_raw_results,
        leads_extracted=total_leads_extracted,
        leads_valid=total_leads_extracted,  # groq_extractor already filters invalid ones out
        leads_new=len(all_new_leads),
        dead_links=dead_link_count,
    )

    warning = run_log.check_for_degradation()
    if warning:
        print(f"\n{warning}")

    dedup_store.mark_queries_run([q["id"] for q in todays_queries])
    print("\nDone. Query rotation updated for tomorrow.")


if __name__ == "__main__":
    main()
