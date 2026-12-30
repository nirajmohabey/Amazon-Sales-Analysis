"""
Rule-based decision intelligence.

Each rule emits: id, condition (human-readable), recommendation, priority,
estimated_impact (method + numbers), supporting_metrics.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pandas as pd

from configs.settings import paths as pathmap


# A month needs this many orders before its revenue says anything about the season. With fewer, one
# large order can make a peak: shuffling the 100 bundled orders at random gives a swing as large as
# the real one about 12% of the time.
MIN_ORDERS_PER_MONTH = 30


def _load_metrics() -> dict:
    p = pathmap()["outputs_metrics"] / "all_metrics.json"
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def _load_analytics() -> dict:
    p = pathmap()["outputs_analytics"] / "insights.json"
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def _margin_table(rows: list, name_key: str) -> pd.DataFrame:
    return pd.DataFrame(rows)


def evaluate_rules() -> list[dict[str, Any]]:
    m = _load_metrics()
    a = _load_analytics()
    decisions: list[dict[str, Any]] = []

    margin_ch = _margin_table(m["margin_by_channel"], "Sales Channel")
    margin_item = _margin_table(m["margin_by_item_type"], "Item Type")
    yoy = pd.DataFrame(m.get("yoy_changes") or [])
    kpis = m["kpis"]
    monthly_idx = pd.DataFrame(m.get("monthly_seasonality") or [])

    # Rule 1: channel margin gap → shift mix (only if gap is material; conservative impact)
    # Like for like: raw margins also differ when one channel simply sells other products.
    if len(margin_ch) >= 2:
        best = margin_ch.loc[margin_ch["margin_vs_mix_pp"].idxmax()]
        worst = margin_ch.loc[margin_ch["margin_vs_mix_pp"].idxmin()]
        gap = float(best["margin_vs_mix_pp"] - worst["margin_vs_mix_pp"])
        if gap >= 3.0:
            worst_share = float(worst["revenue"] / kpis["revenue_total"]) if kpis["revenue_total"] else 0.0
            if gap < 6.0:
                shift = min(0.06, worst_share * 0.35)
                conservative_factor = 0.45
            else:
                shift = min(0.12, worst_share * 0.45)
                conservative_factor = 0.65
            est_rev = kpis["revenue_total"] * shift
            raw_lift = est_rev * gap / 100.0
            est_profit_lift = raw_lift * conservative_factor
            decisions.append(
                {
                    "rule_id": "CH-001",
                    "title": "Rebalance sales channel mix",
                    "condition_met": f"Like-for-like margin gap between channels is {gap:.1f} percentage points "
                    f"({best['Sales Channel']} vs {worst['Sales Channel']}).",
                    "recommendation": (
                        f"Shift incremental demand capture and marketing spend toward "
                        f"'{best['Sales Channel']}' where margin is higher; deprioritize costly "
                        f"offline/online subsidies on '{worst['Sales Channel']}' for comparable SKUs."
                    ),
                    "priority": "high" if gap >= 8 else "medium",
                    "estimated_impact": {
                        "method": "linear_margin_transfer_conservative",
                        "assumption": (
                            f"Transfer up to {shift*100:.1f}% of revenue from lower- to higher-margin channel; "
                            f"apply {conservative_factor:.0%} realization factor for execution leakage."
                        ),
                        "estimated_incremental_profit": round(est_profit_lift, 2),
                        "estimated_incremental_profit_pct_of_total": round(
                            100 * est_profit_lift / kpis["profit_total"], 2
                        )
                        if kpis["profit_total"]
                        else None,
                    },
                    "supporting_metrics": {
                        "best_channel": best["Sales Channel"],
                        "best_margin_pct": round(float(best["margin_pct"]), 2),
                        "best_margin_vs_mix_pp": round(float(best["margin_vs_mix_pp"]), 2),
                        "worst_channel": worst["Sales Channel"],
                        "worst_margin_pct": round(float(worst["margin_pct"]), 2),
                        "worst_margin_vs_mix_pp": round(float(worst["margin_vs_mix_pp"]), 2),
                    },
                }
            )

    # Rule 2: underperforming item types (high revenue, low margin) → pricing or COGS
    if len(margin_item) > 0:
        mi = margin_item.sort_values("revenue", ascending=False)
        top_rev = mi.iloc[0]
        med_margin = float(mi["margin_pct"].median())
        if float(top_rev["margin_pct"]) < med_margin - 5 and float(top_rev["revenue"]) > kpis["revenue_total"] * 0.12:
            item = top_rev["Item Type"]
            recoverable = float(top_rev["revenue"]) * (med_margin - float(top_rev["margin_pct"])) / 100.0 * 0.25
            decisions.append(
                {
                    "rule_id": "PR-002",
                    "title": "Margin recovery on high-volume category",
                    "condition_met": (
                        f"'{item}' drives outsized revenue but margin is "
                        f"{float(top_rev['margin_pct']):.1f}% vs portfolio median {med_margin:.1f}%."
                    ),
                    "recommendation": (
                        f"Run pricing elasticity test and supplier renegotiation on '{item}'; "
                        "tighten discounting in lowest-margin deals."
                    ),
                    "priority": "high",
                    "estimated_impact": {
                        "method": "margin_gap_closure_partial",
                        "assumption": "Close 25% of the gap to portfolio median margin on this category's revenue base.",
                        "estimated_incremental_profit": round(recoverable, 2),
                        "estimated_incremental_profit_pct_of_total": round(
                            100 * recoverable / kpis["profit_total"], 2
                        )
                        if kpis["profit_total"]
                        else None,
                    },
                    "supporting_metrics": {
                        "item_type": item,
                        "category_revenue": round(float(top_rev["revenue"]), 2),
                        "category_margin_pct": round(float(top_rev["margin_pct"]), 2),
                    },
                }
            )

    # Rule 3: negative YoY → growth intervention (latest year)
    if len(yoy) > 0:
        latest_year = max(int(r["order_year"]) for r in m["revenue_profit_by_year"])
        last = yoy.iloc[-1]
        if int(last["order_year"]) == latest_year and float(last["revenue_yoy_pct"]) < -5:
            decisions.append(
                {
                    "rule_id": "GR-003",
                    "title": "Reverse revenue contraction",
                    "condition_met": (
                        f"Revenue in {int(last['order_year'])} changed {float(last['revenue_yoy_pct']):.1f}% against "
                        f"the same days of the year before ({last['compared_from']} to {last['compared_to']})."
                    ),
                    "recommendation": (
                        "Prioritize retention in top countries and top item types; "
                        "launch win-back in channels with positive margin contribution."
                    ),
                    "priority": "high",
                    "estimated_impact": {
                        "method": "counterfactual_yoy_recovery",
                        "assumption": "Stabilize YoY to 0% then recover +5% vs trough via mix improvements modeled in CH-001/PR-002.",
                        "estimated_revenue_at_risk": round(
                            float(last["prior_revenue"]) - float(last["compared_revenue"]), 2
                        ),
                        "note": "Quantified profit recovery depends on executing margin-positive growth levers above.",
                    },
                    "supporting_metrics": {
                        "year": int(last["order_year"]),
                        "revenue_yoy_pct": float(last["revenue_yoy_pct"]),
                        "compared_orders": int(last["compared_orders"]),
                        "prior_orders": int(last["prior_orders"]),
                    },
                }
            )

        worst_yoy = yoy.loc[yoy["revenue_yoy_pct"].idxmin()]
        if float(worst_yoy["revenue_yoy_pct"]) <= -15:
            decisions.append(
                {
                    "rule_id": "GR-007",
                    "title": "Stabilize historically volatile revenue years",
                    "condition_met": (
                        f"At least one fiscal year posted revenue YoY of "
                        f"{float(worst_yoy['revenue_yoy_pct']):.1f}% (year {int(worst_yoy['order_year'])}, "
                        f"same days of both years, {worst_yoy['compared_from']} to {worst_yoy['compared_to']})."
                    ),
                    "recommendation": (
                        "Instrument yearly planning with leading indicators (channel mix, top-country concentration) "
                        "and scenario forecasts; tie GTM budget to margin floors."
                    ),
                    "priority": "high",
                    "estimated_impact": {
                        "method": "volatility_cost_proxy",
                        "assumption": "Avoiding one repeat -20% revenue year preserves roughly 15-25% of that year's gross profit at prior margin.",
                        "estimated_profit_preserved_band": [
                            round(0.15 * float(worst_yoy["profit"]), 2),
                            round(0.25 * float(worst_yoy["profit"]), 2),
                        ],
                    },
                    "supporting_metrics": {
                        "worst_yoy_year": int(worst_yoy["order_year"]),
                        "revenue_yoy_pct": float(worst_yoy["revenue_yoy_pct"]),
                        "compared_orders": int(worst_yoy["compared_orders"]),
                        "prior_orders": int(worst_yoy["prior_orders"]),
                    },
                }
            )

    # Rule 3b: region margin spread (pricing / localization / logistics), like for like
    margin_reg = _margin_table(m["margin_by_region"], "Region")
    if len(margin_reg) >= 2:
        rbest = margin_reg.loc[margin_reg["margin_vs_mix_pp"].idxmax()]
        rworst = margin_reg.loc[margin_reg["margin_vs_mix_pp"].idxmin()]
        rgap = float(rbest["margin_vs_mix_pp"] - rworst["margin_vs_mix_pp"])
        if rgap >= 8.0:
            low_rev_share = float(rworst["revenue"] / kpis["revenue_total"]) if kpis["revenue_total"] else 0.0
            raw_lift = (
                float(rworst["revenue"])
                * rgap
                / 100.0
                * min(0.25, 0.12 + low_rev_share)
            )
            lift = raw_lift * 0.55
            decisions.append(
                {
                    "rule_id": "RG-008",
                    "title": "Close regional margin gap",
                    "condition_met": (
                        f"Like-for-like margin spread of {rgap:.1f} pp between '{rbest['Region']}' "
                        f"({float(rbest['margin_vs_mix_pp']):+.1f} pp against its product mix) and "
                        f"'{rworst['Region']}' ({float(rworst['margin_vs_mix_pp']):+.1f} pp)."
                    ),
                    "recommendation": (
                        f"Audit fulfillment and net pricing in '{rworst['Region']}'; "
                        f"reuse playbooks from '{rbest['Region']}' for bundle design and discount guardrails."
                    ),
                    "priority": "high" if rgap >= 12 else "medium",
                    "estimated_impact": {
                        "method": "partial_margin_convergence",
                        "assumption": (
                            "Capture a capped fraction of the margin gap on the low region's revenue base; "
                            "55% realization factor for pricing, logistics, and competitive constraints."
                        ),
                        "estimated_incremental_profit": round(lift, 2),
                        "estimated_incremental_profit_pct_of_total": round(
                            100 * lift / kpis["profit_total"], 2
                        )
                        if kpis["profit_total"]
                        else None,
                    },
                    "supporting_metrics": {
                        "high_margin_region": rbest["Region"],
                        "low_margin_region": rworst["Region"],
                        "high_margin_vs_mix_pp": round(float(rbest["margin_vs_mix_pp"]), 2),
                        "low_margin_vs_mix_pp": round(float(rworst["margin_vs_mix_pp"]), 2),
                    },
                }
            )

    # Rule 4: seasonality → inventory and campaign timing (gated on monthly order depth)
    if len(monthly_idx) > 0 and "monthly_orders" in monthly_idx.columns:
        peak = monthly_idx.loc[monthly_idx["seasonality_index"].idxmax()]
        trough = monthly_idx.loc[monthly_idx["seasonality_index"].idxmin()]
        spread = float(peak["seasonality_index"]) - float(trough["seasonality_index"])
        peak_orders = int(peak["monthly_orders"])
        trough_orders = int(trough["monthly_orders"])
        if spread >= 25 and min(peak_orders, trough_orders) >= MIN_ORDERS_PER_MONTH:
            decisions.append(
                {
                    "rule_id": "OP-004",
                    "title": "Align ops and marketing with seasonal demand",
                    "condition_met": (
                        f"Monthly seasonality index spread is {spread:.1f} points; "
                        f"peak month orders={peak_orders}, trough month orders={trough_orders} "
                        f"(at least {MIN_ORDERS_PER_MONTH} needed in each)."
                    ),
                    "recommendation": (
                        f"Increase inventory and paid acquisition ahead of month {int(peak['order_month'])}; "
                        f"reduce holding cost focus in month {int(trough['order_month'])}."
                    ),
                    "priority": "medium",
                    "estimated_impact": {
                        "method": "working_capital_and_conversion_lift_proxy",
                        "assumption": (
                            "5% reduction in stockouts in peak months and 3% better conversion from timed campaigns."
                        ),
                        "estimated_revenue_uplift_pct_band": [1.5, 4.5],
                        "note": "Narrow band vs generic retail benchmarks; validate with experiments on this dataset grain.",
                    },
                    "supporting_metrics": {
                        "peak_month": int(peak["order_month"]),
                        "trough_month": int(trough["order_month"]),
                        "peak_month_orders": peak_orders,
                        "trough_month_orders": trough_orders,
                        "seasonality_index_spread": round(spread, 2),
                    },
                }
            )

    # Rule 5: concentration risk
    conc = a.get("concentration") or {}
    if conc.get("interpretation") == "revenue_concentrated_in_few_countries":
        top_share = conc.get("revenue_top1_country_share_pct", 0)
        decisions.append(
            {
                "rule_id": "RK-005",
                "title": "Diversify geographic revenue concentration",
                "condition_met": f"Single-country revenue share is {top_share:.1f}% with few countries driving 80% of revenue.",
                "recommendation": (
                    "Seed demand in secondary countries with similar margin profiles; "
                    "avoid over-discounting in the dominant country that masks margin risk."
                ),
                "priority": "medium",
                "estimated_impact": {
                    "method": "risk_reduction_qualitative",
                    "assumption": "Reducing top-1 share by 5pts via incremental markets with portfolio-average margin.",
                    "estimated_revenue_shift": round(0.05 * kpis["revenue_total"], 2),
                    "note": "Primary value is downside protection vs single-market shock.",
                },
                "supporting_metrics": conc,
            }
        )

    return decisions


def run_decision_engine() -> list[dict[str, Any]]:
    out_dir = pathmap()["outputs_decisions"]
    out_dir.mkdir(parents=True, exist_ok=True)
    decisions = evaluate_rules()
    payload = {
        "generated_at_artifact": "outputs/decisions/decisions.json",
        "orders_analyzed": _load_metrics()["kpis"].get("order_count"),
        "decision_count": len(decisions),
        "decisions": decisions,
    }
    with open(out_dir / "decisions.json", "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
    return decisions


if __name__ == "__main__":
    import sys
    from pathlib import Path

    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    run_decision_engine()
