"""
extractor.py
------------
Extracts raw data from the mock ERP server via JSON-RPC calls.
Returns raw DataFrames with extraction metadata.
"""

import logging
from datetime import datetime
import pandas as pd

from erp_mock_server import call, batch_call

logger = logging.getLogger("erp_pipeline.extractor")


class ERPExtractor:
    """Handles all data extraction from the ERP JSON-RPC endpoint."""

    def __init__(self, order_limit: int = 100, customer_limit: int = 50):
        self.order_limit    = order_limit
        self.customer_limit = customer_limit
        self._extracted_at  = None

    def _rpc(self, method: str, params: dict = None) -> list[dict]:
        """Make a single RPC call and return result list."""
        resp = call(method, params or {})
        if "error" in resp:
            raise RuntimeError(f"RPC error [{method}]: {resp['error']['message']}")
        data = resp["result"]
        logger.info("  ✓ %s  →  %d records", method, len(data))
        return data

    def extract_orders(self) -> pd.DataFrame:
        raw = self._rpc("erp.getOrders", {"limit": self.order_limit})
        df  = pd.DataFrame(raw)
        df["_source"] = "erp.getOrders"
        return df

    def extract_customers(self) -> pd.DataFrame:
        raw = self._rpc("erp.getCustomers", {"limit": self.customer_limit})
        df  = pd.DataFrame(raw)
        df["_source"] = "erp.getCustomers"
        return df

    def extract_inventory(self) -> pd.DataFrame:
        raw = self._rpc("erp.getInventory", {})
        df  = pd.DataFrame(raw)
        df["_source"] = "erp.getInventory"
        return df

    def extract_financials(self, months: int = 12) -> pd.DataFrame:
        raw = self._rpc("erp.getFinancials", {"months": months})
        df  = pd.DataFrame(raw)
        df["_source"] = "erp.getFinancials"
        return df

    def extract_all(self) -> dict[str, pd.DataFrame]:
        """Run all extractions and return a labelled dict of raw DataFrames."""
        self._extracted_at = datetime.utcnow()
        logger.info("── Extraction started at %s ──", self._extracted_at.isoformat())
        datasets = {
            "orders":     self.extract_orders(),
            "customers":  self.extract_customers(),
            "inventory":  self.extract_inventory(),
            "financials": self.extract_financials(),
        }
        total = sum(len(v) for v in datasets.values())
        logger.info("── Extraction complete  →  %d total rows ──", total)
        return datasets

    @property
    def extracted_at(self) -> datetime | None:
        return self._extracted_at
