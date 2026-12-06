"""Fetch the 40 centroids and write docs/rainfed_check_results.txt.

The rules are the committed plan. This script does not fit a model and does not
change the demo. From backend/:

  .\\.venv\\Scripts\\python.exe scripts\\run_rainfed_check.py
"""

from __future__ import annotations

import json
import sys
import time
import urllib.parse
import urllib.request
from datetime import date, timedelta
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from validation.rainfed_check import (
    GROUP_A,
    GROUP_B,
    JULY_NOVEMBER,
    JUNE_OCTOBER,
    PRIMARY_CUT,
    PRIMARY_LOSS,
    SENSITIVITY_CUTS,
    SENSITIVITY_LOSS,
    decision,
    expanding_percent,
    fire_rate,
    geometry_centroid,
    hit_and_miss,
    lift,
    loss_rate,
    median_spearman,
    polygon_name,
    read_daily_csv,
    resample,
    season_total,
    with_flags,
    write_daily_csv,
)
from validation.trigger_compare import expanding_deviation

ROOT = BACKEND.parent
PSA = BACKEND / "data" / "panel" / "raw" / "psa"
GEO = BACKEND / "data" / "panel" / "raw" / "boundaries" / "provinces.geojson"
CACHE = BACKEND / "data" / "panel" / "raw" / "open_meteo"
HARVEST = BACKEND / "data" / "harvest" / "nueva_ecija_palay.json"
OUT = ROOT / "docs" / "rainfed_check_results.txt"
ARCHIVE = "https://archive-api.open-meteo.com/v1/archive"
START = date(2001, 1, 1)
END = date(2025, 12, 31)
GAP_SECONDS = 8
EXPECTED_LOSSES = {2009, 2010, 2011, 2015, 2016}


def _meta(path: Path) -> dict[str, dict[str, str]]:
    raw = json.loads(path.read_text(encoding="utf-8-sig"))
    return {
        variable["code"]: dict(zip(variable["values"], variable["valueTexts"]))
        for variable in raw["variables"]
    }


def _cells(path: Path, index: dict[str, dict[str, str]]) -> dict[tuple, float]:
    raw = json.loads(path.read_text(encoding="utf-8-sig"))
    codes = [column["code"] for column in raw["columns"] if column.get("type") != "c"]
    found = {}
    for row in raw["data"]:
        keys = dict(zip(codes, row["key"]))
        raw_value = str(row["values"][0]).replace(",", "").strip()
        try:
            value = float(raw_value)
        except ValueError:
            continue
        crop = index["Ecosystem/Croptype"][keys["Ecosystem/Croptype"]]
        place = index["Geolocation"][keys["Geolocation"]].lstrip(".")
        year = int(index["Year"][keys["Year"]])
        period = index["Period"][keys["Period"]]
        found[(crop, place, year, period)] = value
    return found


def semester2_yields() -> dict[str, dict[int, float]]:
    area = _cells(PSA / "area.json", _meta(PSA / "0022E4EAHC0_meta.json"))
    production = _cells(PSA / "production.json", _meta(PSA / "0012E4EVCP0_meta.json"))
    yields: dict[str, dict[int, float]] = {}
    for key, harvested in area.items():
        crop, place, year, period = key
        if crop != "Palay" or period != "Semester 2" or not 2001 <= year <= 2025:
            continue
        if harvested <= 0 or key not in production:
            continue
        yields.setdefault(place, {})[year] = round(production[key] / harvested, 2)
    return yields


def check_nueva_ecija(yields: dict[str, dict[int, float]]) -> list[int]:
    deviation = expanding_deviation(yields["Nueva Ecija"])
    losses = sorted(year for year, value in deviation.items() if value is not None and value <= -10)
    if set(losses) != EXPECTED_LOSSES:
        raise SystemExit(f"Nueva Ecija loss years are {losses}, not the five years in the feasibility note")
    return losses


def centroids() -> dict[str, tuple[float, float]]:
    raw = json.loads(GEO.read_text(encoding="utf-8"))
    by_name = {}
    for feature in raw["features"]:
        name = feature["properties"]["ADM2_EN"]
        by_name[name] = geometry_centroid(feature["geometry"])
    found = {}
    for province in GROUP_A + GROUP_B:
        polygon = polygon_name(province)
        if polygon not in by_name:
            raise SystemExit(f"no polygon for {province} ({polygon})")
        found[province] = by_name[polygon]
    return found


def _days() -> list[str]:
    found = []
    cursor = START
    while cursor <= END:
        found.append(cursor.isoformat())
        cursor += timedelta(days=1)
    return found


def _slug(province: str) -> str:
    return "".join(character.lower() if character.isalnum() else "_" for character in province).strip("_")


def _cache_path(province: str) -> Path:
    return CACHE / f"{_slug(province)}.csv"


def _cache_complete(province: str) -> bool:
    path = _cache_path(province)
    if not path.exists():
        return False
    rows = read_daily_csv(path)
    present = {row["date"] for row in rows if row["province"] == province}
    return present.issuperset(_days())


def _request(latitude: float, longitude: float, start: date, end: date) -> dict[str, float | None]:
    params = urllib.parse.urlencode(
        {
            "latitude": latitude,
            "longitude": longitude,
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            "daily": "precipitation_sum",
            "timezone": "Asia/Manila",
        }
    )
    request = urllib.request.Request(
        f"{ARCHIVE}?{params}",
        headers={"User-Agent": "RainCheck/0.1 (educational; non-commercial research)"},
    )
    with urllib.request.urlopen(request, timeout=180) as response:
        payload = json.loads(response.read().decode("utf-8"))
    daily = payload.get("daily") or {}
    times = daily.get("time") or []
    amounts = daily.get("precipitation_sum") or []
    if not times:
        raise RuntimeError(f"Open-Meteo returned no days for {start} to {end}")
    return {day: None if amount is None else float(amount) for day, amount in zip(times, amounts)}


def _fetch_province(province: str, point: tuple[float, float], last_request: list[float]) -> str:
    if _cache_complete(province):
        return "cache"
    spans = [(START, END)]
    try:
        _pause(last_request)
        by_date = _request(point[1], point[0], START, END)
        how = "one request"
    except Exception:
        by_date = {}
        spans = []
        cursor = START
        while cursor <= END:
            chunk_end = min(date(cursor.year + 4, 12, 31), END)
            _pause(last_request)
            by_date.update(_request(point[1], point[0], cursor, chunk_end))
            spans.append((cursor, chunk_end))
            cursor = chunk_end + timedelta(days=1)
        how = "five-year chunks after the full span was refused"
    rows = [
        {"province": province, "date": day, "precipitation_mm": by_date.get(day)}
        for day in _days()
    ]
    CACHE.mkdir(parents=True, exist_ok=True)
    write_daily_csv(_cache_path(province), rows)
    if not _cache_complete(province):
        raise SystemExit(f"{province} is still missing a day after {how}")
    return how


def _pause(last_request: list[float]) -> None:
    if last_request:
        remaining = GAP_SECONDS - (time.time() - last_request[0])
        if remaining > 0:
            time.sleep(remaining)
    last_request[:] = [time.time()]


def totals_for(province: str, window: tuple[int, int, int, int]) -> dict[int, float]:
    by_date = {row["date"]: row["precipitation_mm"] for row in read_daily_csv(_cache_path(province))}
    found = {}
    for year in range(2001, 2026):
        total = season_total(by_date, year, window)
        if total is not None:
            found[year] = total
    return found


def scored(yields: dict[str, dict[int, float]], totals: dict[str, dict[int, float]], group: str, names: tuple[str, ...]) -> list[dict]:
    rows = []
    for province in names:
        deviation = expanding_deviation(yields[province])
        for year, value in deviation.items():
            if value is None:
                continue
            percent = expanding_percent(totals[province], year)
            if percent is None:
                continue
            rows.append(
                {
                    "province": province,
                    "group": group,
                    "year": year,
                    "percent": percent,
                    "deviation": value,
                }
            )
    return rows


def _num(value, digits: int = 4) -> str:
    if value is None:
        return "undefined"
    return f"{value:.{digits}f}"


def _interval(value) -> str:
    if value is None:
        return "not used (fewer than 1,000 defined resamples)"
    return f"{value[0]:.4f} to {value[1]:.4f}"


def _block(title: str, rows_a: list[dict], rows_b: list[dict], lift_result: dict, spearman_result: dict) -> list[str]:
    lines = [title]
    for label, rows, side in (("Group A", rows_a, "a"), ("Group B", rows_b, "b")):
        hits, misses = hit_and_miss(rows)
        lines.append(
            f"  {label}: scored {len(rows)}. "
            f"Fire rate {_num(fire_rate(rows))}. "
            f"Loss base rate {_num(loss_rate(rows))}. "
            f"Lift {_num(lift(rows))}, interval {_interval(lift_result[f'interval_{side}'])}. "
            f"Hit rate {_num(hits)}. Miss rate {_num(misses)}. "
            f"Median Spearman {_num(spearman_result[side])}, interval {_interval(spearman_result[f'interval_{side}'])}."
        )
    lines.append(
        f"  A minus B lift {_num(lift_result['difference'])}, interval {_interval(lift_result['interval_difference'])}. "
        f"Defined resamples {lift_result['defined_difference']} of {lift_result['draws']}; "
        f"dropped {lift_result['dropped_difference']}."
    )
    lines.append(
        f"  A minus B median Spearman {_num(spearman_result['difference'])}, "
        f"interval {_interval(spearman_result['interval_difference'])}. "
        f"Defined resamples {spearman_result['defined_difference']} of {spearman_result['draws']}; "
        f"dropped {spearman_result['dropped_difference']}."
    )
    return lines


def render(yields, points, fetch_notes, losses, primary_rows) -> str:
    rows_a, rows_b = primary_rows
    primary_lift = resample(with_flags(rows_a, PRIMARY_CUT, PRIMARY_LOSS), with_flags(rows_b, PRIMARY_CUT, PRIMARY_LOSS), lift)
    primary_spearman = resample(rows_a, rows_b, median_spearman)
    ruled = decision(
        primary_lift["interval_a"],
        primary_spearman["interval_a"],
        primary_lift["interval_difference"],
        primary_spearman["interval_difference"],
    )
    years = sorted({row["year"] for row in rows_a + rows_b})
    lines = [
        "Rainfed versus irrigated check. Results.",
        "Run from the rules in docs/rainfed_check_plan.txt (commit b9dfee460c214886d39af863dde1aa8df0d16b45). No threshold was moved after these numbers were read. No model was fitted.",
        "",
        "Outcome, in the words of the decision rule: " + ruled["outcome"] + ".",
        "Checks that cleared: " + (", ".join(ruled["cleared"]) if ruled["cleared"] else "none") + ".",
        "Checks with a reversed sign: " + (", ".join(ruled["reversed"]) if ruled["reversed"] else "none") + ".",
        "A reversed sign is not support.",
        "",
        "The effective sample is the year pool, not the province-season count. "
        f"Primary scored seasons: group A {len(rows_a)}, group B {len(rows_b)}. "
        f"Calendar years in the shared pool: {len(years)} ({years[0]}-{years[-1]})."
        if years
        else "No scored seasons.",
        "",
        "Groups. Mean Semester 2 rainfed share, as fixed in the plan. Group A is rainfed share at least 0.50. Group B is the 20 lowest shares among provinces with a yield series.",
        "Group A: " + ", ".join(GROUP_A) + ".",
        "Group B: " + ", ".join(GROUP_B) + ".",
        "PSA spells Tawi-Tawi as Tawi-tawi. The polygon names fixed in the plan are Tawi-Tawi and Samar (Western Samar).",
        "",
        "Code path. Nueva Ecija is not in either group. On this extract its Semester 2 expanding-window loss years at -10% are "
        + ", ".join(str(year) for year in losses)
        + ". Those are the five years named in docs/panel_feasibility.txt.",
        "",
        "Primary specification. June-October rainfall percentage, trigger strictly below 80, loss deviation -10% or lower.",
    ]
    flagged_a = with_flags(rows_a, PRIMARY_CUT, PRIMARY_LOSS)
    flagged_b = with_flags(rows_b, PRIMARY_CUT, PRIMARY_LOSS)
    lines.extend(_block("Primary", flagged_a, flagged_b, primary_lift, primary_spearman))
    lines.append("Province median uses each province with at least 3 scored pairs. Provinces left out of the median:")
    for label, rows in (("Group A", rows_a), ("Group B", rows_b)):
        defined = []
        missing = []
        by_province: dict[str, list] = {}
        for row in rows:
            by_province.setdefault(row["province"], []).append(row)
        for province in (GROUP_A if label == "Group A" else GROUP_B):
            group = by_province.get(province, [])
            value = median_spearman(group)
            if value is None:
                missing.append(f"{province} ({len(group)} pairs)")
            else:
                defined.append(f"{province} {value:.4f}")
        lines.append(f"  {label} defined: " + "; ".join(defined) + ".")
        lines.append(f"  {label} undefined: " + (", ".join(missing) if missing else "none") + ".")
    lines.append("")
    lines.append("Sensitivities. Reported only. They do not replace the primary decision.")
    for window_name, window in (("June-October", JUNE_OCTOBER), ("July-November", JULY_NOVEMBER)):
        base_a = scored(yields, points[window_name], "A", GROUP_A)
        base_b = scored(yields, points[window_name], "B", GROUP_B)
        spearman_result = primary_spearman if window_name == "June-October" else resample(base_a, base_b, median_spearman)
        for cut in (PRIMARY_CUT, *SENSITIVITY_CUTS):
            for loss_at in (PRIMARY_LOSS, SENSITIVITY_LOSS):
                if window_name == "June-October" and cut == PRIMARY_CUT and loss_at == PRIMARY_LOSS:
                    continue
                lift_result = resample(
                    with_flags(base_a, cut, loss_at),
                    with_flags(base_b, cut, loss_at),
                    lift,
                )
                lines.extend(
                    _block(
                        f"{window_name}, below {cut}, loss {loss_at}% or lower",
                        with_flags(base_a, cut, loss_at),
                        with_flags(base_b, cut, loss_at),
                        lift_result,
                        spearman_result,
                    )
                )
    lines.extend(
        [
            "",
            "Rainfall fetch. Open-Meteo archive, daily precipitation_sum, timezone Asia/Manila, 2001-01-01 through 2025-12-31. Requests were at least 8 seconds apart. The cache is backend/data/panel/raw/open_meteo/ and is gitignored.",
            "Weather data by Open-Meteo.com (https://open-meteo.com/), CC BY 4.0. The change made here is the sum of daily precipitation over the window. Free access is non-commercial.",
            "Yields: Philippine Statistics Authority OpenSTAT, CC BY 4.0, https://openstat.psa.gov.ph/Terms. Yield is production divided by harvested area, rounded to 0.01 tonnes per hectare.",
            "Centroids, longitude and latitude rounded to 4 decimal degrees:",
        ]
    )
    for province, point, how in fetch_notes:
        lines.append(f"  {province}: longitude {point[0]:.4f}, latitude {point[1]:.4f}. {how}.")
    lines.extend(
        [
            "",
            "Limitations. A centroid rainfall total is a crude stand-in for farm weather. The June-October window and Semester 2 (July-December) are different calendars, and the July-November sensitivity does not remove that. Several province rows change geography; Sulu and Siquijor end in 2023, and Maguindanao del Sur may not be the same area across the split. Losses from typhoons, pests, and other causes are inside the yield label. The rainfed share is harvested area, not an irrigation-service inventory, and no other irrigation data is used. No model is fitted.",
            "The year pool is sorted ascending before the draws. That order is the stable reading of the plan's year pool, and it was written before these intervals were read.",
        ]
    )
    return "\n".join(lines) + "\n"


def main() -> int:
    yields = semester2_yields()
    losses = check_nueva_ecija(yields)
    points = centroids()
    last_request: list[float] = []
    fetch_notes = []
    for province in GROUP_A + GROUP_B:
        how = _fetch_province(province, points[province], last_request)
        fetch_notes.append((province, points[province], how))
        print(f"{province}: {how}", flush=True)
    by_window = {}
    for name, window in (("June-October", JUNE_OCTOBER), ("July-November", JULY_NOVEMBER)):
        by_window[name] = {province: totals_for(province, window) for province in GROUP_A + GROUP_B}
    primary = (
        scored(yields, by_window["June-October"], "A", GROUP_A),
        scored(yields, by_window["June-October"], "B", GROUP_B),
    )
    OUT.write_text(render(yields, by_window, fetch_notes, losses, primary), encoding="utf-8")
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
