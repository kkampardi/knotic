import pytest

from windsurf import analysis


@pytest.mark.parametrize("kn,bft", [(0, 0), (3.9, 1), (10.9, 3), (11, 4), (21.9, 5), (33.9, 7), (64, 12)])
def test_beaufort(kn, bft):
    assert analysis.beaufort(kn) == bft


def test_compass():
    assert analysis.compass(0) == "N"
    assert analysis.compass(359) == "N"
    assert analysis.compass(90) == "E"
    assert analysis.compass(225) == "SW"


def test_circular_mean_wraps_around_north():
    assert analysis.circular_mean([350, 10]) == pytest.approx(0, abs=1e-6)
    assert analysis.circular_mean([None, 90]) == pytest.approx(90)
    assert analysis.circular_mean([None]) is None


@pytest.mark.parametrize("wind_from,expected", [
    (315, "onshore"),     # beach faces NW, wind from NW
    (0, "cross_on"),
    (45, "cross"),
    (90, "cross_off"),
    (135, "offshore"),    # wind from SE blows out to sea
])
def test_shore_relation(wind_from, expected):
    assert analysis.shore_relation(wind_from, sea_bearing=315) == expected


def test_sail_size():
    assert analysis.sail_size(20, 75) == 5.0
    assert analysis.sail_size(5, 75) is None          # too little wind
    assert analysis.sail_size(9, 120) == 10.0         # capped
    assert analysis.sail_size(40, 50) == 3.0          # floor


def test_rate_good_conditions():
    stars, warnings = analysis.rate(20, 24, "cross_on", 0.8)
    assert stars == 5 and warnings == []


def test_rate_offshore_is_zero():
    stars, warnings = analysis.rate(20, 24, "offshore", 0.5)
    assert stars == 0
    assert any(w["code"] == "offshore" for w in warnings)


def test_rate_gusty_and_storm():
    stars, warnings = analysis.rate(16, 30, "cross", None)
    assert stars == 3 and [w["code"] for w in warnings] == ["gusty"]
    stars, warnings = analysis.rate(38, 45, "cross", None)
    assert stars == 0 and "storm" in [w["code"] for w in warnings]


def test_model_agreement():
    assert analysis.model_agreement([15]) == (None, None)
    assert analysis.model_agreement([14, 15, 16])[0] == "high"
    assert analysis.model_agreement([10, 15, 18])[0] == "medium"
    assert analysis.model_agreement([5, 20])[0] == "low"


def test_gear_good_wind():
    g = analysis.gear(16, 20, 75)
    assert g["sail_m2"] == [5.0, 6.3]               # 20 kn → 5.0, 16 kn → 6.3
    assert g["board_type"] == "Freeride / freemove"
    assert g["board_l"] == [115, 135]               # 75 kg + 40..60 L


def test_gear_light_wind_suggests_foil():
    g = analysis.gear(9, 11, 75)
    assert g["board_type"] == "Big freeride or foil"
    assert "foil" in g["note"]


def test_gear_no_planing():
    g = analysis.gear(3, 6, 80)
    assert g["sail_m2"] is None and "SUP" in g["note"]


def test_gear_storm():
    assert "Stay on the beach" in analysis.gear(25, 36, 75)["note"]


def test_gear_heavier_rider_needs_bigger_kit():
    light, heavy = analysis.gear(18, 18, 60), analysis.gear(18, 18, 95)
    assert heavy["sail_m2"][0] > light["sail_m2"][0]
    assert heavy["board_l"][0] > light["board_l"][0]


def test_style_changes_sail_size():
    free = analysis.sail_size(20, 75)
    assert analysis.sail_size(20, 75, "race") > free
    assert analysis.sail_size(20, 75, "wave") < analysis.sail_size(20, 75, "freestyle") < free


def test_style_sail_limits():
    assert analysis.sail_size(10, 100, "wave") == 6.0      # wave sails stop at 6.0
    assert analysis.sail_size(30, 50, "race") == 5.0       # race sails start at 5.0


def test_style_boards():
    assert analysis.gear(17, 21, 75, "slalom")["board_type"] == "Medium slalom"
    assert analysis.gear(9, 13, 75, "race")["board_type"] == "Formula / foil race"
    assert analysis.gear(17, 21, 75, "freestyle")["board_type"] == "Freestyle"
    wave = analysis.gear(17, 21, 75, "wave")
    assert wave["board_type"] == "Wave" and wave["board_l"] == [80, 95]


def test_style_too_light_note():
    assert "wave sailing" in analysis.gear(11, 13, 75, "wave")["note"]
    assert analysis.gear(11, 13, 75, "race")["note"] is None   # race is fine at 12 kn
    assert "slalom" in analysis.gear(6, 9, 75, "slalom")["note"]


def test_slalom_suggests_a_fin():
    g = analysis.gear(16, 22, 75, "slalom")
    small, big = g["sail_m2"]
    assert g["fin_cm"] == [analysis.fin_length(small, 75), analysis.fin_length(big, 75)]
    assert g["fin_cm"][0] <= g["fin_cm"][1]
    assert analysis.fin_length(9.0) == 44 and analysis.fin_length(7.0) == 36
    assert analysis.fin_length(6.4, 58) == 33                     # lighter rider, shorter fin
    assert analysis.fin_length(3.0) == 30 and analysis.fin_length(12) == 50   # limits
    assert "fin_cm" not in analysis.gear(16, 22, 75, "freeride")
    assert "fin_cm" not in analysis.gear(3, 6, 75, "slalom")      # no sail, no fin


def test_every_style_has_a_board_for_any_wind():
    for style in analysis.STYLES:
        for wind in (3, 9, 13, 17, 21, 27, 33):
            assert analysis.gear(wind, wind, 75, style)["board_type"]


def test_spots_have_valid_note_levels():
    from windsurf import forecast
    for spot in forecast.load_spots():
        if spot.get("notes"):
            assert spot.get("note_level") in ("info", "warning", "danger"), spot["id"]


def test_slalom_calibration_real_rider():
    # 58 kg planes on a 6.4 m² cam sail when the bridge reads 17 km/h (9.2 kn).
    assert analysis.sail_size(17 / 1.852, 58, "slalom") == 6.4
