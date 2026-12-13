from datetime import timedelta

import pytest

from apps.core.utils.dates import parse_jalali_date
from apps.finance import solo_monthly


@pytest.mark.parametrize("today, selected, expected", [
    ("1403/12/01", "1403/12/01", None),
    ("1403/12/15", "1404/01/01", None),
    ("1404/01/10", "1404/01/10", ("1404/01/01", "1404/01/09", "1403/12/01", "1403/12/09")),
    ("1404/02/01", "1404/01/15", ("1404/01/01", "1404/01/31", "1403/12/01", "1403/12/30")),
    ("1403/01/31", "1403/01/15", ("1403/01/01", "1403/01/29", "1402/12/01", "1402/12/29")),
])
def test_monthly_comparison_boundaries(monkeypatch, today, selected, expected):
    calls = []

    def projection(salon, span, *, include_current_balances):
        assert include_current_balances is False
        calls.append((span["start_date"], span["end_date"]))
        return {"total_earned": 100, "net_received": 80, "other_cost": 40,
                "specialist_cost": 10, "operating_estimate": 50}

    monkeypatch.setattr(solo_monthly, "finance_dashboard", projection)
    result = solo_monthly.monthly_review(object(), parse_jalali_date(selected), today=parse_jalali_date(today))
    if expected is None:
        assert result is None and not calls
    else:
        dates = tuple(map(parse_jalali_date, expected))
        assert calls == [dates[:2], dates[2:]]
        assert len(result["rows"]) == 4
        assert result["rows"][2]["current"] == 50
        assert all(row["difference"] == 0 and row["percent"] == 0 for row in result["rows"])


def test_monthly_review_negative_baseline(monkeypatch):
    values = iter([
        {"total_earned": 100, "net_received": 80, "other_cost": 40, "specialist_cost": 10, "operating_estimate": 50},
        {"total_earned": 0, "net_received": -10, "other_cost": 20, "specialist_cost": 0, "operating_estimate": -20},
    ])
    monkeypatch.setattr(solo_monthly, "finance_dashboard", lambda *a, **kw: next(values))
    day = parse_jalali_date("1404/02/10")
    result = solo_monthly.monthly_review(object(), day, today=day)
    assert result["rows"][0]["percent"] is None
    assert result["rows"][1]["percent"] is None
    assert result["rows"][3]["percent"] is None
    assert result["rows"][3]["difference"] == 70
