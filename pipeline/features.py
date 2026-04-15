"""Feature engineering for analytics and BI layers."""

from __future__ import annotations

import numpy as np
import pandas as pd


def engineer(df: pd.DataFrame) -> pd.DataFrame:
    out = df.copy()
    out["order_year"] = out["Order Date"].dt.year.astype("Int64")
    out["order_month"] = out["Order Date"].dt.month.astype("Int64")
    out["order_quarter"] = out["Order Date"].dt.quarter.astype("Int64")
    out["order_dow"] = out["Order Date"].dt.dayofweek.astype("Int64")
    out["days_to_ship"] = (out["Ship Date"] - out["Order Date"]).dt.days.astype("Int64")

    rev = out["Total Revenue"].replace(0, np.nan)
    out["profit_margin_pct"] = (out["Total Profit"] / rev * 100).round(4)
    cost = out["Unit Cost"].replace(0, np.nan)
    out["unit_contribution"] = out["Unit Price"] - out["Unit Cost"]
    out["markup_pct"] = ((out["Unit Price"] - cost) / cost * 100).round(4)
    out["revenue_per_unit_sold"] = (out["Total Revenue"] / out["Units Sold"].replace(0, np.nan)).round(4)

    out["channel_online"] = (out["Sales Channel"].str.lower() == "online").astype(int)
    out["priority_high"] = out["Order Priority"].isin(["H", "C"]).astype(int)

    def _season(m: int) -> str:
        if m in (12, 1, 2):
            return "winter"
        if m in (3, 4, 5):
            return "spring"
        if m in (6, 7, 8):
            return "summer"
        return "fall"

    out["season"] = out["order_month"].astype(int).map(_season)

    return out


def align_for_tableau(df: pd.DataFrame) -> pd.DataFrame:
    """Widen processed table: keep original BI column names + engineered fields."""
    return df.rename(
        columns={
            "order_year": "Order Year",
            "order_month": "Order Month",
            "order_quarter": "Order Quarter",
            "order_dow": "Order DOW",
            "days_to_ship": "Days To Ship",
            "profit_margin_pct": "Profit Margin Pct",
            "unit_contribution": "Unit Contribution",
            "markup_pct": "Markup Pct",
            "revenue_per_unit_sold": "Revenue Per Unit",
            "channel_online": "Is Online Channel",
            "priority_high": "Is High Priority",
            "season": "Season Bucket",
        }
    )
