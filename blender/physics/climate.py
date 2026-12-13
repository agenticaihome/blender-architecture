"""CTE climate zones (DB-HE 2019 Anejo B) and the monthly climate of each zone.

A site is a climate zone such as ``D3``: the letter is the winter severity (alpha, A to E),
the digit the summer one (1 to 4). The zone of a place comes from its province and its
altitude (DB-HE 2019, tabla a-Anejo B); without an altitude, the reference altitude of the
province capital in DB-HE 2013 (tabla B.1) is used. The climate data of each zone is in
``climate_data.py`` (the CTE reference climate files).

Zone codes are the names of the CTE climate files: ``A3`` ... ``E1`` for the peninsula,
Baleares, Ceuta and Melilla, and ``A1c`` ... ``E1c``, ``alfa1c`` ... ``alfa4c`` for the
Canary Islands. ``α3`` or ``alfa3`` is understood as ``alfa3c`` (alpha only exists there).
"""

from __future__ import annotations

import re
import unicodedata
from typing import Dict, List, Optional, Tuple

from .climate_data import ZONES

#: DB-HE 2019 tabla a-Anejo B: province -> (reference altitude of its capital in DB-HE 2013
#: tabla B.1, m; [(highest altitude of the band in m or None, zone), ...]).
PROVINCES: Dict[str, Tuple[int, List[Tuple[Optional[int], str]]]] = {
    'Albacete': (677, [(450, 'C3'), (950, 'D3'), (None, 'E1')]),
    'Alicante/Alacant': (7, [(250, 'B4'), (700, 'C3'), (None, 'D3')]),
    'Almería': (0, [(100, 'A4'), (250, 'B4'), (400, 'B3'), (800, 'C3'), (None, 'D3')]),
    'Araba/Álava': (512, [(600, 'D1'), (None, 'E1')]),
    'Asturias': (214, [(50, 'C1'), (550, 'D1'), (None, 'E1')]),
    'Badajoz': (168, [(400, 'C4'), (450, 'C3'), (None, 'D3')]),
    'Balears, Illes': (1, [(250, 'B3'), (None, 'C3')]),
    'Barcelona': (1, [(250, 'C2'), (450, 'D2'), (750, 'D1'), (None, 'E1')]),
    'Bizkaia': (214, [(250, 'C1'), (None, 'D1')]),
    'Burgos': (861, [(600, 'D1'), (None, 'E1')]),
    'Cantabria': (1, [(150, 'C1'), (650, 'D1'), (None, 'E1')]),
    'Castellón/Castelló': (18, [(100, 'B3'), (500, 'C3'), (600, 'D3'), (1000, 'D2'), (None, 'E1')]),
    'Ceuta': (0, [(None, 'B3')]),
    'Ciudad Real': (630, [(450, 'C4'), (500, 'C3'), (None, 'D3')]),
    'Coruña, A': (0, [(200, 'C1'), (None, 'D1')]),
    'Cuenca': (975, [(800, 'D3'), (1050, 'D2'), (None, 'E1')]),
    'Cáceres': (385, [(600, 'C4'), (1050, 'D3'), (None, 'E1')]),
    'Cádiz': (0, [(150, 'A3'), (450, 'B3'), (600, 'C3'), (850, 'C2'), (None, 'D2')]),
    'Córdoba': (113, [(150, 'B4'), (550, 'C4'), (None, 'D3')]),
    'Gipuzkoa': (5, [(400, 'D1'), (None, 'E1')]),
    'Girona': (143, [(100, 'C2'), (600, 'D2'), (None, 'E1')]),
    'Granada': (754, [(50, 'A4'), (350, 'B4'), (600, 'C4'), (800, 'C3'), (1300, 'D3'), (None, 'E1')]),
    'Guadalajara': (708, [(950, 'D3'), (1000, 'D2'), (None, 'E1')]),
    'Huelva': (50, [(50, 'A4'), (150, 'B4'), (350, 'B3'), (800, 'C3'), (None, 'D3')]),
    'Huesca': (432, [(200, 'C3'), (400, 'D3'), (700, 'D2'), (None, 'E1')]),
    'Jaén': (436, [(350, 'B4'), (750, 'C4'), (1250, 'D3'), (None, 'E1')]),
    'León': (346, [(None, 'E1')]),
    'Lleida': (131, [(100, 'C3'), (600, 'D3'), (None, 'E1')]),
    'Lugo': (412, [(500, 'D1'), (None, 'E1')]),
    'Madrid': (589, [(500, 'C3'), (950, 'D3'), (1000, 'D2'), (None, 'E1')]),
    'Melilla': (130, [(None, 'A3')]),
    'Murcia': (25, [(100, 'B3'), (550, 'C3'), (None, 'D3')]),
    'Málaga': (0, [(100, 'A3'), (300, 'B3'), (700, 'C3'), (None, 'D3')]),
    'Navarra': (456, [(100, 'C2'), (350, 'D2'), (600, 'D1'), (None, 'E1')]),
    'Ourense': (327, [(150, 'C3'), (300, 'C2'), (800, 'D2'), (None, 'E1')]),
    'Palencia': (722, [(800, 'D1'), (None, 'E1')]),
    'Palmas, Las': (114, [(350, 'alfa3'), (750, 'A2'), (1000, 'B2'), (None, 'C2')]),
    'Pontevedra': (77, [(350, 'C1'), (None, 'D1')]),
    'Rioja, La': (379, [(200, 'C2'), (700, 'D2'), (None, 'E1')]),
    'Salamanca': (770, [(850, 'D2'), (None, 'E1')]),
    'Santa Cruz de Tenerife': (0, [(350, 'alfa3'), (750, 'A2'), (1000, 'B2'), (None, 'C2')]),
    'Segovia': (1013, [(1050, 'D2'), (None, 'E1')]),
    'Sevilla': (9, [(200, 'B4'), (None, 'C4')]),
    'Soria': (984, [(750, 'D2'), (800, 'D1'), (None, 'E1')]),
    'Tarragona': (1, [(100, 'B3'), (500, 'C3'), (None, 'D3')]),
    'Teruel': (995, [(450, 'C3'), (500, 'C2'), (1000, 'D2'), (None, 'E1')]),
    'Toledo': (445, [(500, 'C4'), (None, 'D3')]),
    'Valencia/València': (8, [(50, 'B3'), (500, 'C3'), (950, 'D2'), (None, 'E1')]),
    'Valladolid': (704, [(800, 'D2'), (None, 'E1')]),
    'Zamora': (617, [(800, 'D2'), (None, 'E1')]),
    'Zaragoza': (207, [(200, 'C3'), (650, 'D3'), (None, 'E1')]),
    'Ávila': (1054, [(550, 'D2'), (850, 'D1'), (None, 'E1')]),
}
CANARIAS = ("Palmas, Las", "Santa Cruz de Tenerife")

#: Other names of the provinces (capitals, old names, islands), folded.
ALIASES = {
    "alicante": "Alicante/Alacant", "alacant": "Alicante/Alacant", "alava": "Araba/Álava",
    "araba": "Araba/Álava", "vitoria": "Araba/Álava", "gasteiz": "Araba/Álava", "oviedo": "Asturias",
    "gijon": "Asturias", "baleares": "Balears, Illes", "illes balears": "Balears, Illes",
    "islas baleares": "Balears, Illes", "mallorca": "Balears, Illes", "palma": "Balears, Illes",
    "palma de mallorca": "Balears, Illes", "ibiza": "Balears, Illes", "menorca": "Balears, Illes",
    "vizcaya": "Bizkaia", "bilbao": "Bizkaia", "santander": "Cantabria", "castellon": "Castellón/Castelló",
    "castello": "Castellón/Castelló", "a coruna": "Coruña, A", "la coruna": "Coruña, A",
    "coruna": "Coruña, A", "guipuzcoa": "Gipuzkoa", "san sebastian": "Gipuzkoa", "donostia": "Gipuzkoa",
    "gerona": "Girona", "lerida": "Lleida", "logrono": "Rioja, La", "la rioja": "Rioja, La",
    "rioja": "Rioja, La", "pamplona": "Navarra", "iruna": "Navarra", "orense": "Ourense",
    "las palmas": "Palmas, Las", "gran canaria": "Palmas, Las", "lanzarote": "Palmas, Las",
    "fuerteventura": "Palmas, Las", "tenerife": "Santa Cruz de Tenerife",
    "santa cruz": "Santa Cruz de Tenerife", "la palma": "Santa Cruz de Tenerife",
    "valencia": "Valencia/València",
}
DEFAULT_ZONE = "D3"  # Madrid (589 m), when the house says nothing about its site


def fold(text: str) -> str:
    text = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", text.lower()).strip()


_FOLDED = {fold(p.split(",")[0].split("/")[0]): p for p in PROVINCES}
_FOLDED.update({fold(p): p for p in PROVINCES})
_FOLDED.update(ALIASES)


def province(name: str) -> str:
    """The province (as in the CTE table) of a name: a province, its capital, an island."""
    key = fold(name)
    if key in _FOLDED:
        return _FOLDED[key]
    raise ValueError("unknown province %r (a Spanish province, such as Madrid or Burgos)" % name)


def province_names() -> List[str]:
    """Every folded name the natural language parser understands, longest first (for a regular expression)."""
    return sorted(_FOLDED, key=len, reverse=True)


def zone_for(name: str, altitude: Optional[float] = None) -> str:
    """The climate zone of a place: its province and altitude (m) by DB-HE tabla a-Anejo B."""
    p = province(name)
    capital, bands = PROVINCES[p]
    h = float(capital if altitude is None else altitude)
    if not -100 <= h <= 4000:
        raise ValueError("the altitude is -100 to 4000 m, not %g" % h)
    zone = next(z for top, z in bands if top is None or h <= top)
    return zone + "c" if p in CANARIAS else zone


def normalize_zone(zone: str) -> str:
    """``d3`` -> ``D3``; ``α3`` / ``alfa3`` -> ``alfa3c``; a code that is not a CTE zone is a
    ValueError."""
    z = str(zone).strip().replace("α", "alfa").replace("Α", "alfa")
    m = re.fullmatch(r"(?i)(alfa|alpha|[a-e])\s*([1-4])\s*(c?)", z)
    if not m:
        raise ValueError("unknown climate zone %r (CTE zones such as A3, C2, D3, E1, alfa3)" % zone)
    letter, digit, canarias = m.group(1).lower(), m.group(2), m.group(3).lower()
    code = ("alfa" if letter in ("alfa", "alpha") else letter.upper()) + digit
    if code.startswith("alfa"):
        canarias = "c"
    if code + canarias not in ZONES:
        if not canarias and code + "c" in ZONES:
            canarias = "c"  # A1, A2, B1, B2, C... only exist in the Canary Islands
        else:
            raise ValueError("there is no CTE climate zone %r" % zone)
    return code + canarias


def winter(zone: str) -> str:
    """The winter letter of a zone: alpha (as 'α'), A, B, C, D or E."""
    z = normalize_zone(zone)
    return "α" if z.startswith("alfa") else z[0]


def summer(zone: str) -> int:
    z = normalize_zone(zone)
    return int(re.search(r"\d", z).group(0))


def label(zone: str) -> str:
    """``D3`` / ``α3 (Canarias)``."""
    z = normalize_zone(zone)
    text = winter(z) + str(summer(z))
    return text + " (Canarias)" if z.endswith("c") else text


def data(zone: str) -> Dict:
    """The monthly climate of a zone (see climate_data.py)."""
    return ZONES[normalize_zone(zone)]
