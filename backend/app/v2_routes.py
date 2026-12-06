"""Seasonal bullet-loan demo. The v1 routes are not changed.

POST /api/v2/demo/run creates a fresh loan on the existing contract and calls
check_and_apply. The only relief decision is observed rainfall strictly below
the trigger. A model score is not an input. GET /api/v2/loans/{id} reads the
on-chain loan and its relief history.
"""
from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.loans import (
    DEMO_BORROWER,
    _chain,
    _jsonable,
    _oracle_body,
    _season_daily,
    _simulate,
    get_client,
    get_service,
)
from app.service import LIMITATIONS
from chain.client import LoanReliefClient
from chain.evidence import build_evidence
from chain.oracle import check_and_apply
from policy.bullet import bullet_schedule
from policy.tenths import extension_months_from_tenths, shortfall_bps
from policy.viability import illustrative_break_even

router = APIRouter()

V2_PRINCIPAL_CENTS = 5_000_000
V2_RATE_BPS = 200
V2_TERM_MONTHS = 4
V2_TRIGGER_TENTHS = 13_630
V2_MAX_REDUCTION_BPS = 0
V2_MAX_DEFERRAL_MONTHS = 3
DESIGN_NOTE = "Tiers and the cap are placeholders, not fitted."
VIABILITY_CAVEAT = (
    "ILLUSTRATIVE. No default or loss data were used. Cost of funds and loss given default "
    "are scenarios, not measurements. The tier cuts are placeholders. Nothing here shows that "
    "a lender would adopt relief, or that defaults fall."
)


class V2DemoBody(BaseModel):
    year: int = Field(..., ge=1900, le=2100, examples=[2004])


def tier_for_observed(observed_tenths: int) -> int:
    """Tier months for this demo's trigger. The displayed percentage is not an input."""
    return extension_months_from_tenths(V2_TRIGGER_TENTHS, observed_tenths)


def _severity_text(gap_bps: int) -> str:
    shown = (Decimal(gap_bps) / Decimal(100)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)
    return f"{shown}%"


def _bullet(extension_months: int) -> dict:
    schedule = bullet_schedule(V2_PRINCIPAL_CENTS, V2_RATE_BPS, V2_TERM_MONTHS, extension_months)
    return {
        "due_at_original_maturity_cents": schedule.due_at_original_maturity_cents,
        "due_at_extended_maturity_cents": schedule.due_at_extended_maturity_cents,
        "extra_interest_cents": schedule.extension_interest_cents,
    }


@router.post("/api/v2/demo/run")
def v2_demo_run(
    body: V2DemoBody,
    client: LoanReliefClient = Depends(get_client),
    service=Depends(get_service),
) -> dict:
    simulated = _simulate(service, body.year)
    daily = _season_daily(service, body.year)
    from app import loans as loan_routes

    payload = build_evidence(
        region_name=service.region["name"],
        latitude=float(service.region["latitude"]),
        longitude=float(service.region["longitude"]),
        season_id=body.year,
        daily_precip_mm=daily,
        trigger_tenths_mm=V2_TRIGGER_TENTHS,
        fetched_at=loan_routes._fetched_at(),
    )
    observed = int(payload["season_total_tenths_mm"])
    below = bool(payload["below_trigger"])
    gap = shortfall_bps(V2_TRIGGER_TENTHS, observed)
    months = tier_for_observed(observed)
    created = _chain(lambda: client.create_loan(
        DEMO_BORROWER,
        V2_PRINCIPAL_CENTS,
        V2_RATE_BPS,
        V2_TERM_MONTHS,
        V2_TRIGGER_TENTHS,
        V2_MAX_REDUCTION_BPS,
        V2_MAX_DEFERRAL_MONTHS,
    ))
    result = _chain(lambda: check_and_apply(
        client,
        loan_id=created["loan_id"],
        season_id=body.year,
        daily_precip_mm=daily,
        region_name=service.region["name"],
        latitude=float(service.region["latitude"]),
        longitude=float(service.region["longitude"]),
        fetched_at=loan_routes._fetched_at(),
        evidence_dir=loan_routes.EVIDENCE_DIR,
        relief_kind="DEFERRAL",
        relief_value=months if below else 0,
    ))
    amounts = _bullet(months)
    trigger = simulated["trigger"]
    return {
        "loan_mode": "v2",
        "year": body.year,
        "limitations": LIMITATIONS,
        "weekly": simulated["weeks"],
        "p_relief": simulated.get("p_relief"),
        "rainfall_line": {
            **trigger,
            "observed_rainfall_mm": observed / 10,
            "fired": below,
            "uses_model_score": False,
        },
        "season_total_tenths_mm": observed,
        "season_total_mm": observed / 10,
        "trigger_tenths_mm": V2_TRIGGER_TENTHS,
        "trigger_mm": V2_TRIGGER_TENTHS / 10,
        "severity_bps": gap if below else 0,
        "severity_percent": _severity_text(gap if below else 0),
        "tier_months": months,
        "extension_months": months,
        **amounts,
        "tx_hash": result.get("tx_hash"),
        "evidence_hash": result.get("evidence_hash"),
        "loan": {
            "id": created["loan_id"],
            "create_tx_hash": created["tx_hash"],
            "borrower": DEMO_BORROWER,
            "principal_cents": V2_PRINCIPAL_CENTS,
            "annual_rate_bps": V2_RATE_BPS,
            "term_months": V2_TERM_MONTHS,
            "trigger_rainfall_tenths_mm": V2_TRIGGER_TENTHS,
            "max_reduction_bps": V2_MAX_REDUCTION_BPS,
            "max_deferral_months": V2_MAX_DEFERRAL_MONTHS,
        },
        "oracle": _oracle_body(result),
        "design_choices": {
            "tiers_and_cap": DESIGN_NOTE,
            "viability_label": "ILLUSTRATIVE",
            "viability_caveat": VIABILITY_CAVEAT,
            "viability": illustrative_break_even(),
        },
    }


@router.get("/api/v2/loans/{loan_id}")
def v2_get_loan(loan_id: int, client: LoanReliefClient = Depends(get_client)) -> dict:
    loan = _chain(lambda: client.get_loan(loan_id))
    history = _chain(lambda: client.get_history(loan_id))
    extension = 0
    for row in history:
        if row.get("reliefType") == "DEFERRAL":
            extension += int(row["reliefValue"])
    extension = min(extension, V2_MAX_DEFERRAL_MONTHS)
    return {
        "loan": _jsonable(loan),
        "relief_history": [_jsonable(row) for row in history],
        "extension_months": extension,
        **_bullet(extension),
        "limitations": LIMITATIONS,
    }
