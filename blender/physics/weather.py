"""A CTE reference climate file (``zonaXX.met``) as an EnergyPlus weather file (EPW).

The CTE files (DB-HE, "Archivos climáticos CTE DB-HE", the zip
https://www.codigotecnico.org/pdf/Documentos/HE/CTEdatosMET_20140418.zip) have one line per
hour: month, day, hour, dry-bulb temperature (C), effective sky temperature (C), direct and
diffuse irradiance on the horizontal (W/m2), humidity ratio (kg/kg), relative humidity (%),
wind speed (m/s) and direction (deg), solar azimuth and zenith (deg). They are in SOLAR time:
the EPW gets the time zone ``longitude / 15`` so that EnergyPlus puts the sun where the data
has it (up to the equation of time).

Derived fields: dew point (from the humidity ratio and the pressure of the altitude, Magnus
formula), direct normal irradiance (direct horizontal / cos zenith, 0 below 2 degrees of sun),
global horizontal (direct + diffuse), infrared from the sky (sigma T_sky^4). The rest is the
EPW "missing" value, which EnergyPlus fills or ignores.
"""

from __future__ import annotations

import math
from typing import List

SIGMA = 5.670374e-8


def pressure(altitude: float) -> float:
    """Standard atmospheric pressure (Pa) at an altitude (m)."""
    return 101325.0 * (1.0 - 2.25577e-5 * float(altitude)) ** 5.25588


def dew_point(humidity_ratio: float, p: float) -> float:
    """Dew point (C) from the humidity ratio (kg/kg) and the pressure (Pa) (Magnus, over water)."""
    pw = max(1e-3, humidity_ratio * p / (0.621945 + humidity_ratio))  # Pa
    g = math.log(pw / 611.2)
    return 243.12 * g / (17.62 - g)


def parse_met(text: str):
    lines = [l for l in text.splitlines() if l.strip()]
    lat, lon, alt, ref = (float(v) for v in lines[1].split()[:4])
    rows = [[float(v) for v in l.split()] for l in lines[2:] if len(l.split()) >= 13]
    return {"name": lines[0].strip(), "lat": lat, "lon": lon, "alt": alt, "reflong": ref, "rows": rows}


def met_to_epw(text: str, zone: str = "") -> str:
    met = parse_met(text)
    p = pressure(met["alt"])
    tz = met["lon"] / 15.0
    head = [
        "LOCATION,CTE %s,,ESP,CTE DB-HE zona%s.met,000000,%.4f,%.4f,%.3f,%.1f" % (
            zone, zone, met["lat"], met["lon"], tz, met["alt"]),
        "DESIGN CONDITIONS,0",
        "TYPICAL/EXTREME PERIODS,0",
        "GROUND TEMPERATURES,0",
        "HOLIDAYS/DAYLIGHT SAVINGS,No,0,0,0",
        "COMMENTS 1,CTE DB-HE reference climate %s converted by blender-architecture "
        "(blender/physics/weather.py); solar time" % zone,
        "COMMENTS 2,",
        "DATA PERIODS,1,1,Data,Sunday, 1/ 1,12/31",
    ]
    out: List[str] = list(head)
    for r in met["rows"]:
        month, day, hour, t, t_sky, beam_h, diffuse, w, rh, wind, wind_dir, _az, zenith = r[:13]
        cosz = math.cos(math.radians(zenith))
        dni = beam_h / cosz if cosz > 0.035 and beam_h > 0 else 0.0
        dni = min(dni, 1200.0)
        ir = SIGMA * (t_sky + 273.15) ** 4
        fields = [2014, int(month), int(day), int(hour), 60, "?9?9?9?9E0?9?9?9?9?9?9?9?9?9?9?9?9?9?9?9*9*9?9?9?9",
                  "%.1f" % t, "%.1f" % dew_point(w, p), "%d" % round(min(100, max(1, rh))), "%d" % round(p),
                  9999, 9999, "%.1f" % ir, "%.0f" % (beam_h + diffuse), "%.0f" % dni, "%.0f" % diffuse,
                  999999, 999999, 999999, 9999, "%.0f" % (wind_dir % 360), "%.1f" % wind,
                  99, 99, 9999, 99999, 9, 999999999, 999, 0.999, 999, 99, 999, 999, 99]
        out.append(",".join(str(f) for f in fields))
    return "\n".join(out) + "\n"
