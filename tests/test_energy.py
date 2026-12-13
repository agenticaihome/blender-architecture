"""Energy study (blender/physics/envelope.py, energy.py): hand-checked cases. Pure Python.

The box house (README, "Estudios"): House.simple(10, 8), one floor 2.8 m, the modern
construction, a door 0.9 x 2.1 m (south) and two windows 1.4 x 1.2 m (north, east), zone D3:

* walls: 36 m x 2.8 m - 5.25 m2 of openings = 95.55 m2 x U 0.36684 = 35.051 W/K
* gables (ridge along x: east and west): 2 x 8 x 2.8008 / 2 = 22.407 m2 x 0.36684 = 8.220 W/K
* roof: 80 / cos 35 = 97.662 m2 x U 0.25845 = 25.241 W/K
* slab: B' = 4.444, Ra = 0.06 / 0.034 = 1.765 -> U 0.51157 x 80 = 40.926 W/K
* windows: Uw(1.4 x 1.2) = 1.63966 x 3.36 m2 = 5.509 W/K; door 1.89 m2 x 2.2 = 4.158 W/K
* thermal bridges (insulation outside): corners 4 x 2.8 x 0.05 + ground 36 x 0.30 + eaves
  36 x 0.15 + openings 15.5 x 0.10 = 18.31 W/K
* H_tr = 137.414 W/K; V = 224 + 112.03 = 336.03 m3; A = 300.87 m2; K = 0.4567 W/m2K
"""

import math
import os
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from blender.model import House, edits  # noqa: E402
from blender.physics import climate, energy, envelope  # noqa: E402


def box(zone="D3", preset="modern"):
    h = House.simple(width=10, depth=8)
    edits.set_assembly(h, preset=preset)
    edits.set_site(h, zone=zone)
    h.validate()
    return h


def test_box_house_ua_by_hand():
    env = envelope.envelope(box())
    u_wall = 1 / (0.13 + 0.01 / 1.3 + 0.08 / 0.037 + 0.24 / 0.667 + 0.015 / 0.57 + 0.04)
    u_roof = 1 / (0.10 + 0.02 / 1.3 + 0.02 / 0.13 + 0.14 / 0.04 + 0.015 / 0.25 + 0.04)
    rise = 4 * math.tan(math.radians(35))
    ra = 0.06 / 0.034
    u4, u5 = 0.56 + (0.51 - 0.56) * (ra - 1.5) / 0.5, 0.50 + (0.47 - 0.50) * (ra - 1.5) / 0.5
    u_slab = u4 + (u5 - u4) * (80 / 18 - 4)
    w, hh = 1.4, 1.2
    f = ((w + hh) - math.sqrt((w + hh) ** 2 - 4 * 0.25 * w * hh)) / 4
    glass, lg = (w - 2 * f) * (hh - 2 * f), 2 * ((w - 2 * f) + (hh - 2 * f))
    uw = (glass * 1.3 + (w * hh - glass) * 1.8 + lg * 0.08) / (w * hh)
    parts = {
        "wall": (36 * 2.8 - 1.89 - 2 * 1.68) * u_wall,
        "gable": 2 * 8 * rise / 2 * u_wall,
        "roof": 80 / math.cos(math.radians(35)) * u_roof,
        "ground": 80 * u_slab,
        "window": 2 * 1.68 * uw,
        "door": 1.89 * 2.2,
    }
    bridges = 4 * 2.8 * 0.05 + 36 * 0.30 + 36 * 0.15 + (2 * 2 * (1.4 + 1.2) + 2 * 2.1 + 0.9) * 0.10
    assert u_slab == pytest.approx(0.51157, abs=1e-5) and uw == pytest.approx(1.63966, abs=1e-5)
    for kind, value in parts.items():
        assert sum(s.h for s in env.of(kind)) == pytest.approx(value, rel=1e-9), kind
    assert env.h_bridges == pytest.approx(bridges) == pytest.approx(18.31)
    assert env.h_tr == pytest.approx(sum(parts.values()) + bridges)
    assert env.h_tr == pytest.approx(137.414, abs=1e-3)
    assert env.volume == pytest.approx(224 + 10 * 8 * rise / 2)
    assert env.area == pytest.approx(300.87, abs=0.01)
    assert env.insulation == "outside"
    # orientations: the door faces south, the windows north and east
    assert {(s.kind, s.orientation) for s in env.of("window", "door")} == {
        ("door", "S"), ("window", "N"), ("window", "E")}


def test_north_turns_the_orientations():
    h = box()
    edits.set_site(h, facing="north")  # the front (model south) faces north
    env = envelope.envelope(h)
    assert {(s.kind, s.orientation) for s in env.of("window", "door")} == {
        ("door", "N"), ("window", "S"), ("window", "W")}
    edits.set_site(h, north=45)
    assert envelope.orientation(180 + 45) == "SW"
    assert {s.orientation for s in envelope.envelope(h).of("door")} == {"SW"}


def test_two_floors_and_partitions_add_junctions():
    h = box()
    edits.create_wall(h, room="main", x=5.0)
    edits.set_floors(h, 2)
    edits.snap(h)
    h.validate()
    env = envelope.envelope(h)
    kinds = {b.kind for b in env.bridges}
    assert {"ground", "floor_slab", "eaves", "corner", "partition"} <= kinds
    assert sum(b.length for b in env.bridges if b.kind == "floor_slab") == pytest.approx(36)
    # modern: the insulation is outside, the partitions cost nothing
    assert all(b.psi == 0.0 for b in env.bridges if b.kind == "partition")


def test_operating_conditions_of_anejo_d():
    assert energy.THETA_HEAT == pytest.approx(19.0)
    assert energy.THETA_COOL == pytest.approx(26.0)
    occ = (5 * (7 * 2.15 + 8 * 0.54 + 8 * 1.08 + 2.15) / 24 + 2 * 2.15) / 7
    light = (7 * 0.44 + 11 * 1.32 + 2.20 + 4 * 4.40 + 2.20) / 24
    assert energy.INTERNAL_GAINS == pytest.approx(occ + 2 * light) == pytest.approx(4.812, abs=1e-3)


def test_monthly_method_by_hand():
    t = [5.0] * 12
    zero = [0.0] * 12
    months = energy.monthly(100.0, 30.0, t, zero, zero)
    # no gains: Q_H = H (19 - 5) t
    assert months[0]["heating"] == pytest.approx(100 * 14 * 31 * 24 / 1000)
    assert months[6]["heating"] == 0 and months[6]["cooling"] == 0  # July: no heating; no gains
    # gains equal to the losses: eta = a / (a + 1) with a = 1 + 30 / 15 = 3
    q_ht = 100 * 14 * 31 * 24 / 1000
    months = energy.monthly(100.0, 30.0, t, [q_ht] * 12, zero)
    assert months[0]["eta_heating"] == pytest.approx(0.75)
    assert months[0]["heating"] == pytest.approx(q_ht * 0.25)
    assert energy.utilisation(0.5, 3) == pytest.approx((1 - 0.5 ** 3) / (1 - 0.5 ** 4))
    # cooling in July: gains, outdoors 30 C (above 26): every gain and the heat let in count
    months = energy.monthly(100.0, 30.0, [30.0] * 12, [500.0] * 12, zero)
    q_c_ht = 100 * (26 - 30) * 31 * 24 / 1000
    assert months[6]["eta_cooling"] == 1.0 and months[6]["cooling"] == pytest.approx(500 - q_c_ht)


def test_limits_and_airtightness():
    assert energy.k_limit("D3", 0.5) == 0.48 and energy.k_limit("D3", 5) == 0.67
    assert energy.k_limit("C2", 2.5) == pytest.approx((0.53 + 0.72) / 2)
    assert energy.k_limit("alfa3c", 1) == 0.67
    assert energy.n50_limit(3) == pytest.approx(4.5)
    assert [energy.ventilation_flow(n) for n in (0, 1, 2, 3, 5)] == [12, 12, 24, 33, 33]
    h = box()
    env = envelope.envelope(h)
    opaque = sum(s.area for s in env.of("wall", "gable", "roof"))
    expected = 0.629 * (16 * opaque + 9 * (1.89 + 3.36)) / env.volume
    from blender.model import construction as C
    assert energy.airtightness(env, C.effective_site(h))["n50"] == pytest.approx(expected)
    edits.set_site(h, n50=2.0)
    assert energy.study(h)["airtightness"]["n50"] == 2.0


def test_study_of_the_box():
    s = energy.study(box())
    k = next(c for c in s["checks"] if c["check"] == "K")
    assert k["value"] == pytest.approx(137.414 / 300.87, abs=1e-3)
    assert k["limit"] == pytest.approx(0.48 + (0.67 - 0.48) * (336.03 / 300.87 - 1) / 3, abs=1e-3)
    wall = next(c for c in s["checks"] if c["check"].startswith("U muros"))
    assert wall["value"] == pytest.approx(0.367, abs=1e-3) and wall["pass"]  # 0.41 in D
    assert s["heating_kwh"] == pytest.approx(sum(m["heating_kwh"] for m in s["monthly"]), abs=0.5)
    assert s["monthly"][6]["heating_kwh"] == 0 and s["monthly"][0]["cooling_kwh"] == 0
    # colder zone: more heating; warmer: more cooling
    assert energy.study(box("E1"))["heating_kwh"] > s["heating_kwh"] > energy.study(box("A3"))["heating_kwh"]
    assert energy.study(box("B4"))["cooling_kwh"] > s["cooling_kwh"]
    # uninsulated medieval walls lose much more
    assert energy.study(box(preset="medieval"))["heating_kwh"] > 2 * s["heating_kwh"]


def test_more_insulation_less_heating_and_bridges_matter():
    h = box()
    before = energy.study(h)
    edits.set_insulation(h, 0.16)
    after = energy.study(h)
    assert after["h_breakdown"]["wall"] < before["h_breakdown"]["wall"]
    assert after["heating_kwh"] < before["heating_kwh"]
    # interior insulation: a concrete floor slab cuts it (psi 0.6 instead of 0.1)
    two = box()
    edits.set_floors(two, 2)
    edits.snap(two)
    outside = energy.study(two)["h_breakdown"]["bridges"]
    edits.set_assembly(two, "exterior_wall", layers=[
        {"material": "mortar", "thickness": 0.01}, {"material": "brick_perforated", "thickness": 0.24},
        {"material": "eps", "thickness": 0.08}, {"material": "plasterboard", "thickness": 0.015}])
    assert energy.study(two)["h_breakdown"]["bridges"] > outside


def test_every_example_and_zone_runs():
    for name in ("small_house", "cottage", "medieval_house"):
        h = House.load(os.path.join(REPO, "examples", name + ".json"))
        for zone in climate.ZONES:
            edits.set_site(h, zone=zone)
            s = energy.study(h)
            assert s["heating_kwh"] >= 0 and s["cooling_kwh"] >= 0
            assert 0 < s["time_constant_h"] < 500
