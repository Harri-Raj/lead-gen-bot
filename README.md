# CM Art Career Consulting - Daily Lead Generator

Finds new potential leads every day (prospective students/parents, education
agents, school counselors, partner orgs) by searching the web via Apify and
qualifying results with Groq. Runs for free on GitHub Actions and never
re-searches the same query twice in a row — it rotates through a query pool.

## How it works
1. `config/queries.json` holds ~30 search queries grouped by lead type.
2. Each day, the script picks the N least-recently-used queries (never-run
   ones first).
3. Each query runs through Apify's Google Search Scraper.
4. Groq reads the raw results and pulls out genuine leads with a relevance
   score (1-5) and a reason.
5. Anything already seen before (same URL) is dropped.
6. New leads go into a Google Sheet (if configured) and a CSV backup at
   `data/leads_export.csv`.
7. The rotation state and dedup history live in `data/leads_seen.db`
   (SQLite), which GitHub Actions commits back to the repo after each run —
   this is what makes state persist for free, with no external database.

## One-time setup

### 1. Apify (free, no card needed)
- Sign up at apify.com
- Go to Settings → Integrations → copy your API token

### 2. Groq (free)
- Sign up at console.groq.com
- Create an API key

### 3. Google Sheet (optional but recommended)
- Create a new Google Sheet, note its ID from the URL:
  `https://docs.google.com/spreadsheets/d/THIS_PART_IS_THE_ID/edit`
- In Google Cloud Console: create a project → enable "Google Sheets API" →
  create a Service Account → create a JSON key for it
- Open the downloaded JSON key file, copy its entire contents
- Share the Google Sheet with the service account's email (found in the
  JSON as `client_email`), giving it Editor access
- If you skip this step, leads still get saved to `data/leads_export.csv`

### 4. Put this project on GitHub
```
cd lead-gen-bot
git init
git add .
git commit -m "Initial lead-gen bot"
git remote add origin <your-repo-url>
git push -u origin main
```

### 5. Add GitHub Secrets
In your repo: Settings → Secrets and variables → Actions → New repository secret
- `APIFY_TOKEN`
- `GROQ_API_KEY`
- `GOOGLE_SHEETS_CREDS_JSON` (paste the whole JSON key file contents)
- `SHEET_ID`

### 6. Enable the workflow
The workflow in `.github/workflows/daily_leads.yml` runs automatically at
09:00 UTC daily once secrets are set. You can also trigger it manually from
the "Actions" tab → "Daily Lead Generation" → "Run workflow" to test it
immediately.

## Running locally (for testing before you deploy)
```
pip install -r requirements.txt
cp .env.example .env   # fill in your keys
export $(cat .env | xargs)

# Run this FIRST - verifies Apify's actual response schema matches what
# the code expects, before you trust the full pipeline on it.
python src/test_apify_actor.py

# Then run the real pipeline
python src/main.py
```

## Built-in quality and health checks
- **Dead link detection** (`src/link_checker.py`): every new lead's URL
  gets a quick liveness check before saving. Dead links aren't dropped -
  they're flagged with Status "Dead Link - Skip" so you can see the
  pattern (e.g. if a category is consistently producing dead links, that
  category's queries may need rethinking) instead of the data silently
  vanishing.
- **Run health log** (`src/run_log.py`, writes to `data/run_log.csv`):
  tracks queries run, raw results, leads extracted, and dead links for
  every run. If 2 runs in a row produce zero new leads, or the average
  raw result count drops sharply, a warning prints in the run's log
  output - visible in the GitHub Actions log - so degradation doesn't go
  unnoticed for weeks.

## Human review workflow
Every lead lands with a **Status** column set to "Needs Review" (or
"Needs Review (High Confidence)" for score-5 leads). This is deliberate:
leads are inferred from a two-line search snippet by an LLM, not verified
contact data. Nothing should go to outreach until a human on the team
has glanced at it and confirmed it's real and relevant. Update the
Status column manually in the Sheet as leads get reviewed (e.g. to
"Approved" or "Rejected") - the bot never overwrites existing rows, so
your review status is safe across future runs.

## Adjusting volume / cost
- `QUERIES_PER_DAY` (default 8) controls how many queries run per day.
  At Apify's current Google Search Scraper rate (~$0.05-0.15 per 1,000
  results), 8 queries/day costs a few cents a month - well inside Apify's
  free $5/month credit. Increase this once you've validated lead quality.
- Add more queries to `config/queries.json` anytime; the rotator picks them
  up automatically.

## Extending
- **Better LinkedIn coverage (costs more, worth it if agent/counselor
  leads matter most):** the current `education_agent` and
  `school_counselor` queries rely on `site:linkedin.com` via Google
  search, which only surfaces what Google has indexed - a small fraction
  of real profiles. Swapping `ACTOR_ID` in `src/apify_search.py` to a
  dedicated LinkedIn search actor for just those two categories (keep
  the cheap Google actor for the higher-volume `prospective_student`
  queries) would meaningfully improve this, at a per-result cost instead
  of near-zero.
- **Lead enrichment (costs more, worth it once volume justifies it):**
  right now leads are inferred from a two-line search snippet. Adding a
  page-content fetch step for score-4/5 leads only (via an Apify content
  crawler, or an email-finder actor) before saving would raise quality
  meaningfully without paying to enrich every low-score lead too.
- Adjust the qualification logic/prompt in `src/groq_extractor.py` if lead
  quality needs tuning - e.g. tightening the score threshold or category
  definitions.
