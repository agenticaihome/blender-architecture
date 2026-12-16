"""The house as an EnergyPlus model (IDF), and an optional run to compare with the monthly method.

``idf(h)`` writes the input file in pure Python; EnergyPlus is not needed for that. ``run``
needs the ``energyplus`` program (the compose profile ``energyplus``: ``docker compose
--profile energyplus run --rm energyplus``) and the CTE climate files (``CTE_CLIMATE_DIR``).
The Celaut service does not depend on it.

The model (one thermal zone, as the monthly method):

* geometry from the house: exterior walls of every floor (vertical rectangles on the wall
  lines), windows and doors in them, the two slopes and the two gable ends of the roof over
  the footprint, the floor of each ground floor room on the ground, and the parts of a floor
  with no floor above (flat roof) or below (exposed floor) as grid cells. Interior walls and
  the floors between storeys are ``InternalMass`` (both faces), so their heat capacity counts;
* constructions from the assemblies (``Material`` per layer, ``Material:AirGap``); the thermal
  bridges of the monthly method (sum psi L) are added to the exterior walls by raising the
  conductivity of all their layers by one factor (same H_tr, same mass); the slab gets an
  extra layer (or more conductive layers, when the table gives more than its layers) so that
  its U is the one of DA DB-HE/1 table 3 and the ground is at the monthly outdoor temperature
  (``Site:GroundTemperature:BuildingSurface``), as in the monthly method;
* windows ``WindowMaterial:SimpleGlazingSystem`` with the Uw of the window and SHGC
  ``g x (1 - frame fraction)`` (EnergyPlus applies the angles), doors ``Material:NoMass``;
* DB-HE Anejo D: thermostat schedules (17/20 C heating Oct-May, 27/off/25/27 C cooling
  Jun-Sep), internal gains by hour, workdays and weekends (``OtherEquipment``, W/m2);
  ventilation + infiltration as a constant flow (DB-HS 3 + n50/20, as the monthly method);
* ``ZoneHVAC:IdealLoadsAirSystem``: the sensible heating and cooling it gives are the demand;
* weather: the CTE reference climate of the zone converted to EPW (``weather.py``).
"""

from __future__ import annotations

import csv
import math
import os
import re
import shutil
import subprocess
from typing import Dict, List, Optional, Tuple

from . import climate, energy, thermal
from .envelope import SIDE_AZIMUTH, envelope
from .materials import AIR_GAP, MATERIALS
from .weather import met_to_epw

VERSION = "26.2"
ZONE = "House"


def _f(value: float) -> str:
    return ("%.6f" % value).rstrip("0").rstrip(".")


def _obj(kind: str, *fields) -> str:
    values = ["" if f is None else (_f(f) if isinstance(f, float) else str(f)) for f in fields]
    body = ",\n    ".join(values)
    return "%s,\n    %s;\n" % (kind, body)


def _vertices(points) -> List[str]:
    out = []
    for x, y, z in points:
        out.extend([_f(float(x)), _f(float(y)), _f(float(z))])
    return out


class _Writer:
    def __init__(self):
        self.parts: List[str] = []
        self.materials: Dict[str, str] = {}

    def add(self, kind, *fields):
        self.parts.append(_obj(kind, *fields))

    def material(self, key: str, thickness: float, conductivity: Optional[float] = None,
                 scale: float = 1.0) -> str:
        if key == AIR_GAP:
            name = "AirGap %.3f" % thickness + ("" if scale == 1.0 else " x%.4f" % scale)
            if name not in self.materials:
                from .materials import air_gap_resistance
                self.materials[name] = _obj("Material:AirGap", name, air_gap_resistance(thickness) / scale)
            return name
        m = MATERIALS[key]
        lam = m.lambda_ if conductivity is None else conductivity
        name = "%s %.3f" % (key, thickness) + ("" if conductivity is None else " k%.4f" % lam)
        if name not in self.materials:
            self.materials[name] = _obj("Material", name, "MediumRough", float(thickness), float(lam),
                                        float(m.density), float(m.heat_capacity), 0.9, 0.6, 0.6)
        return name

    def no_mass(self, name: str, r: float) -> str:
        if name not in self.materials:
            self.materials[name] = _obj("Material:NoMass", name, "MediumRough", max(0.001, float(r)), 0.9, 0.6, 0.6)
        return name

    def construction(self, name: str, layers: List[str]):
        self.add("Construction", name, *layers)

    def text(self) -> str:
        return "".join(self.parts[:1] + list(self.materials.values()) + self.parts[1:])


def _assembly_layers(w: _Writer, assembly, scale: float = 1.0) -> List[str]:
    """The materials of the layers; ``scale`` multiplies every conductivity (divides every R)."""
    names = []
    for layer in assembly.layers:
        conductivity = None
        if scale != 1.0 and layer.material != AIR_GAP:
            conductivity = MATERIALS[layer.material].lambda_ * scale
        names.append(w.material(layer.material, float(layer.thickness), conductivity, scale))
    return names


def _wall_rect(start, end, side, z0, z1):
    """Vertices (upper left first, counterclockwise seen from outside) of a vertical rectangle."""
    a = math.radians(SIDE_AZIMUTH[side])
    nx, ny = math.sin(a), math.cos(a)  # outward normal in the model frame (north = +y)
    right = (-ny, nx)
    left_pt, right_pt = sorted([start, end], key=lambda p: p[0] * right[0] + p[1] * right[1])
    return [(left_pt[0], left_pt[1], z1), (left_pt[0], left_pt[1], z0),
            (right_pt[0], right_pt[1], z0), (right_pt[0], right_pt[1], z1)]


def _cells(lower, upper):
    """Grid cells inside a room of ``lower`` and outside every room of ``upper``."""
    xs = sorted({v for r in list(lower) + list(upper) for v in (r.bounds[0], r.bounds[2])})
    ys = sorted({v for r in list(lower) + list(upper) for v in (r.bounds[1], r.bounds[3])})
    out = []
    for x0, x1 in zip(xs, xs[1:]):
        for y0, y1 in zip(ys, ys[1:]):
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            inside = lambda rooms: any(r.bounds[0] < cx < r.bounds[2] and r.bounds[1] < cy < r.bounds[3]  # noqa: E731
                                       for r in rooms)
            if inside(lower) and not inside(upper):
                out.append((x0, y0, x1, y1))
    return out


def idf(h, weather_name: Optional[str] = None) -> str:
    """The EnergyPlus input file of the house (see the module docstring)."""
    from ..model import construction as C

    polygons = [r.name for f in h.floors for r in f.rooms if r.is_polygon]
    if polygons:  # the IDF geometry is made of boxes (docs/FREE_FORM.md: a later step)
        raise ValueError("the EnergyPlus export handles rectangular rooms only (polygon rooms: %s); "
                         "the monthly energy study handles any shape" % ", ".join(polygons))
    c, site = C.effective(h), C.effective_site(h)
    env = envelope(h)
    zone_code = env.zone
    meta = climate.data(zone_code)
    w = _Writer()
    w.add("Version", VERSION)
    w.add("SimulationControl", "No", "No", "No", "No", "Yes", "No", 1)
    w.add("Building", h.name, float(site.north), "Suburbs", 0.04, 0.4, "FullExterior", 25, 6)
    w.add("Timestep", 4)
    w.add("Site:Location", "CTE %s" % zone_code, float(meta["lat"]), float(meta["lon"]),
          float(meta["lon"]) / 15.0, float(meta["alt"]))
    w.add("RunPeriod", "Year", 1, 1, None, 12, 31, None, "Monday", "No", "No", "No", "No", "No")
    w.add("GlobalGeometryRules", "UpperLeftCorner", "Counterclockwise", "World")
    w.add("Site:GroundTemperature:BuildingSurface", *[float(t) for t in meta["t"]])
    w.add("ScheduleTypeLimits", "Any Number")
    w.add("Schedule:Constant", "Always On", "Any Number", 1.0)
    w.add("Schedule:Constant", "Dual Setpoint", "Any Number", 4.0)
    heat = ["Through: 5/31", "For: AllDays", "Until: 07:00", 17.0, "Until: 23:00", 20.0, "Until: 24:00", 17.0,
            "Through: 9/30", "For: AllDays", "Until: 24:00", -50.0,
            "Through: 12/31", "For: AllDays", "Until: 07:00", 17.0, "Until: 23:00", 20.0, "Until: 24:00", 17.0]
    cool = ["Through: 5/31", "For: AllDays", "Until: 24:00", 100.0,
            "Through: 9/30", "For: AllDays", "Until: 07:00", 27.0, "Until: 15:00", 100.0, "Until: 23:00", 25.0,
            "Until: 24:00", 27.0, "Through: 12/31", "For: AllDays", "Until: 24:00", 100.0]
    w.add("Schedule:Compact", "Heating Setpoint", "Any Number", *heat)
    w.add("Schedule:Compact", "Cooling Setpoint", "Any Number", *cool)
    # Anejo D table b, W/m2 (sensible occupancy; lighting + equipment)
    w.add("Schedule:Compact", "Occupancy Gains", "Any Number", "Through: 12/31", "For: Weekdays",
          "Until: 07:00", 2.15, "Until: 15:00", 0.54, "Until: 23:00", 1.08, "Until: 24:00", 2.15,
          "For: AllOtherDays", "Until: 24:00", 2.15)
    w.add("Schedule:Compact", "Lighting Equipment Gains", "Any Number", "Through: 12/31", "For: AllDays",
          "Until: 07:00", 0.88, "Until: 18:00", 2.64, "Until: 19:00", 4.40, "Until: 23:00", 8.80,
          "Until: 24:00", 4.40)

    # constructions
    walls = env.of("wall", "gable")
    wall_area = sum(s.area for s in walls)
    u_wall = thermal.u_value(c.exterior_wall, "exterior_wall")
    scale = 1.0
    if env.h_bridges > 0 and wall_area > 0:
        # every layer conducts more (same mass) so that U' A = U A + sum psi L
        target = u_wall + env.h_bridges / wall_area
        layers_r = c.exterior_wall.resistance("vertical")
        scale = layers_r / max(1e-3, 1.0 / target - 0.17)
    w.construction("Exterior Wall", _assembly_layers(w, c.exterior_wall, scale))
    w.construction("Roof", _assembly_layers(w, c.roof))
    slab = thermal.ground_slab(h)
    u_slab = thermal.slab_u(slab["b_prime"], thermal.insulation_resistance(c.ground_floor))
    r_ground = 1.0 / u_slab - 0.17 - c.ground_floor.resistance("horizontal")
    if r_ground >= 0.01:
        w.construction("Ground Floor", [w.no_mass("Ground equivalent", r_ground)] +
                       _assembly_layers(w, c.ground_floor))
    else:  # the table gives more than the layers alone: they conduct more
        scale = c.ground_floor.resistance("horizontal") / max(1e-3, 1.0 / u_slab - 0.17)
        w.construction("Ground Floor", _assembly_layers(w, c.ground_floor, scale))
    w.construction("Exposed Floor", _assembly_layers(w, c.ground_floor))
    w.construction("Interior Wall", _assembly_layers(w, c.interior_wall))
    w.construction("Intermediate Floor", _assembly_layers(w, c.intermediate_floor))
    w.construction("Door", [w.no_mass("Door layer", 1.0 / float(c.door_u) - 0.17)])
    windows: Dict[Tuple[float, float], str] = {}

    def window_construction(width, height):
        key = (round(width, 3), round(height, 3))
        if key not in windows:
            name = "Window %gx%g" % key
            u = c.window.u_window(width, height)
            shgc = c.window.g_glazing * (1.0 - float(c.window.frame_fraction))
            w.add("WindowMaterial:SimpleGlazingSystem", name + " glazing", u, shgc, min(0.9, shgc + 0.1))
            w.construction(name, [name + " glazing"])
            windows[key] = name
        return windows[key]

    w.add("Zone", ZONE, 0.0, 0.0, 0.0, 0.0, 1, 1, "autocalculate", float(env.volume), float(env.floor_area))

    def surface(name, kind, construction, boundary, points, sun=True):
        w.add("BuildingSurface:Detailed", name, kind, construction, ZONE, None, boundary, None,
              "SunExposed" if sun else "NoSun", "WindExposed" if sun else "NoWind", "autocalculate",
              len(points), *_vertices(points))

    floors = sorted(h.floors, key=lambda f: f.level)
    n = 0
    for f in floors:
        z0 = h.base_z(f.level)
        z1 = z0 + float(f.height)
        for wall in f.walls(base_z=z0):
            if not wall.exterior:
                continue
            n += 1
            side = re.search(r":(north|south|east|west)", wall.id).group(1)
            name = "Wall %d %s" % (n, wall.id)
            surface(name, "Wall", "Exterior Wall", "Outdoors", _wall_rect(wall.start, wall.end, side, z0, z1))
            dx, dy = (wall.end[0] - wall.start[0]) / wall.length, (wall.end[1] - wall.start[1]) / wall.length
            for k, op in enumerate(f.openings_for(wall.id)):
                u0, u1 = op.span(wall.length)
                p0 = (wall.start[0] + dx * u0, wall.start[1] + dy * u0)
                p1 = (wall.start[0] + dx * u1, wall.start[1] + dy * u1)
                zs, ze = op.z_span()
                pts = _wall_rect(p0, p1, side, z0 + zs, z0 + ze)
                if op.kind == "window":
                    w.add("FenestrationSurface:Detailed", "%s window %d" % (name, k), "Window",
                          window_construction(float(op.width), float(op.height)), name, None, "autocalculate",
                          None, 1, 4, *_vertices(pts))
                else:
                    w.add("FenestrationSurface:Detailed", "%s door %d" % (name, k), "Door", "Door", name, None,
                          "autocalculate", None, 1, 4, *_vertices(pts))
        inner = sum(x.length for x in f.walls() if not x.exterior) * float(f.height)
        if inner > 0:
            w.add("InternalMass", "Interior walls L%d" % f.level, "Interior Wall", ZONE, None, 2 * inner)
    for r in floors[0].rooms:
        x0, y0, x1, y1 = r.bounds
        z = h.base_z(floors[0].level)
        surface("Ground floor %s" % r.name, "Floor", "Ground Floor", "Ground",
                [(x0, y1, z), (x1, y1, z), (x1, y0, z), (x0, y0, z)], sun=False)
    for below, above in zip(floors, floors[1:]):
        z = h.base_z(above.level)
        for i, (x0, y0, x1, y1) in enumerate(_cells(below.rooms, above.rooms)):
            surface("Flat roof L%d %d" % (below.level, i), "Roof", "Roof", "Outdoors",
                    [(x0, y1, z), (x0, y0, z), (x1, y0, z), (x1, y1, z)])
        for i, (x0, y0, x1, y1) in enumerate(_cells(above.rooms, below.rooms)):
            surface("Exposed floor L%d %d" % (above.level, i), "Floor", "Exposed Floor", "Outdoors",
                    [(x0, y1, z), (x1, y1, z), (x1, y0, z), (x0, y0, z)])
        covered = sum(max(0.0, min(a.bounds[2], b.bounds[2]) - max(a.bounds[0], b.bounds[0])) *
                      max(0.0, min(a.bounds[3], b.bounds[3]) - max(a.bounds[1], b.bounds[1]))
                      for a in below.rooms for b in above.rooms)
        if covered > 0:
            w.add("InternalMass", "Floor between L%d and L%d" % (below.level, above.level), "Intermediate Floor",
                  ZONE, None, 2 * covered)
    # the roof: its two slopes over the footprint (envelope.py takes the plan of the top floor:
    # the same for a house whose top floor fills the footprint) and the two gables
    top = floors[-1]
    x0, y0, x1, y1 = h.footprint()
    zt = h.base_z(top.level) + float(top.height)
    rise = h.roof.height_for(x1 - x0, y1 - y0)
    zr = zt + rise
    if h.roof.resolved_ridge_axis(x1 - x0, y1 - y0) == "x":
        ym = (y0 + y1) / 2
        surface("Roof south", "Roof", "Roof", "Outdoors", [(x0, ym, zr), (x0, y0, zt), (x1, y0, zt), (x1, ym, zr)])
        surface("Roof north", "Roof", "Roof", "Outdoors", [(x1, ym, zr), (x1, y1, zt), (x0, y1, zt), (x0, ym, zr)])
        surface("Gable east", "Wall", "Exterior Wall", "Outdoors", [(x1, ym, zr), (x1, y0, zt), (x1, y1, zt)])
        surface("Gable west", "Wall", "Exterior Wall", "Outdoors", [(x0, ym, zr), (x0, y1, zt), (x0, y0, zt)])
    else:
        xm = (x0 + x1) / 2
        surface("Roof east", "Roof", "Roof", "Outdoors", [(xm, y0, zr), (x1, y0, zt), (x1, y1, zt), (xm, y1, zr)])
        surface("Roof west", "Roof", "Roof", "Outdoors", [(xm, y1, zr), (x0, y1, zt), (x0, y0, zt), (xm, y0, zr)])
        surface("Gable north", "Wall", "Exterior Wall", "Outdoors", [(xm, y1, zr), (x1, y1, zt), (x0, y1, zt)])
        surface("Gable south", "Wall", "Exterior Wall", "Outdoors", [(xm, y0, zr), (x0, y0, zt), (x1, y0, zt)])

    # internal gains, ventilation + infiltration, ideal loads
    w.add("OtherEquipment", "Occupancy", "None", ZONE, "Occupancy Gains", "Watts/Area", None, 1.0, None,
          0.0, 0.5, 0.0, 0.0, "Occupancy")
    w.add("OtherEquipment", "Lighting and equipment", "None", ZONE, "Lighting Equipment Gains", "Watts/Area",
          None, 1.0, None, 0.0, 0.5, 0.0, 0.0, "Lighting")
    study = energy.study(h)
    air = study["airtightness"]
    flow = air["ventilation_l_s"] / 1000.0 + air["infiltration_ach"] * env.volume / 3600.0
    w.add("ZoneInfiltration:DesignFlowRate", "Ventilation and infiltration", ZONE, "Always On", "Flow/Zone",
          flow, None, None, None, 1.0, 0.0, 0.0, 0.0)
    w.add("ZoneControl:Thermostat", "House Thermostat", ZONE, "Dual Setpoint",
          "ThermostatSetpoint:DualSetpoint", "House Dual Setpoint")
    w.add("ThermostatSetpoint:DualSetpoint", "House Dual Setpoint", "Heating Setpoint", "Cooling Setpoint")
    w.add("ZoneHVAC:EquipmentConnections", ZONE, "House Equipment", "House Supply Inlet", None,
          "House Zone Air", "House Return Air")
    w.add("ZoneHVAC:EquipmentList", "House Equipment", "SequentialLoad", "ZoneHVAC:IdealLoadsAirSystem",
          "House Ideal Loads", 1, 1, None, None)
    w.add("ZoneHVAC:IdealLoadsAirSystem", "House Ideal Loads", None, "House Supply Inlet", None, None,
          50.0, 13.0, 0.0156, 0.0077, "NoLimit", None, None, "NoLimit", None, None, None, None,
          "ConstantSupplyHumidityRatio", None, "ConstantSupplyHumidityRatio")
    for var in ("Zone Ideal Loads Zone Sensible Heating Energy", "Zone Ideal Loads Zone Sensible Cooling Energy",
                "Zone Mean Air Temperature"):
        w.add("Output:Variable", "*", var, "Monthly")
    w.add("OutputControl:Table:Style", "Comma")
    return w.text()


def climate_dir() -> str:
    return os.environ.get("CTE_CLIMATE_DIR", "/opt/cte-climate")


def epw(zone: str, directory: Optional[str] = None) -> Optional[str]:
    """The EPW text of a zone from its CTE ``.met`` file, or None when the file is not here."""
    path = os.path.join(directory or climate_dir(), "zona%s.met" % zone.replace("alfa", "Alfa"))
    if not os.path.exists(path):
        return None
    with open(path, encoding="latin-1") as handle:
        return met_to_epw(handle.read(), zone)


def export(h, folder: str) -> Dict[str, str]:
    """Write house.idf (and the EPW of its zone when the CTE climate files are here)."""
    os.makedirs(folder, exist_ok=True)
    zone = envelope(h).zone
    files = {"idf": os.path.join(folder, "house.idf")}
    with open(files["idf"], "w") as handle:
        handle.write(idf(h))
    text = epw(zone)
    if text is not None:
        files["epw"] = os.path.join(folder, "zona%s.epw" % zone)
        with open(files["epw"], "w") as handle:
            handle.write(text)
    return files


def available() -> bool:
    return shutil.which(os.environ.get("ENERGYPLUS", "energyplus")) is not None


def run(h, folder: str, timeout: float = 600) -> Dict:
    """Run EnergyPlus on the house and compare its annual demand with the monthly method."""
    files = export(h, folder)
    if "epw" not in files:
        raise RuntimeError("no CTE climate file for zone %s in %s" % (envelope(h).zone, climate_dir()))
    program = shutil.which(os.environ.get("ENERGYPLUS", "energyplus"))
    if program is None:
        raise RuntimeError("EnergyPlus is not installed here (docker compose --profile energyplus)")
    out = os.path.join(folder, "eplus")
    proc = subprocess.run([program, "-r", "-w", files["epw"], "-d", out, files["idf"]],
                          capture_output=True, text=True, timeout=timeout)
    err = os.path.join(out, "eplusout.err")
    errors = open(err).read() if os.path.exists(err) else ""
    if proc.returncode != 0 or "EnergyPlus Completed Successfully" not in errors:
        severe = [l.strip() for l in errors.splitlines() if "** Severe" in l or "**  Fatal" in l][:8]
        raise RuntimeError("EnergyPlus failed: %s" % ("; ".join(severe) or proc.stderr[-500:]))
    monthly = read_monthly(os.path.join(out, "eplusout.csv"))
    study = energy.study(h)
    ep_h, ep_c = sum(m["heating_kwh"] for m in monthly), sum(m["cooling_kwh"] for m in monthly)
    area = study["floor_area"]
    warnings = len(re.findall(r"\*\* Warning \*\*", errors))
    return {
        "files": dict(files, err=err, csv=os.path.join(out, "eplusout.csv")),
        "warnings": warnings,
        "energyplus": {"heating_kwh": round(ep_h, 1), "cooling_kwh": round(ep_c, 1),
                       "heating_kwh_m2": round(ep_h / area, 1), "cooling_kwh_m2": round(ep_c / area, 1),
                       "monthly": monthly},
        "monthly_method": {"heating_kwh": study["heating_kwh"], "cooling_kwh": study["cooling_kwh"],
                           "heating_kwh_m2": study["heating_kwh_m2"], "cooling_kwh_m2": study["cooling_kwh_m2"]},
        "gap": {"heating_pct": _gap(study["heating_kwh"], ep_h), "cooling_pct": _gap(study["cooling_kwh"], ep_c)},
    }


def _gap(monthly_method: float, reference: float) -> Optional[float]:
    if reference <= 1e-6:
        return None
    return round(100.0 * (monthly_method - reference) / reference, 1)


def read_monthly(path: str) -> List[Dict]:
    """Monthly sensible heating and cooling (kWh) and mean air temperature of eplusout.csv."""
    with open(path, newline="") as handle:
        rows = list(csv.reader(handle))
    head = rows[0]
    col = lambda text: next(i for i, h in enumerate(head) if text in h)  # noqa: E731
    ih, ic, it = col("Sensible Heating Energy"), col("Sensible Cooling Energy"), col("Zone Mean Air Temperature")
    out = []
    for r in rows[1:13]:
        out.append({"month": r[0].strip(), "heating_kwh": round(float(r[ih]) / 3.6e6, 1),
                    "cooling_kwh": round(float(r[ic]) / 3.6e6, 1), "t_air": round(float(r[it]), 2)})
    return out


def main(argv=None):
    """``python3 -m blender.physics.energyplus house.json [out_dir] [--run]``."""
    import argparse
    import json

    from ..model import House

    parser = argparse.ArgumentParser(description=main.__doc__)
    parser.add_argument("house")
    parser.add_argument("out", nargs="?", default="out/energyplus")
    parser.add_argument("--run", action="store_true")
    args = parser.parse_args(argv)
    h = House.load(args.house)
    h.validate()
    if args.run:
        result = run(h, args.out)
        result["energyplus"].pop("monthly")
        print(json.dumps(result, indent=1))
    else:
        print(json.dumps(export(h, args.out), indent=1))


if __name__ == "__main__":
    main()
