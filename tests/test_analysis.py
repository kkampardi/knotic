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
