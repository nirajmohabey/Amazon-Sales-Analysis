#!/usr/bin/env python3
"""
End-to-end analytics platform: pipeline -> metrics -> analytics -> decisions.

Run from repository root:
    python run_platform.py
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main() -> None:
    from analytics.engine import run_analytics
    from decision_engine.rules import run_decision_engine
    from metrics.compute import run_metrics
    from observability.manifest import write_run_manifest
    from pipeline.run import run_pipeline
    from validate.consistency import assert_consistency

    print("1/5 Pipeline (clean + features -> processed)...")
    pl = run_pipeline()
    print(f"    rows: {pl['rows_processed']}")

    print("2/5 Metrics layer...")
    run_metrics()

    print("3/5 Consistency checks (Parquet vs metrics JSON)...")
    assert_consistency()

    print("4/5 Analytics engine...")
    run_analytics()

    print("5/5 Decision engine...")
    d = run_decision_engine()
    print(f"    {len(d)} decision rules fired")

    write_run_manifest(decision_count=len(d), pipeline_rows=pl["rows_processed"])
    print("Complete. See outputs/, outputs/run_manifest.json, and data/processed/.")


if __name__ == "__main__":
    main()
