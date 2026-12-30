"""Render a static KPI preview image from processed data (no Tableau required)."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import matplotlib.pyplot as plt
import pandas as pd


def main() -> None:
    from configs.settings import paths as pathmap

    p = pathmap()
    pq = p["processed_parquet"]
    if not pq.is_file():
        raise SystemExit(f"Run python run_platform.py first. Missing {pq}")

    df = pd.read_parquet(pq)
    p["images"].mkdir(parents=True, exist_ok=True)

    fig, axes = plt.subplots(2, 2, figsize=(12, 9))
    fig.suptitle("Sales analytics preview (from processed layer)", fontsize=14, fontweight="bold")

    yearly = df.groupby("order_year")["Total Revenue"].sum()
    # The data can stop mid-year. Without a label, the last bar reads as a full year.
    last = pd.to_datetime(df["Order Date"]).max()
    if last.month < 12:
        yearly = yearly.rename({last.year: f"{last.year}\n(to {last:%b})"})
    yearly.plot(kind="bar", ax=axes[0, 0], color="#2ecc71", edgecolor="black")
    axes[0, 0].set_title("Revenue by year")
    axes[0, 0].set_xlabel("Year")

    monthly = df.groupby("order_month")["Total Revenue"].sum()
    monthly.plot(kind="line", ax=axes[0, 1], marker="o", color="#3498db")
    axes[0, 1].set_title("Revenue by calendar month")
    axes[0, 1].set_xlabel("Month")

    ch = df.groupby("Sales Channel")["Total Profit"].sum()
    ch.plot(kind="barh", ax=axes[1, 0], color="#9b59b6")
    axes[1, 0].set_title("Profit by channel")

    top_c = df.groupby("Country")["Total Profit"].sum().nlargest(8)
    top_c.plot(kind="barh", ax=axes[1, 1], color="#e67e22")
    axes[1, 1].set_title("Top countries by profit")

    plt.tight_layout()
    out = p["images"] / "dashboard_screenshot.png"
    fig.savefig(out, dpi=150, bbox_inches="tight")
    plt.close()
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
