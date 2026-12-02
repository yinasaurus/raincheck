"""Compare a rainfall trigger with a yield trigger. Pure functions only.

Nothing here is an input to the oracle, the live payment line, or the schedule.
The rules are the ones written in docs/trigger_compare_plan.txt before these numbers.
"""

from __future__ import annotations

from app.harvest import trend_line
from validation.analyze import deviation_percent

RAINFALL_LINE_MM = 1363.0
PRIMARY_THRESHOLD = -10
THRESHOLDS = (-5, -10, -15)
MIN_PRIOR_YEARS = 8

LABEL = "Exploration on the same data used to define the triggers. Not a validation. Not on-chain."

NOTES = (
    "A yield trigger can pay only after the yield statistics are published. That lag is not measured here.",
    "The yield figure is a government province-level survey. The oracle problem moves to the data publisher.",
    "A yield trigger also counts losses that are not from the weather.",
    "The yield is province-level, not farm-level.",
    "Wet-season yield in this file is Semester 2, the July to December harvest. Rainfall is June to October. The two calendars may not match.",
    "The full-sample trend can give a different deviation from the expanding window. The counts use the expanding window.",
    "The number of evaluation years is small. No significance test is applied.",
)

SOURCES = (
    {
        "name": "Philippine Statistics Authority OpenSTAT, as republished by PhilRice PalayStat",
        "what": "Nueva Ecija wet-season palay yield",
    },
    {"name": "Open-Meteo", "what": "June to October rainfall", "licence": "CC BY 4.0"},
)


def expanding_expected(yields: dict[int, float], year: int) -> float | None:
    """Trend yield for one year, fitted on earlier years only."""
    prior = {item: value for item, value in yields.items() if item < year}
    if len(prior) < MIN_PRIOR_YEARS:
        return None
    line = trend_line(prior)
    if line is None:
        return None
    expected = line[0] * year + line[1]
    if expected <= 0:
        return None
    return expected


def expanding_deviation(yields: dict[int, float]) -> dict[int, int | None]:
    found = {}
    for year, actual in yields.items():
        expected = expanding_expected(yields, year)
        found[year] = None if expected is None else deviation_percent(actual, expected)
    return found


def full_sample_deviation(yields: dict[int, float]) -> dict[int, int | None]:
    line = trend_line(yields)
    found = {}
    for year, actual in yields.items():
        if line is None:
            found[year] = None
            continue
        expected = line[0] * year + line[1]
        found[year] = None if expected <= 0 else deviation_percent(actual, expected)
    return found


def rainfall_fired(total_mm: float | None) -> bool | None:
    if total_mm is None:
        return None
    return float(total_mm) < RAINFALL_LINE_MM


def yield_fired(deviation: int | None, threshold: int) -> bool | None:
    if deviation is None:
        return None
    return deviation <= threshold


def _metrics(rows: list[dict], fired_key: str) -> dict:
    evaluation = [row for row in rows if row["in_evaluation"]]
    loss = [row for row in evaluation if row["loss_year"] is True]
    fired = [row for row in evaluation if row[fired_key] is True]
    hits = [row for row in fired if row["loss_year"] is True]
    misses = [row for row in loss if row[fired_key] is False]
    paid_without_loss = [row for row in fired if row["loss_year"] is False]
    count = len(evaluation)
    loss_count = len(loss)
    return {
        "evaluation_years": count,
        "times_fired": len(fired),
        "fire_rate": None if count == 0 else f"{len(fired)}/{count}",
        "loss_years": loss_count,
        "hits": len(hits),
        "misses": len(misses),
        "paid_without_loss": len(paid_without_loss),
        "miss_rate": None if loss_count == 0 else f"{len(misses)}/{loss_count}",
    }


def _rows(rainfall: dict[int, float | None], yields: dict[int, float], threshold: int) -> list[dict]:
    expanding = expanding_deviation(yields)
    full = full_sample_deviation(yields)
    years = sorted(set(rainfall) | set(yields))
    rows = []
    for year in years:
        total = rainfall.get(year)
        deviation = expanding.get(year)
        if year not in yields:
            deviation = None
        full_deviation = full.get(year) if year in yields else None
        loss = None if deviation is None else deviation <= PRIMARY_THRESHOLD
        fired_rain = rainfall_fired(total if year in rainfall else None)
        fired_yield = yield_fired(deviation, threshold)
        rows.append(
            {
                "year": year,
                "rainfall_mm": None if year not in rainfall else total,
                "rainfall_fired": fired_rain,
                "yield_deviation_pct": deviation,
                "full_sample_deviation_pct": full_deviation,
                "yield_fired": fired_yield,
                "loss_year": loss,
                "in_evaluation": fired_rain is not None and deviation is not None,
            }
        )
    return rows


def _times(count: int) -> str:
    return f"{count} time" if count == 1 else f"{count} times"


def _years(count: int) -> str:
    return f"{count} evaluation year" if count == 1 else f"{count} evaluation years"


def _not_loss(count: int) -> str:
    if count == 1:
        return "1 evaluation year that was not a loss year"
    return f"{count} evaluation years that were not loss years"


def _findings(rows: list[dict], rainfall: dict, yield_summary: dict, threshold: int) -> list[str]:
    evaluation = [row for row in rows if row["in_evaluation"]]
    differ = sum(
        1
        for row in evaluation
        if row["full_sample_deviation_pct"] is not None and row["full_sample_deviation_pct"] != row["yield_deviation_pct"]
    )
    span = ""
    if evaluation:
        span = f" The evaluation years in this file run from {evaluation[0]['year']} to {evaluation[-1]['year']}."
    lines = [
        (
            f"Over {_years(rainfall['evaluation_years'])}, the rainfall trigger fired "
            f"{_times(rainfall['times_fired'])} and the yield trigger fired {_times(yield_summary['times_fired'])}.{span} "
            "A year with rainfall but no expanding-window trend stays in the table and is left out of these counts."
        ),
        (
            f"Loss years, an expanding-window deviation of {PRIMARY_THRESHOLD}% or lower: {rainfall['loss_years']}. "
            f"The rainfall trigger fired in {rainfall['hits']} of them and did not fire in {rainfall['misses']}. "
            f"It also fired in {_not_loss(rainfall['paid_without_loss'])}."
        ),
        (
            f"At the {threshold}% cut, the yield trigger fired in {yield_summary['hits']} loss years "
            f"and did not fire in {yield_summary['misses']}. "
            f"It also fired in {_not_loss(yield_summary['paid_without_loss'])}."
        ),
    ]
    if threshold == PRIMARY_THRESHOLD:
        lines.append(
            "At the -10% cut the yield trigger and the loss label are the same rule, "
            "so that trigger's misses on this label are zero by construction. "
            "The -5% and -15% cuts are different rules from the loss label."
        )
    outside = [row["year"] for row in rows if row["rainfall_fired"] is True and not row["in_evaluation"]]
    if outside:
        listed = ", ".join(str(year) for year in outside)
        lines.append(
            f"The rainfall trigger also fired in {listed}. "
            "Those years have no expanding-window trend, so they stay out of the counts above."
        )
    if differ == 0:
        lines.append("On this file the full-sample deviation and the expanding-window deviation match in every evaluation year.")
    else:
        lines.append(
            f"On this file the full-sample deviation and the expanding-window deviation differ in {differ} evaluation years."
        )
    return lines


def _pack(rows: list[dict], threshold: int) -> dict:
    rainfall = _metrics(rows, "rainfall_fired")
    yielded = _metrics(rows, "yield_fired")
    return {
        "threshold": threshold,
        "summary": {"rainfall": rainfall, "yield": yielded},
        "findings": _findings(rows, rainfall, yielded, threshold),
    }


def build_comparison(rainfall: dict[int, float | None], yields: dict[int, float], threshold: int = PRIMARY_THRESHOLD) -> dict:
    if threshold not in THRESHOLDS:
        raise ValueError("threshold must be -5, -10, or -15")
    rows = _rows(rainfall, yields, threshold)
    primary = _pack(rows, threshold)
    sensitivity = {}
    for cut in THRESHOLDS:
        cut_rows = rows if cut == threshold else _rows(rainfall, yields, cut)
        sensitivity[str(cut)] = _pack(cut_rows, cut)["summary"]
    return {
        "threshold": threshold,
        "thresholds": list(THRESHOLDS),
        "primary_threshold": PRIMARY_THRESHOLD,
        "trend_method": "expanding window fitted on prior years only, minimum 8 prior years",
        "sensitivity_trend_method": "full-sample straight line fitted on every wet-season yield",
        "rainfall_rule": "season rainfall strictly below 1,363.0 mm",
        "yield_rule": f"expanding-window deviation <= {threshold}%",
        "loss_rule": "expanding-window deviation <= -10%",
        "rows": rows,
        "summary": primary["summary"],
        "sensitivity": sensitivity,
        "findings": primary["findings"],
        "notes": list(NOTES),
        "label": LABEL,
        "sources": list(SOURCES),
    }
