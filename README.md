# ERP → Google Sheets ETL Pipeline

A production-ready Python pipeline that mocks an ERP JSON-RPC server,
extracts data, cleans it with pandas, and auto-pushes to Google Sheets
with daily scheduling and structured logging.

---

## Architecture

```
erp_mock_server.py   ←  JSON-RPC 2.0 mock ERP (orders, customers, inventory, financials)
        ↓
extractor.py         ←  RPC call layer → raw pandas DataFrames
        ↓
cleaner.py           ←  pandas cleaning rules + quality reporting
        ↓
sheets_uploader.py   ←  gspread push → Google Sheets (one sheet per dataset + ETL_Log)
        ↓
pipeline.py          ←  orchestrator + daily scheduler + CLI
logger_config.py     ←  coloured console + rotating daily log file
```

---

## Quick Start

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Single dry-run (no Google auth needed)

```bash
DRY_RUN=1 python pipeline.py --run-once
```

This runs the full Extract → Clean cycle, saves CSV snapshots to `data/`,
and skips the Sheets upload.

---

## Google Sheets Authentication

Choose **one** of the three methods below:

### Option A — Service Account (recommended for servers / CI)

1. Create a service account in [Google Cloud Console](https://console.cloud.google.com/).
2. Enable the **Google Sheets API** and **Google Drive API**.
3. Download the JSON key file.
4. Set the environment variable:

```bash
export GOOGLE_SERVICE_ACCOUNT_FILE=/path/to/service-account.json
```

### Option B — Application Default Credentials (GCE / Cloud Run)

```bash
gcloud auth application-default login
export GOOGLE_APPLICATION_CREDENTIALS=~/.config/gcloud/application_default_credentials.json
```

### Option C — OAuth2 Browser Flow (local development)

1. Create OAuth2 Desktop credentials in Cloud Console.
2. Download `client_secrets.json` into the project directory.
3. On first run the browser will open for consent; a `token.json` is saved for
   subsequent runs.

---

## Running the Pipeline

### One-off run

```bash
python pipeline.py --run-once
```

### Scheduled daemon (runs daily at 06:00 UTC)

```bash
python pipeline.py --schedule 06:00
```

### Custom schedule

```bash
python pipeline.py --schedule 14:30
```

### Environment variables

| Variable                      | Default              | Description                              |
|-------------------------------|----------------------|------------------------------------------|
| `GOOGLE_SERVICE_ACCOUNT_FILE` | —                    | Path to service-account JSON             |
| `GOOGLE_APPLICATION_CREDENTIALS` | —                 | Path for ADC                             |
| `GOOGLE_SHEETS_ID`            | — (creates new)      | Target spreadsheet ID                    |
| `SHEETS_TITLE`                | `ERP Pipeline – …`   | Title for new spreadsheets               |
| `DRY_RUN`                     | `0`                  | `1` = skip upload, local CSVs only       |
| `LOG_LEVEL`                   | `INFO`               | `DEBUG` / `INFO` / `WARNING`             |

---

## Output

### Google Sheets tabs

| Sheet       | Contents                                          |
|-------------|---------------------------------------------------|
| Orders      | Cleaned order lines with derived columns          |
| Customers   | Deduplicated customer master                      |
| Inventory   | Stock levels, reorder flags, inventory value      |
| Financials  | Monthly P&L with recalculated margins             |
| ETL_Log     | Append-only run history with quality metrics      |

### Local files (`data/`)

- `orders_YYYYMMDD_HHMMSS.csv`
- `customers_YYYYMMDD_HHMMSS.csv`
- `inventory_YYYYMMDD_HHMMSS.csv`
- `financials_YYYYMMDD_HHMMSS.csv`
- `quality_report_YYYYMMDD_HHMMSS.json`

### Log files (`logs/`)

- `erp_pipeline_YYYY-MM-DD.log`  — rotated daily, 30-day retention

---

## Data Cleaning Rules

### Orders
- Coerce `total_amount` string → float
- Fill null `status` → `"unknown"`
- Drop rows with negative `quantity`
- Parse `order_date` / `ship_date` to datetime
- Normalise email addresses (remove whitespace, lowercase)
- Title-case `customer_name`
- Recalculate `total_amount` where null
- Deduplicate by `order_id`

### Customers
- Lowercase `account_status`
- Normalise emails
- Deduplicate by `email`, keeping most-recent record

### Inventory
- Recalculate `inventory_value = stock_on_hand × unit_price`
- Recalculate `below_reorder` flag
- Add `stock_out` boolean

### Financials
- Recalculate `gross_profit`, `gross_margin_pct`, `ebitda`, `ebitda_margin_pct`
- Sort by period and deduplicate

---

## Project Structure

```
erp_pipeline/
├── pipeline.py           # Orchestrator + scheduler + CLI
├── erp_mock_server.py    # Mock ERP JSON-RPC server
├── extractor.py          # Data extraction layer
├── cleaner.py            # Pandas cleaning & quality reporting
├── sheets_uploader.py    # Google Sheets push
├── logger_config.py      # Logging setup
├── requirements.txt
├── data/                 # Local CSV snapshots
└── logs/                 # Rotating log files
```
