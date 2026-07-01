"""
Persistent state for the lead bot.

Two jobs:
1. Query rotation - remembers when each query was last run, so main.py
   always picks the least-recently-used queries first. This is what
   guarantees "not searching the same resource every day."
2. Lead dedup - remembers every lead URL/identifier ever saved, so the
   same person/page is never added to the sheet twice.

The DB file (data/leads_seen.db) is committed back to the repo by the
GitHub Actions workflow after each run, so state persists for free
without needing an external database.
"""
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "leads_seen.db"


def _connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS query_history (
            query_id TEXT PRIMARY KEY,
            last_run TEXT,
            times_run INTEGER DEFAULT 0
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS seen_leads (
            identifier TEXT PRIMARY KEY,
            category TEXT,
            first_seen TEXT,
            source_query_id TEXT
        )
    """)
    return conn


def pick_queries(all_queries: list[dict], n: int) -> list[dict]:
    """Return the n least-recently-run queries (never-run ones first)."""
    conn = _connect()
    rows = conn.execute("SELECT query_id, last_run FROM query_history").fetchall()
    last_run_map = {qid: last_run for qid, last_run in rows}
    conn.close()

    def sort_key(q):
        last_run = last_run_map.get(q["id"])
        # Never-run queries (None) sort first
        return (last_run is not None, last_run or "")

    ordered = sorted(all_queries, key=sort_key)
    return ordered[:n]


def mark_queries_run(query_ids: list[str]):
    conn = _connect()
    now = datetime.now(timezone.utc).isoformat()
    for qid in query_ids:
        conn.execute("""
            INSERT INTO query_history (query_id, last_run, times_run)
            VALUES (?, ?, 1)
            ON CONFLICT(query_id) DO UPDATE SET
                last_run = excluded.last_run,
                times_run = times_run + 1
        """, (qid, now))
    conn.commit()
    conn.close()


def filter_new_leads(candidates: list[dict]) -> list[dict]:
    """
    candidates: list of dicts with at least an 'identifier' key
    (e.g. the lead's URL). Returns only the ones not seen before.
    """
    conn = _connect()
    seen = {row[0] for row in conn.execute("SELECT identifier FROM seen_leads")}
    conn.close()
    return [c for c in candidates if c["identifier"] not in seen]


def save_leads(leads: list[dict]):
    conn = _connect()
    now = datetime.now(timezone.utc).isoformat()
    for lead in leads:
        conn.execute("""
            INSERT OR IGNORE INTO seen_leads (identifier, category, first_seen, source_query_id)
            VALUES (?, ?, ?, ?)
        """, (lead["identifier"], lead.get("category", ""), now, lead.get("source_query_id", "")))
    conn.commit()
    conn.close()
