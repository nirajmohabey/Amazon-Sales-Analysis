"""Central configuration — no hardcoded machine paths."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    raw_csv_name: str = "amazon_sales.csv"
    processed_stem: str = "sales_analytics_ready"
    tableau_csv_name: str = "Amazon Sales data.csv"
    margin_tolerance: float = 0.02
    revenue_units_tolerance: float = 0.05


def project_root() -> Path:
    """Repository root (parent of configs/)."""
    return Path(__file__).resolve().parent.parent


def paths(settings: Settings | None = None) -> dict[str, Path]:
    s = settings or Settings()
    root = project_root()
    return {
        "root": root,
        "raw_csv": root / "data" / "raw" / s.raw_csv_name,
        "processed_parquet": root / "data" / "processed" / f"{s.processed_stem}.parquet",
        "processed_csv": root / "data" / "processed" / f"{s.processed_stem}.csv",
        "tableau_csv": root / "data" / "processed" / s.tableau_csv_name,
        "outputs_metrics": root / "outputs" / "metrics",
        "outputs_analytics": root / "outputs" / "analytics",
        "outputs_decisions": root / "outputs" / "decisions",
        "images": root / "images",
    }
