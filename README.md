# Amazon sales analysis

The Python analysis and Tableau dashboard use the same sales-order data. The pipeline checks that their totals agree and flags the products and regions behind changes in sales.

```bash
pip install -r requirements.txt && python run_platform.py
```

---

## Problem

Stakeholders cannot act on ad-hoc spreadsheets or disconnected notebooks. They need **agreed definitions** for revenue and margin, **repeatable** outputs on every run, and a clear line from **data → insight → recommended action**—without hidden manual steps.

---

## Solution

A **decision-support analytics platform** with six cooperating layers:

| Layer | Role |
|--------|------|
| **Data Processing Pipeline** | Validate business rules, engineer features, publish Parquet and BI-ready CSV |
| **Metrics Layer** | Compute and persist KPIs, margins, time series, and seasonality (JSON) |
| **Analytics Engine** | Derive trends, segment views, performers, and concentration signals (JSON) |
| **Decision Intelligence Layer** | Apply guarded rules; each output ties to metrics, states assumptions, and uses conservative impact math |
| **Quality & observability** | Parquet↔JSON consistency checks, validation report, run manifest |
| **Experience layer** | Tableau workbook + optional static chart preview |

Implementation folders (`pipeline/`, `metrics/`, `analytics/`, `decision_engine/`, etc.) mirror these layers for engineers; the names above are how the **system** should be discussed with mixed audiences.

---

## Architecture

```mermaid
flowchart TB
    subgraph ingest [Raw Data]
        R[data/raw/amazon_sales.csv]
    end

    subgraph pipe [Data Processing Pipeline]
        P[clean + validate]
        F[feature engineering]
    end

    subgraph out_proc [Processed dataset]
        PQ[(Parquet)]
        CSV[BI CSV for Tableau]
    end

    subgraph met [Metrics Layer]
        M[outputs/metrics/*.json]
    end

    subgraph ana [Analytics Engine]
        A[outputs/analytics/*.json]
    end

    subgraph dec [Decision Intelligence Layer]
        D[outputs/decisions/decisions.json]
    end

    subgraph ship [Delivery & observability]
        MAN[outputs/run_manifest.json]
        TB[Tableau .twb]
        IMG[images/*.png]
    end

    R --> P --> F --> PQ
    F --> CSV
    PQ --> M
    M --> A
    M --> D
    A --> D
    M --> MAN
    D --> MAN
    CSV --> TB
    PQ -. preview .-> IMG
```

**End-to-end flow:** Raw orders → **Data Processing Pipeline** → **Metrics Layer** → **Analytics Engine** → **Decision Intelligence Layer** → recommendations and dashboards, with quality checks on the path.

---

## What this is (and is not)

This repository is **not** an exploratory data analysis (EDA) project or a tutorial notebook. It is a **small but production-shaped decision-support platform**: metrics are **materialized**, analytics is **separated** from presentation, and recommendations are **rule-governed** and **auditable**. EDA can still happen in the optional notebook; the **product** of the repo is the repeatable platform run.

---

## Data flow (technical)

1. **`pipeline/clean.py`** — types, dates, duplicate `Order ID`, revenue ≈ units × price, profit ≈ revenue − cost, ship ≥ order.  
2. **`pipeline/features.py`** — calendar features, margin %, channel flags, season bucket.  
3. **Artifacts** — `data/processed/sales_analytics_ready.parquet`, CSV copies, and **`Amazon Sales data.csv`** for BI.  
4. **`metrics/compute.py`** — single read of Parquet; all KPIs from that frame.  
5. **`validate/consistency.py`** — checks that JSON KPIs and the Tableau CSV match the Parquet, order by order for the CSV (run fails on drift).  
6. **`analytics/engine.py`** — reads the same Parquet.  
7. **`decision_engine/rules.py`** — reads `all_metrics.json` + `insights.json` only (no alternate ground truth).

---

## Metrics Layer

- **KPIs**: revenue, profit, orders, units, mean revenue per order line, blended margin %, mean days-to-ship.  
- **Time**: revenue/profit by year, YoY %. The orders run from 2010-02-02 to 2017-05-22, so the first and last years are partial. YoY compares only the days both years cover, and only adjacent years. Each record shows the dates and order counts behind it. Check those counts first. The 2017 change of 2,084% compares 8 orders with 2.  
- **Margins**: by channel, region, item type (with order counts on item type).  
- **Geography**: top countries by profit.  
- **Seasonality**: monthly revenue, order count per month, seasonality index (formula documented in `outputs/metrics/all_metrics.json` → `metric_definitions`).  
- **Data quality**: coverage and order-depth signals for interpreting sparse months.

**Outputs:** `outputs/metrics/kpis.json`, `margins.json`, `geography.json`, `time_series.json`, **`all_metrics.json`**, `pipeline_validation.json`.

---

## Analytics Engine

- **Trends**: monthly revenue series; OLS slope vs. **elapsed calendar months** (methodology in JSON).  
- **Segments**: channel × region matrix; highest/lowest revenue cells.  
- **Performers**: top/bottom item types and countries.  
- **Seasonality**: ranked months with explicit methodology.  
- **Concentration**: top-1 country share, countries for ~80% revenue, interpretation flag.

**Outputs:** `outputs/analytics/insights.json` (+ split JSON files).

---

## Decision Intelligence Layer

Rules fire only when **metrics and analytics** satisfy thresholds. Each recommendation includes **supporting_metrics**, **assumptions**, and **estimated_impact** fields that are **scenario-style estimates** (e.g. partial margin capture, realization factors)—not guarantees.

| Rule ID | Trigger (summary) |
|---------|---------------------|
| **CH-001** | Like-for-like channel margin gap (≥ 3 pp); conservative shift and realization factor. |
| **PR-002** | High-revenue item type with margin materially below portfolio median. |
| **GR-003** | Latest year's revenue is down more than 5% against the same days of the year before. |
| **GR-007** | Historical severe YoY downturn (planning / volatility lens). |
| **RG-008** | Like-for-like regional margin spread (≥ 8 pp); capped gap capture with explicit realization discount. |
| **OP-004** | Seasonality signal with at least 30 orders in both the peak and the trough month. The bundled data has 4 to 13 orders per month, so it does not fire. |
| **RK-005** | Revenue concentration flag from analytics. |

**Like for like** means `margin_vs_mix_pp`: a group's margin minus the margin its own product mix would earn at average item margins. In the bundled data every item type has the same margin in every region and channel. Raw regional margins still differ by about 15 points because regions sell different products. Earlier versions read that as a pricing problem and proposed a $75,811 profit gain. CH-001 and RG-008 no longer fire on this data.

**Output:** `outputs/decisions/decisions.json`.

---

## Dashboard & reporting

- **Tableau:** `dashboard/Amazon_Sales_Dashboard.twb` → live CSV at `../data/processed/Amazon Sales data.csv` (path relative to the workbook). Packaged extract is **disabled** so refresh uses the repo file.  
- **Static preview:** `python scripts/generate_dashboard_preview.py` → `images/dashboard_screenshot.png`.

More detail: [`dashboard/README.md`](dashboard/README.md).

---

## Setup

**Python 3.10+**

```bash
git clone <your-repo-url>
cd "Amazon Sales Analysis"
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python run_platform.py
python -m pytest -q
```

**Optional:** `python scripts/generate_dashboard_preview.py`  
**Notebook:** `notebooks/EDA.ipynb` loads processed data via `configs.settings` (portable paths).

---

## Example outputs

**Run manifest** (`outputs/run_manifest.json`) summarizes the last run (rows processed, decisions emitted, artifact paths).

**Decision excerpt** (`outputs/decisions/decisions.json`)—figures **vary with data**; structure is stable. The example below shows the structure:

```json
{
  "rule_id": "GR-007",
  "title": "Stabilize historically volatile revenue years",
  "condition_met": "At least one fiscal year posted revenue YoY of -47.4% (year 2011, same days of both years, 02-02 to 12-31).",
  "priority": "high"
}
```

---

## Why this matters

- **Reliable numbers:** One curated dataset drives metrics, analytics, and BI; automated checks catch **metric drift** between Parquet and published JSON before anyone presents the wrong total.  
- **Defensible decisions:** Recommendations cite **which KPIs** fired the rule and spell out **assumptions**; impact lines are **conservative scenarios**, not slogans.  
- **Repeatable operations:** A single command rebuilds the full stack—critical for audits, handoffs, and interviews where “show me it run” is the bar.  
- **Aligned reporting:** Tableau consumes the **same** processed export as the platform, so leadership and analysts are not arguing over two versions of the truth.

---

## Repository layout

```
configs/           # settings and path resolution
data/raw/          # source CSV
data/processed/    # generated Parquet + CSV (after run)
pipeline/          # Data Processing Pipeline (code)
metrics/           # Metrics Layer (code)
analytics/         # Analytics Engine (code)
decision_engine/   # Decision Intelligence Layer (code)
validate/          # consistency checks
observability/     # run manifest
dashboard/         # Tableau
scripts/           # preview charts
outputs/           # generated JSON
tests/
run_platform.py
requirements.txt
LICENSE
```

---

## License

MIT — see [LICENSE](LICENSE).
