"""Construction of the house (blender/model/construction.py) and the physics data it reads:
materials, CTE climate zones, U values. Pure Python.

The hand-checked numbers (README, "Estudios"):

* modern exterior wall, 1 cm mortar + 8 cm EPS + 24 cm perforated brick + 1.5 cm gypsum:
  R = 0.13 + 0.01/1.3 + 0.08/0.037 + 0.24/0.667 + 0.015/0.57 + 0.04 = 2.7260 m2K/W,
  U = 0.3668 W/m2K.
* slab of a 10 x 8 m ground floor (B' = 80 / 18 = 4.444) with 5 cm XPS (Ra = 1.4706):
  DA DB-HE/1 table 3 -> 0.5635 (B' 4) and 0.5029 (B' 5) -> U = 0.5366 W/m2K.
* low-e double glazing (Ug 1.3) in a PVC frame (Uf 1.8), 25 % frame, ISO 10077-1 reference
  window 1.23 x 1.48 m, psi 0.08 W/mK: Uw = 1.6316 W/m2K.
"""

import copy
import json
import os
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from blender.model import House, ValidationError, edits  # noqa: E402
from blender.model import construction as C  # noqa: E402
from blender.physics import climate, materials, thermal  # noqa: E402

EXAMPLES = os.path.join(REPO, "examples")


def two_rooms():
    h = House.simple(width=10, depth=8)
    edits.create_wall(h, room="main", x=5.0)
    h.validate()
    return h


# -- materials and U values -------------------------------------------------------------------

def test_material_library_has_sources_and_sane_values():
    assert len(materials.MATERIALS) >= 20
    for m in materials.MATERIALS.values():
        assert m.source in ("CEC", "ISO", "EN")
        assert 0.02 <= m.lambda_ <= 3.5 and 10 <= m.density <= 3000
        assert 700 <= m.heat_capacity <= 2500 and m.mu >= 1
    for key in materials.WORDS:
        assert key in materials.MATERIALS


def test_u_of_a_wall_by_hand():
    wall = C.style_default("modern").exterior_wall
    r = 0.13 + 0.01 / 1.3 + 0.08 / 0.037 + 0.24 / 0.667 + 0.015 / 0.57 + 0.04
    assert r == pytest.approx(2.7260, abs=1e-4)
    assert thermal.u_value(wall, "exterior_wall") == pytest.approx(1 / r)
    assert thermal.u_value(wall, "exterior_wall") == pytest.approx(0.3668, abs=1e-4)
    # a roof has the surface resistances of an upward heat flow (0.10 + 0.04)
    roof = C.Assembly([C.Layer("mineral_wool", 0.1)])
    assert thermal.u_value(roof, "roof") == pytest.approx(1 / (0.10 + 2.5 + 0.04))


def test_air_gap_by_da_db_he_1_table_2():
    assert materials.air_gap_resistance(0.01) == pytest.approx(0.15)
    assert materials.air_gap_resistance(0.03) == pytest.approx(0.17 + 0.01 / 3)
    assert materials.air_gap_resistance(0.10) == pytest.approx(0.18)
    assert materials.air_gap_resistance(0.05, "horizontal") == pytest.approx(0.16)
    gap = C.Assembly([C.Layer("brick_hollow", 0.07), C.Layer("air_gap", 0.02)])
    assert gap.resistance() == pytest.approx(0.07 / 0.432 + 0.17)


def test_slab_on_the_ground_by_da_db_he_1_table_3():
    h = House.simple(width=10, depth=8)
    slab = thermal.ground_slab(h)
    assert slab["area"] == pytest.approx(80) and slab["perimeter"] == pytest.approx(36)
    assert slab["b_prime"] == pytest.approx(80 / 18)
    ra = 0.05 / 0.034
    u4 = 0.62 + (0.56 - 0.62) * (ra - 1.0) / 0.5
    u5 = 0.55 + (0.50 - 0.55) * (ra - 1.0) / 0.5
    expected = u4 + (u5 - u4) * (80 / 18 - 4)
    assert expected == pytest.approx(0.5366, abs=1e-4)
    assert thermal.slab_u(80 / 18, ra) == pytest.approx(expected)
    # table corners, no insulation, and the extrapolation past Ra = 2.5
    assert thermal.slab_u(1, 0) == pytest.approx(2.35)
    assert thermal.slab_u(25, 2.5) == pytest.approx(0.20)
    assert thermal.slab_u(10, 3.5) == pytest.approx(1 / (1 / 0.31 + 1.0))
    cottage = C.style_default("cottage")
    assert thermal.element_u(cottage, "ground_floor", h) == pytest.approx(expected)


def test_window_u_by_iso_10077():
    w = C.WindowSpec("double_low_e", "pvc", 0.25)
    assert w.u_window() == pytest.approx(1.6316, abs=1e-4)
    # a bigger window has less frame edge per m2 but the same frame fraction
    assert w.u_window(2.0, 1.5) < w.u_window(0.6, 0.6)
    assert C.WindowSpec(u=1.1).u_window() == 1.1
    assert C.WindowSpec("single", "wood").g_glazing == 0.85
    assert C.WindowSpec("triple_low_e", "wood", g=0.4).g_glazing == 0.4


# -- climate zones ------------------------------------------------------------------------------

def test_climate_zone_from_province_and_altitude():
    assert climate.zone_for("Madrid") == "D3"  # capital, 589 m
    assert climate.zone_for("Madrid", 400) == "C3"
    assert climate.zone_for("burgos") == "E1"
    assert climate.zone_for("Granada", 900) == "D3"
    assert climate.zone_for("Granada") == "C3"
    assert climate.zone_for("Sevilla") == "B4"
    assert climate.zone_for("Bilbao") == "C1"  # a capital names its province
    assert climate.zone_for("Las Palmas") == "alfa3c"
    assert climate.zone_for("Tenerife", 1200) == "C2c"
    assert len(climate.PROVINCES) == 52
    with pytest.raises(ValueError):
        climate.zone_for("Atlantis")


def test_zone_codes_and_climate_data():
    assert climate.normalize_zone("d3") == "D3"
    assert climate.normalize_zone("α3") == climate.normalize_zone("alfa3") == "alfa3c"
    assert climate.normalize_zone("B1") == "B1c"  # only in the Canary Islands
    assert climate.winter("alfa3c") == "α" and climate.summer("E1") == 1
    assert climate.label("C2c") == "C2 (Canarias)"
    for bad in ("F1", "D5", "Z"):
        with pytest.raises(ValueError):
            climate.normalize_zone(bad)
    assert len(climate.ZONES) == 32
    for zone, d in climate.ZONES.items():
        assert len(d["t"]) == len(d["rh"]) == 12
        assert set(d["rad"]) == {"N", "NE", "E", "SE", "S", "SW", "W", "NW", "HZ"}
    d3 = climate.data("D3")
    assert d3["rad"]["HZ"][0] == 54.1 and d3["t"][0] == 4.9 and d3["t"][7] == 24.5
    assert sum(climate.data("E1")["t"]) < sum(d3["t"]) < sum(climate.data("A3")["t"])
    # the south facade gets more sun in winter than the north one
    assert d3["rad"]["S"][0] > 2 * d3["rad"]["N"][0]


# -- the model ----------------------------------------------------------------------------------

def test_a_house_without_construction_keeps_its_json_and_geometry():
    for name in ("small_house", "cottage", "medieval_house"):
        raw = json.load(open(os.path.join(EXAMPLES, name + ".json")))
        h = House.from_dict(raw)
        assert h.construction is None and h.site is None
        data = h.to_dict()
        assert "construction" not in data and "site" not in data
        assert all("interior_wall_thickness" not in f for f in data["floors"])
        # the default of its style fits the walls it has
        c = C.effective(h)
        assert c.exterior_wall.thickness == pytest.approx(h.floors[0].wall_thickness)
        assert c.interior_wall.thickness == pytest.approx(h.floors[0].wall_thickness)


def test_the_walls_follow_the_assemblies():
    h = two_rooms()
    assert edits.set_insulation(h, 0.12) is not None
    c = h.construction
    total = c.exterior_wall.thickness
    assert total == pytest.approx(0.29)
    h.validate()
    walls = h.all_walls()
    assert {round(w.thickness, 4) for w in walls if w.exterior} == {round(total, 4)}
    assert {round(w.thickness, 4) for w in walls if not w.exterior} == {round(c.interior_wall.thickness, 4)}
    # the JSON round trip keeps the construction and the thicknesses
    again = House.from_json(h.to_json())
    again.validate()
    assert again.to_dict() == h.to_dict()
    # a house JSON whose walls disagree with its assemblies: the construction wins
    data = h.to_dict()
    data["floors"][0]["wall_thickness"] = 0.5
    assert House.from_dict(data).floors[0].wall_thickness == pytest.approx(total)
    # and a model changed by hand behind its back is not valid
    h.floors[0].wall_thickness = 0.5
    with pytest.raises(ValidationError, match="assembly"):
        h.validate()


def test_new_floors_get_the_thickness_of_the_construction():
    h = two_rooms()
    edits.set_assembly(h, preset="modern")
    edits.set_floors(h, 2)
    edits.snap(h)
    h.validate()
    assert h.floors[1].wall_thickness == pytest.approx(0.345)
    assert h.floors[1].interior_wall_thickness == pytest.approx(0.10)


def test_the_scandinavian_preset_is_a_timber_house():
    h = House.simple(10, 8)
    h.style = "scandinavian"
    c = C.effective(h)  # the default of the style, fitted to the 25 cm walls
    assert abs(c.exterior_wall.thickness - 0.25) < 1e-6
    assert [l.material for l in c.exterior_wall.layers][:3] == ["softwood", "air_gap", "mineral_wool"]
    assert c.window.glazing == "triple_low_e"
    assert "scandinavian" in C.PRESETS
    assert edits.set_assembly(h, preset="scandinavian")
    h.validate()


def test_presets_and_layers():
    h = House.simple()
    assert "medieval" in edits.set_assembly(h, preset="medieval")
    assert h.construction.window.glazing == "double"
    h.validate()
    assert h.floors[0].wall_thickness == pytest.approx(0.52)
    assert edits.set_assembly(h, preset="medieval") is None  # nothing changes
    edits.set_assembly(h, "roof", layers=[{"material": "roof_tile", "thickness": 0.02},
                                          {"material": "wood_fibre", "thickness": 0.16},
                                          {"material": "osb", "thickness": 0.018}])
    assert h.construction.roof.insulation() == 1
    for bad in ([{"material": "cheese", "thickness": 0.1}], [{"material": "eps", "thickness": 2}], []):
        with pytest.raises(ValueError):
            edits.set_assembly(h, "roof", layers=bad)
    with pytest.raises(ValueError):
        edits.set_assembly(h, "exterior_wall", layers=[{"material": "eps", "thickness": 0.01}])  # 1 cm wall


def test_insulation_structure_windows_and_site():
    h = House.simple()
    edits.set_assembly(h, preset="medieval")
    # no insulation yet: it goes just inside the main (stone) layer
    edits.set_insulation(h, 0.06, material="wood_fibre")
    layers = [l.material for l in h.construction.exterior_wall.layers]
    assert layers == ["limestone", "wood_fibre", "lime_plaster"]
    assert edits.set_insulation(h, 0.06) is None
    assert "without insulation" in edits.set_insulation(h, 0)
    with pytest.raises(ValueError):
        edits.set_insulation(h, 0.1, material="concrete")
    # stone outside turns the stones of the render on, brick turns them off
    edits.set_structure(h, "granite")
    assert h.stone_walls is True
    edits.set_structure(h, "brick_solid", thickness=0.24)
    assert h.stone_walls is False and h.floors[0].wall_thickness == pytest.approx(0.26)
    with pytest.raises(ValueError):
        edits.set_structure(h, "eps")
    text = edits.set_windows(h, glazing="triple_low_e", frame="pvc")
    assert "triple" in text and h.construction.window.u is None
    edits.set_windows(h, u=0.9, g=0.45, door_u=1.4)
    assert h.construction.window.u_window() == 0.9 and h.construction.door_u == 1.4
    edits.set_windows(h, glazing="double")  # a new product forgets the measured values
    assert h.construction.window.u is None and h.construction.window.g is None
    assert "E1" in edits.set_site(h, province="León")
    assert "D3" in edits.set_site(h, province="Granada", altitude=900)
    edits.set_site(h, zone="alfa3")
    assert h.site.zone == "alfa3c" and h.site.province is None
    edits.set_site(h, facing="north")
    assert h.site.north == 180
    edits.set_site(h, north=-30)
    assert h.site.north == 330
    edits.set_site(h, n50=3)
    edits.set_site(h, q50=4)
    assert h.site.q50 == 4 and h.site.n50 is None
    with pytest.raises(ValueError):
        edits.set_site(h, zone="Z9")
    h.validate()
    again = House.from_json(h.to_json())
    assert again.to_dict() == h.to_dict()


def test_modify_wall_thickness_goes_to_the_main_layer():
    h = two_rooms()
    edits.set_assembly(h, preset="cottage")
    exterior = next(w for w in h.all_walls() if w.exterior)
    interior = next(w for w in h.all_walls() if not w.exterior)
    edits.modify_wall(h, exterior.id, thickness=0.5)
    edits.modify_wall(h, interior.id, thickness=0.12)
    h.validate()
    assert h.construction.exterior_wall.layers[0].thickness == pytest.approx(0.335)  # stone
    assert h.construction.interior_wall.thickness == pytest.approx(0.12)
    assert h.floors[0].wall_thickness == pytest.approx(0.5)


def test_report_and_schema():
    h = two_rooms()
    edits.set_site(h, province="Burgos")
    r = C.report(h)
    assert r["explicit"] is False and r["site"]["zone_resolved"] == "E1"
    assert set(r["elements"]) == set(C.ELEMENTS)
    for e in C.ELEMENTS:
        assert 0.1 < r["elements"][e]["u"] < 6
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.load(open(os.path.join(REPO, "mcp", "schemas", "house_schema.json")))
    edits.set_insulation(h, 0.1)
    edits.set_windows(h, u=1.2)
    jsonschema.validate(h.to_dict(), schema)
    assert set(schema["$defs"]["site"]["properties"]) == {"zone", "province", "altitude", "north", "n50", "q50", "ld",
                                                              "obstruction"}
    assert set(schema["$defs"]["construction"]["properties"]) == set(C.Construction.from_dict(
        h.construction.to_dict()).to_dict())


def test_effective_does_not_touch_the_house():
    h = House.simple()
    before = copy.deepcopy(h.to_dict())
    C.effective(h)
    C.report(h)
    assert h.to_dict() == before and h.construction is None
