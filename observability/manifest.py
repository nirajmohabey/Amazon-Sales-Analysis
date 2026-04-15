"""Run manifest for reproducibility and quick health checks."""

from __future__ import annotations

import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from configs.settings import paths as pathmap


def write_run_manifest(*, decision_count: int, pipeline_rows: int) -> dict[str, Any]:
    p = pathmap()
    root = p["root"]
    git_sha: str | None = None
    try:
        r = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=root,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if r.returncode == 0:
            git_sha = r.stdout.strip()
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass

    def _rp(path: Path) -> str:
        return path.relative_to(root).as_posix()

    manifest: dict[str, Any] = {
        "run_timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "git_short_sha": git_sha,
        "pipeline_rows_out": pipeline_rows,
        "decision_rules_fired": decision_count,
        "artifacts": {
            "processed_parquet": _rp(p["processed_parquet"]),
            "metrics_dir": _rp(p["outputs_metrics"]),
            "analytics_dir": _rp(p["outputs_analytics"]),
            "decisions_file": _rp(p["outputs_decisions"] / "decisions.json"),
        },
        "consistency": "validated_after_metrics",
    }

    out = p["root"] / "outputs" / "run_manifest.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
    return manifest
