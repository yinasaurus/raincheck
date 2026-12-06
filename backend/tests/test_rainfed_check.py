"""The rainfed check. Expectations are literals or the year reference below.

The reference resamples years. It does not call validation.rainfed_check.
"""

import random
from pathlib import Path

import pytest

from validation.analyze import _percentile
from validation.rainfed_check import (
    JUNE_OCTOBER,
    MIXED,
    NOT_SUPPORTED,
    SUPPORT,
    decision,
    expanding_percent,
    hit_and_miss,
    lift,
    paired_spearman,
    read_daily_csv,
    resampled_lifts,
    season_total,
    write_daily_csv,
    year_draws,
)


def _prior() -> dict[int, float]:
    totals = {year: 100.0 for year in range(2001, 2009)}
    totals[2009] = 50.0
    totals[2010] = 1000.0
    return totals


def test_expanding_percent_uses_only_prior_years():
    # Eight earlier seasons at 100. 2009 is half of that mean. 2010 must not move it.
    assert expanding_percent(_prior(), 2009) == 50.0
    changed = _prior()
    changed[2010] = 1.0
    assert expanding_percent(changed, 2009) == 50.0
    assert expanding_percent(_prior(), 2008) is None
    zero = {year: 0.0 for year in range(2001, 2010)}
    zero[2009] = 10.0
    assert expanding_percent(zero, 2009) is None


def test_lift_on_a_toy_set():
    # Two fired seasons, both losses. Two quiet seasons. Base rate 1/2, so lift is 2.
    rows = [
        {"fired": True, "loss": True},
        {"fired": True, "loss": True},
        {"fired": False, "loss": False},
        {"fired": False, "loss": False},
    ]
    assert lift(rows) == 2
    assert hit_and_miss(rows) == (1, 0)
    # One of the two fires is not a loss, and one quiet season is. Lift is 1.
    mixed = [
        {"fired": True, "loss": True},
        {"fired": True, "loss": False},
        {"fired": False, "loss": True},
        {"fired": False, "loss": False},
    ]
    assert lift(mixed) == 1
    assert hit_and_miss(mixed) == (0.5, 0.5)
    assert lift([{"fired": False, "loss": True}]) is None


def _reference_lifts(rows: list[dict], draws: int, seed: int) -> list[float | None]:
    """Independent year resample. A draw repeats every province of that year together."""
    pool = sorted({row["year"] for row in rows})
    picker = random.Random(seed)
    by_year: dict[int, list[dict]] = {}
    for row in rows:
        by_year.setdefault(row["year"], []).append(row)
    found = []
    for _ in range(draws):
        draw = [picker.choice(pool) for _ in range(len(pool))]
        expanded = [row for year in draw for row in by_year.get(year, [])]
        found.append(lift(expanded))
    return found


def test_year_resample_matches_an_independent_reference():
    # Both provinces move with the year. A province resample can split a year. This cannot.
    rows = []
    for province in ("A", "B"):
        rows.append({"province": province, "year": 2009, "fired": True, "loss": True})
        rows.append({"province": province, "year": 2010, "fired": False, "loss": False})
    assert year_draws([2010, 2009], draws=1, seed=1363) == _reference_draws()
    found = resampled_lifts(rows, rows, draws=30, seed=1363)
    assert found == _reference_lifts(rows, 30, 1363)
    # The first shared draw keeps the two provinces on the same years.
    first = year_draws([2009, 2010], draws=1, seed=1363)[0]
    assert len(first) == 2
    assert set(first) <= {2009, 2010}


def _reference_draws() -> list[list[int]]:
    picker = random.Random(1363)
    pool = [2009, 2010]
    return [[picker.choice(pool) for _ in range(len(pool))]]


def test_resampled_interval_uses_the_shared_year_percentile():
    rows = []
    for province in ("A", "B"):
        rows.append({"province": province, "year": 2009, "fired": True, "loss": True, "percent": 70.0, "deviation": -20})
        rows.append({"province": province, "year": 2010, "fired": False, "loss": False, "percent": 110.0, "deviation": 5})
    series = [value for value in _reference_lifts(rows, 20, 1363) if value is not None]
    series.sort()
    low = _percentile(series, 0.025)
    high = _percentile(series, 0.975)
    from validation.rainfed_check import resample

    found = resample(rows, rows, lift, draws=20, seed=1363, min_defined=1)
    assert found["interval_a"] == (low, high)


def test_positive_spearman_is_the_required_sign():
    assert paired_spearman([1, 2, 3, 4], [1, 2, 3, 4]) > 0
    assert paired_spearman([1, 2, 3, 4], [4, 3, 2, 1]) < 0


def test_decision_rule_literals():
    above = (0.2, 0.4)
    lift_above = (1.1, 2.0)
    includes = (-0.2, 0.2)
    reversed_spearman = (-0.4, -0.1)
    assert decision(lift_above, above, above, above)["outcome"] == SUPPORT
    assert decision(includes, includes, includes, includes)["outcome"] == NOT_SUPPORTED
    mixed = decision(lift_above, includes, includes, includes)
    assert mixed["outcome"] == MIXED
    assert mixed["outcome"] != SUPPORT
    reversed_case = decision(lift_above, reversed_spearman, above, above)
    assert reversed_case["outcome"] == MIXED
    assert "group A median Spearman" in reversed_case["reversed"]
    assert reversed_case["outcome"] != SUPPORT
    none = decision((0.2, 0.4), reversed_spearman, (-0.5, -0.1), (-0.2, -0.05))
    assert none["outcome"] == NOT_SUPPORTED


def test_daily_csv_round_trip_keeps_a_missing_day(tmp_path: Path):
    path = tmp_path / "daily.csv"
    write_daily_csv(
        path,
        [
            {"province": "Bohol", "date": "2009-06-01", "precipitation_mm": 1.5},
            {"province": "Bohol", "date": "2009-06-02", "precipitation_mm": None},
        ],
    )
    found = read_daily_csv(path)
    assert found[0]["precipitation_mm"] == 1.5
    assert found[1]["precipitation_mm"] is None
    by_date = {row["date"]: row["precipitation_mm"] for row in found}
    assert season_total(by_date, 2009, JUNE_OCTOBER) is None
    with pytest.raises(ValueError):
        write_daily_csv(path, found + [{"province": "Bohol", "date": "2009-06-01", "precipitation_mm": 3}])
        read_daily_csv(path)
