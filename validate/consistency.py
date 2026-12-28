"""Validate metrics and analytics against the processed dataset."""

from __future__ import annotations

from typing import Any

import pandas as pd

from configs.settings import paths as pathmap


COMPARED_IN_TABLEAU = ["Units Sold", "Total Revenue", "Total Cost", "Total Profit"]


def tableau_errors(df: pd.DataFrame, tableau: pd.DataFrame) -> list[str]:
    """Compare the CSV that Tableau reads with the Parquet, order by order."""
    errors: list[str] = []
    if tableau["Order ID"].duplicated().any():
        errors.append("Tableau CSV repeats an Order ID")
    missing = set(df["Order ID"]) - set(tableau["Order ID"])
    extra = set(tableau["Order ID"]) - set(df["Order ID"])
    if missing or extra:
        errors.append(f"Tableau CSV order IDs differ: {len(missing)} missing, {len(extra)} extra")
    if errors:
        return errors
    left = df.set_index("Order ID")
    right = tableau.set_index("Order ID").loc[left.index]
    for column in COMPARED_IN_TABLEAU:
        wrong = int(((left[column].astype(float) - right[column].astype(float)).abs() <= 0.005).eq(False).sum())
        if wrong:
            errors.append(f"Tableau CSV {column} differs on {wrong} orders")
    if (pd.to_datetime(right["Order Date"]) != left["Order Date"]).any():
        errors.append("Tableau CSV Order Date differs")
    return errors


def run_consistency_checks() -> dict[str, Any]:
    """
    Assert KPIs in all_metrics.json match recomputation from Parquet.
    Fails fast with clear errors if artifacts drift.
    """
    p = pathmap()
    df = pd.read_parquet(p["processed_parquet"])
    import json

    with open(p["outputs_metrics"] / "all_metrics.json", encoding="utf-8") as f:
        m = json.load(f)

    k = m["kpis"]
    tol = 0.01

    errors: list[str] = []
    rev = float(df["Total Revenue"].sum())
    prof = float(df["Total Profit"].sum())
    if abs(k["revenue_total"] - rev) > tol:
        errors.append(f"revenue_total mismatch: json={k['revenue_total']} parquet={rev}")
    if abs(k["profit_total"] - prof) > tol:
        errors.append(f"profit_total mismatch: json={k['profit_total']} parquet={prof}")
    if k["order_count"] != len(df):
        errors.append(f"order_count mismatch: json={k['order_count']} rows={len(df)}")

    ch = pd.DataFrame(m["margin_by_channel"])
    for _, row in ch.iterrows():
        ch_name = row["Sales Channel"]
        sub = df[df["Sales Channel"] == ch_name]
        mexp = float(sub["Total Profit"].sum() / sub["Total Revenue"].sum() * 100) if sub["Total Revenue"].sum() else 0.0
        if abs(float(row["margin_pct"]) - mexp) > 0.05:
            errors.append(f"margin_pct channel {ch_name}: json={row['margin_pct']} expected={mexp}")

    if p["tableau_csv"].is_file():
        errors.extend(tableau_errors(df, pd.read_csv(p["tableau_csv"])))
    else:
        errors.append(f"Tableau CSV is missing: {p['tableau_csv'].name}")

    return {
        "status": "ok" if not errors else "failed",
        "errors": errors,
        "checks_run": ["kpis_vs_parquet", "margin_by_channel_vs_parquet", "tableau_csv_vs_parquet"],
    }


def assert_consistency() -> None:
    r = run_consistency_checks()
    if r["status"] != "ok":
        raise AssertionError("; ".join(r["errors"]))
