"""The trigger comparison stays off the payment path."""

from fastapi.testclient import TestClient

from validation.trigger_compare import (
    DEFINES_LABEL,
    FORBIDDEN_WORDS,
    RAINFALL_LINE_MM,
    build_comparison,
    comparison_text,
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
    assert yielded["times_fired"] == 1
    assert yielded["fire_rate"] == "1/2"
    assert yielded["hits"] is None
    assert yielded["misses"] is None
    assert yielded["paid_without_loss"] is None
    assert yielded["miss_rate"] == DEFINES_LABEL
    looser = build_comparison(rainfall, yields, -5)
    assert looser["summary"]["yield"]["hits"] is None
    assert looser["summary"]["yield"]["miss_rate"] is None
    assert "adds 2010" in looser["fired_set_note"]
    assert "loss label is unchanged" in looser["fired_set_note"].lower()
    assert "error" not in looser["fired_set_note"].lower()
    _assert_clean(body)


def _assert_clean(body: dict) -> None:
    text = comparison_text(body).lower()
    for word in FORBIDDEN_WORDS:
        assert word not in text


def test_wording_avoids_performance_claims_on_the_recorded_file():
    from app.harvest import wet_season_yields
    from app.service import RainCheckService

    service = RainCheckService()
    rainfall = {int(row["year"]): row.get("season_total_mm") for row in service.backtest()["rows"]}
    body = build_comparison(rainfall, wet_season_yields(service.harvest), -10)
    yielded = body["summary"]["yield"]
    assert yielded["hits"] is None
    assert yielded["misses"] is None
    assert yielded["paid_without_loss"] is None
    assert yielded["performance"] == DEFINES_LABEL
    assert body["summary"]["rainfall"]["misses"] == 5
    narrower = build_comparison(rainfall, wet_season_yields(service.harvest), -15)
    assert "leaves out 2016" in narrower["fired_set_note"]
    assert "loss label is unchanged" in narrower["fired_set_note"].lower()
    _assert_clean(body)
    _assert_clean(narrower)
    joined = comparison_text(body)
    assert "by definition" in joined
    assert "2003 and 2004" in joined
    assert "full-sample trend" in joined


def test_readme_comparison_section_avoids_the_forbidden_words():
    from pathlib import Path

    readme = Path(__file__).resolve().parents[2].joinpath("README.md").read_text(encoding="utf-8")
    section = readme.split("## Trigger designs we compared", 1)[1].split("\n## ", 1)[0].lower()
    for word in FORBIDDEN_WORDS:
        assert word not in section
    assert "662daba" in section
    assert "10:00:47" in section
    assert "39da13b" in section
    assert "10:23:19" in section
    assert "df11950" in section
    assert "13:11:59" in section
    assert "no longer reported as performance" in section
    assert "n/a: this trigger defines the loss label" in section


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
    assert body["summary"]["yield"]["hits"] is None
    assert body["summary"]["yield"]["miss_rate"] == DEFINES_LABEL
    assert body["shows"] and body["does_not_show"]
    assert "findings" in body and body["notes"]
    _assert_clean(body)
    bad = client.get("/api/trigger-compare", params={"threshold": -7})
    assert bad.status_code == 400
