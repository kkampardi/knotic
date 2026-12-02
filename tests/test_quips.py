import pytest

from windsurf import quips


def _day(wind_max, gust_max=None, wave_max=0.5, best_stars=3):
    return {"wind_max_kn": wind_max, "gust_max_kn": gust_max,
            "wave_max_m": wave_max, "best_stars": best_stars}


def _hours(n=6, wind=15, shore="cross", agreement="high"):
    return [{"wind_kn": wind, "shore": shore, "agreement": agreement} for _ in range(n)]


@pytest.mark.parametrize("wind_max,expected", [
    (3, "calm"), (9, "light"), (15, "moderate"), (22, "good"), (30, "strong"), (36, "storm"),
])
def test_mood_by_wind(wind_max, expected):
    assert quips.day_mood(_day(wind_max), _hours(wind=wind_max)) == expected


def test_storm_from_gusts_alone():
    assert quips.day_mood(_day(20, gust_max=42), _hours(wind=20)) == "storm"


def test_offshore_beats_wind():
    assert quips.day_mood(_day(22, best_stars=0), _hours(wind=22, shore="offshore")) == "offshore"


def test_gusty():
    assert quips.day_mood(_day(14, gust_max=28), _hours(wind=14)) == "gusty"


def test_big_waves():
    assert quips.day_mood(_day(15, wave_max=2.4), _hours()) == "waves"


def test_models_disagree():
    assert quips.day_mood(_day(15), _hours(agreement="low")) == "uncertain"


def test_quip_is_stable_and_valid():
    q = quips.quip_for("good", "2026-12-02", "drepano")
    assert q == quips.quip_for("good", "2026-12-02", "drepano")
    assert q in quips.QUIPS["good"]


def test_every_mood_has_jokes_and_emoji():
    for mood, jokes in quips.QUIPS.items():
        assert jokes and mood in quips.EMOJI
