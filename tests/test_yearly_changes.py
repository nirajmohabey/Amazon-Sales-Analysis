"""Year-over-year changes compare like with like, and the Tableau file matches the Parquet."""
import json

import pandas as pd
import pytest

from decision_engine import rules
from metrics.compute import compute_all, yearly_changes
from pipeline.clean import clean
from pipeline.features import align_for_tableau, engineer
from configs.settings import Settings, paths
from validate.consistency import tableau_errors


def orders(*rows):
    frame = pd.DataFrame(rows, columns=["Order Date", "Total Revenue"])
    frame["Order Date"] = pd.to_datetime(frame["Order Date"])
    frame["Total Profit"] = frame["Total Revenue"] / 10
    frame["order_year"] = frame["Order Date"].dt.year.astype("Int64")
    return frame


def test_partial_last_year_uses_the_same_days():
    out = yearly_changes(orders(
        ("2015-01-01", 100), ("2015-12-31", 100),
        ("2016-03-01", 100), ("2016-11-01", 900),
        ("2017-05-22", 50),
    )).set_index("order_year")
    # January to 22 May: 50 against 100. Whole-year totals would say 50 against 1,000.
    assert out.loc[2017, "revenue_yoy_pct"] == pytest.approx(-50)
    assert (out.loc[2017, "compared_from"], out.loc[2017, "compared_to"]) == ("01-01", "05-22")
    assert not out.loc[2017, "full_year"] and out.loc[2016, "full_year"]
    assert out.loc[2016, "revenue_yoy_pct"] == pytest.approx(400)


def test_partial_first_year_uses_the_same_days():
    out = yearly_changes(orders(("2010-06-01", 100), ("2011-02-01", 700), ("2011-08-01", 150), ("2012-12-31", 1)))
    assert out.loc[1, "revenue_yoy_pct"] == pytest.approx(50)


def test_missing_year_and_empty_prior_window_give_no_change():
    out = yearly_changes(orders(("2010-01-01", 100), ("2012-01-01", 200), ("2012-09-01", 5), ("2013-02-01", 9)))
    assert out["order_year"].tolist() == [2010, 2012, 2013]
    assert pd.isna(out.loc[1, "revenue_yoy_pct"])
    out = yearly_changes(orders(("2010-09-01", 100), ("2011-03-01", 200)))
    assert out["revenue_yoy_pct"].isna().all()


@pytest.fixture(scope="module")
def bundled():
    frame, _ = clean(paths()["raw_csv"], Settings())
    return engineer(frame)


def test_bundled_data_and_decisions(bundled, tmp_path, monkeypatch):
    source = tmp_path / "orders.parquet"
    bundled.to_parquet(source)
    payload = compute_all(source, tmp_path)
    json.loads((tmp_path / "all_metrics.json").read_text())
    last = payload["yoy_changes"][-1]
    early_2016 = bundled[(bundled["Order Date"] >= "2016-01-01") & (bundled["Order Date"] <= "2016-05-22")]
    assert last["order_year"] == 2017 and last["compared_to"] == "05-22"
    assert last["prior_revenue"] == pytest.approx(early_2016["Total Revenue"].sum())
    assert sum(r["revenue"] for r in payload["revenue_profit_by_year"]) == pytest.approx(payload["kpis"]["revenue_total"])

    # A drop in an older year is not the "latest" one when the newest year has no comparison.
    payload["yoy_changes"] = [dict(payload["yoy_changes"][0], revenue_yoy_pct=-40.0)]
    monkeypatch.setattr(rules, "_load_metrics", lambda: payload)
    monkeypatch.setattr(rules, "_load_analytics", dict)
    assert "GR-003" not in {d["rule_id"] for d in rules.evaluate_rules()}
    payload["yoy_changes"] = [dict(last, revenue_yoy_pct=-40.0, prior_revenue=100.0, compared_revenue=60.0)]
    fired = {d["rule_id"]: d for d in rules.evaluate_rules()}
    assert fired["GR-003"]["estimated_impact"]["estimated_revenue_at_risk"] == 40


def test_tableau_file_must_match(bundled):
    export = align_for_tableau(bundled).reset_index(drop=True)
    assert tableau_errors(bundled, export) == []
    assert "1 missing" in tableau_errors(bundled, export.drop(index=3))[0]
    assert "repeats" in tableau_errors(bundled, pd.concat([export, export.iloc[[0]]]))[0]
    export.loc[0, "Total Revenue"] += 5
    export.loc[1, "Total Revenue"] -= 5
    assert tableau_errors(bundled, export) == ["Tableau CSV Total Revenue differs on 2 orders"]
    export.loc[0, "Total Profit"] = None
    assert any("Total Profit" in e for e in tableau_errors(bundled, export))


@pytest.mark.parametrize("depth, fires", [(29, False), (30, True)])
def test_seasonal_advice_needs_enough_orders(monkeypatch, depth, fires):
    months = [{"order_month": 1, "seasonality_index": 60, "monthly_orders": 200},
              {"order_month": 7, "seasonality_index": 140, "monthly_orders": depth}]
    payload = {"margin_by_channel": [], "margin_by_item_type": [], "monthly_seasonality": months,
               "margin_by_region": [], "kpis": {"revenue_total": 1000.0}}
    monkeypatch.setattr(rules, "_load_metrics", lambda: payload)
    monkeypatch.setattr(rules, "_load_analytics", dict)
    assert ("OP-004" in {d["rule_id"] for d in rules.evaluate_rules()}) is fires
