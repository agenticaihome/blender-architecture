"""EnergyPlus export (blender/physics/energyplus.py, weather.py).

The IDF and the EPW are pure Python and always tested. The run needs EnergyPlus and the CTE
climate files: the compose profile ``energyplus`` has both
(``docker compose --profile energyplus run --rm energyplus``); without them it is skipped.
"""

import json
import math
import os
import re
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from blender.model import House, edits  # noqa: E402
from blender.model import construction as C  # noqa: E402
from blender.physics import energyplus as ep  # noqa: E402
from blender.physics import envelope, thermal, weather  # noqa: E402


def box(zone="D3"):
    h = House.simple(width=10, depth=8)
    edits.set_assembly(h, preset="modern")
    edits.set_site(h, zone=zone)
    h.validate()
    return h


def objects(text, kind):
    """The field lists of every object of a kind in an IDF."""
    out = []
    for m in re.finditer(r"^%s,\n(.*?);\n" % re.escape(kind), text, re.S | re.M):
        out.append([f.strip() for f in m.group(1).split(",\n")])
    return out


def normal(points):
    """Newell's normal of a polygon."""
    nx = ny = nz = 0.0
    for (x0, y0, z0), (x1, y1, z1) in zip(points, points[1:] + points[:1]):
        nx += (y0 - y1) * (z0 + z1)
        ny += (z0 - z1) * (x0 + x1)
        nz += (x0 - x1) * (y0 + y1)
    return nx, ny, nz


def points_of(fields, first):
    values = [float(v) for v in fields[first:]]
    return [tuple(values[i:i + 3]) for i in range(0, len(values), 3)]


def test_idf_of_the_box():
    h = box()
    text = ep.idf(h)
    assert text.startswith("Version,\n    26.2;")
    surfaces = objects(text, "BuildingSurface:Detailed")
    kinds = sorted(s[1] for s in surfaces)
    assert kinds == ["Floor", "Roof", "Roof", "Wall", "Wall", "Wall", "Wall", "Wall", "Wall"]
    windows = objects(text, "FenestrationSurface:Detailed")
    assert sorted(w[1] for w in windows) == ["Door", "Window", "Window"]
    zone = objects(text, "Zone")[0]
    env = envelope.envelope(h)
    assert float(zone[8]) == pytest.approx(env.volume, rel=1e-5) and float(zone[9]) == pytest.approx(80)
    # every surface faces out: walls horizontally away from the centre, roofs up, the floor down
    centre = (5.0, 4.0)
    for s in surfaces:
        pts = points_of(s, 11)
        nx, ny, nz = normal(pts)
        cx = sum(p[0] for p in pts) / len(pts)
        cy = sum(p[1] for p in pts) / len(pts)
        if s[1] == "Wall":
            assert abs(nz) < 1e-9 and nx * (cx - centre[0]) + ny * (cy - centre[1]) > 0, s[0]
        elif s[1] == "Roof":
            assert nz > 0, s[0]
        else:
            assert nz < 0 and nx == ny == 0, s[0]
    # areas: the walls (gross) and the roof as in envelope.py
    area = lambda pts: 0.5 * math.sqrt(sum(c * c for c in normal(pts)))  # noqa: E731
    walls = [area(points_of(s, 11)) for s in surfaces if s[1] == "Wall" and not s[0].startswith("Gable")]
    assert sum(walls) == pytest.approx(36 * 2.8)
    roof = sum(area(points_of(s, 11)) for s in surfaces if s[1] == "Roof")
    assert roof == pytest.approx(80 / math.cos(math.radians(35)))
    # each window in the plane of its wall and inside it
    by_name = {s[0]: points_of(s, 11) for s in surfaces}
    for win in windows:
        wall = by_name[win[3]]
        pts = points_of(win, 9)
        n = normal(wall)
        assert all(abs(sum(n[i] * (p[i] - wall[0][i]) for i in range(3))) < 1e-6 for p in pts)
        for i in range(3):
            lo, hi = min(p[i] for p in wall), max(p[i] for p in wall)
            assert all(lo - 1e-9 <= p[i] <= hi + 1e-9 for p in pts)


def test_thermal_bridges_and_slab_keep_h_tr():
    h = box()
    text = ep.idf(h)
    env = envelope.envelope(h)
    c = C.effective(h)
    layers = objects(text, "Construction")
    wall = next(l for l in layers if l[0] == "Exterior Wall")[1:]
    mats = {m[0]: m for m in objects(text, "Material")}
    r = 0.13 + 0.04 + sum(float(mats[n][2]) / float(mats[n][3]) for n in wall)
    walls = sum(s.area for s in env.of("wall", "gable"))
    assert walls / r == pytest.approx(sum(s.h for s in env.of("wall", "gable")) + env.h_bridges, rel=1e-4)
    ground = next(l for l in layers if l[0] == "Ground Floor")[1:]
    nomass = {m[0]: m for m in objects(text, "Material:NoMass")}
    r_ground = 0.17 + sum(float(nomass[n][2]) if n in nomass else float(mats[n][2]) / float(mats[n][3])
                          for n in ground)
    slab = thermal.ground_slab(h)
    assert 1 / r_ground == pytest.approx(thermal.slab_u(slab["b_prime"], thermal.insulation_resistance(c.ground_floor)),
                                         rel=1e-4)
    glazing = objects(text, "WindowMaterial:SimpleGlazingSystem")[0]
    assert float(glazing[1]) == pytest.approx(c.window.u_window(1.4, 1.2), rel=1e-5)
    assert float(glazing[2]) == pytest.approx(0.67 * 0.75)


def test_two_floors_and_partitions_become_internal_mass():
    h = box()
    edits.create_wall(h, room="main", x=5.0)
    edits.set_floors(h, 2)
    edits.snap(h)
    edits.create_room(h, level=1)  # an upper room over nothing: an exposed floor
    edits.snap(h)
    h.validate()
    text = ep.idf(h)
    masses = [m[0] for m in objects(text, "InternalMass")]
    assert "Floor between L0 and L1" in masses and "Interior walls L0" in masses
    names = [s[0] for s in objects(text, "BuildingSurface:Detailed")]
    assert any(n.startswith("Exposed floor L1") for n in names)
    north = ep.idf(House.from_json(h.to_json()))
    assert north == text  # deterministic


def test_epw_from_a_met_file():
    met = "zonaD3.met\n40.683331 -4.133333 667.000000 15.000000\n" + "\n".join(
        "  1  1  %d  10.0  -2.9  %d  50  0.00572  75  1.1  218  0.0  %s" % (hour, 300 if hour == 12 else 0,
                                                                         "30.0" if hour == 12 else "90.0")
        for hour in range(1, 25))
    text = weather.met_to_epw(met, "D3")
    lines = text.strip().splitlines()
    assert lines[0].startswith("LOCATION,CTE D3,,ESP") and len(lines) == 8 + 24
    assert float(lines[0].split(",")[8]) == pytest.approx(-4.133333 / 15, abs=1e-3)
    noon = lines[8 + 11].split(",")
    assert noon[3] == "12" and float(noon[6]) == 10.0
    assert float(noon[7]) == pytest.approx(weather.dew_point(0.00572, weather.pressure(667)), abs=0.05)
    assert float(noon[7]) == pytest.approx(4.68, abs=0.05)
    assert float(noon[13]) == 350 and float(noon[14]) == pytest.approx(300 / math.cos(math.radians(30)), abs=0.5)
    assert float(noon[15]) == 50
    assert float(noon[12]) == pytest.approx(5.670374e-8 * (273.15 - 2.9) ** 4, abs=0.1)
    assert weather.pressure(0) == pytest.approx(101325)


needs_energyplus = pytest.mark.skipif(not ep.available() or ep.epw("D3") is None,
                                      reason="EnergyPlus or the CTE climate files are not here "
                                             "(docker compose --profile energyplus run --rm energyplus)")


@needs_energyplus
@pytest.mark.parametrize("name, zone", [("box", "D3"), ("cottage", "D3"), ("box", "E1"), ("box", "B4")])
def test_energyplus_runs_and_compares(name, zone, tmp_path):
    if name == "box":
        h = box(zone)
    else:
        h = House.load(os.path.join(REPO, "examples", name + ".json"))
        edits.set_site(h, zone=zone)
    result = ep.run(h, str(tmp_path / ("%s-%s" % (name, zone))))
    e, m = result["energyplus"], result["monthly_method"]
    assert len(e["monthly"]) == 12 and e["heating_kwh"] > 0
    assert e["monthly"][6]["heating_kwh"] == pytest.approx(0, abs=1)  # no heating in July
    # the two methods are not forced to agree: the gap is reported (README); a sanity bound
    assert abs(result["gap"]["heating_pct"]) < 60
    out = os.environ.get("OUT_DIR")
    if out:
        os.makedirs(out, exist_ok=True)
        with open(os.path.join(out, "compare-%s-%s.json" % (name, zone)), "w") as handle:
            json.dump({k: v for k, v in result.items() if k != "files"}, handle, indent=1)
