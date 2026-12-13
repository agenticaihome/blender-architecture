"""The material library: typical design values of building materials.

Each material has its thermal conductivity ``lambda_`` (W/m K), density ``density``
(kg/m3), specific heat ``heat_capacity`` (J/kg K) and water vapour resistance factor
``mu`` (-). They are typical values of a generic product, for estimates; a real project
uses the declared values of the products it buys.

Sources (``source`` of each material):

* ``CEC``: Catálogo de Elementos Constructivos del CTE (Instituto Eduardo Torroja /
  Ministerio, v6.3), the generic materials of its database (the same names and values as
  the material database of the official tool HULC).
* ``ISO``: UNE-EN ISO 10456:2012, table 3 (design values of building materials).
* ``EN``: a typical declared value of the product standard (EN 13171 wood fibre, EN 13165
  PUR/PIR); the generic catalogues have no row for it.

``AIR_GAP`` is not a material: an unventilated air layer whose thermal resistance comes
from DA DB-HE/1 table 2 (it depends on its thickness and on the direction of the heat
flow), see :func:`air_gap_resistance`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Optional


@dataclass(frozen=True)
class Material:
    key: str
    es: str
    en: str
    lambda_: float  # W/m K
    density: float  # kg/m3
    heat_capacity: float  # J/kg K
    mu: float  # water vapour resistance factor
    group: str  # stone, masonry, concrete, mortar, board, insulation, wood, finish, membrane
    source: str

    def to_dict(self) -> Dict:
        return {"key": self.key, "es": self.es, "en": self.en, "lambda": self.lambda_,
                "density": self.density, "heat_capacity": self.heat_capacity, "mu": self.mu,
                "group": self.group, "source": self.source}


_M = [
    # stone (ISO 10456 table 3, natural stone)
    Material("granite", "Granito", "Granite", 2.8, 2600, 1000, 10000, "stone", "ISO"),
    Material("limestone", "Piedra caliza (semidura)", "Limestone (medium hard)", 1.4, 2000, 1000, 50,
             "stone", "ISO"),
    Material("sandstone", "Arenisca", "Sandstone", 2.3, 2600, 1000, 40, "stone", "ISO"),
    Material("slate", "Pizarra", "Slate", 2.2, 2400, 1000, 800, "stone", "ISO"),
    # masonry (CEC: fábricas de ladrillo)
    Material("brick_solid", "Ladrillo macizo (1/2 pie LM)", "Solid brick", 0.991, 2170, 1000, 10,
             "masonry", "CEC"),
    Material("brick_perforated", "Ladrillo perforado (1/2 pie LP)", "Perforated brick", 0.667, 1140,
             1000, 10, "masonry", "CEC"),
    Material("brick_hollow", "Ladrillo hueco doble (tabicón LH)", "Hollow brick", 0.432, 930, 1000, 10,
             "masonry", "CEC"),
    # concrete and mortars (CEC)
    Material("concrete", "Hormigón en masa (2300-2600)", "Concrete", 2.0, 2450, 1000, 80, "concrete", "CEC"),
    Material("concrete_reinforced", "Hormigón armado", "Reinforced concrete", 2.5, 2600, 1000, 80,
             "concrete", "CEC"),
    Material("mortar", "Mortero de cemento o cal (revoco)", "Cement mortar (render)", 1.3, 1900, 1000, 10,
             "mortar", "CEC"),
    Material("lime_plaster", "Revoco de cal y arena", "Lime plaster", 0.8, 1600, 1000, 10, "mortar", "ISO"),
    Material("gypsum_plaster", "Enlucido de yeso", "Gypsum plaster", 0.57, 1150, 1000, 6, "mortar", "CEC"),
    Material("plasterboard", "Placa de yeso laminado (PYL)", "Gypsum plasterboard", 0.25, 825, 1000, 4,
             "board", "CEC"),
    # insulation
    Material("mineral_wool", "Lana mineral (MW)", "Mineral wool", 0.040, 40, 1000, 1, "insulation", "CEC"),
    Material("eps", "Poliestireno expandido (EPS)", "Expanded polystyrene (EPS)", 0.037, 30, 1000, 20,
             "insulation", "CEC"),
    Material("xps", "Poliestireno extruido (XPS)", "Extruded polystyrene (XPS)", 0.034, 38, 1000, 100,
             "insulation", "CEC"),
    Material("pur", "Poliuretano (PUR/PIR)", "Polyurethane (PUR/PIR)", 0.028, 35, 1000, 60, "insulation", "EN"),
    Material("wood_fibre", "Fibra de madera", "Wood fibre", 0.040, 160, 2100, 5, "insulation", "EN"),
    # wood (CEC: maderas; ISO for OSB)
    Material("softwood", "Madera de conífera (peso medio)", "Softwood", 0.15, 480, 1600, 20, "wood", "CEC"),
    Material("hardwood", "Madera de frondosa (peso medio)", "Hardwood", 0.18, 660, 1600, 50, "wood", "CEC"),
    Material("osb", "Tablero de virutas orientadas (OSB)", "Oriented strand board (OSB)", 0.13, 650, 1700, 30,
             "wood", "ISO"),
    # finishes and membranes (CEC)
    Material("ceramic_tile", "Baldosa cerámica", "Ceramic floor tile", 1.0, 2000, 800, 30, "finish", "CEC"),
    Material("roof_tile", "Teja cerámica", "Clay roof tile", 1.3, 2300, 840, 30, "finish", "CEC"),
    Material("bitumen", "Lámina bituminosa", "Bitumen membrane", 0.23, 1100, 1000, 50000, "membrane", "CEC"),
    Material("vapour_barrier", "Barrera de vapor (polietileno)", "Vapour barrier (polyethylene)", 0.33, 920,
             2200, 100000, "membrane", "CEC"),
    Material("gravel", "Arena y grava", "Sand and gravel", 2.0, 1700, 910, 50, "finish", "ISO"),
]
MATERIALS: Dict[str, Material] = {m.key: m for m in _M}
AIR_GAP = "air_gap"
GROUPS = ("stone", "masonry", "concrete", "mortar", "board", "insulation", "wood", "finish", "membrane")

#: Words of the natural language parser (folded: no accents, lower case) for each material key.
WORDS = {
    "granite": "granito|granite",
    "limestone": "piedra caliza|caliza|limestone|piedra|stone",
    "sandstone": "arenisca|sandstone",
    "slate": "pizarra|slate",
    "brick_solid": "ladrillo macizo|solid brick",
    "brick_perforated": "ladrillo perforado|ladrillo|perforated brick|brick",
    "brick_hollow": "ladrillo hueco|tabicon|hollow brick",
    "concrete_reinforced": "hormigon armado|reinforced concrete",
    "concrete": "hormigon|concrete",
    "mineral_wool": "lana mineral|lana de roca|lana de vidrio|mineral wool|rock wool|glass wool",
    "eps": "poliestireno expandido|eps|porexpan",
    "xps": "poliestireno extruido|xps",
    "pur": "poliuretano|pur|pir|polyurethane",
    "wood_fibre": "fibra de madera|wood fibre|wood fiber",
    "softwood": "madera|wood|timber|softwood",
    "plasterboard": "pladur|yeso laminado|plasterboard|drywall",
}


def get(key: str) -> Material:
    try:
        return MATERIALS[key]
    except KeyError:
        raise ValueError("unknown material %r; the materials are %s" % (key, ", ".join(MATERIALS))) from None


# DA DB-HE/1 table 2: thermal resistance of unventilated air layers (m2 K/W) by thickness (cm),
# for a horizontal heat flow (vertical layers) and for an upward one (horizontal layers).
# Intermediate thicknesses are interpolated (as the table says); over 5 cm it stays.
_AIR = {"vertical": [(0.0, 0.0), (1.0, 0.15), (2.0, 0.17), (5.0, 0.18)],
        "horizontal": [(0.0, 0.0), (1.0, 0.15), (2.0, 0.16), (5.0, 0.16)]}


def interpolate(points, x):
    """Linear interpolation in a sorted list of (x, y); clamped at both ends."""
    if x <= points[0][0]:
        return points[0][1]
    for (x0, y0), (x1, y1) in zip(points, points[1:]):
        if x <= x1:
            return y0 + (y1 - y0) * (x - x0) / (x1 - x0)
    return points[-1][1]


def air_gap_resistance(thickness: float, position: str = "vertical") -> float:
    """R (m2 K/W) of an unventilated air layer ``thickness`` metres thick."""
    return interpolate(_AIR[position], float(thickness) * 100.0)


# -- glazing and frames of the windows ------------------------------------------------------
# Ug (W/m2 K) of typical glazings and their total solar energy transmittance at normal
# incidence g_gl,n (DA DB-HE/1 table 11); psi of the glazing edge (W/m K) by frame family
# (DA DB-HE/1 table 10, conventional spacers); Uf (W/m2 K) of typical frames (CEC, huecos).

GLAZINGS = {
    "single": {"es": "vidrio sencillo", "en": "single glazing", "u": 5.7, "g": 0.85, "panes": 1, "tv": 0.90},
    "double": {"es": "doble acristalamiento (4/12/4)", "en": "double glazing (4/12/4)", "u": 2.8,
               "g": 0.75, "panes": 2, "tv": 0.81},
    "double_low_e": {"es": "doble bajo emisivo con argón (4/16/4)", "en": "double low-e, argon (4/16/4)",
                     "u": 1.3, "g": 0.67, "panes": 2, "tv": 0.78},
    "triple_low_e": {"es": "triple bajo emisivo", "en": "triple low-e", "u": 0.7, "g": 0.50, "panes": 3,
                     "tv": 0.70},
}
# tv: light transmittance at normal incidence (UNE-EN 410), typical clear products.
FRAMES = {
    "wood": {"es": "madera", "en": "wood", "u": 2.2, "psi": "wood"},
    "pvc": {"es": "PVC (tres cámaras)", "en": "PVC (three chambers)", "u": 1.8, "psi": "wood"},
    "aluminium": {"es": "aluminio sin rotura de puente térmico", "en": "aluminium", "u": 5.7,
                  "psi": "metal"},
    "aluminium_rpt": {"es": "aluminio con rotura de puente térmico", "en": "thermally broken aluminium",
                      "u": 3.2, "psi": "metal_rpt"},
}
# DA DB-HE/1 table 10, conventional spacer: psi by frame family and glazing (single, double,
# low-e double or triple).
PSI_GLAZING = {"wood": (0.0, 0.06, 0.08), "metal_rpt": (0.0, 0.08, 0.11), "metal": (0.0, 0.02, 0.05)}
GLAZING_WORDS = {
    "triple_low_e": r"triple(?: acristalamiento| vidrio)?|triple glazing|triple[- ]glazed",
    "double_low_e": r"(?:doble )?(?:vidrio |acristalamiento )?bajo emisivo|low[- ]?e",
    "double": r"doble (?:acristalamiento|vidrio|cristal)|double[- ]glaz\w*|climalit",
    "single": r"(?:vidrio|cristal|acristalamiento) (?:sencillo|simple)|single[- ]glaz\w*",
}
FRAME_WORDS = {
    "aluminium_rpt": r"aluminio con (?:rotura|rpt)\w*(?: de puente termico)?|thermally broken aluminium",
    "aluminium": r"aluminio|alumin(?:i)?um",
    "pvc": r"pvc",
    "wood": r"(?:carpinteria|marcos?) de madera|wood(?:en)? frames?",
}


def psi_glazing(frame: str, glazing: str) -> float:
    family = FRAMES[frame]["psi"]
    column = 0 if GLAZINGS[glazing]["panes"] == 1 else 1 if glazing == "double" else 2
    return PSI_GLAZING[family][column]


def table() -> Dict[str, Optional[Dict]]:
    """The library as plain data (for the MCP tool and the docs)."""
    return {k: m.to_dict() for k, m in MATERIALS.items()}
