"""Smoke test: full stack runs without error."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def test_end_to_end_platform():
    from analytics.engine import run_analytics
    from configs.settings import paths as pathmap
    from decision_engine.rules import run_decision_engine
    from metrics.compute import run_metrics
    from pipeline.run import run_pipeline

    pl = run_pipeline()
    assert pl["rows_processed"] >= 1
    assert Path(pl["processed_parquet"]).is_file()

    from observability.manifest import write_run_manifest

    run_metrics()
    p = pathmap()
    with open(p["outputs_metrics"] / "all_metrics.json", encoding="utf-8") as f:
        m = json.load(f)
    assert m["kpis"]["revenue_total"] > 0
    assert "data_quality" in m
    assert m["monthly_seasonality"] and "monthly_orders" in m["monthly_seasonality"][0]

    from validate.consistency import assert_consistency

    assert_consistency()

    run_analytics()
    with open(p["outputs_analytics"] / "insights.json", encoding="utf-8") as f:
        a = json.load(f)
    assert "trends" in a

    decisions = run_decision_engine()
    assert isinstance(decisions, list)
    assert len(decisions) >= 1

    write_run_manifest(decision_count=len(decisions), pipeline_rows=pl["rows_processed"])
    mf = p["root"] / "outputs" / "run_manifest.json"
    assert mf.is_file()
