"""
Appends new leads to a Google Sheet using a service account.

Setup (one-time, see README.md):
1. Create a Google Cloud service account, enable the Sheets API.
2. Download its JSON key, put its contents in the GOOGLE_SHEETS_CREDS_JSON
   env var / GitHub secret.
3. Create a Google Sheet, share it (Editor access) with the service
   account's email address (looks like xxx@xxx.iam.gserviceaccount.com).
4. Put the sheet's ID (from its URL) in the SHEET_ID env var.
"""
import json
import os
from datetime import date

import gspread
from google.oauth2.service_account import Credentials

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
HEADER = ["Date Found", "Status", "Category", "Name/Org", "URL", "Reason", "Score", "Source Query"]

# Leads are AI-inferred from a two-line search snippet, not verified contact
# data. Every row starts as "Needs Review" so a human confirms it's real
# before anyone reaches out - nothing goes from bot to client unreviewed.
# Score 5 leads still get flagged, just with a note - "high confidence" is
# not the same thing as "verified."
DEFAULT_STATUS = "Needs Review"


def get_sheet():
    creds_dict = json.loads(os.environ["GOOGLE_SHEETS_CREDS_JSON"])
    creds = Credentials.from_service_account_info(creds_dict, scopes=SCOPES)
    gc = gspread.authorize(creds)
    sh = gc.open_by_key(os.environ["SHEET_ID"])
    worksheet = sh.sheet1

    if worksheet.row_count == 0 or worksheet.acell("A1").value != HEADER[0]:
        worksheet.update("A1", [HEADER])

    return worksheet


def append_leads(worksheet, leads: list[dict], query_map: dict):
    today = date.today().isoformat()
    rows = []
    for lead in leads:
        if not lead.get("link_alive", True):
            status = "Dead Link - Skip"
        elif lead.get("score", 0) >= 5:
            status = "Needs Review (High Confidence)"
        else:
            status = DEFAULT_STATUS
        rows.append([
            today,
            status,
            lead.get("category", ""),
            lead.get("name_or_org", ""),
            lead.get("identifier", ""),
            lead.get("reason", ""),
            lead.get("score", ""),
            query_map.get(lead.get("source_query_id", ""), ""),
        ])
    if rows:
        worksheet.append_rows(rows, value_input_option="USER_ENTERED")
