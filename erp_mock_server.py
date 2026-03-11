"""
erp_mock_server.py
------------------
Mocks an ERP JSON-RPC 2.0 server that returns realistic business data.
Supports methods: get_orders, get_customers, get_inventory, get_financials
"""

import json
import random
import uuid
from datetime import datetime, timedelta
from faker import Faker

fake = Faker()
random.seed(42)

# ── Static reference data ──────────────────────────────────────────────────────
PRODUCTS = [
    {"sku": "PROD-001", "name": "Industrial Pump A", "category": "Machinery",    "unit_price": 4299.99},
    {"sku": "PROD-002", "name": "Safety Valve X12",  "category": "Components",   "unit_price":  189.50},
    {"sku": "PROD-003", "name": "Control Panel v3",  "category": "Electronics",  "unit_price": 2150.00},
    {"sku": "PROD-004", "name": "Steel Pipe 2in",    "category": "Materials",    "unit_price":   45.75},
    {"sku": "PROD-005", "name": "Sensor Module BT",  "category": "Electronics",  "unit_price":  320.00},
    {"sku": "PROD-006", "name": "Hydraulic Cylinder","category": "Machinery",    "unit_price": 1850.00},
    {"sku": "PROD-007", "name": "Filter Unit F9",    "category": "Components",   "unit_price":   95.00},
    {"sku": "PROD-008", "name": "Conveyor Belt 5m",  "category": "Machinery",    "unit_price": 3200.00},
]

STATUSES       = ["pending", "processing", "shipped", "delivered", "cancelled", "returned"]
PAYMENT_TERMS  = ["Net30", "Net60", "Net90", "Immediate", "Net15"]
REGIONS        = ["North America", "Europe", "Asia Pacific", "Latin America", "Middle East"]
CURRENCIES     = ["USD", "EUR", "GBP", "JPY", "AUD"]


def _random_date(days_back: int = 90) -> str:
    d = datetime.now() - timedelta(days=random.randint(0, days_back))
    return d.strftime("%Y-%m-%dT%H:%M:%S")


def _inject_dirty_data(record: dict) -> dict:
    """Randomly introduce data quality issues for cleaning demo."""
    r = dict(record)
    if random.random() < 0.08:  r["customer_name"] = r.get("customer_name", "").upper()
    if random.random() < 0.05:  r["total_amount"]  = str(r.get("total_amount", 0))   # str instead of float
    if random.random() < 0.06:  r["email"]         = r.get("email", "").replace("@", " @ ")
    if random.random() < 0.04:  r["quantity"]      = -abs(r.get("quantity", 1))       # negative qty
    if random.random() < 0.03:  r["status"]        = None                             # null status
    if random.random() < 0.04:  r["order_date"]    = ""                               # blank date
    return r


# ── RPC method handlers ────────────────────────────────────────────────────────

def _get_orders(params: dict) -> list[dict]:
    n      = params.get("limit", 50)
    offset = params.get("offset", 0)
    orders = []
    for i in range(n):
        product = random.choice(PRODUCTS)
        qty     = random.randint(1, 200)
        orders.append(_inject_dirty_data({
            "order_id":      f"ORD-{100000 + offset + i}",
            "customer_id":   f"CUST-{random.randint(1000, 9999)}",
            "customer_name": fake.company(),
            "email":         fake.company_email(),
            "sku":           product["sku"],
            "product_name":  product["name"],
            "category":      product["category"],
            "quantity":      qty,
            "unit_price":    product["unit_price"],
            "total_amount":  round(qty * product["unit_price"], 2),
            "currency":      random.choice(CURRENCIES),
            "status":        random.choice(STATUSES),
            "payment_terms": random.choice(PAYMENT_TERMS),
            "region":        random.choice(REGIONS),
            "order_date":    _random_date(90),
            "ship_date":     _random_date(30) if random.random() > 0.3 else None,
        }))
    return orders


def _get_customers(params: dict) -> list[dict]:
    n = params.get("limit", 30)
    customers = []
    for _ in range(n):
        customers.append(_inject_dirty_data({
            "customer_id":   f"CUST-{random.randint(1000, 9999)}",
            "company_name":  fake.company(),
            "contact_name":  fake.name(),
            "email":         fake.company_email(),
            "phone":         fake.phone_number(),
            "country":       fake.country(),
            "region":        random.choice(REGIONS),
            "credit_limit":  round(random.uniform(10000, 500000), 2),
            "payment_terms": random.choice(PAYMENT_TERMS),
            "account_status":random.choice(["active", "inactive", "on_hold", "ACTIVE"]),
            "since_date":    _random_date(1825),
        }))
    return customers


def _get_inventory(params: dict) -> list[dict]:
    rows = []
    for p in PRODUCTS:
        stock    = random.randint(0, 5000)
        reorder  = random.randint(50, 500)
        rows.append(_inject_dirty_data({
            "sku":             p["sku"],
            "product_name":    p["name"],
            "category":        p["category"],
            "unit_price":      p["unit_price"],
            "stock_on_hand":   stock,
            "reorder_point":   reorder,
            "reorder_qty":     reorder * 2,
            "warehouse":       random.choice(["WH-East", "WH-West", "WH-Central", "WH-North"]),
            "last_received":   _random_date(60),
            "below_reorder":   stock < reorder,
            "inventory_value": round(stock * p["unit_price"], 2),
        }))
    return rows


def _get_financials(params: dict) -> list[dict]:
    months = params.get("months", 12)
    rows   = []
    base   = datetime.now()
    for m in range(months):
        d = base - timedelta(days=30 * m)
        revenue  = round(random.uniform(80_000, 500_000), 2)
        cogs     = round(revenue * random.uniform(0.35, 0.55), 2)
        opex     = round(revenue * random.uniform(0.15, 0.30), 2)
        rows.append({
            "period":          d.strftime("%Y-%m"),
            "revenue":         revenue,
            "cogs":            cogs,
            "gross_profit":    round(revenue - cogs, 2),
            "gross_margin_pct":round((revenue - cogs) / revenue * 100, 2),
            "operating_expense": opex,
            "ebitda":          round(revenue - cogs - opex, 2),
            "region":          random.choice(REGIONS),
            "currency":        "USD",
        })
    return rows


# ── JSON-RPC dispatcher ────────────────────────────────────────────────────────

METHODS = {
    "erp.getOrders":     _get_orders,
    "erp.getCustomers":  _get_customers,
    "erp.getInventory":  _get_inventory,
    "erp.getFinancials": _get_financials,
}


def call(method: str, params: dict | None = None, req_id: int = 1) -> dict:
    """
    Simulate a JSON-RPC 2.0 call.
    Returns a dict matching the JSON-RPC response envelope.
    """
    params = params or {}
    if method not in METHODS:
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }
    try:
        result = METHODS[method](params)
        return {"jsonrpc": "2.0", "id": req_id, "result": result}
    except Exception as exc:
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "error": {"code": -32603, "message": str(exc)},
        }


def batch_call(requests: list[dict]) -> list[dict]:
    """Process a JSON-RPC batch request."""
    return [call(r.get("method", ""), r.get("params", {}), r.get("id", i))
            for i, r in enumerate(requests)]
