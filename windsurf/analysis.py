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


def sail_size(knots: float, weight_kg: float) -> float | None:
    """Rule-of-thumb sail size (m²): 1.34 × weight / knots, limited to 3–10 m²."""
    if knots < 8:
        return None
    return round(min(10.0, max(3.0, 1.34 * weight_kg / knots)), 1)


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
