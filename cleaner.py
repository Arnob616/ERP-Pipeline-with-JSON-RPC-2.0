"""
cleaner.py
----------
Cleans and transforms raw ERP DataFrames using pandas.
Each dataset gets a dedicated cleaning method with documented rules.
Returns cleaned DataFrames and a quality report.
"""

import logging
import re
from datetime import datetime

import pandas as pd
import numpy as np

logger = logging.getLogger("erp_pipeline.cleaner")


# ── helpers ────────────────────────────────────────────────────────────────────

def _pct_null(series: pd.Series) -> float:
    return round(series.isna().mean() * 100, 2)


def _log_quality(name: str, before: pd.DataFrame, after: pd.DataFrame, issues: list[str]):
    dropped = len(before) - len(after)
    logger.info(
        "  [%s] rows: %d → %d  (dropped %d)  |  issues fixed: %s",
        name, len(before), len(after), dropped, ", ".join(issues) if issues else "none"
    )


# ── dataset-specific cleaners ─────────────────────────────────────────────────

def clean_orders(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    raw = df.copy()
    issues = []
    report: dict = {"dataset": "orders", "raw_rows": len(raw)}

    # 1. Drop internal metadata column
    df = df.drop(columns=["_source"], errors="ignore")

    # 2. Coerce total_amount to numeric (was sometimes serialised as str)
    before_numeric = df["total_amount"].dtype
    df["total_amount"] = pd.to_numeric(df["total_amount"], errors="coerce")
    if df["total_amount"].isna().sum() > 0:
        issues.append("total_amount coerced to numeric")

    # 3. Fill null status with 'unknown'
    null_status = df["status"].isna().sum()
    if null_status:
        df["status"] = df["status"].fillna("unknown")
        issues.append(f"status: {null_status} nulls → 'unknown'")

    # 4. Remove rows with negative quantity (data entry error)
    neg_qty = (df["quantity"] < 0).sum()
    if neg_qty:
        df = df[df["quantity"] >= 0]
        issues.append(f"dropped {neg_qty} rows with negative quantity")

    # 5. Parse order_date; set blank/invalid to NaT
    df["order_date"] = pd.to_datetime(df["order_date"], errors="coerce")
    df["ship_date"]  = pd.to_datetime(df["ship_date"],  errors="coerce")
    nat_dates = df["order_date"].isna().sum()
    if nat_dates:
        issues.append(f"order_date: {nat_dates} unparseable → NaT")

    # 6. Standardise text columns (strip whitespace, title-case company names)
    df["customer_name"] = df["customer_name"].str.strip().str.title()
    df["email"]         = df["email"].str.replace(r"\s+", "", regex=True).str.lower()
    df["status"]        = df["status"].str.lower().str.strip()
    df["region"]        = df["region"].str.strip()
    issues.append("text columns normalised")

    # 7. Recalculate total_amount from qty × unit_price where it was null
    mask = df["total_amount"].isna()
    df.loc[mask, "total_amount"] = (df.loc[mask, "quantity"] * df.loc[mask, "unit_price"]).round(2)

    # 8. Derived columns
    df["gross_revenue_usd"] = df["total_amount"]   # simplified; real impl would FX-convert
    df["order_year_month"]  = df["order_date"].dt.to_period("M").astype(str)

    # 9. Dedup
    before_dedup = len(df)
    df = df.drop_duplicates(subset=["order_id"])
    dupes = before_dedup - len(df)
    if dupes:
        issues.append(f"dropped {dupes} duplicate order_ids")

    report.update({
        "clean_rows": len(df),
        "dropped_rows": len(raw) - len(df),
        "null_pct_total_amount": _pct_null(df["total_amount"]),
        "null_pct_order_date": _pct_null(df["order_date"]),
        "issues_fixed": issues,
    })
    _log_quality("orders", raw, df, issues)
    return df.reset_index(drop=True), report


def clean_customers(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    raw = df.copy()
    issues = []
    report: dict = {"dataset": "customers", "raw_rows": len(raw)}

    df = df.drop(columns=["_source"], errors="ignore")

    # Normalise account_status (mixed case: "active" / "ACTIVE")
    df["account_status"] = df["account_status"].str.strip().str.lower()
    issues.append("account_status lowercased")

    # Fix emails
    df["email"] = df["email"].str.replace(r"\s+", "", regex=True).str.lower()

    # Standardise company / contact names
    df["company_name"] = df["company_name"].str.strip().str.title()
    df["contact_name"] = df["contact_name"].str.strip().str.title()

    # Coerce credit_limit
    df["credit_limit"] = pd.to_numeric(df["credit_limit"], errors="coerce").fillna(0.0)

    # Parse since_date
    df["since_date"] = pd.to_datetime(df["since_date"], errors="coerce")

    # Dedup by email (keep most recent)
    df = df.sort_values("since_date", ascending=False).drop_duplicates(subset=["email"])
    issues.append("deduped by email")

    report.update({"clean_rows": len(df), "dropped_rows": len(raw) - len(df), "issues_fixed": issues})
    _log_quality("customers", raw, df, issues)
    return df.reset_index(drop=True), report


def clean_inventory(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    raw = df.copy()
    issues = []
    report: dict = {"dataset": "inventory", "raw_rows": len(raw)}

    df = df.drop(columns=["_source"], errors="ignore")

    # Ensure numeric
    for col in ["stock_on_hand", "reorder_point", "reorder_qty", "unit_price", "inventory_value"]:
        df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0)

    # Recalculate inventory_value to override dirty values
    df["inventory_value"] = (df["stock_on_hand"] * df["unit_price"]).round(2)

    # Recalculate below_reorder flag
    df["below_reorder"] = df["stock_on_hand"] < df["reorder_point"]

    # Stock-out flag
    df["stock_out"] = df["stock_on_hand"] == 0

    # Parse last_received
    df["last_received"] = pd.to_datetime(df["last_received"], errors="coerce")

    # Dedup by SKU+warehouse (keep latest)
    df = df.drop_duplicates(subset=["sku", "warehouse"])
    issues.append("deduped by sku+warehouse; inventory_value recalculated")

    report.update({"clean_rows": len(df), "dropped_rows": len(raw) - len(df), "issues_fixed": issues})
    _log_quality("inventory", raw, df, issues)
    return df.reset_index(drop=True), report


def clean_financials(df: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    raw = df.copy()
    issues = []
    report: dict = {"dataset": "financials", "raw_rows": len(raw)}

    df = df.drop(columns=["_source"], errors="ignore")

    for col in ["revenue", "cogs", "gross_profit", "operating_expense", "ebitda"]:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    # Recalculate derived financials for integrity
    df["gross_profit"]    = (df["revenue"] - df["cogs"]).round(2)
    df["gross_margin_pct"]= (df["gross_profit"] / df["revenue"] * 100).round(2)
    df["ebitda"]          = (df["gross_profit"] - df["operating_expense"]).round(2)
    df["ebitda_margin_pct"]= (df["ebitda"] / df["revenue"] * 100).round(2)
    issues.append("derived financial ratios recalculated")

    df = df.sort_values("period").drop_duplicates(subset=["period", "region"])

    report.update({"clean_rows": len(df), "dropped_rows": len(raw) - len(df), "issues_fixed": issues})
    _log_quality("financials", raw, df, issues)
    return df.reset_index(drop=True), report


# ── orchestrator ──────────────────────────────────────────────────────────────

CLEANERS = {
    "orders":     clean_orders,
    "customers":  clean_customers,
    "inventory":  clean_inventory,
    "financials": clean_financials,
}


def clean_all(raw_datasets: dict[str, pd.DataFrame]) -> tuple[dict[str, pd.DataFrame], list[dict]]:
    """
    Clean all extracted datasets.
    Returns:
        cleaned: dict of cleaned DataFrames
        quality_reports: list of per-dataset quality report dicts
    """
    logger.info("── Cleaning started ──")
    cleaned = {}
    quality_reports = []

    for name, df in raw_datasets.items():
        if name not in CLEANERS:
            logger.warning("No cleaner for dataset '%s', passing through raw.", name)
            cleaned[name] = df
            continue
        clean_df, report = CLEANERS[name](df)
        cleaned[name] = clean_df
        quality_reports.append(report)

    logger.info("── Cleaning complete ──")
    return cleaned, quality_reports
