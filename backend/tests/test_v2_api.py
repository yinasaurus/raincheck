"""v2 routes with a fake chain client. Weather and the tier decision are real."""

import importlib.util
from pathlib import Path

import pytest

from chain.client import ChainRevert, ChainUnavailable
from data.paths import DAILY_CSV, MODEL_PATH

_spec = importlib.util.spec_from_file_location("loan_api_fakes", Path(__file__).with_name("test_loans_api.py"))
_module = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_module)
FakeClient = _module.FakeClient

pytestmark = pytest.mark.skipif(
    not (DAILY_CSV.exists() and MODEL_PATH.exists()),
    reason="run python -m ml.train first",
)


@pytest.fixture()
def api(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from app.loans import get_client
    from app.main import app
    import app.loans as loans

    monkeypatch.setattr(loans, "EVIDENCE_DIR", tmp_path)
    fake = FakeClient()
    app.dependency_overrides[get_client] = lambda: fake
    client = TestClient(app)
    yield client, fake
    app.dependency_overrides.clear()


def _money_row(body: dict) -> None:
    assert body["due_at_original_maturity_cents"] == 5_033_333
    assert body["due_at_extended_maturity_cents"] == 5_050_000
    assert body["extra_interest_cents"] == 16_667
    assert body["extension_months"] == 2
    assert body["tier_months"] == 2


def test_dry_years_are_the_two_month_tier_and_2020_sends_nothing(api):
    client, fake = api
    expected = {2003: "9.4%", 2004: "8.7%", 2017: "9.1%"}
    for year, percent in expected.items():
        response = client.post("/api/v2/demo/run", json={"year": year})
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["loan_mode"] == "v2"
        assert body["severity_percent"] == percent
        assert body["trigger_tenths_mm"] == 13630
        assert body["loan"]["principal_cents"] == 5_000_000
        assert body["loan"]["annual_rate_bps"] == 200
        assert body["loan"]["term_months"] == 4
        assert body["loan"]["max_reduction_bps"] == 0
        assert body["loan"]["max_deferral_months"] == 3
        _money_row(body)
        assert body["tx_hash"].startswith("0x")
        assert body["evidence_hash"].startswith("0x")
        assert body["oracle"]["relief_applied"] is True
        assert body["oracle"]["relief_kind"] == "DEFERRAL"
        assert body["oracle"]["relief_value"] == 2
        assert body["weekly"]
        assert any(week.get("p_relief") is not None for week in body["weekly"])
        assert body["p_relief"] is not None
        assert body["design_choices"]["tiers_and_cap"] == "Tiers and the cap are placeholders, not fitted."
        assert body["design_choices"]["viability_label"] == "ILLUSTRATIVE"
        assert body["design_choices"]["viability"]
        assert all(row["label"] == "ILLUSTRATIVE" for row in body["design_choices"]["viability"])
        evidence = client.get("/api/evidence/" + body["evidence_hash"])
        assert evidence.status_code == 200, evidence.text
        assert "model_score" not in evidence.json()["payload"]
        stored = fake.loans[body["loan"]["id"]]["history"]
        assert stored[0]["reliefType"] == "DEFERRAL"
        assert stored[0]["reliefValue"] == 2
        read = client.get(f"/api/v2/loans/{body['loan']['id']}")
        assert read.status_code == 200, read.text
        assert read.json()["relief_history"][0]["reliefType"] == "DEFERRAL"
        assert read.json()["extension_months"] == 2
        assert read.json()["extra_interest_cents"] == 16_667

    wet = client.post("/api/v2/demo/run", json={"year": 2020})
    assert wet.status_code == 200, wet.text
    wet_body = wet.json()
    assert wet_body["extension_months"] == 0
    assert wet_body["tx_hash"] is None
    assert wet_body["oracle"]["relief_applied"] is False
    assert "No transaction was sent" in wet_body["oracle"]["reason"]
    assert wet_body["due_at_original_maturity_cents"] == 5_033_333
    assert wet_body["due_at_extended_maturity_cents"] == 5_033_333
    assert wet_body["extra_interest_cents"] == 0
    assert len(fake.loans[wet_body["loan"]["id"]]["history"]) == 0


def test_v1_demo_money_is_unchanged(api):
    client, fake = api
    response = client.post("/api/demo/run", json={"year": 2004})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["loan"]["principal_cents"] == 10_000_000
    assert body["loan"]["annual_rate_bps"] == 1200
    assert body["loan"]["term_months"] == 24
    assert "loan_mode" not in body
    month = next(row for row in body["schedule_before"] if row["month"] == 4)
    relieved = next(row for row in body["schedule_after"] if row["month"] == 4)
    assert f"{month['payment_cents'] / 100:,.2f}" == "4,707.35"
    assert f"{relieved['payment_cents'] / 100:,.2f}" == "3,295.14"
    assert f"{body['summary']['baseline_total_paid_cents'] / 100:,.2f}" == "112,976.34"
    assert f"{body['summary']['relief_total_paid_cents'] / 100:,.2f}" == "113,436.80"
    assert fake.created[0]["max_reduction"] == 5000
    assert fake.loans[1]["history"][0]["reliefType"] == "REDUCTION"


def test_v2_errors_match_v1(api):
    client, fake = api

    def explode(loan_id):
        raise ChainRevert("NotOracle")

    fake.get_loan = explode
    denied = client.get("/api/v2/loans/1")
    assert denied.status_code == 409
    assert denied.json()["detail"] == "NotOracle"

    fake.down = True
    down = client.post("/api/v2/demo/run", json={"year": 2004})
    assert down.status_code == 503
    assert "chain node" in down.json()["detail"]
