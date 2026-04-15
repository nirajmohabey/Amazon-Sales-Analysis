"""Run cleaning + feature engineering and write processed datasets."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from configs.settings import Settings, paths as pathmap
from pipeline.clean import clean
from pipeline.features import align_for_tableau, engineer


def run_pipeline(settings: Settings | None = None) -> dict:
    settings = settings or Settings()
    p = pathmap(settings)
    p["outputs_metrics"].mkdir(parents=True, exist_ok=True)
    (p["root"] / "data" / "processed").mkdir(parents=True, exist_ok=True)

    raw_path = p["raw_csv"]
    if not raw_path.is_file():
        raise FileNotFoundError(f"Missing raw file: {raw_path}")

    df_clean, validation = clean(raw_path, settings)
    df_feat = engineer(df_clean)

    df_feat.to_parquet(p["processed_parquet"], index=False)
    df_feat.to_csv(p["processed_csv"], index=False)

    df_bi = align_for_tableau(df_feat)
    df_bi.to_csv(p["tableau_csv"], index=False)

    report_path = p["root"] / "outputs" / "metrics" / "pipeline_validation.json"
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(validation, f, indent=2)

    return {
        "rows_processed": len(df_feat),
        "processed_parquet": str(p["processed_parquet"]),
        "processed_csv": str(p["processed_csv"]),
        "tableau_csv": str(p["tableau_csv"]),
        "validation": validation,
    }


if __name__ == "__main__":
    out = run_pipeline()
    print(json.dumps({k: v for k, v in out.items() if k != "validation"}, indent=2))
    print("validation:", json.dumps(out["validation"], indent=2))
