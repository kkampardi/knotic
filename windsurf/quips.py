"""A (hopefully) funny one-liner for each forecast day.

Author: PyCat

To add jokes, just append strings to the lists below. The same day and spot
always get the same joke, so it doesn't change on every page refresh.
"""
from __future__ import annotations

import zlib

QUIPS: dict[str, list[str]] = {
    "storm": [
        "Liquid smoke! The sea is literally steaming. Stay on the beach and film the brave fools.",
        "Gale force. Your board wants to fly to Italy. Don't let it.",
        "Even the seagulls are walking today.",
        "Three sheets to the wind — and that's just the beach umbrellas.",
    ],
    "offshore": [
        "Offshore wind: a free one-way ticket to Italy. Not today.",
        "Wind's blowing out to sea. Great for Odysseus, bad for you.",
        "Offshore. The ultimate walk of shame starts at the horizon.",
        "Sailing close to the wind is an idiom, not a plan. Stay in.",
    ],
    "gusty": [
        "Gusty with a 90% chance of catapult. Hold on to your boom (and your dignity).",
        "On-off-on-off. The wind has commitment issues today.",
        "Lulls and punches. Expect at least one free flight over the nose.",
        "The wind is in a mood. Rig for the gusts, swear at the lulls.",
    ],
    "waves": [
        "Big waves: free ride in the washing machine, spin cycle included.",
        "Rag-doll season. Bring nose plugs and humility.",
        "The sea is doing push-ups. Respect it.",
    ],
    "uncertain": [
        "The models can't agree. Wait and see which way the wind blows.",
        "Seven forecasts, seven opinions. Basically a Greek family dinner.",
        "Forecast confidence: about the same as your first water start.",
    ],
    "calm": [
        "In the doldrums. Even the flags called in sick today.",
        "Glassy enough to check your hair in. Bring a book, not a sail.",
        "Zero wind. Perfect day to tell everyone how epic last Tuesday was.",
        "The sea is a mirror and your boom is a very expensive towel rack.",
    ],
    "light": [
        "Light airs. Big sail, big hopes, big walk of shame.",
        "Enough wind to get out, not enough to get back. Pack snacks for the walk of shame.",
        "Foilers smiling, everyone else rigging 9.5 and praying.",
        "Pumping session: free cardio, zero planing.",
    ],
    "moderate": [
        "Mowing-the-lawn conditions. Straight lines, happy lines.",
        "Just enough to plane if you sweet-talk your sail.",
        "Good day to finally land that jibe you've been 'working on' since 2019.",
        "Getting your second wind? The wind is getting its first.",
    ],
    "good": [
        "Blasting & trucking! Call in sick (to work, not to the beach).",
        "Dialed in. This is the session you'll exaggerate about later.",
        "Full planing, big grins. Sunscreen your teeth.",
        "The wind gods have answered. Rig and go!",
    ],
    "strong": [
        "Nukin'! Small sail, tight harness, big eyes.",
        "It's honking out there. Catapults available at no extra cost.",
        "Cranking conditions. Experts only — everyone else, enjoy the show from the beach bar.",
        "Your smallest sail has been waiting all year for this.",
    ],
}

EMOJI = {
    "storm": "🌪️", "offshore": "🚫", "gusty": "🎢", "waves": "🌊", "uncertain": "🤷",
    "calm": "😴", "light": "🍃", "moderate": "🙂", "good": "🤙", "strong": "🔥",
}


def day_mood(day: dict, hours: list[dict]) -> str:
    """Pick the one thing worth joking about for this day (most important first)."""
    wind_max = day["wind_max_kn"]
    gust_max = day["gust_max_kn"] or 0
    windy = [h for h in hours if h["wind_kn"] >= 8]

    if wind_max >= 34 or gust_max >= 40:
        return "storm"
    if windy and sum(h["shore"] == "offshore" for h in windy) * 2 >= len(windy) and day["best_stars"] == 0:
        return "offshore"
    if wind_max >= 12 and gust_max - wind_max >= 12:
        return "gusty"
    if (day["wave_max_m"] or 0) >= 2:
        return "waves"
    if sum(h["agreement"] == "low" for h in hours) * 2 >= len(hours):
        return "uncertain"
    if wind_max < 6:
        return "calm"
    if wind_max < 12:
        return "light"
    if wind_max < 18:
        return "moderate"
    if wind_max < 25:
        return "good"
    return "strong"


def quip_for(mood: str, date: str, spot_id: str) -> str:
    """Same day + spot → same joke (stable across refreshes)."""
    options = QUIPS[mood]
    return options[zlib.crc32(f"{spot_id}:{date}".encode()) % len(options)]
