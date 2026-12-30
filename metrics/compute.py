"""Compute KPIs from processed parquet; write structured JSON."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd

from configs.settings import paths as pathmap
from metrics import definitions as D


def _json_safe(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_json_safe(v) for v in obj]
    if isinstance(obj, bool):
        return obj
    if isinstance(obj, (float, int)):
        if isinstance(obj, float) and (pd.isna(obj) or obj != obj):
            return None
        return float(obj) if isinstance(obj, float) else int(obj)
    if obj is None or (isinstance(obj, float) and pd.isna(obj)):
        return None
    if hasattr(obj, "item"):
        try:
            return obj.item()
        except Exception:
            pass
    return obj


def yearly_changes(df: pd.DataFrame) -> pd.DataFrame:
    """Year totals, plus change against the year before over the days both years cover.

    The file starts and ends mid-year, so whole-year totals of the first and last year
    are not comparable with a full year. Coverage is the first to the last order date in
    the file. A year with no adjacent earlier year has no change.
    """
    first, last = df["Order Date"].min(), df["Order Date"].max()
    day = df["Order Date"].dt.month * 100 + df["Order Date"].dt.day
    years = sorted(int(y) for y in df["order_year"].unique())

    def covered(year: int) -> tuple[int, int]:
        start = first.month * 100 + first.day if year == first.year else 101
        end = last.month * 100 + last.day if year == last.year else 1231
        return start, end

    def month_day(value: int) -> str:
        return f"{value // 100:02d}-{value % 100:02d}"

    def pct(now: float, before: float) -> float:
        return (now - before) / abs(before) * 100 if before else float("nan")

    rows = []
    for year in years:
        in_year = df["order_year"] == year
        start, end = covered(year)
        row: dict[str, Any] = {
            "order_year": year,
            "revenue": float(df.loc[in_year, "Total Revenue"].sum()),
            "profit": float(df.loc[in_year, "Total Profit"].sum()),
            "orders": int(in_year.sum()),
            "covered_from": month_day(start),
            "covered_to": month_day(end),
            "full_year": (start, end) == (101, 1231),
        }
        if year - 1 in years:
            before_start, before_end = covered(year - 1)
            start, end = max(start, before_start), min(end, before_end)
            window = day.between(start, end)
            now, before = df[in_year & window], df[(df["order_year"] == year - 1) & window]
            row |= {
                "compared_from": month_day(start),
                "compared_to": month_day(end),
                "compared_orders": len(now),
                "prior_orders": len(before),
                "compared_revenue": float(now["Total Revenue"].sum()),
                "prior_revenue": float(before["Total Revenue"].sum()),
                "compared_profit": float(now["Total Profit"].sum()),
                "prior_profit": float(before["Total Profit"].sum()),
            }
            if start <= end:
                row["revenue_yoy_pct"] = pct(row["compared_revenue"], row["prior_revenue"])
                row["profit_yoy_pct"] = pct(row["compared_profit"], row["prior_profit"])
        rows.append(row)
    return pd.DataFrame(rows).reindex(columns=YEARLY_COLUMNS)


YEARLY_COLUMNS = [
    "order_year", "revenue", "profit", "orders", "covered_from", "covered_to", "full_year",
    "compared_from", "compared_to", "compared_orders", "prior_orders",
    "compared_revenue", "prior_revenue", "compared_profit", "prior_profit",
    "revenue_yoy_pct", "profit_yoy_pct",
]


def margin_against_mix(df: pd.DataFrame, group: str) -> pd.Series:
    """Margin of each group minus the margin its own product mix would earn at average item margins.

    A region that sells more low-margin products has a low margin even when every product earns the
    same there as elsewhere. This figure removes that mix effect, so a gap points to pricing or cost.
    """
    item = df.groupby("Item Type")[["Total Revenue", "Total Profit"]].sum()
    item_margin = item["Total Profit"] / item["Total Revenue"].where(item["Total Revenue"] != 0)
    expected = df["Total Revenue"] * df["Item Type"].map(item_margin)
    difference = (df["Total Profit"] - expected).groupby(df[group]).sum()
    revenue = df.groupby(group)["Total Revenue"].sum()
    # Rounding removes floating-point noise around zero.
    return (difference / revenue.where(revenue != 0) * 100).fillna(0.0).round(6) + 0.0


def compute_all(processed_parquet: Path, out_dir: Path) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    df = pd.read_parquet(processed_parquet)

    kpis: dict[str, Any] = {
        D.REVENUE_TOTAL: float(df["Total Revenue"].sum()),
        D.PROFIT_TOTAL: float(df["Total Profit"].sum()),
        D.ORDER_COUNT: int(len(df)),
        D.UNITS_TOTAL: int(df["Units Sold"].sum()),
        D.AVG_ORDER_VALUE: float(df["Total Revenue"].mean()),
        D.AVG_PROFIT_MARGIN_PCT: float(
            (df["Total Profit"].sum() / df["Total Revenue"].sum() * 100)
            if df["Total Revenue"].sum()
            else 0.0
        ),
        D.AVG_DAYS_TO_SHIP: float(df["days_to_ship"].mean()),
    }

    yearly = yearly_changes(df)
    yearly = yearly.astype(object).where(yearly.notna(), None)
    year_records = yearly.to_dict(orient="records")
    for record in year_records:
        for count in ("compared_orders", "prior_orders"):
            record[count] = None if record[count] is None else int(record[count])
    yoy_records = [r for r in year_records if r["revenue_yoy_pct"] is not None]

    def _margin_by(df_in: pd.DataFrame, col: str, with_orders: bool = False) -> pd.DataFrame:
        g = df_in.groupby(col, as_index=False)
        agg = g.agg(revenue=("Total Revenue", "sum"), profit=("Total Profit", "sum"))
        agg["margin_pct"] = (agg["profit"] / agg["revenue"].replace(0, float("nan")) * 100).fillna(0.0)
        if with_orders:
            oc = df_in.groupby(col).size().reset_index(name="orders")
            agg = agg.merge(oc, on=col)
        return agg

    margin_channel = _margin_by(df, "Sales Channel")
    margin_region = _margin_by(df, "Region")
    margin_item = _margin_by(df, "Item Type", with_orders=True)
    for table, column in ((margin_channel, "Sales Channel"), (margin_region, "Region")):
        table["margin_vs_mix_pp"] = table[column].map(margin_against_mix(df, column))

    top_countries = (
        df.groupby("Country", as_index=False)
        .agg(profit=("Total Profit", "sum"), revenue=("Total Revenue", "sum"))
        .sort_values("profit", ascending=False)
        .head(10)
    )

    monthly = (
        df.groupby("order_month", as_index=False)
        .agg(
            monthly_revenue=("Total Revenue", "sum"),
            monthly_orders=("Order ID", "count"),
        )
        .sort_values("order_month")
    )
    mean_rev = monthly["monthly_revenue"].mean()
    monthly["seasonality_index"] = (
        (monthly["monthly_revenue"] / mean_rev * 100) if mean_rev else 100.0
    )

    per_month_counts = df.groupby("order_month").size()
    data_quality = {
        "processed_row_count": len(df),
        "distinct_order_ids": int(df["Order ID"].nunique()),
        "first_order_date": df["Order Date"].min().date().isoformat(),
        "last_order_date": df["Order Date"].max().date().isoformat(),
        "calendar_months_with_orders": int(df["order_month"].nunique()),
        "min_orders_per_calendar_month": int(per_month_counts.min()) if len(per_month_counts) else 0,
        "max_orders_per_calendar_month": int(per_month_counts.max()) if len(per_month_counts) else 0,
    }

    metric_definitions = {
        "revenue_total": "Sum of Total Revenue (order lines).",
        "profit_total": "Sum of Total Profit (order lines).",
        "order_count": "Number of order rows after pipeline validation.",
        "avg_order_value": "Mean Total Revenue per order line (same grain as order_count).",
        "avg_profit_margin_pct": "Blended margin: sum(profit) / sum(revenue) * 100.",
        "margin_vs_mix_pp": (
            "Margin minus the margin the same product mix would earn at average item margins, in "
            "percentage points. Zero means the group differs only in what it sells."
        ),
        "avg_days_to_ship": "Mean ship lag in days (Ship Date - Order Date).",
        "revenue_yoy_pct": (
            "Change from the adjacent earlier year over the calendar days both years cover "
            "(compared_from to compared_to). The file's first and last order dates bound coverage."
        ),
        "seasonality_index": "Monthly revenue / mean(monthly revenue) * 100 over months that have at least one order.",
    }

    payload = {
        "kpis": _json_safe(kpis),
        "revenue_profit_by_year": _json_safe(year_records),
        "yoy_changes": _json_safe(yoy_records),
        "margin_by_channel": margin_channel.to_dict(orient="records"),
        "margin_by_region": margin_region.to_dict(orient="records"),
        "margin_by_item_type": margin_item.to_dict(orient="records"),
        "top_countries_by_profit": top_countries.to_dict(orient="records"),
        "monthly_seasonality": monthly.to_dict(orient="records"),
        "data_quality": data_quality,
        "metric_definitions": metric_definitions,
    }

    for name, chunk in [
        ("kpis.json", {"kpis": payload["kpis"], "yoy_changes": payload["yoy_changes"]}),
        ("margins.json", {
            "margin_by_channel": payload["margin_by_channel"],
            "margin_by_region": payload["margin_by_region"],
            "margin_by_item_type": payload["margin_by_item_type"],
        }),
        ("geography.json", {"top_countries_by_profit": payload["top_countries_by_profit"]}),
        ("time_series.json", {
            "revenue_profit_by_year": payload["revenue_profit_by_year"],
            "monthly_seasonality": payload["monthly_seasonality"],
        }),
        ("all_metrics.json", payload),
    ]:
        with open(out_dir / name, "w", encoding="utf-8") as f:
            json.dump(_json_safe(chunk), f, indent=2)

    return payload


def run_metrics() -> dict[str, Any]:
    p = pathmap()
    return compute_all(p["processed_parquet"], p["outputs_metrics"])
