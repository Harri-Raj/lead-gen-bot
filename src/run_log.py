"""
Logs one summary row per run to data/run_log.csv, and warns if recent
runs look unhealthy (e.g. zero leads for several days in a row, or a
sudden drop in raw results). This is what turns "untested at scale" into
"visible if it degrades" - without this, a schema change or a burned-out
API key could silently produce empty runs for weeks before anyone notices.
"""
import csv
from datetime import date
from pathlib import Path

RUN_LOG_PATH = Path(__file__).resolve().parent.parent / "data" / "run_log.csv"
HEADER = ["Date", "Queries Run", "Raw Results", "Leads Extracted",
          "Leads After Validation", "Leads After Dedup", "Dead Links Found"]

CONSECUTIVE_ZERO_WARNING_THRESHOLD = 2


def log_run(queries_run: int, raw_results: int, leads_extracted: int,
            leads_valid: int, leads_new: int, dead_links: int):
    RUN_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    file_exists = RUN_LOG_PATH.exists()
    with open(RUN_LOG_PATH, "a", newline="") as f:
        writer = csv.writer(f)
        if not file_exists:
            writer.writerow(HEADER)
        writer.writerow([
            date.today().isoformat(), queries_run, raw_results,
            leads_extracted, leads_valid, leads_new, dead_links,
        ])


def check_for_degradation() -> str | None:
    """Reads the last few runs and returns a warning string if something
    looks wrong, or None if things look healthy. Called at the end of
    main.py so the warning shows up in the GitHub Actions log where
    you'll actually see it."""
    if not RUN_LOG_PATH.exists():
        return None

    with open(RUN_LOG_PATH) as f:
        rows = list(csv.DictReader(f))

    if len(rows) < CONSECUTIVE_ZERO_WARNING_THRESHOLD:
        return None

    recent = rows[-CONSECUTIVE_ZERO_WARNING_THRESHOLD:]
    if all(int(r["Leads After Dedup"]) == 0 for r in recent):
        return (
            f"⚠️  WARNING: {CONSECUTIVE_ZERO_WARNING_THRESHOLD} runs in a row "
            f"found zero new leads. This usually means an API key expired, "
            f"an Apify actor's schema changed, or Groq is failing silently. "
            f"Run src/test_apify_actor.py to check."
        )

    if len(rows) >= 5:
        recent_raw = [int(r["Raw Results"]) for r in rows[-5:]]
        avg_recent = sum(recent_raw) / len(recent_raw)
        if avg_recent < 3:
            return (
                f"⚠️  WARNING: average raw results per run over the last 5 "
                f"runs is only {avg_recent:.1f}. Apify may be returning far "
                f"less data than expected - worth checking test_apify_actor.py."
            )

    return None
