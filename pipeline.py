"""
pipeline.py
-----------
Main ERP pipeline orchestrator.

Usage:
    # Single run (useful for testing / CI):
    python pipeline.py --run-once

    # Scheduled daemon (runs daily at 06:00 UTC):
    python pipeline.py --schedule 06:00

    # Custom schedule:
    python pipeline.py --schedule 14:30

Environment variables:
    GOOGLE_SERVICE_ACCOUNT_FILE   Path to service-account JSON   (preferred)
    GOOGLE_APPLICATION_CREDENTIALS Path for ADC                  (alternative)
    GOOGLE_SHEETS_ID              Existing spreadsheet ID        (optional)
    SHEETS_TITLE                  Spreadsheet title              (optional)
    LOG_LEVEL                     DEBUG | INFO | WARNING         (default INFO)
    DRY_RUN                       1 = skip Google Sheets upload  (default 0)
"""

import argparse
import json
import logging
import os
import signal
import sys
import time
from datetime import datetime
from pathlib import Path

import pandas as pd
import schedule

from logger_config import setup_logging
from extractor import ERPExtractor
from cleaner import clean_all

logger = logging.getLogger("erp_pipeline.main")

DATA_DIR = Path(__file__).parent / "data"
DATA_DIR.mkdir(exist_ok=True)


# ── pipeline run ──────────────────────────────────────────────────────────────

def run_pipeline() -> dict:
    """
    Execute one full ETL cycle.
    Returns a summary dict.
    """
    run_start = datetime.utcnow()
    logger.info("═" * 60)
    logger.info("  ERP PIPELINE  —  run started  %s", run_start.isoformat())
    logger.info("═" * 60)

    summary = {
        "run_timestamp": run_start.isoformat(),
        "status": "running",
        "sheets_url": None,
        "datasets": {},
    }

    try:
        # ── 1. Extract ───────────────────────────────────────────────────────
        logger.info("[1/3] Extracting data from ERP server …")
        extractor = ERPExtractor(order_limit=120, customer_limit=60)
        raw = extractor.extract_all()

        for name, df in raw.items():
            summary["datasets"][name] = {"raw_rows": len(df)}

        # ── 2. Clean ─────────────────────────────────────────────────────────
        logger.info("[2/3] Cleaning & transforming data …")
        cleaned, quality_reports = clean_all(raw)

        for report in quality_reports:
            name = report["dataset"]
            summary["datasets"][name].update({
                "clean_rows":   report["clean_rows"],
                "dropped_rows": report["dropped_rows"],
                "issues_fixed": len(report.get("issues_fixed", [])),
            })

        # Save local CSV snapshots
        ts_str = run_start.strftime("%Y%m%d_%H%M%S")
        for name, df in cleaned.items():
            csv_path = DATA_DIR / f"{name}_{ts_str}.csv"
            df.to_csv(csv_path, index=False)
            logger.info("  Saved local snapshot: %s", csv_path.name)

        # Save quality report JSON
        qr_path = DATA_DIR / f"quality_report_{ts_str}.json"
        with open(qr_path, "w") as f:
            json.dump(quality_reports, f, indent=2, default=str)
        logger.info("  Quality report saved: %s", qr_path.name)

        # ── 3. Upload ─────────────────────────────────────────────────────────
        dry_run = os.getenv("DRY_RUN", "0") == "1"
        if dry_run:
            logger.warning("[3/3] DRY_RUN=1 — skipping Google Sheets upload.")
            summary["sheets_url"] = "DRY_RUN"
        else:
            logger.info("[3/3] Uploading to Google Sheets …")
            from sheets_uploader import SheetsUploader
            uploader = SheetsUploader()
            url = uploader.push(cleaned, quality_reports, run_ts=run_start)
            summary["sheets_url"] = url
            logger.info("  ✓ Sheets URL: %s", url)

        # ── Done ──────────────────────────────────────────────────────────────
        duration = (datetime.utcnow() - run_start).total_seconds()
        summary["status"]      = "success"
        summary["duration_sec"]= round(duration, 2)
        logger.info("═" * 60)
        logger.info("  PIPELINE COMPLETE  —  %.1fs  —  %s", duration, summary["sheets_url"])
        logger.info("═" * 60)

    except Exception as exc:
        summary["status"] = "error"
        summary["error"]  = str(exc)
        logger.exception("Pipeline failed: %s", exc)

    return summary


# ── scheduler ─────────────────────────────────────────────────────────────────

def _scheduled_job():
    summary = run_pipeline()
    if summary["status"] != "success":
        logger.error("Scheduled run failed: %s", summary.get("error"))


def start_scheduler(run_time: str):
    logger.info("Scheduling daily pipeline run at %s UTC …", run_time)
    schedule.every().day.at(run_time).do(_scheduled_job)

    # Also run immediately on startup
    logger.info("Executing initial run before entering scheduler loop …")
    _scheduled_job()

    def _shutdown(sig, frame):
        logger.info("Shutdown signal received — stopping scheduler.")
        sys.exit(0)

    signal.signal(signal.SIGINT,  _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    while True:
        schedule.run_pending()
        next_run = schedule.next_run()
        logger.debug("Scheduler alive — next run: %s", next_run)
        time.sleep(60)


# ── CLI ───────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="ERP → Google Sheets ETL Pipeline")
    group  = parser.add_mutually_exclusive_group()
    group.add_argument("--run-once", action="store_true",
                       help="Execute a single pipeline run and exit.")
    group.add_argument("--schedule", metavar="HH:MM", default="06:00",
                       help="Schedule daily runs at HH:MM UTC (default: 06:00).")
    parser.add_argument("--log-level", default=os.getenv("LOG_LEVEL", "INFO"),
                        choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    args = parser.parse_args()

    setup_logging(args.log_level)

    if args.run_once:
        summary = run_pipeline()
        print("\n── Pipeline Summary ──")
        print(json.dumps(summary, indent=2, default=str))
        sys.exit(0 if summary["status"] == "success" else 1)
    else:
        start_scheduler(args.schedule)


if __name__ == "__main__":
    main()
