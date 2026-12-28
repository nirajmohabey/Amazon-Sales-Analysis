# Tableau dashboard

## Data source

`Amazon_Sales_Dashboard.twb` uses a **live text file** connection:

- **Directory (relative to this workbook):** `../data/processed`
- **File:** `Amazon Sales data.csv`

That CSV is produced by `python run_platform.py` from the repository root. It includes original columns plus engineered fields (margins, calendar features, flags).

The run stops if this CSV and the Parquet file disagree on any order. Orders cover 2010-02-02 to 2017-05-22, so yearly bars for 2010 and 2017 are partial years.

## Extract / Hyper

The workbook contains a **disabled** packaged extract (`extract enabled='false'`). Tableau therefore uses the CSV connection above instead of chasing an old temp Hyper path on another machine.

If you re-enable extracts in Tableau Desktop for performance, **re-point** the extract to this CSV after refresh so paths stay portable.

## Open locally

1. Run `python run_platform.py` once so `data/processed/Amazon Sales data.csv` exists.
2. Open `Amazon_Sales_Dashboard.twb` in Tableau Desktop (2024.1+ matches the workbook build).
3. If prompted, confirm the data source resolves to `data/processed/Amazon Sales data.csv` under the repo.

## New columns from the pipeline

After refresh, additional fields (e.g. `Profit Margin Pct`, `Days To Ship`, `Season Bucket`) may appear in the data pane for new visuals. Existing sheets use the original core measures.

## Publish / portfolio

Publish to Tableau Server or Public and replace the connection with your hosted data source as needed. Keep this repository as the reproducible metric and decision layer.

## Static preview (no Tableau)

```bash
python scripts/generate_dashboard_preview.py
```

Writes `images/dashboard_screenshot.png`.
