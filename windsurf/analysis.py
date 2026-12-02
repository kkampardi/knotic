"""Windsurf-specific calculations. Pure functions, no network access.

Author: PyCat
"""
from __future__ import annotations

import math
import statistics

COMPASS = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
           "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]

# Upper limit (exclusive, knots) of Beaufort 0..11; anything above is 12.
_BEAUFORT_LIMITS_KN = [1, 4, 7, 11, 17, 22, 28, 34, 41, 48, 56, 64]

SHORE_LABELS = {
    "onshore": "Onshore (from the sea)",
    "cross_on": "Cross-onshore",
    "cross": "Cross-shore (along the beach)",
    "cross_off": "Cross-offshore",
    "offshore": "Offshore (blows out to sea!)",
}


def beaufort(knots: float) -> int:
    for force, limit in enumerate(_BEAUFORT_LIMITS_KN):
        if knots < limit:
            return force
    return 12


def compass(degrees: float) -> str:
    return COMPASS[round((degrees % 360) / 22.5) % 16]


def angle_diff(a: float, b: float) -> float:
    """Smallest absolute difference between two bearings (0..180)."""
    d = abs(a - b) % 360
    return 360 - d if d > 180 else d


def circular_mean(angles: list[float | None]) -> float | None:
    """Average of bearings (so that 350° and 10° average to 0°, not 180°)."""
    values = [a for a in angles if a is not None]
    if not values:
        return None
    s = sum(math.sin(math.radians(a)) for a in values)
    c = sum(math.cos(math.radians(a)) for a in values)
    if abs(s) < 1e-9 and abs(c) < 1e-9:  # exactly opposite directions
        return values[0]
    # Rounding first avoids float noise turning -0.0000001° into 359.9999999°.
    return round(math.degrees(math.atan2(s, c)), 6) % 360


def shore_relation(wind_from: float, sea_bearing: float) -> str:
    """Wind direction relative to the beach.

    sea_bearing: compass direction you face when standing on the beach
    looking at the sea. Wind *from* that direction blows onshore.
    """
    d = angle_diff(wind_from, sea_bearing)
    if d <= 30:
        return "onshore"
    if d <= 67.5:
        return "cross_on"
    if d <= 112.5:
        return "cross"
    if d <= 150:
        return "cross_off"
    return "offshore"


def model_agreement(winds: list[float]) -> tuple[str | None, float | None]:
    """How much the weather models agree on wind speed.

    Uses the standard deviation (knots): under 2 = high, under 4 = medium,
    otherwise low. Needs at least two models.
    """
    if len(winds) < 2:
        return None, None
    sd = statistics.pstdev(winds)
    if sd < 2:
        return "high", sd
    if sd < 4:
        return "medium", sd
    return "low", sd


# Windsurf styles. Each one changes the suggested gear:
#   sail_factor: × the freeride sail size (race rigs bigger, wave smaller)
#   sail_limits: smallest / biggest sail that makes sense (m²)
#   min_wind:    below this (knots) the style isn't really on
#   boards:      by average wind (knots): (upper limit, type, litres above body weight)
STYLES = {
    "freeride": {
        "label": "Freeride", "sail_factor": 1.0, "sail_limits": (3.0, 10.0), "min_wind": 12,
        "too_light": "Light for planing — biggest sail you own, or bring the foil",
        "boards": [
            (8, "Longboard / SUP or foil", (100, 140)),
            (12, "Big freeride or foil", (80, 110)),
            (16, "Freeride", (60, 80)),
            (22, "Freeride / freemove", (40, 60)),
            (28, "Freestyle-wave", (20, 40)),
            (999, "Wave", (0, 20)),
        ],
    },
    "race": {
        "label": "Race", "sail_factor": 1.15, "sail_limits": (5.0, 12.0), "min_wind": 10,
        "too_light": "Pumping-only conditions — race foil or formula with the biggest sail",
        "boards": [
            (8, "Foil race / longboard", (80, 120)),
            (12, "Formula / foil race", (80, 120)),
            (18, "Large slalom", (40, 60)),
            (25, "Medium slalom", (20, 40)),
            (999, "Small slalom", (10, 25)),
        ],
    },
    "freestyle": {
        "label": "Freestyle", "sail_factor": 0.9, "sail_limits": (3.5, 6.5), "min_wind": 15,
        "too_light": "Too light for most tricks — practise light-wind freestyle (duck jibes, spins)",
        "boards": [
            (8, "Longboard / SUP or foil", (100, 140)),
            (14, "Big freestyle", (40, 60)),
            (20, "Freestyle", (20, 35)),
            (999, "Small freestyle", (10, 25)),
        ],
    },
    "wave": {
        "label": "Wave", "sail_factor": 0.85, "sail_limits": (3.0, 6.0), "min_wind": 15,
        "too_light": "Too light for wave sailing — a bigger onshore board helps",
        "boards": [
            (8, "Longboard / SUP or foil", (100, 140)),
            (16, "Big wave / onshore", (15, 35)),
            (24, "Wave", (5, 20)),
            (999, "Small wave", (-5, 10)),
        ],
    },
}
DEFAULT_STYLE = "freeride"


def sail_size(knots: float, weight_kg: float, style: str = DEFAULT_STYLE) -> float | None:
    """Rule-of-thumb sail size (m²): 1.34 × weight / knots, adjusted for the style."""
    if knots < 8:
        return None
    s = STYLES[style]
    lo, hi = s["sail_limits"]
    return round(min(hi, max(lo, s["sail_factor"] * 1.34 * weight_kg / knots)), 1)


def _round_to(value: float, step: float) -> float:
    return round(value / step) * step


def gear(wind_low: float, wind_high: float, weight_kg: float, style: str = DEFAULT_STYLE) -> dict:
    """Rig and board suggestion for a wind range (knots), rider weight and style.

    Sail: from the strongest wind (smallest sail) to the lightest (biggest sail).
    Board: volume = body weight + extra litres that depend on the wind and style.
    """
    s = STYLES[style]
    if wind_high >= 34:
        return {"style": style, "note": "Stay on the beach — too windy for any gear"}

    avg = (wind_low + wind_high) / 2
    board_type, (extra_lo, extra_hi) = next((t, e) for limit, t, e in s["boards"] if avg < limit)
    board = [int(_round_to(weight_kg + extra_lo, 5)), int(_round_to(weight_kg + extra_hi, 5))]
    result = {"style": style, "board_l": board, "board_type": board_type}

    if wind_high < 8:
        return {**result, "sail_m2": None,
                "note": "Not enough wind to plane — foil, longboard or a SUP day"}

    small = sail_size(wind_high, weight_kg, style)
    big = sail_size(max(wind_low, 8), weight_kg, style)
    note = None
    if avg < s["min_wind"]:
        note = s["too_light"]
    elif avg >= 25:
        note = "Smallest sail, short harness lines, tight grip"
    return {**result, "sail_m2": [small, big], "note": note}


def rate(wind: float, gust: float | None, shore: str | None,
         wave_height: float | None) -> tuple[int, list[dict]]:
    """0–5 stars for windsurfing, plus warnings."""
    warnings: list[dict] = []

    if wind < 8:
        stars = 0
    elif wind < 12:
        stars = 1
    elif wind < 15:
        stars = 2
    elif wind < 18:
        stars = 4
    elif wind < 28:
        stars = 5
    elif wind < 35:
        stars = 3
        warnings.append({"code": "strong", "text": "Very strong wind — experts only"})
    else:
        stars = 0

    if wind >= 35 or (gust is not None and gust >= 40):
        stars = 0
        warnings.append({"code": "storm", "text": "Gale-force wind — stay out of the water"})

    if gust is not None and wind >= 8 and gust - wind > max(8.0, 0.5 * wind):
        stars -= 1
        warnings.append({"code": "gusty", "text": "Gusty, unsteady wind"})

    if shore == "offshore" and wind >= 8:
        stars = 0
        warnings.append({"code": "offshore", "text": "Offshore: the wind pushes you out to sea — dangerous"})
    elif shore == "cross_off" and wind >= 8:
        stars -= 1
        warnings.append({"code": "cross_off", "text": "Cross-offshore: careful, getting back may be hard"})

    if wave_height is not None and wave_height >= 2.5:
        warnings.append({"code": "big_waves", "text": f"Big waves ({wave_height:.1f} m)"})

    return max(0, min(5, stars)), warnings
