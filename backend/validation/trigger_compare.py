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
DEFINES_LABEL = "n/a: this trigger defines the loss label"
FORBIDDEN_WORDS = ("better", "outperforms", "validated", "proves", "supports", "catches", "accurate")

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


def _list_years(years: list[int]) -> str:
    if len(years) == 1:
        return str(years[0])
    if len(years) == 2:
        return f"{years[0]} and {years[1]}"
    return ", ".join(str(year) for year in years[:-1]) + f", and {years[-1]}"


def _about_ten(fired: int, total: int) -> str:
    if total <= 0:
        return "no evaluated seasons"
    tenths = round(fired * 10 / total)
    return f"about {tenths} of 10 evaluated seasons"


def _trend_phrase(deviation: int | None) -> str:
    if deviation is None:
        return "yield deviation not available"
    if deviation > 0:
        return "yield above trend"
    if deviation < 0:
        return "yield below trend"
    return "yield at the trend"


def _low_yield_outside_window(row: dict) -> bool | None:
    """Inside the window, the loss label. Outside it, the full-sample trend."""
    if row["in_evaluation"]:
        return row["loss_year"]
    full = row["full_sample_deviation_pct"]
    if full is None:
        return None
    return full <= PRIMARY_THRESHOLD


def _fired_set_note(rows: list[dict], threshold: int) -> str | None:
    if threshold == PRIMARY_THRESHOLD:
        return None
    evaluation = [row for row in rows if row["in_evaluation"]]
    fired = [row["year"] for row in evaluation if row["yield_fired"] is True]
    loss = [row["year"] for row in evaluation if row["loss_year"] is True]
    added = [year for year in fired if year not in loss]
    left_out = [year for year in loss if year not in fired]
    unchanged = "The loss label is unchanged: an expanding-window deviation of -10% or lower."
    if not added and not left_out:
        return f"At {threshold}% the fired set is the same years as at -10%. {unchanged}"
    parts = []
    if added:
        parts.append(f"adds {_list_years(added)}")
    if left_out:
        parts.append(f"leaves out {_list_years(left_out)}")
    return f"At {threshold}% the fired set {' and '.join(parts)}. {unchanged}"


def _shows(rows: list[dict], rainfall: dict) -> list[str]:
    evaluation = [row for row in rows if row["in_evaluation"]]
    if not evaluation:
        return ["No year in this file has both a rainfall total and an expanding-window trend."]
    first, last = evaluation[0]["year"], evaluation[-1]["year"]
    fired = [row for row in evaluation if row["rainfall_fired"] is True]
    if not fired:
        fired_bit = "the rainfall rule did not fire"
    elif len(fired) == 1:
        row = fired[0]
        fired_bit = f"the rainfall rule fired once ({row['year']}, {_trend_phrase(row['yield_deviation_pct'])})"
    else:
        detail = ", ".join(f"{row['year']} ({_trend_phrase(row['yield_deviation_pct'])})" for row in fired)
        fired_bit = f"the rainfall rule fired {len(fired)} times ({detail})"
    loss_count = len([row for row in evaluation if row["loss_year"] is True])
    if rainfall["hits"] == 0:
        loss_bit = f"in none of the {loss_count} years with yield 10% or more below trend"
    else:
        loss_bit = f"in {rainfall['hits']} of the {loss_count} years with yield 10% or more below trend"
    lines = [f"In the {len(evaluation)} evaluated seasons ({first}-{last}) {fired_bit} and {loss_bit}."]
    with_rain = [row for row in rows if row["rainfall_fired"] is not None]
    fired_all = [row for row in with_rain if row["rainfall_fired"] is True]
    low = [row for row in fired_all if _low_yield_outside_window(row) is True]
    unknown = [row for row in fired_all if _low_yield_outside_window(row) is None]
    if low:
        low_bit = f"{len(low)} in a low-yield year"
    elif unknown:
        low_bit = "a low-yield check is not available for every fired year"
    else:
        low_bit = "none in a low-yield year"
    lines.append(f"Across all {len(with_rain)} seasons it fired in {len(fired_all)}, {low_bit}.")
    outside = [row["year"] for row in fired_all if not row["in_evaluation"]]
    if outside:
        verb = "sits" if len(outside) == 1 else "sit"
        lines.append(
            f"{_list_years(outside)} {verb} outside the expanding-window evaluation. "
            "For those years the full-sample trend is the sensitivity check."
        )
    return lines


def _loss_sets_match(rows: list[dict]) -> tuple[bool, int, int]:
    evaluation = [row for row in rows if row["in_evaluation"]]
    expanding = {row["year"] for row in evaluation if row["loss_year"] is True}
    full = {
        row["year"]
        for row in evaluation
        if row["full_sample_deviation_pct"] is not None and row["full_sample_deviation_pct"] <= PRIMARY_THRESHOLD
    }
    differ = sum(
        1
        for row in evaluation
        if row["full_sample_deviation_pct"] is not None and row["full_sample_deviation_pct"] != row["yield_deviation_pct"]
    )
    return expanding == full, differ, len(evaluation)


def _does_not_show(rows: list[dict], yield_summary: dict, threshold: int) -> list[str]:
    same, differ, count = _loss_sets_match(rows)
    loss_count = yield_summary["loss_years"]
    if threshold == PRIMARY_THRESHOLD:
        opening = (
            "This does not show how a yield trigger would perform. "
            "It pays in those years by definition, because the rule and the loss label are the same."
        )
    else:
        opening = "This does not show how a yield trigger would perform. " + (_fired_set_note(rows, threshold) or "")
    if same:
        trend = (
            f"The trend method changes the deviations (differences in {differ} of {count} years) "
            f"while the {loss_count} loss years stay the same under both trends."
        )
    else:
        trend = (
            f"The trend method changes the deviations (differences in {differ} of {count} years). "
            "The loss years are not the same set under both trends."
        )
    return [
        opening,
        (
            "At this cut the yield trigger would have fired in "
            f"{_about_ten(yield_summary['times_fired'], yield_summary['evaluation_years'])}."
        ),
        "It pays only after the survey data is published. The lag is not measured here.",
        "It depends on a province-level government survey, not one farm.",
        "It counts losses from any cause, including losses that are not from the weather.",
        "The yield period may not match the June to October rainfall window. Wet-season yield in this file is the July to December harvest.",
        trend,
        "This is an exploration on the same small dataset. It is not a validation.",
    ]


def _yield_view(raw: dict, threshold: int) -> dict:
    defines = threshold == PRIMARY_THRESHOLD
    return {
        "evaluation_years": raw["evaluation_years"],
        "times_fired": raw["times_fired"],
        "fire_rate": raw["fire_rate"],
        "loss_years": raw["loss_years"],
        "hits": None,
        "misses": None,
        "paid_without_loss": None,
        "miss_rate": DEFINES_LABEL if defines else None,
        "performance": DEFINES_LABEL if defines else None,
    }


def _pack(rows: list[dict], threshold: int) -> dict:
    rainfall = _metrics(rows, "rainfall_fired")
    raw_yield = _metrics(rows, "yield_fired")
    shows = _shows(rows, rainfall)
    does_not_show = _does_not_show(rows, raw_yield, threshold)
    return {
        "summary": {"rainfall": rainfall, "yield": _yield_view(raw_yield, threshold)},
        "shows": shows,
        "does_not_show": does_not_show,
        "findings": shows + does_not_show,
        "fired_set_note": _fired_set_note(rows, threshold),
    }


def comparison_text(body: dict) -> str:
    """Every sentence this comparison shows, for the wording check."""
    parts = [body.get("label", ""), body.get("fired_set_note") or ""]
    for key in ("findings", "shows", "does_not_show", "notes"):
        parts.extend(body.get(key) or [])
    yield_summary = body.get("summary", {}).get("yield", {})
    parts.append(str(yield_summary.get("performance") or ""))
    parts.append(str(yield_summary.get("miss_rate") or ""))
    return "\n".join(parts)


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
        "shows": primary["shows"],
        "does_not_show": primary["does_not_show"],
        "findings": primary["findings"],
        "fired_set_note": primary["fired_set_note"],
        "notes": list(NOTES),
        "label": LABEL,
        "sources": list(SOURCES),
    }
