"""The trigger comparison stays off the payment path."""

from fastapi.testclient import TestClient

from validation.trigger_compare import (
    RAINFALL_LINE_MM,
    build_comparison,
    expanding_deviation,
    expanding_expected,
    rainfall_fired,
    yield_fired,
)


def _flat_prior() -> dict[int, float]:
    return {year: 4.0 for year in range(2001, 2009)}


def test_expanding_window_uses_only_prior_years():
    low = {**_flat_prior(), 2009: 2.0}
    high = {**_flat_prior(), 2009: 8.0}
    assert expanding_expected(low, 2009) == expanding_expected(high, 2009)
    assert expanding_expected(_flat_prior(), 2008) is None
    assert expanding_deviation(low)[2009] == -50
    assert expanding_deviation(high)[2009] == 100
    assert expanding_deviation(_flat_prior()).get(2008) is None


def test_threshold_semantics():
    assert rainfall_fired(RAINFALL_LINE_MM) is False
    assert rainfall_fired(RAINFALL_LINE_MM - 0.1) is True
    assert rainfall_fired(None) is None
    assert yield_fired(-10, -10) is True
    assert yield_fired(-9, -10) is False
    assert yield_fired(None, -10) is None


def test_hit_miss_and_false_pay_on_a_toy_set():
    yields = {**_flat_prior(), 2009: 2.0}
    yields[2010] = expanding_expected(yields, 2010) * 0.94
    rainfall = {2001: 1500.0, 2009: 2000.0, 2010: 1000.0, 2013: None}
    body = build_comparison(rainfall, yields, -10)
    by_year = {row["year"]: row for row in body["rows"]}
    assert by_year[2001]["yield_deviation_pct"] is None
    assert by_year[2001]["yield_fired"] is None
    assert by_year[2001]["loss_year"] is None
    assert by_year[2013]["rainfall_mm"] is None
    assert by_year[2013]["rainfall_fired"] is None
    assert by_year[2013]["in_evaluation"] is False
    assert by_year[2009]["yield_deviation_pct"] == -50
    assert by_year[2009]["loss_year"] is True
    assert by_year[2010]["yield_deviation_pct"] == -6
    assert by_year[2010]["loss_year"] is False
    rain = body["summary"]["rainfall"]
    yielded = body["summary"]["yield"]
    assert rain["evaluation_years"] == 2
    assert rain["loss_years"] == 1
    assert rain["hits"] == 0
    assert rain["misses"] == 1
    assert rain["paid_without_loss"] == 1
    assert rain["miss_rate"] == "1/1"
    assert yielded["hits"] == 1
    assert yielded["misses"] == 0
    assert yielded["paid_without_loss"] == 0
    looser = build_comparison(rainfall, yields, -5)["summary"]["yield"]
    assert looser["hits"] == 1
    assert looser["paid_without_loss"] == 1
    banned = " ".join(body["findings"]).lower()
    for word in ("validated", "proves", "supports"):
        assert word not in banned


def test_api_shape_keeps_missing_years_null():
    from app.main import app

    client = TestClient(app)
    response = client.get("/api/trigger-compare", params={"threshold": -10})
    assert response.status_code == 200
    body = response.json()
    assert body["threshold"] == -10
    assert body["thresholds"] == [-5, -10, -15]
    assert body["label"].startswith("Exploration")
    assert body["sources"][0]["name"].startswith("Philippine Statistics Authority")
    assert "Open-Meteo" in body["sources"][1]["name"]
    early = next(row for row in body["rows"] if row["year"] == 2001)
    assert early["yield_deviation_pct"] is None
    assert early["yield_fired"] is None
    assert early["loss_year"] is None
    assert "summary" in body and "rainfall" in body["summary"] and "yield" in body["summary"]
    assert "findings" in body and body["notes"]
    bad = client.get("/api/trigger-compare", params={"threshold": -7})
    assert bad.status_code == 400
