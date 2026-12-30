"""Channel and region rules must not mistake a different product mix for a margin problem."""
import json

import pandas as pd
import pytest

from decision_engine import rules
from metrics.compute import margin_against_mix


def sales(*rows):
    frame = pd.DataFrame(rows, columns=["Region", "Item Type", "Total Revenue", "margin"])
    frame["Total Profit"] = frame["Total Revenue"] * frame.pop("margin")
    return frame


def test_different_mix_with_equal_item_margins_is_not_a_gap():
    df = sales(("North", "Clothes", 900, 0.6), ("North", "Meat", 100, 0.1),
               ("South", "Clothes", 100, 0.6), ("South", "Meat", 900, 0.1))
    raw = df.groupby("Region")[["Total Profit", "Total Revenue"]].sum()
    assert (raw["Total Profit"] / raw["Total Revenue"]).tolist() == pytest.approx([0.55, 0.15])
    assert margin_against_mix(df, "Region").tolist() == [0, 0]


def test_a_real_gap_inside_one_product_is_kept():
    df = sales(("North", "Clothes", 500, 0.6), ("South", "Clothes", 500, 0.4))
    assert margin_against_mix(df, "Region").to_dict() == pytest.approx({"North": 10, "South": -10})


def decide(monkeypatch, region_gap, channel_gap):
    """Run the rules on the published metrics with only the like-for-like figures replaced."""
    metrics = rules._load_metrics()
    for table, gap in (("margin_by_region", region_gap), ("margin_by_channel", channel_gap)):
        for i, row in enumerate(metrics[table]):
            row["margin_vs_mix_pp"] = -gap if i == 0 else 0.0
    monkeypatch.setattr(rules, "_load_metrics", lambda: json.loads(json.dumps(metrics)))
    return {d["rule_id"] for d in rules.evaluate_rules()}


def test_rules_follow_the_like_for_like_gap(monkeypatch):
    assert {"CH-001", "RG-008"} <= decide(monkeypatch, region_gap=9, channel_gap=4)


def test_bundled_data_has_no_channel_or_region_margin_problem():
    metrics = rules._load_metrics()
    raw = [r["margin_pct"] for r in metrics["margin_by_region"]]
    assert max(raw) - min(raw) > 8  # Raw margins differ, which used to trigger RG-008.
    assert {r["margin_vs_mix_pp"] for r in metrics["margin_by_region"] + metrics["margin_by_channel"]} == {0}
    assert not {"CH-001", "RG-008"} & {d["rule_id"] for d in rules.evaluate_rules()}
