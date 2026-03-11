"""
sheets_uploader.py
------------------
Pushes cleaned DataFrames to Google Sheets.

Authentication modes (in priority order):
  1. Service-account JSON file   →  set GOOGLE_SERVICE_ACCOUNT_FILE env var
  2. Application Default Creds   →  set GOOGLE_APPLICATION_CREDENTIALS env var
  3. OAuth2 browser flow         →  interactive, writes token to ./token.json

Each dataset lands in its own worksheet inside one spreadsheet.
An 'ETL_Log' sheet tracks every run.

Set GOOGLE_SHEETS_ID env var to push to an existing spreadsheet,
or leave blank to create a new one (name derived from SHEETS_TITLE env var).
"""

import json
import logging
import os
from datetime import datetime
from typing import Optional

import pandas as pd

logger = logging.getLogger("erp_pipeline.sheets")


# ── lazy import so the file is importable even without gspread ────────────────
def _get_gspread():
    try:
        import gspread
        from google.oauth2 import service_account
        from google.oauth2.credentials import Credentials
        from google_auth_oauthlib.flow import InstalledAppFlow
        from google.auth.transport.requests import Request
        return gspread, service_account, Credentials, InstalledAppFlow, Request
    except ImportError as e:
        raise ImportError(
            "gspread / google-auth packages missing.  "
            "Run: pip install gspread google-auth google-auth-oauthlib"
        ) from e


SCOPES = [
    "https://spreadsheets.google.com/feeds",
    "https://www.googleapis.com/auth/drive",
]


# ── auth helpers ──────────────────────────────────────────────────────────────

def _auth_service_account(sa_file: str):
    gspread, service_account, *_ = _get_gspread()
    creds = service_account.Credentials.from_service_account_file(sa_file, scopes=SCOPES)
    return gspread.authorize(creds)


def _auth_adc():
    """Application Default Credentials (Cloud Run, GCE, etc.)."""
    import google.auth
    gspread, *_ = _get_gspread()
    creds, _ = google.auth.default(scopes=SCOPES)
    return gspread.authorize(creds)


def _auth_oauth(token_path: str = "token.json", secrets_path: str = "client_secrets.json"):
    gspread, _, Credentials, InstalledAppFlow, Request = _get_gspread()
    creds = None
    if os.path.exists(token_path):
        creds = Credentials.from_authorized_user_file(token_path, SCOPES)
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(secrets_path, SCOPES)
            creds = flow.run_local_server(port=0)
        with open(token_path, "w") as f:
            f.write(creds.to_json())
    return gspread.authorize(creds)


def _build_client():
    sa_file = os.getenv("GOOGLE_SERVICE_ACCOUNT_FILE")
    if sa_file and os.path.exists(sa_file):
        logger.info("Auth: service-account file (%s)", sa_file)
        return _auth_service_account(sa_file)
    adc = os.getenv("GOOGLE_APPLICATION_CREDENTIALS")
    if adc:
        logger.info("Auth: application default credentials")
        return _auth_adc()
    logger.info("Auth: OAuth2 browser flow")
    return _auth_oauth()


# ── sheet helpers ─────────────────────────────────────────────────────────────

def _get_or_create_spreadsheet(client, title: str, sheet_id: Optional[str] = None):
    gspread, *_ = _get_gspread()
    if sheet_id:
        try:
            ss = client.open_by_key(sheet_id)
            logger.info("Opened existing spreadsheet: %s  (%s)", ss.title, sheet_id)
            return ss
        except Exception:
            logger.warning("Could not open sheet %s, creating new one.", sheet_id)
    ss = client.create(title)
    ss.share(None, perm_type="anyone", role="reader")   # public read-only link
    logger.info("Created new spreadsheet: %s  (%s)", title, ss.id)
    return ss


def _df_to_sheet(worksheet, df: pd.DataFrame):
    """Clear the worksheet and write df (header + data)."""
    worksheet.clear()
    # Convert all values to JSON-serialisable types
    df_clean = df.copy()
    for col in df_clean.columns:
        if pd.api.types.is_datetime64_any_dtype(df_clean[col]):
            df_clean[col] = df_clean[col].astype(str).replace("NaT", "")
        elif pd.api.types.is_bool_dtype(df_clean[col]):
            df_clean[col] = df_clean[col].astype(str)
        else:
            df_clean[col] = df_clean[col].fillna("").astype(str)

    header = [df_clean.columns.tolist()]
    rows   = df_clean.values.tolist()
    worksheet.update(header + rows, value_input_option="USER_ENTERED")


def _ensure_worksheet(ss, title: str, rows: int = 5000, cols: int = 50):
    try:
        ws = ss.worksheet(title)
    except Exception:
        ws = ss.add_worksheet(title=title, rows=rows, cols=cols)
    return ws


# ── public API ────────────────────────────────────────────────────────────────

class SheetsUploader:
    """
    Uploads cleaned DataFrames to a Google Spreadsheet.

    Usage (with service account):
        os.environ["GOOGLE_SERVICE_ACCOUNT_FILE"] = "/path/to/sa.json"
        os.environ["GOOGLE_SHEETS_ID"] = "your-sheet-id"
        uploader = SheetsUploader()
        uploader.push(cleaned_datasets, quality_reports)
    """

    SHEET_MAP = {
        "orders":     "Orders",
        "customers":  "Customers",
        "inventory":  "Inventory",
        "financials": "Financials",
    }

    def __init__(self):
        self.sheet_id    = os.getenv("GOOGLE_SHEETS_ID", "")
        self.sheet_title = os.getenv("SHEETS_TITLE", f"ERP Pipeline – {datetime.utcnow():%Y-%m-%d}")
        self._client     = None
        self._spreadsheet = None

    def _connect(self):
        if self._client is None:
            self._client      = _build_client()
            self._spreadsheet = _get_or_create_spreadsheet(
                self._client, self.sheet_title, self.sheet_id or None
            )

    def push(
        self,
        datasets: dict[str, pd.DataFrame],
        quality_reports: list[dict],
        run_ts: Optional[datetime] = None,
    ) -> str:
        """
        Push all datasets + a quality/log sheet to Google Sheets.
        Returns the spreadsheet URL.
        """
        self._connect()
        ss  = self._spreadsheet
        run_ts = run_ts or datetime.utcnow()

        for key, ws_title in self.SHEET_MAP.items():
            if key not in datasets:
                continue
            df = datasets[key]
            ws = _ensure_worksheet(ss, ws_title)
            _df_to_sheet(ws, df)
            logger.info("  ✓ Uploaded '%s' → sheet '%s'  (%d rows)", key, ws_title, len(df))

        # Write quality / ETL log sheet
        self._write_log(ss, quality_reports, run_ts)

        url = f"https://docs.google.com/spreadsheets/d/{ss.id}"
        logger.info("Spreadsheet URL: %s", url)
        return url

    def _write_log(self, ss, quality_reports: list[dict], run_ts: datetime):
        ws = _ensure_worksheet(ss, "ETL_Log", rows=1000, cols=20)
        # Read existing log rows
        try:
            existing = ws.get_all_values()
        except Exception:
            existing = []

        new_rows = []
        for r in quality_reports:
            new_rows.append([
                run_ts.isoformat(),
                r.get("dataset", ""),
                r.get("raw_rows", ""),
                r.get("clean_rows", ""),
                r.get("dropped_rows", ""),
                "; ".join(r.get("issues_fixed", [])),
            ])

        header = [["run_timestamp", "dataset", "raw_rows", "clean_rows", "dropped_rows", "issues_fixed"]]
        if not existing:
            ws.update(header + new_rows, value_input_option="USER_ENTERED")
        else:
            # Append below existing data
            next_row = len(existing) + 1
            ws.insert_rows(new_rows, row=next_row)
        logger.info("  ✓ ETL_Log updated")
