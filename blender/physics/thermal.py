"""Thermal transmittance (U) of the construction elements, by CTE DA DB-HE/1.

* Opaque elements in contact with the outside air (DA DB-HE/1 section 1, eq. 1):
  ``U = 1 / (Rsi + sum(e_i / lambda_i) + Rse)``, with the surface resistances of table 1
  (walls: Rsi 0.13, Rse 0.04; roofs, upward flow: 0.10 / 0.04) and of table 6 for the
  interior partitions (vertical 0.13 / 0.13, horizontal 0.10 / 0.10).
* Slabs on the ground (DA DB-HE/1 section 1.2, case 1, table 3): U_s from the
  characteristic length ``B' = A / (P / 2)`` (A: area of the slab, P: its exposed perimeter)
  and the thermal resistance of its insulation ``Ra``. The table is read with the column
  Ra = 0 (no insulation) and the columns D >= 1.5 m (insulation over the whole slab), and
  interpolated linearly in B' and Ra; past Ra = 2.5 m2K/W the extra resistance is added in
  series: ``U = 1 / (1 / U(2.5) + Ra - 2.5)`` (an extrapolation of ours).
* Windows: UNE-EN ISO 10077-1 (``WindowSpec.u_window``).
"""

from __future__ import annotations

from typing import Dict

from .materials import interpolate

#: (Rsi, Rse) by element (DA DB-HE/1 tables 1 and 6).
SURFACE = {"exterior_wall": (0.13, 0.04), "roof": (0.10, 0.04), "interior_wall": (0.13, 0.13),
           "intermediate_floor": (0.10, 0.10)}

_B = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 12, 14, 16, 18, 20]
_RA = [0.0, 0.5, 1.0, 1.5, 2.0, 2.5]
# DA DB-HE/1 table 3, U_s (W/m2K): Ra = 0 from the first column, Ra 0.5..2.5 from D >= 1.5 m
# (B' = 1 has no value there: the D = 1.0 m row is used).
_US = {
    1: [2.35, 1.39, 1.01, 0.80, 0.66, 0.57],
    2: [1.56, 1.04, 0.83, 0.70, 0.61, 0.55],
    3: [1.20, 0.85, 0.71, 0.63, 0.57, 0.53],
    4: [0.99, 0.73, 0.62, 0.56, 0.51, 0.48],
    5: [0.85, 0.64, 0.55, 0.50, 0.47, 0.44],
    6: [0.74, 0.57, 0.50, 0.45, 0.43, 0.41],
    7: [0.66, 0.51, 0.45, 0.42, 0.39, 0.37],
    8: [0.60, 0.47, 0.42, 0.38, 0.36, 0.35],
    9: [0.55, 0.43, 0.39, 0.36, 0.34, 0.33],
    10: [0.51, 0.40, 0.36, 0.34, 0.32, 0.31],
    12: [0.44, 0.36, 0.32, 0.30, 0.28, 0.27],
    14: [0.39, 0.32, 0.29, 0.27, 0.26, 0.25],
    16: [0.35, 0.29, 0.26, 0.25, 0.24, 0.23],
    18: [0.32, 0.27, 0.24, 0.23, 0.22, 0.21],
    20: [0.30, 0.25, 0.22, 0.21, 0.20, 0.20],
}


def u_value(assembly, element: str) -> float:
    """U (W/m2K) of an assembly that is not a slab on the ground."""
    rsi, rse = SURFACE[element]
    position = "vertical" if element.endswith("wall") else "horizontal"
    return 1.0 / (rsi + assembly.resistance(position) + rse)


def insulation_resistance(assembly) -> float:
    """Ra: the thermal resistance of the insulation layers of an assembly (m2K/W)."""
    return sum(l.resistance("horizontal") for l in assembly.layers if l.group == "insulation")


def slab_u(b_prime: float, ra: float) -> float:
    """U_s (W/m2K) of a slab on the ground (DA DB-HE/1 table 3, see the module docstring)."""
    b = max(1.0, min(20.0, float(b_prime)))
    ra = max(0.0, float(ra))
    extra = max(0.0, ra - 2.5)
    ra = min(ra, 2.5)

    def row(bk):
        return interpolate(list(zip(_RA, _US[bk])), ra)

    lo = max(k for k in _B if k <= b)
    hi = min(k for k in _B if k >= b)
    u = row(lo) if lo == hi else row(lo) + (row(hi) - row(lo)) * (b - lo) / (hi - lo)
    return 1.0 / (1.0 / u + extra) if extra else u


def b_prime(area: float, exposed_perimeter: float) -> float:
    """Characteristic length B' = A / (P / 2) (DA DB-HE/1 eq. 4)."""
    return float(area) / (0.5 * float(exposed_perimeter)) if exposed_perimeter > 0 else 20.0


def ground_slab(house) -> Dict[str, float]:
    """Area, exposed perimeter and B' of the ground floor slab of a house: the rooms of the
    lowest floor, and the length of its exterior walls."""
    ground = min(house.floors, key=lambda f: f.level)
    area = sum(r.area for r in ground.rooms)
    perimeter = sum(w.length for w in ground.walls() if w.exterior)
    return {"area": area, "perimeter": perimeter, "b_prime": b_prime(area, perimeter)}


def element_u(construction, element: str, house=None) -> float:
    """U of an element of a construction; the ground floor needs the house (its B')."""
    assembly = construction.assembly(element)
    if element == "ground_floor":
        b = ground_slab(house)["b_prime"] if house is not None else 8.0
        return slab_u(b, insulation_resistance(assembly))
    return u_value(assembly, element)
