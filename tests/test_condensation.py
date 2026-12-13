"""Condensation study (blender/physics/condensation.py): hand-checked cases. Pure Python.

Interstitial, by hand (README, "Estudios"): a wall of 15 cm concrete (lambda 2.0, mu 80) lined
inside with 8 cm mineral wool (0.04, mu 1) and plasterboard (1.5 cm, 0.25, mu 4), zone E1 in
January (2.9 C outside): R_T = 0.04 + 0.075 + 2.0 + 0.06 + 0.13 = 2.305; the concrete | wool
interface is at 2.9 + 0.115 / 2.305 x 17.1 = 3.753 C, p_sat 798.8 Pa, far below the straight
vapour line (about 1280 Pa): the water condenses there at
g = 2e-10 ((p_i - 798.8) / 0.14 - (798.8 - p_e) / 12) kg/m2 s.
"""

import math
import os
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from blender.model import House, edits  # noqa: E402
from blender.model import construction as C  # noqa: E402
from blender.physics import climate  # noqa: E402
from blender.physics import condensation as K  # noqa: E402


def a(*layers):
    return C.Assembly([C.Layer(m, t) for m, t in layers])


def test_saturation_pressure():
    assert K.p_sat(20) == pytest.approx(2336.8, abs=0.5)  # DA DB-HE/2 eq. 13 uses 2337
    assert K.p_sat(0) == pytest.approx(610.5)
    assert K.p_sat(-5) == pytest.approx(610.5 * math.exp(21.875 * -5 / 260.5))


def test_surface_condensation_by_hand():
    assert K.f_rsi(0.4) == pytest.approx(0.9)
    h = House.simple()
    edits.set_assembly(h, preset="medieval")
    s = K.study(h)
    wall = next(x for x in s["surface"] if x["element"] == "exterior_wall")
    assert wall["f_rsi"] == pytest.approx(1 - 0.25 * wall["u"], abs=1e-3)
    assert wall["f_rsi_min"] == 0.61 and wall["pass"] is False  # zone D, class 3
    edits.set_site(h, zone="A3")
    assert next(x for x in K.study(h)["surface"] if x["element"] == "exterior_wall")["pass"] is True  # 0.50
    assert K.F_RSI_MIN == {"α": 0.42, "A": 0.50, "B": 0.52, "C": 0.56, "D": 0.61, "E": 0.64}


def test_glaser_january_by_hand():
    wall = a(("concrete", 0.15), ("mineral_wool", 0.08), ("plasterboard", 0.015))
    data = climate.data("E1")
    te, rhe = data["t"][0], data["rh"][0] / 100
    prof = K.profile(wall, "exterior_wall", te, rhe)
    total = 0.04 + 0.075 + 2.0 + 0.06 + 0.13
    t1 = te + (0.04 + 0.075) / total * (20 - te)
    assert prof["t"][1] == pytest.approx(t1) and t1 == pytest.approx(3.753, abs=1e-3)
    ps1 = 610.5 * math.exp(17.269 * t1 / (237.3 + t1))
    assert ps1 == pytest.approx(798.8, abs=0.5)
    pi, pe = 0.55 * K.p_sat(20), rhe * K.p_sat(te)
    assert prof["x"] == pytest.approx([0, 12.0, 12.08, 12.14])
    rate = 2e-10 * ((pi - ps1) / 0.14 - (ps1 - pe) / 12.0)
    r = K.interstitial(wall, "exterior_wall", "E1")
    assert r["january"]["condensation_g_m2_month"] == pytest.approx(rate * 31 * 86400 * 1000, abs=0.1)
    assert r["january"]["interfaces"] == ["concrete | mineral_wool"]
    assert r["in_insulation"] and r["pass"] is False and r["max_g_m2"] > 1000
    # a vapour barrier on the warm side of the wool stops it
    barrier = a(("concrete", 0.15), ("mineral_wool", 0.08), ("vapour_barrier", 0.001), ("plasterboard", 0.015))
    assert K.interstitial(barrier, "exterior_wall", "E1")["max_g_m2"] < 5


def test_insulation_outside_does_not_condense():
    etics = C.style_default("modern").exterior_wall
    for zone in ("A3", "D3", "E1"):
        r = K.interstitial(etics, "exterior_wall", zone)
        assert r["max_g_m2"] == 0 and r["pass"]


def test_water_dries_out_in_summer():
    # a little condensation in winter that the summer dries: allowed outside the insulation
    wall = a(("limestone", 0.3), ("brick_hollow", 0.07), ("gypsum_plaster", 0.015))
    r = K.interstitial(wall, "exterior_wall", "E1")
    assert r["dries_out"] and r["left_g_m2"] == 0


def test_study_and_vapour_barrier_edit():
    h = House.simple()
    edits.set_assembly(h, preset="modern")
    s = K.study(h)
    assert not s["interstitial"]["roof"]["pass"]  # wool under OSB, no barrier
    assert "set_vapour_barrier" in C.TOOLS
    edits.set_vapour_barrier(h, "roof")
    h.validate()
    assert [l.material for l in h.construction.roof.layers] == [
        "roof_tile", "osb", "mineral_wool", "vapour_barrier", "plasterboard"]
    assert K.study(h)["interstitial"]["roof"]["pass"]
    assert edits.set_vapour_barrier(h, "roof") is None
    assert "without" in edits.set_vapour_barrier(h, "roof", on=False)
    assert {c["check"] for c in s["checks"]} >= {"fRsi exterior_wall", "Glaser roof"}
