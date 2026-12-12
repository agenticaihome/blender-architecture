"""Condensation risk of the envelope, by CTE DA DB-HE/2 and UNE-EN ISO 13788 (pure Python).

An ESTIMATE for design decisions, not a certified check. Conditions (DA DB-HE/2 section 2):
inside 20 C and 55 % relative humidity (residential, humidity class 3 or less); outside the
monthly mean temperature and humidity of the CTE reference climate of the zone (DA DB-HE/2
uses its table C.1 of the province capitals; the reference climate of the zone is the same
kind of data).

Surface condensation (DA DB-HE/2 4.1): the temperature factor of the inner surface
``f_Rsi = 1 - 0.25 U`` (eq. 9) of every opaque element must be at least ``f_Rsi,min`` of
table 1 for its winter zone (class 3: 0.42 / 0.50 / 0.52 / 0.56 / 0.61 / 0.64 for alpha, A,
B, C, D, E). Thermal bridges need a 2D calculation (UNE-EN ISO 10211): not done here.

Interstitial condensation (DA DB-HE/2 4.2, the Glaser method, and UNE-EN ISO 13788 for the
monthly balance): through the layers, the temperature falls with their thermal resistance
(eq. 14-16) and the vapour pressure with their equivalent air thickness ``Sd = e mu``
(eq. 17-18). Where the vapour pressure would exceed the saturation pressure
(``p_sat = 610.5 exp(17.269 t / (237.3 + t))``, ``21.875`` and ``265.5`` below 0 C) the water
condenses at that interface; the profile is then the lowest line under the saturation
pressures (ISO 13788, 6.3) and the rate at a condensation interface is
``g = delta_0 (slope in - slope out)``, delta_0 = 2e-10 kg/(m s Pa). Month by month, the water
gathers and dries out (an interface with water stays at saturation); two years from October,
the second one reported. DA DB-HE/2 does not check elements on the ground, nor walls with a
vapour barrier on the warm side; condensation in an insulation layer is not admissible
(DA DB-HE/2 4.2.1), elsewhere it must dry out within the year.
"""

from __future__ import annotations

import math
from typing import Dict, List, Tuple

from . import climate, thermal
from .materials import AIR_GAP, MATERIALS

THETA_I, PHI_I = 20.0, 0.55
DELTA_0 = 2e-10  # kg/(m s Pa)
F_RSI_MIN = {"α": 0.42, "A": 0.50, "B": 0.52, "C": 0.56, "D": 0.61, "E": 0.64}
DAYS = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
CHECKED = ("exterior_wall", "roof")  # ground floors are not checked (DA DB-HE/2 4.2.1)


def p_sat(t: float) -> float:
    """Saturation vapour pressure (Pa) at t (C), ISO 13788 annex E / DA DB-HE/2 eq. 11."""
    if t >= 0:
        return 610.5 * math.exp(17.269 * t / (237.3 + t))
    return 610.5 * math.exp(21.875 * t / (265.5 + t))


def f_rsi(u: float) -> float:
    return 1.0 - 0.25 * float(u)


def mu(layer) -> float:
    return 1.0 if layer.material == AIR_GAP else MATERIALS[layer.material].mu


def profile(assembly, element: str, t_e: float, rh_e: float) -> Dict:
    """Temperatures, saturation and vapour pressures at the interfaces of an assembly
    (outside -> inside), for an outdoor temperature and relative humidity (0-1)."""
    rsi, rse = thermal.SURFACE[element]
    position = "vertical" if element.endswith("wall") else "horizontal"
    rs = [l.resistance(position) for l in assembly.layers]
    total = rse + sum(rs) + rsi
    dt = THETA_I - t_e
    temps = [t_e + rse / total * dt]  # outer surface
    for r in rs:
        temps.append(temps[-1] + r / total * dt)
    sd = [float(l.thickness) * mu(l) for l in assembly.layers]
    x = [0.0]
    for s in sd:
        x.append(x[-1] + s)
    return {"t": temps, "psat": [p_sat(t) for t in temps], "x": x, "sd": sd,
            "pe": rh_e * p_sat(t_e), "pi": PHI_I * p_sat(THETA_I),
            "t_si": temps[-1] + rsi / total * dt}


def _line(points, xs):
    """Values at xs of the polyline through points (sorted by x)."""
    out = []
    for x in xs:
        for (x0, y0), (x1, y1) in zip(points, points[1:]):
            if x0 - 1e-12 <= x <= x1 + 1e-12:
                out.append(y0 + (y1 - y0) * ((x - x0) / (x1 - x0) if x1 > x0 else 0.0))
                break
    return out


def balance(prof: Dict, wet: Dict[int, float]) -> Tuple[Dict[int, float], List[float]]:
    """The vapour pressure profile and the condensation (+) / drying (-) rate (kg/m2 s) at each
    interface that condenses or holds water (``wet``: interface -> kg/m2 held)."""
    x, psat = prof["x"], prof["psat"]
    n = len(x)
    fixed = set(i for i, w in wet.items() if w > 0)
    while True:
        pts = [(x[0], prof["pe"])] + [(x[i], psat[i]) for i in sorted(fixed)] + [(x[-1], prof["pi"])]
        p = _line(pts, x)
        over = [i for i in range(1, n - 1) if i not in fixed and p[i] > psat[i] + 1e-9]
        if not over:
            rates = {}
            for i in sorted(fixed):
                k = sorted(fixed).index(i)
                left = pts[k]
                right = pts[k + 2]
                here = pts[k + 1]
                g_in = (right[1] - here[1]) / max(1e-9, right[0] - here[0])  # from the inside
                g_out = (here[1] - left[1]) / max(1e-9, here[0] - left[0])  # to the outside
                rates[i] = DELTA_0 * (g_in - g_out)
            dry = [i for i, g in rates.items() if g < 0 and wet.get(i, 0.0) <= 0]
            if not dry:
                return rates, p
            fixed -= set(dry)
        else:
            # the interface with the largest excess condenses first (ISO 13788 6.3)
            fixed.add(max(over, key=lambda i: p[i] - psat[i]))


def interstitial(assembly, element: str, zone: str) -> Dict:
    """Month by month condensation and drying of an assembly in a climate zone."""
    data = climate.data(zone)
    n = len(assembly.layers) + 1
    wet: Dict[int, float] = {}
    months = []
    order = [(9 + k) % 12 for k in range(24)]  # October, two years
    for step, m in enumerate(order):
        prof = profile(assembly, element, data["t"][m], data["rh"][m] / 100.0)
        rates, _ = balance(prof, wet)
        seconds = DAYS[m] * 86400.0
        for i, g in rates.items():
            wet[i] = max(0.0, wet.get(i, 0.0) + g * seconds)
        if step >= 12:
            months.append({"month": m, "condensing": {i: g * seconds for i, g in rates.items() if g > 0},
                           "held": {i: w for i, w in wet.items() if w > 0}})
    january = profile(assembly, element, data["t"][0], data["rh"][0] / 100.0)
    jan_rates, jan_p = balance(january, {})
    peak = max([sum(m["held"].values()) for m in months] + [0.0])
    left = sum(wet.values())
    places = sorted({i for m in months for i in list(m["condensing"]) + list(m["held"])})
    names = [l.material for l in assembly.layers]

    def where(i):  # interface i is between layer i-1 (outside) and layer i (inside)
        return "%s | %s" % (names[i - 1], names[i]) if 0 < i < n - 1 else "surface"

    in_insulation = any(assembly.layers[i - 1].group == "insulation" or assembly.layers[i].group == "insulation"
                        for i in places if 0 < i < n - 1)
    return {
        "january": {"t": [round(t, 2) for t in january["t"]], "psat": [round(p) for p in january["psat"]],
                    "p": [round(p) for p in jan_p], "pi": round(january["pi"]), "pe": round(january["pe"]),
                    "condensation_g_m2_month": round(sum(jan_rates.values()) * 31 * 86400 * 1000, 1),
                    "interfaces": [where(i) for i in sorted(jan_rates)]},
        "interfaces": [where(i) for i in places],
        "max_g_m2": round(peak * 1000, 1),
        "left_g_m2": round(left * 1000, 1),
        "dries_out": left * 1000 < 0.1,
        "in_insulation": bool(in_insulation),
        "pass": peak * 1000 < 0.1 or (left * 1000 < 0.1 and not in_insulation),
    }


def study(h) -> Dict:
    from ..model import construction as C
    from .envelope import envelope

    c = C.effective(h)
    zone = envelope(h).zone
    letter = climate.winter(zone)
    limit = F_RSI_MIN[letter]
    data = climate.data(zone)
    surface = []
    for element in ("exterior_wall", "roof", "ground_floor"):
        u = thermal.element_u(c, element, h)
        f = f_rsi(u)
        surface.append({"element": element, "u": round(u, 3), "f_rsi": round(f, 3), "f_rsi_min": limit,
                        "pass": round(f, 3) >= limit})
    inter = {}
    for element in CHECKED:
        inter[element] = interstitial(c.assembly(element), element, zone)
    checks = [{"check": "fRsi %s" % s["element"], "value": s["f_rsi"], "limit": s["f_rsi_min"], "unit": "",
               "pass": s["pass"], "ref": "DA DB-HE/2 tabla 1"} for s in surface]
    checks += [{"check": "Glaser %s" % e, "value": r["max_g_m2"], "limit": 0.0, "unit": "g/m2",
                "pass": r["pass"], "ref": "DA DB-HE/2 4.2"} for e, r in inter.items()]
    return {"zone": zone, "zone_label": climate.label(zone), "inside": {"t": THETA_I, "rh": PHI_I * 100},
            "january": {"t": data["t"][0], "rh": data["rh"][0]},
            "surface": surface, "interstitial": inter, "checks": checks,
            "estimate": "Estimación (DA DB-HE/2: fRsi y método de Glaser; balance mensual de UNE-EN ISO 13788); "
                        "no es una verificación certificada; sin puentes térmicos."}
