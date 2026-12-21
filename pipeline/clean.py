"""Validate and clean order-level sales data."""

from __future__ import annotations

import numpy as np
import pandas as pd

from configs.settings import Settings


def load_raw(path) -> pd.DataFrame:
    df = pd.read_csv(path)
    df.columns = [c.strip() for c in df.columns]
    return df


def parse_dates(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    for col in ("Order Date", "Ship Date"):
        out[col] = pd.to_datetime(out[col], errors="coerce")
    return out


def trim_categoricals(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    for col in out.select_dtypes(include=["object"]).columns:
        out[col] = out[col].astype(str).str.strip()
    return out


def validate_business_rules(df: pd.DataFrame, settings: Settings) -> tuple[pd.DataFrame, dict]:
    """Return cleaned frame and a validation report."""
    report: dict = {"rows_in": len(df), "issues": []}
    out = df.copy()

    dup_ids = out["Order ID"].duplicated()
    if dup_ids.any():
        report["issues"].append(
            {"type": "duplicate_order_id", "count": int(dup_ids.sum())}
        )
        out = out.drop_duplicates(subset=["Order ID"], keep="first")

    bad_dates = out["Order Date"].isna() | out["Ship Date"].isna()
    if bad_dates.any():
        report["issues"].append({"type": "invalid_dates_dropped", "count": int(bad_dates.sum())})
        out = out.loc[~bad_dates].copy()

    # Sales exclude returns. Losses are valid when revenue is below cost.
    fields = ["Units Sold", "Unit Price", "Unit Cost", "Total Revenue", "Total Cost", "Total Profit"]
    if not out.columns.is_unique or not set(fields).issubset(out.columns):
        raise ValueError("Expected unique sales columns including units, prices, costs and profit")
    values = out[fields].apply(pd.to_numeric, errors="coerce").astype(float)
    valid = (np.isfinite(values).all(axis=1) & values[fields[:-1]].ge(0).all(axis=1)
             & values["Units Sold"].mod(1).eq(0))
    if not valid.all():
        report["issues"].append({"type": "invalid_sales_values", "count": int((~valid).sum())})
    out = out.loc[valid].copy()
    out[fields] = values.loc[valid]

    def agrees(actual, implied, tolerance):
        scale = np.maximum(1.0, np.maximum(actual.abs(), implied.abs()))
        return np.isfinite(implied) & ((actual - implied).abs() <= 0.01 + tolerance * scale)

    implied_revenue = out["Units Sold"] * out["Unit Price"]
    rev_ok = agrees(out["Total Revenue"], implied_revenue, settings.revenue_units_tolerance)
    if not rev_ok.all():
        n = int((~rev_ok).sum())
        report["issues"].append({"type": "revenue_units_mismatch", "count": n})
        out = out.loc[rev_ok].copy()

    cost_ok = agrees(out["Total Cost"], out["Units Sold"] * out["Unit Cost"], settings.revenue_units_tolerance)
    if not cost_ok.all():
        report["issues"].append({"type": "cost_units_mismatch", "count": int((~cost_ok).sum())})
        out = out.loc[cost_ok].copy()

    implied_profit = out["Total Revenue"] - out["Total Cost"]
    profit_ok = agrees(out["Total Profit"], implied_profit, settings.margin_tolerance)
    if not profit_ok.all():
        n = int((~profit_ok).sum())
        report["issues"].append({"type": "profit_identity_mismatch", "count": n})
        out = out.loc[profit_ok].copy()

    ship_ok = out["Ship Date"] >= out["Order Date"]
    if not ship_ok.all():
        n = int((~ship_ok).sum())
        report["issues"].append({"type": "ship_before_order_dropped", "count": n})
        out = out.loc[ship_ok].copy()

    report["rows_out"] = len(out)
    return out, report


def clean(raw_path, settings: Settings | None = None) -> tuple[pd.DataFrame, dict]:
    settings = settings or Settings()
    df = load_raw(raw_path)
    df = trim_categoricals(df)
    df = parse_dates(df)
    df, report = validate_business_rules(df, settings)
    return df, report
