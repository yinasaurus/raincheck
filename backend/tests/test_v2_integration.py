"""One v2 pass against a local Hardhat node. Skipped when the node is not running."""

import pytest

from chain.client import ChainUnavailable, LoanReliefClient

try:
    LoanReliefClient()
    SKIP = None
except ChainUnavailable as exc:
    SKIP = str(exc)

pytestmark = pytest.mark.skipif(SKIP is not None, reason=f"no local chain: {SKIP}")


def test_v2_demo_on_the_local_node():
    from fastapi.testclient import TestClient

    from app.main import app

    client = TestClient(app)
    expected = {2003: "9.4%", 2004: "8.7%", 2017: "9.1%"}
    for year, percent in expected.items():
        response = client.post("/api/v2/demo/run", json={"year": year})
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["severity_percent"] == percent
        assert body["extension_months"] == 2
        assert body["due_at_original_maturity_cents"] == 5_033_333
        assert body["due_at_extended_maturity_cents"] == 5_050_000
        assert body["extra_interest_cents"] == 16_667
        assert body["tx_hash"].startswith("0x")
        assert body["oracle"]["relief_kind"] == "DEFERRAL"
        read = client.get(f"/api/v2/loans/{body['loan']['id']}")
        assert read.status_code == 200, read.text
        assert read.json()["relief_history"][0]["reliefType"] == "DEFERRAL"
        assert read.json()["relief_history"][0]["reliefValue"] == 2

    wet = client.post("/api/v2/demo/run", json={"year": 2020})
    assert wet.status_code == 200, wet.text
    assert wet.json()["oracle"]["relief_applied"] is False
    assert wet.json()["tx_hash"] is None
    assert wet.json()["extension_months"] == 0
