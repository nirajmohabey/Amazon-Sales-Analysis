import pandas as pd
import pytest

from configs.settings import Settings
from pipeline.clean import validate_business_rules


def validate(**changes):
    row = {"Order ID": 1, "Order Date": pd.Timestamp("2024-01-01"),
           "Ship Date": pd.Timestamp("2024-01-02"), "Units Sold": "2",
           "Unit Price": "5", "Unit Cost": 6, "Total Revenue": 10,
           "Total Cost": 12, "Total Profit": -2}
    return validate_business_rules(pd.DataFrame([{**row, **changes}]), Settings())


@pytest.mark.parametrize("field, value", [
    ("Units Sold", -2), ("Units Sold", 2.01), ("Unit Price", "bad"),
    ("Unit Cost", -1), ("Total Revenue", -10), ("Total Revenue", float("inf")),
    ("Total Profit", float("nan")), ("Total Profit", -25), ("Total Cost", -12),
])
def test_bad_row_is_dropped(field, value):
    frame, report = validate(**{field: value})
    assert frame.empty and report["issues"][0]["count"] == 1


def test_valid_loss_and_numeric_text():
    frame, report = validate()
    assert not report["issues"] and frame.iloc[0]["Total Profit"] == -2
    assert frame.iloc[0]["Units Sold"] == 2


def test_cost_is_checked_even_if_profit_matches():
    assert validate(**{"Total Cost": 30, "Total Profit": -20})[0].empty
