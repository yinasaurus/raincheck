"""Rainfed versus irrigated check. The rules are docs/rainfed_check_plan.txt.

Nothing here is an input to the demo, the oracle, the contract, or the tiers.
No model is fitted.
"""

from __future__ import annotations

import csv
import random
from collections import defaultdict
from datetime import date, timedelta

from validation.analyze import _percentile, median, spearman

MIN_PRIOR_YEARS = 8
MIN_PAIRS = 3
DRAWS = 2000
SEED = 1363
MIN_DEFINED_RESAMPLES = 1000
PRIMARY_LOSS = -10
SENSITIVITY_LOSS = -15
PRIMARY_CUT = 80
SENSITIVITY_CUTS = (70, 75, 85)
JUNE_OCTOBER = (6, 1, 10, 31)
JULY_NOVEMBER = (7, 1, 11, 30)

SUPPORT = "rainfall shortfall tracks yield loss in rainfed provinces"
MIXED = "mixed"
NOT_SUPPORTED = "not supported"

GROUP_A = (
    "Tawi-tawi",
    "Sulu",
    "Samar",
    "Northern Samar",
    "Masbate",
    "Guimaras",
    "Lanao del Sur",
    "Maguindanao del Sur",
    "Capiz",
    "Eastern Samar",
    "Marinduque",
    "Zamboanga Sibugay",
    "Zamboanga del Norte",
    "Iloilo",
    "Catanduanes",
    "Bohol",
    "Romblon",
    "Palawan",
    "Aklan",
    "Antique",
)
GROUP_B = (
    "Camiguin",
    "Biliran",
    "Bataan",
    "Laguna",
    "Nueva Vizcaya",
    "Davao del Sur",
    "Isabela",
    "Pampanga",
    "Aurora",
    "Davao del Norte",
    "Kalinga",
    "Misamis Occidental",
    "Misamis Oriental",
    "Ifugao",
    "Cebu",
    "Siquijor",
    "Tarlac",
    "Quirino",
    "Bukidnon",
    "Southern Leyte",
)
POLYGON_NAME = {
    "Tawi-tawi": "Tawi-Tawi",
    "Samar": "Samar (Western Samar)",
}

CHECK_NAMES = (
    "group A lift",
    "group A median Spearman",
    "group A minus group B lift",
    "group A minus group B median Spearman",
)


def polygon_name(province: str) -> str:
    return POLYGON_NAME.get(province, province)


def expanding_percent(totals: dict[int, float], year: int, min_prior: int = MIN_PRIOR_YEARS) -> float | None:
    """Season total as a percentage of the mean of earlier years only."""
    if year not in totals:
        return None
    prior = [totals[item] for item in sorted(totals) if item < year]
    if len(prior) < min_prior:
        return None
    mean = sum(prior) / len(prior)
    if mean == 0:
        return None
    return 100.0 * totals[year] / mean


def window_dates(year: int, window: tuple[int, int, int, int]) -> list[str]:
    start = date(year, window[0], window[1])
    end = date(year, window[2], window[3])
    days = []
    cursor = start
    while cursor <= end:
        days.append(cursor.isoformat())
        cursor += timedelta(days=1)
    return days


def season_total(by_date: dict[str, float | None], year: int, window: tuple[int, int, int, int]) -> float | None:
    """Sum of the window. A missing day leaves the season unscored."""
    total = 0.0
    for day in window_dates(year, window):
        value = by_date.get(day)
        if value is None:
            return None
        total += float(value)
    return total


def write_daily_csv(path, rows: list[dict]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=["province", "date", "precipitation_mm"])
        writer.writeheader()
        for row in rows:
            value = row["precipitation_mm"]
            writer.writerow(
                {
                    "province": row["province"],
                    "date": row["date"],
                    "precipitation_mm": "" if value is None else value,
                }
            )


def read_daily_csv(path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None or [item.strip() for item in reader.fieldnames] != [
            "province",
            "date",
            "precipitation_mm",
        ]:
            raise ValueError("daily csv columns must be province, date, precipitation_mm")
        found = []
        seen = set()
        for row in reader:
            day = row["date"].strip()
            key = (row["province"].strip(), day)
            if key in seen:
                raise ValueError(f"duplicate daily row for {key[0]} on {day}")
            seen.add(key)
            raw = row["precipitation_mm"].strip()
            found.append(
                {
                    "province": key[0],
                    "date": day,
                    "precipitation_mm": None if raw == "" else float(raw),
                }
            )
    return found


def ring_centroid(ring: list) -> tuple[float, tuple[float, float] | None]:
    points = ring[:-1] if ring and ring[0] == ring[-1] else list(ring)
    if len(points) < 3:
        return 0.0, None
    area = 0.0
    cx = 0.0
    cy = 0.0
    for index, point in enumerate(points):
        x1, y1 = float(point[0]), float(point[1])
        x2, y2 = float(points[(index + 1) % len(points)][0]), float(points[(index + 1) % len(points)][1])
        cross = x1 * y2 - x2 * y1
        area += cross
        cx += (x1 + x2) * cross
        cy += (y1 + y2) * cross
    area *= 0.5
    if area == 0:
        return 0.0, None
    return area, (cx / (6 * area), cy / (6 * area))


def geometry_centroid(geometry: dict) -> tuple[float, float]:
    """Shoelace centroid of the exterior ring with the largest absolute area."""
    kind = geometry["type"]
    if kind == "Polygon":
        parts = [geometry["coordinates"]]
    elif kind == "MultiPolygon":
        parts = geometry["coordinates"]
    else:
        raise ValueError(f"unsupported geometry {kind}")
    best_area = -1.0
    best = None
    for part in parts:
        area, centroid = ring_centroid(part[0])
        if centroid is None:
            continue
        if abs(area) > best_area:
            best_area = abs(area)
            best = centroid
    if best is None:
        raise ValueError("polygon has no exterior ring")
    return round(best[0], 4), round(best[1], 4)


def fire_rate(rows: list[dict]) -> float | None:
    if not rows:
        return None
    return sum(1 for row in rows if row["fired"]) / len(rows)


def loss_rate(rows: list[dict]) -> float | None:
    if not rows:
        return None
    return sum(1 for row in rows if row["loss"]) / len(rows)


def lift(rows: list[dict]) -> float | None:
    """P(loss | fired) / P(loss). Undefined when nothing fired or nothing was a loss."""
    if not rows:
        return None
    losses = sum(1 for row in rows if row["loss"])
    fired = [row for row in rows if row["fired"]]
    if losses == 0 or not fired:
        return None
    given = sum(1 for row in fired if row["loss"]) / len(fired)
    return given / (losses / len(rows))


def hit_and_miss(rows: list[dict]) -> tuple[float | None, float | None]:
    losses = [row for row in rows if row["loss"]]
    if not losses:
        return None, None
    hits = sum(1 for row in losses if row["fired"]) / len(losses)
    return hits, 1 - hits


def paired_spearman(percentages: list[float], deviations: list[float]) -> float | None:
    value = spearman(percentages, deviations)
    return value


def median_spearman(rows: list[dict]) -> float | None:
    by_province: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        by_province[row["province"]].append(row)
    values = []
    for group in by_province.values():
        value = paired_spearman(
            [item["percent"] for item in group],
            [float(item["deviation"]) for item in group],
        )
        if value is not None:
            values.append(value)
    return median(values)


def year_draws(years: list[int], draws: int = DRAWS, seed: int = SEED) -> list[list[int]]:
    """Draw calendar years with replacement. Provinces of a year stay together."""
    pool = sorted(set(years))
    if not pool:
        return []
    picker = random.Random(seed)
    return [[picker.choice(pool) for _ in range(len(pool))] for _ in range(draws)]


def _expand(rows: list[dict], draw: list[int]) -> list[dict]:
    by_year: dict[int, list[dict]] = defaultdict(list)
    for row in rows:
        by_year[row["year"]].append(row)
    return [row for year in draw for row in by_year.get(year, [])]


def _interval(values: list[float], min_defined: int = MIN_DEFINED_RESAMPLES) -> tuple[float, float] | None:
    if len(values) < min_defined:
        return None
    ordered = sorted(values)
    return _percentile(ordered, 0.025), _percentile(ordered, 0.975)


def resampled_lifts(rows_a: list[dict], rows_b: list[dict], draws: int = DRAWS, seed: int = SEED) -> list[float | None]:
    """Lift on group A after each shared year draw. None where the draw has no lift."""
    years = [row["year"] for row in rows_a] + [row["year"] for row in rows_b]
    return [lift(_expand(rows_a, draw)) for draw in year_draws(years, draws, seed)]


def resample(
    rows_a: list[dict],
    rows_b: list[dict],
    statistic,
    draws: int = DRAWS,
    seed: int = SEED,
    min_defined: int = MIN_DEFINED_RESAMPLES,
) -> dict:
    """One shared sequence of year draws, applied to both groups."""
    years = [row["year"] for row in rows_a] + [row["year"] for row in rows_b]
    draws_made = year_draws(years, draws, seed)
    point_a = statistic(rows_a)
    point_b = statistic(rows_b)
    samples_a = []
    samples_b = []
    samples_diff = []
    dropped = 0
    for draw in draws_made:
        value_a = statistic(_expand(rows_a, draw))
        value_b = statistic(_expand(rows_b, draw))
        if value_a is None or value_b is None:
            dropped += 1
            if value_a is not None:
                samples_a.append(value_a)
            if value_b is not None:
                samples_b.append(value_b)
            continue
        samples_a.append(value_a)
        samples_b.append(value_b)
        samples_diff.append(value_a - value_b)
    return {
        "a": point_a,
        "b": point_b,
        "difference": None if point_a is None or point_b is None else point_a - point_b,
        "interval_a": _interval(samples_a, min_defined),
        "interval_b": _interval(samples_b, min_defined),
        "interval_difference": _interval(samples_diff, min_defined),
        "defined_a": len(samples_a),
        "defined_b": len(samples_b),
        "defined_difference": len(samples_diff),
        "dropped_difference": dropped,
        "draws": len(draws_made),
    }


def _side(interval: tuple[float, float] | None, null: float) -> str:
    if interval is None:
        return "undefined"
    low, high = interval
    if low > null:
        return "above"
    if high < null:
        return "below"
    return "includes"


def decision(lift_interval, spearman_interval, lift_difference_interval, spearman_difference_interval) -> dict:
    """The four checks written in the plan. A reversed sign is not support."""
    sides = (
        _side(lift_interval, 1),
        _side(spearman_interval, 0),
        _side(lift_difference_interval, 0),
        _side(spearman_difference_interval, 0),
    )
    cleared = [name for name, side in zip(CHECK_NAMES, sides) if side == "above"]
    reversed_checks = [name for name, side in zip(CHECK_NAMES, sides) if side == "below"]
    if len(cleared) == 4:
        outcome = SUPPORT
    elif cleared:
        outcome = MIXED
    else:
        outcome = NOT_SUPPORTED
    return {"outcome": outcome, "cleared": cleared, "reversed": reversed_checks}


def with_flags(rows: list[dict], cut: float, loss_threshold: int) -> list[dict]:
    flagged = []
    for row in rows:
        flagged.append(
            {
                **row,
                "fired": row["percent"] < cut,
                "loss": row["deviation"] <= loss_threshold,
            }
        )
    return flagged
