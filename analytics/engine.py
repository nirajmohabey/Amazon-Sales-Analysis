"""Analytics engine: interpretable structured outputs for product and GTM."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from configs.settings import paths as pathmap


def _json_safe(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {str(k): _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_json_safe(v) for v in obj]
    if isinstance(obj, float):
        if np.isnan(obj) or np.isinf(obj):
            return None
        return float(obj)
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.floating,)):
        return float(obj) if not (np.isnan(obj) or np.isinf(obj)) else None
    return obj


def run_analytics(processed_parquet: Path | None = None) -> dict[str, Any]:
    p = pathmap()
    pq = processed_parquet or p["processed_parquet"]
    df = pd.read_parquet(pq)
    out_dir = p["outputs_analytics"]
    out_dir.mkdir(parents=True, exist_ok=True)

    # --- Trend: monthly revenue time series + simple slope (orders sorted by month-year)
    df_ts = df.sort_values(["order_year", "order_month"])
    monthly_ts = (
        df_ts.assign(ym=df_ts["order_year"] * 100 + df_ts["order_month"])
        .groupby("ym", as_index=False)
        .agg(
            year=("order_year", "first"),
            month=("order_month", "first"),
            revenue=("Total Revenue", "sum"),
            profit=("Total Profit", "sum"),
            orders=("Order ID", "count"),
        )
        .sort_values("ym")
    )
    # Calendar-ordinal x-axis: slope = change in total revenue per elapsed calendar month (not bucket index).
    if len(monthly_ts) > 1:
        y0 = int(monthly_ts.iloc[0]["year"])
        m0 = int(monthly_ts.iloc[0]["month"])
        base = y0 * 12 + m0
        monthly_ts = monthly_ts.copy()
        monthly_ts["months_since_start"] = (
            monthly_ts["year"].astype(int) * 12 + monthly_ts["month"].astype(int) - base
        )
        x = monthly_ts["months_since_start"].values.astype(float)
    else:
        monthly_ts = monthly_ts.copy()
        monthly_ts["months_since_start"] = 0
        x = np.array([0.0])
    rev = monthly_ts["revenue"].values.astype(float)
    slope = float(np.polyfit(x, rev, 1)[0]) if len(x) > 1 else 0.0
    mean_rev = float(np.mean(rev)) if len(rev) else 0.0
    slope_pct_per_month = (slope / mean_rev * 100) if mean_rev else 0.0

    trends = {
        "monthly_series": monthly_ts.to_dict(orient="records"),
        "linear_trend": {
            "revenue_slope_per_elapsed_calendar_month": slope,
            "methodology": (
                "OLS on (months_since_start, monthly_revenue) where months_since_start advances by true "
                "calendar month gaps; sparse months are omitted from points (not zero-filled)."
            ),
            "interpretation": (
                "upward_revenue_trend_over_calendar_time"
                if slope > 0
                else "flat_or_downward_revenue_trend_over_calendar_time"
            ),
            "approx_pct_of_mean_monthly_revenue_per_calendar_month": round(slope_pct_per_month, 4),
        },
    }

    # --- Segment comparison: channel vs region interaction (lightweight)
    seg = (
        df.groupby(["Sales Channel", "Region"], as_index=False)
        .agg(revenue=("Total Revenue", "sum"), profit=("Total Profit", "sum"), orders=("Order ID", "count"))
        .sort_values("revenue", ascending=False)
    )
    seg["margin_pct"] = (seg["profit"] / seg["revenue"].replace(0, np.nan) * 100).fillna(0.0)
    best = seg.iloc[0].to_dict() if len(seg) else {}
    worst = seg.iloc[-1].to_dict() if len(seg) else {}

    segment_analysis = {
        "channel_region_matrix": seg.to_dict(orient="records"),
        "highest_revenue_segment": best,
        "lowest_revenue_segment": worst,
    }

    # --- Top / bottom performers
    by_item = (
        df.groupby("Item Type", as_index=False)
        .agg(revenue=("Total Revenue", "sum"), profit=("Total Profit", "sum"), orders=("Order ID", "count"))
        .sort_values("profit", ascending=False)
    )
    by_item["margin_pct"] = (by_item["profit"] / by_item["revenue"].replace(0, np.nan) * 100).fillna(0.0)
    top_items = by_item.head(5).to_dict(orient="records")
    bottom_items = by_item.tail(5).sort_values("profit").to_dict(orient="records")

    by_country = (
        df.groupby("Country", as_index=False)
        .agg(revenue=("Total Revenue", "sum"), profit=("Total Profit", "sum"))
        .sort_values("profit", ascending=False)
    )
    top_countries = by_country.head(5).to_dict(orient="records")
    bottom_countries = by_country.tail(5).sort_values("profit").to_dict(orient="records")

    performers = {
        "top_item_types_by_profit": top_items,
        "bottom_item_types_by_profit": bottom_items,
        "top_countries_by_profit": top_countries,
        "bottom_countries_by_profit": bottom_countries,
    }

    # --- Seasonality: index by calendar month (already in metrics; reinforce rank)
    msea = (
        df.groupby("order_month", as_index=False)
        .agg(revenue=("Total Revenue", "sum"))
        .sort_values("order_month")
    )
    avg = msea["revenue"].mean()
    msea["index_vs_avg"] = (msea["revenue"] / avg * 100) if avg else 100.0
    msea = msea.sort_values("index_vs_avg", ascending=False)
    seasonality = {
        "methodology": (
            "Revenue totals by calendar month; index = month_total / mean(month_totals for months with orders). "
            "Does not impute zero for months with no rows (see metrics.data_quality for coverage)."
        ),
        "month_rank_by_revenue_index": msea.to_dict(orient="records"),
        "peak_month": int(msea.iloc[0]["order_month"]) if len(msea) else None,
        "trough_month": int(msea.iloc[-1]["order_month"]) if len(msea) else None,
    }

    # --- Concentration (Pareto-style)
    country_share = (
        df.groupby("Country")["Total Revenue"].sum().sort_values(ascending=False)
    )
    total_rev = float(country_share.sum())
    cum_share = country_share.cumsum() / total_rev if total_rev else country_share * 0
    vals = cum_share.values
    n80 = int(next((i + 1 for i, v in enumerate(vals) if v >= 0.8), len(vals)))
    concentration = {
        "revenue_top1_country_share_pct": float(country_share.iloc[0] / country_share.sum() * 100)
        if len(country_share)
        else 0.0,
        "countries_for_80pct_revenue": min(n80, len(country_share)),
        "interpretation": "revenue_concentrated_in_few_countries" if n80 <= max(3, len(country_share) // 4) else "revenue_more_dispersed",
    }

    full = {
        "trends": trends,
        "segment_analysis": segment_analysis,
        "performers": performers,
        "seasonality": seasonality,
        "concentration": concentration,
    }

    with open(out_dir / "insights.json", "w", encoding="utf-8") as f:
        json.dump(_json_safe(full), f, indent=2)

    for key, chunk in [
        ("trends.json", {"trends": trends}),
        ("segments.json", segment_analysis),
        ("performers.json", performers),
        ("seasonality.json", seasonality),
    ]:
        with open(out_dir / key, "w", encoding="utf-8") as f:
            json.dump(_json_safe(chunk), f, indent=2)

    return full


if __name__ == "__main__":
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    run_analytics()
