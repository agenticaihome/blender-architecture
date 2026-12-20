"""The construction of the house: what its walls, roof and floors are made of, its windows and
its site (pure Python, no bpy).

A construction element (an *assembly*) is a list of layers, each a material of the library
(``blender/physics/materials.py``) and a thickness in metres, listed from the OUTSIDE (or from
BELOW) to the INSIDE (or ABOVE):

* ``exterior_wall``: outside -> inside. Its total thickness IS the thickness of the exterior
  walls in the geometry (``Floor.wall_thickness``).
* ``interior_wall``: one side -> the other. Its total is the thickness of the interior walls
  (``Floor.interior_wall_thickness``).
* ``roof``: outside -> inside (the pitched roof over the top floor).
* ``ground_floor``: ground -> inside (a slab on the ground).
* ``intermediate_floor``: below -> above (between two floors).

The windows are a glazing and a frame (``WindowSpec``), the doors an opaque U value. The
``Site`` says where the house is: a CTE climate zone (directly, or from a province and an
altitude), where north is, and how airtight it is.

A house without a construction (every house before this existed) gets a default one from
its style, with the main layer of each wall made as thick as needed for the walls to keep the
thickness they have (``effective``): the geometry does not change, and the studies have
something to work with. The first change of the construction starts from that default.
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from ..physics import climate, materials
from ..physics.materials import AIR_GAP, FRAMES, GLAZINGS, MATERIALS

ELEMENTS = ("exterior_wall", "interior_wall", "roof", "ground_floor", "intermediate_floor")
ELEMENT_NAMES = {
    "exterior_wall": ("exterior walls", "fachadas"),
    "interior_wall": ("interior walls", "tabiques"),
    "roof": ("roof", "cubierta"),
    "ground_floor": ("ground floor", "suelo de planta baja"),
    "intermediate_floor": ("floors between storeys", "forjados entre plantas"),
}
#: Air layers are vertical in walls, horizontal in roofs and floors (DA DB-HE/1 table 2).
POSITION = {"exterior_wall": "vertical", "interior_wall": "vertical", "roof": "horizontal",
            "ground_floor": "horizontal", "intermediate_floor": "horizontal"}
MIN_LAYER, MAX_LAYER, MAX_LAYERS = 0.001, 1.0, 12
#: The orientation of the house: where its front (the south side of the model, where the
#: door is by default) faces -> the azimuth of the model's +y axis (degrees from true north,
#: clockwise), which is ``Site.north``.
FACING = {"south": 0.0, "southwest": 45.0, "west": 90.0, "northwest": 135.0, "north": 180.0,
          "northeast": 225.0, "east": 270.0, "southeast": 315.0}


def _r(value: float) -> float:
    return round(float(value), 5)


@dataclass
class Layer:
    material: str
    thickness: float

    def validate(self, label: str) -> None:
        if self.material != AIR_GAP and self.material not in MATERIALS:
            raise ValueError("%s: unknown material %r; the materials are %s"
                             % (label, self.material, ", ".join(list(MATERIALS) + [AIR_GAP])))
        t = float(self.thickness)
        if not (math.isfinite(t) and MIN_LAYER <= t <= MAX_LAYER):
            raise ValueError("%s: a layer is %g to %g m thick, not %s" % (label, MIN_LAYER, MAX_LAYER, t))

    def resistance(self, position: str = "vertical") -> float:
        """R of the layer, m2 K/W: thickness / lambda (an air layer: DA DB-HE/1 table 2)."""
        if self.material == AIR_GAP:
            return materials.air_gap_resistance(self.thickness, position)
        return float(self.thickness) / MATERIALS[self.material].lambda_

    @property
    def group(self) -> str:
        return "air" if self.material == AIR_GAP else MATERIALS[self.material].group

    def to_dict(self) -> Dict[str, Any]:
        return {"material": self.material, "thickness": _r(self.thickness)}


@dataclass
class Assembly:
    """The layers of a construction element, outside (or below) -> inside (or above)."""

    layers: List[Layer] = field(default_factory=list)

    def validate(self, label: str) -> None:
        if not self.layers:
            raise ValueError("%s has no layers" % label)
        if len(self.layers) > MAX_LAYERS:
            raise ValueError("%s has more than %d layers" % (label, MAX_LAYERS))
        for i, layer in enumerate(self.layers):
            layer.validate("%s layer %d" % (label, i + 1))

    @property
    def thickness(self) -> float:
        return sum(float(layer.thickness) for layer in self.layers)

    def resistance(self, position: str = "vertical") -> float:
        """The sum of the R of the layers (no surface resistances), m2 K/W."""
        return sum(layer.resistance(position) for layer in self.layers)

    def mass(self) -> float:
        """Mass per square metre, kg/m2 (air layers weigh nothing)."""
        return sum(float(l.thickness) * MATERIALS[l.material].density for l in self.layers
                   if l.material != AIR_GAP)

    def core(self) -> int:
        """Index of the main layer: the thickest one that is not insulation, air or a membrane."""
        candidates = [i for i, l in enumerate(self.layers) if l.group not in ("insulation", "air", "membrane")]
        if not candidates:
            candidates = list(range(len(self.layers)))
        return max(candidates, key=lambda i: (float(self.layers[i].thickness), -i))

    def insulation(self) -> Optional[int]:
        """Index of the (first) insulation layer, or None."""
        return next((i for i, l in enumerate(self.layers) if l.group == "insulation"), None)

    def to_dict(self) -> List[Dict[str, Any]]:
        return [layer.to_dict() for layer in self.layers]

    @classmethod
    def from_list(cls, data) -> "Assembly":
        if not isinstance(data, list):
            raise ValueError("an assembly is a list of layers {material, thickness}")
        layers = []
        for item in data:
            if not isinstance(item, dict) or "material" not in item or "thickness" not in item:
                raise ValueError("a layer is {\"material\": <key>, \"thickness\": <m>}")
            layers.append(Layer(material=str(item["material"]), thickness=float(item["thickness"])))
        return cls(layers)

    def describe(self, lang: int = 0) -> str:
        """``25 cm limestone + 8 cm mineral wool + ...``."""
        out = []
        for l in self.layers:
            name = ("air gap", "cámara de aire")[lang] if l.material == AIR_GAP else \
                (MATERIALS[l.material].en.lower(), MATERIALS[l.material].es.lower())[lang]
            out.append("%s cm %s" % (("%.1f" % (float(l.thickness) * 100)).rstrip("0").rstrip("."), name))
        return " + ".join(out)


# ISO 10077-1 reference window (1.23 m x 1.48 m): the U of a window spec on its own.
REFERENCE_WINDOW = (1.23, 1.48)


@dataclass
class WindowSpec:
    """The windows of the house: a glazing and a frame (or measured u / g values)."""

    glazing: str = "double_low_e"
    frame: str = "pvc"
    #: Share of the window area that is frame (FM in DB-HE), 0.1 to 0.5.
    frame_fraction: float = 0.25
    #: Measured values of the product, instead of the ones of the glazing and the frame.
    u: Optional[float] = None
    g: Optional[float] = None

    def validate(self) -> None:
        if self.glazing not in GLAZINGS:
            raise ValueError("window glazing is one of %s, not %r" % (", ".join(GLAZINGS), self.glazing))
        if self.frame not in FRAMES:
            raise ValueError("window frame is one of %s, not %r" % (", ".join(FRAMES), self.frame))
        if not 0.05 <= float(self.frame_fraction) <= 0.6:
            raise ValueError("window frame_fraction is 0.05 to 0.6, not %s" % self.frame_fraction)
        if self.u is not None and not 0.3 <= float(self.u) <= 7.0:
            raise ValueError("window u is 0.3 to 7 W/m2K, not %s" % self.u)
        if self.g is not None and not 0.0 <= float(self.g) <= 0.95:
            raise ValueError("window g is 0 to 0.95, not %s" % self.g)

    def u_window(self, width: float = REFERENCE_WINDOW[0], height: float = REFERENCE_WINDOW[1]) -> float:
        """U of a window of that size, W/m2K (UNE-EN ISO 10077-1, eq. 1):

        ``Uw = (Ag Ug + Af Uf + lg psi_g) / Aw``, with a frame of constant width ``f`` such
        that the frame is ``frame_fraction`` of the area, ``lg`` the perimeter of the glass
        and psi_g of DA DB-HE/1 table 10. A measured ``u`` wins."""
        if self.u is not None:
            return float(self.u)
        w, h = float(width), float(height)
        area = w * h
        fm = float(self.frame_fraction)
        # (w - 2f)(h - 2f) = (1 - fm) w h  ->  4 f^2 - 2 (w + h) f + fm w h = 0
        f = ((w + h) - math.sqrt((w + h) ** 2 - 4 * fm * area)) / 4.0
        glass = (w - 2 * f) * (h - 2 * f)
        lg = 2 * ((w - 2 * f) + (h - 2 * f))
        ug, uf = GLAZINGS[self.glazing]["u"], FRAMES[self.frame]["u"]
        psi = materials.psi_glazing(self.frame, self.glazing)
        return (glass * ug + (area - glass) * uf + lg * psi) / area

    @property
    def g_glazing(self) -> float:
        """g_gl,n: total solar energy transmittance of the glazing at normal incidence."""
        return float(self.g) if self.g is not None else GLAZINGS[self.glazing]["g"]

    def to_dict(self) -> Dict[str, Any]:
        data = {"glazing": self.glazing, "frame": self.frame, "frame_fraction": _r(self.frame_fraction)}
        if self.u is not None:
            data["u"] = _r(self.u)
        if self.g is not None:
            data["g"] = _r(self.g)
        return data

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "WindowSpec":
        return cls(glazing=data.get("glazing", "double_low_e"), frame=data.get("frame", "pvc"),
                   frame_fraction=float(data.get("frame_fraction", 0.25)),
                   u=None if data.get("u") is None else float(data["u"]),
                   g=None if data.get("g") is None else float(data["g"]))

    def describe(self, lang: int = 0) -> str:
        text = "%s, %s %s" % (GLAZINGS[self.glazing][("en", "es")[lang]],
                              ("frame", "marco de")[lang], FRAMES[self.frame][("en", "es")[lang]])
        return text


@dataclass
class Site:
    """Where the house is."""

    #: A CTE climate zone (A3 ... E1, alfa3c ...); wins over province + altitude.
    zone: Optional[str] = None
    #: A Spanish province (or its capital, or an island) and the altitude in metres.
    province: Optional[str] = None
    altitude: Optional[float] = None
    #: Azimuth of the model's +y axis, degrees clockwise from true north (0: the model's
    #: north is true north; 180: the front of the house faces north).
    north: float = 0.0
    #: Airtightness: air changes per hour at 50 Pa (n50, 1/h), or air permeability at 50 Pa
    #: (q50, m3/h m2 of envelope); without either, DB-HE Anejo H's reference values are used.
    n50: Optional[float] = None
    q50: Optional[float] = None
    #: Day noise index outside, Ld (dBA), for the facades (CTE DB-HR table 2.1); None = 60,
    #: the value DB-HR takes for residential areas without official data.
    ld: Optional[float] = None
    #: Angle of the obstructions in front of the windows (buildings, hills, trees), degrees
    #: above the horizon seen from the centre of a window; None = 0 (open site).
    obstruction: Optional[float] = None

    def validate(self) -> None:
        if self.zone is not None:
            climate.normalize_zone(self.zone)
        if self.province is not None:
            climate.zone_for(self.province, self.altitude)
        if self.altitude is not None and not -100 <= float(self.altitude) <= 4000:
            raise ValueError("site altitude is -100 to 4000 m, not %s" % self.altitude)
        if not math.isfinite(float(self.north)) or not 0.0 <= float(self.north) < 360.0:
            raise ValueError("site north is 0 to 360 degrees, not %s" % self.north)
        if self.n50 is not None and self.q50 is not None:
            raise ValueError("give n50 or q50, not both")
        for name in ("n50", "q50"):
            value = getattr(self, name)
            if value is not None and not 0.1 <= float(value) <= 30:
                raise ValueError("site %s is 0.1 to 30, not %s" % (name, value))
        if self.ld is not None and not 30 <= float(self.ld) <= 90:
            raise ValueError("site ld (day noise) is 30 to 90 dBA, not %s" % self.ld)
        if self.obstruction is not None and not 0 <= float(self.obstruction) <= 80:
            raise ValueError("site obstruction is 0 to 80 degrees, not %s" % self.obstruction)

    def resolved_zone(self) -> str:
        if self.zone is not None:
            return climate.normalize_zone(self.zone)
        if self.province is not None:
            return climate.zone_for(self.province, self.altitude)
        return climate.DEFAULT_ZONE

    def to_dict(self) -> Dict[str, Any]:
        data: Dict[str, Any] = {"north": _r(self.north)}
        for name in ("zone", "province", "altitude", "n50", "q50", "ld", "obstruction"):
            value = getattr(self, name)
            if value is not None:
                data[name] = value if isinstance(value, str) else _r(value)
        return data

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Site":
        def opt(name):
            return None if data.get(name) is None else float(data[name])
        return cls(zone=data.get("zone"), province=data.get("province"), altitude=opt("altitude"),
                   north=float(data.get("north", 0.0)), n50=opt("n50"), q50=opt("q50"), ld=opt("ld"),
                   obstruction=opt("obstruction"))


@dataclass
class Construction:
    exterior_wall: Assembly
    interior_wall: Assembly
    roof: Assembly
    ground_floor: Assembly
    intermediate_floor: Assembly
    window: WindowSpec = field(default_factory=WindowSpec)
    #: U of the (opaque) exterior doors, W/m2K.
    door_u: float = 2.2

    def assembly(self, element: str) -> Assembly:
        if element not in ELEMENTS:
            raise ValueError("the elements are %s, not %r" % (", ".join(ELEMENTS), element))
        return getattr(self, element)

    def validate(self) -> None:
        for element in ELEMENTS:
            self.assembly(element).validate(element)
        for element in ("exterior_wall", "interior_wall"):
            t = self.assembly(element).thickness
            if not 0.05 <= t <= 1.0:
                raise ValueError("the %s are %s m thick: walls are 0.05 to 1 m" % (
                    ELEMENT_NAMES[element][0], round(t, 3)))
        self.window.validate()
        if not 0.3 <= float(self.door_u) <= 7.0:
            raise ValueError("door_u is 0.3 to 7 W/m2K, not %s" % self.door_u)

    def to_dict(self) -> Dict[str, Any]:
        data: Dict[str, Any] = {e: self.assembly(e).to_dict() for e in ELEMENTS}
        data["window"] = self.window.to_dict()
        data["door_u"] = _r(self.door_u)
        return data

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Construction":
        if not isinstance(data, dict):
            raise ValueError("construction must be an object")
        missing = [e for e in ELEMENTS if e not in data]
        if missing:
            raise ValueError("construction misses %s" % ", ".join(missing))
        return cls(**{e: Assembly.from_list(data[e]) for e in ELEMENTS},
                   window=WindowSpec.from_dict(data.get("window") or {}),
                   door_u=float(data.get("door_u", 2.2)))


# -- defaults of each style ------------------------------------------------------------------

def _a(*layers) -> Assembly:
    return Assembly([Layer(m, t) for m, t in layers])


#: The styles with a construction of their own (set_assembly preset); fantasy: the cottage's.
PRESETS = ("cottage", "medieval", "modern", "scandinavian")


def style_default(style: str) -> Construction:
    """A sensible construction for a style (outside -> inside):

    * modern: ETICS (8 cm EPS outside a 24 cm perforated brick wall), concrete floors,
      PVC windows with low-e double glazing.
    * cottage: 25 cm of stone lined inside with 8 cm mineral wool and a hollow brick leaf,
      timber floors, wooden windows with low-e double glazing.
    * medieval: 50 cm of stone with lime plaster and no insulation (a traditional wall), a
      tiled roof on boards, double glazing in wooden frames.
    * scandinavian: a timber house: painted board cladding on a ventilated gap, 10 cm mineral
      wool outside a cross-laminated timber wall, 20 cm of mineral wool in the roof, timber
      floors, wooden windows with triple low-e glazing.
    """
    partition = _a(("gypsum_plaster", 0.015), ("brick_hollow", 0.07), ("gypsum_plaster", 0.015))
    if style == "modern":
        return Construction(
            exterior_wall=_a(("mortar", 0.01), ("eps", 0.08), ("brick_perforated", 0.24),
                             ("gypsum_plaster", 0.015)),
            interior_wall=partition,
            roof=_a(("roof_tile", 0.02), ("osb", 0.02), ("mineral_wool", 0.14), ("plasterboard", 0.015)),
            ground_floor=_a(("concrete", 0.15), ("xps", 0.06), ("mortar", 0.04), ("ceramic_tile", 0.01)),
            intermediate_floor=_a(("gypsum_plaster", 0.015), ("concrete_reinforced", 0.2), ("mortar", 0.04),
                                  ("ceramic_tile", 0.01)),
            window=WindowSpec("double_low_e", "pvc", 0.25), door_u=2.2)
    if style == "scandinavian":
        return Construction(
            exterior_wall=_a(("softwood", 0.022), ("air_gap", 0.025), ("mineral_wool", 0.1), ("softwood", 0.09),
                             ("plasterboard", 0.0125)),
            interior_wall=_a(("plasterboard", 0.0125), ("softwood", 0.07), ("plasterboard", 0.0125)),
            roof=_a(("roof_tile", 0.02), ("softwood", 0.022), ("mineral_wool", 0.2), ("plasterboard", 0.0125)),
            ground_floor=_a(("concrete", 0.15), ("xps", 0.1), ("softwood", 0.022)),
            intermediate_floor=_a(("plasterboard", 0.0125), ("mineral_wool", 0.1), ("softwood", 0.022)),
            window=WindowSpec("triple_low_e", "wood", 0.3), door_u=1.4)
    if style == "medieval":
        return Construction(
            exterior_wall=_a(("limestone", 0.5), ("lime_plaster", 0.02)),
            interior_wall=_a(("lime_plaster", 0.015), ("brick_solid", 0.115), ("lime_plaster", 0.015)),
            roof=_a(("roof_tile", 0.02), ("softwood", 0.025)),
            ground_floor=_a(("gravel", 0.15), ("concrete", 0.1), ("limestone", 0.04)),
            intermediate_floor=_a(("softwood", 0.03), ("air_gap", 0.05), ("softwood", 0.02)),
            window=WindowSpec("double", "wood", 0.3), door_u=2.2)
    return Construction(  # cottage (and anything else)
        exterior_wall=_a(("limestone", 0.25), ("mineral_wool", 0.08), ("brick_hollow", 0.07),
                         ("gypsum_plaster", 0.015)),
        interior_wall=partition,
        roof=_a(("roof_tile", 0.02), ("softwood", 0.022), ("mineral_wool", 0.14), ("softwood", 0.02)),
        ground_floor=_a(("concrete", 0.15), ("xps", 0.05), ("mortar", 0.04), ("ceramic_tile", 0.015)),
        intermediate_floor=_a(("plasterboard", 0.015), ("mineral_wool", 0.1), ("softwood", 0.022)),
        window=WindowSpec("double_low_e", "wood", 0.3), door_u=2.2)


def fit(assembly: Assembly, total: float) -> Assembly:
    """A copy of ``assembly`` that is ``total`` metres thick: the main layer takes the
    difference (at least 2 cm); if that is not enough, every layer shrinks in proportion."""
    out = copy.deepcopy(assembly)
    core = out.core()
    rest = out.thickness - float(out.layers[core].thickness)
    if total - rest >= 0.02:
        out.layers[core].thickness = round(total - rest, 4)
    else:
        k = total / out.thickness
        for layer in out.layers:
            layer.thickness = round(max(MIN_LAYER, float(layer.thickness) * k), 4)
    return out


def effective(h) -> Construction:
    """The construction of the house, or (none yet) the default of its style fitted to the
    thickness the walls have (see the module docstring)."""
    if getattr(h, "construction", None) is not None:
        return h.construction
    c = style_default(h.style)
    ground = min(h.floors, key=lambda f: f.level) if h.floors else None
    if ground is not None:
        c.exterior_wall = fit(c.exterior_wall, float(ground.wall_thickness))
        inner = ground.interior_wall_thickness
        c.interior_wall = fit(c.interior_wall, float(ground.wall_thickness if inner is None else inner))
    return c


def effective_site(h) -> Site:
    return h.site if getattr(h, "site", None) is not None else Site()


def apply(h) -> None:
    """Make the geometry follow the construction: every floor's exterior walls are as thick
    as the exterior wall assembly, and its interior walls as the interior one."""
    c = getattr(h, "construction", None)
    if c is None:
        return
    outer, inner = round(c.exterior_wall.thickness, 5), round(c.interior_wall.thickness, 5)
    for f in h.floors:
        f.wall_thickness = outer
        f.interior_wall_thickness = inner


def check(h) -> None:
    """House.validate's part: a valid construction and site, and walls as thick as it says."""
    c = getattr(h, "construction", None)
    if c is not None:
        c.validate()
        for f in h.floors:
            for name, value, assembly in (("exterior", f.wall_thickness, c.exterior_wall),
                                          ("interior", f.interior_wall_thickness, c.interior_wall)):
                if value is None or abs(float(value) - assembly.thickness) > 1e-3:
                    raise ValueError(
                        "floor %d: the %s walls are %s m thick but their assembly is %s m (the "
                        "construction sets the thickness of the walls)" % (
                            f.level, name, value, round(assembly.thickness, 4)))
    site = getattr(h, "site", None)
    if site is not None:
        site.validate()


# -- the changes of the construction (blender.model.edits re-exports them as tools) ---------
# Each one takes the house, changes it in place and returns the text of the change (None:
# nothing changed). A wrong value is a ValueError: the executor keeps the house as it was.

def _own(h) -> Construction:
    """The construction of the house, made explicit (from ``effective``) on the first change."""
    if h.construction is None:
        h.construction = copy.deepcopy(effective(h))
        apply(h)
    return h.construction


def _done(h, text: str) -> str:
    apply(h)
    return text


def _element(element: Optional[str], default: str = "exterior_wall") -> str:
    element = element or default
    if element not in ELEMENTS:
        raise ValueError("the elements are %s, not %r" % (", ".join(ELEMENTS), element))
    return element


def _material(key: str) -> str:
    if key == AIR_GAP:
        return key
    return materials.get(key).key


def set_assembly(h, element: Optional[str] = None, layers: Optional[list] = None,
                 preset: Optional[str] = None) -> Optional[str]:
    """The layers of an element (outside/below -> inside/above), or the ones of a style
    (preset): of one element, or of all of them when no element is given."""
    if (layers is None) == (preset is None):
        raise ValueError("give layers or a preset (a style: cottage, medieval, modern or scandinavian)")
    c = _own(h)
    if preset is not None:
        if preset not in PRESETS:
            raise ValueError("the presets are cottage, medieval, modern and scandinavian, not %r" % preset)
        source = style_default(preset)
        targets = [element] if element else list(ELEMENTS)
        before = copy.deepcopy(c)
        for e in targets:
            setattr(c, _element(e), copy.deepcopy(source.assembly(e)))
        if not element:
            c.window = copy.deepcopy(source.window)
            c.door_u = source.door_u
        if c.to_dict() == before.to_dict():
            return None
        return _done(h, "construction of %s: %s" % (", ".join(targets), preset))
    element = _element(element)
    new = Assembly.from_list(layers)
    for layer in new.layers:
        layer.material = _material(layer.material)
    new.validate(element)
    if new.to_dict() == c.assembly(element).to_dict():
        return None
    trial = copy.deepcopy(c)
    setattr(trial, element, new)
    trial.validate()  # a wall of 1 cm is a wrong wall
    setattr(c, element, new)
    return _done(h, "%s: %s" % (element, new.describe()))


def set_insulation(h, thickness: float, element: Optional[str] = None,
                   material: Optional[str] = None) -> Optional[str]:
    """The insulation of an element: ``thickness`` metres of ``material`` (0 takes it away).
    An element with no insulation gets it just inside its main layer."""
    element = _element(element)
    thickness = float(thickness)
    if not 0 <= thickness <= 0.4:
        raise ValueError("insulation is 0 to 0.4 m thick, not %s" % thickness)
    if material is not None:
        material = _material(material)
        if MATERIALS[material].group != "insulation":
            raise ValueError("%s is not an insulation material (%s)" % (material, ", ".join(
                k for k, m in MATERIALS.items() if m.group == "insulation")))
    c = _own(h)
    a = c.assembly(element)
    before = a.to_dict()
    i = a.insulation()
    if thickness == 0:
        if i is None:
            return None
        a.layers = [l for l in a.layers if l.group != "insulation"]
        if not a.layers:
            raise ValueError("%s would have no layers" % element)
        return _done(h, "%s without insulation" % element)
    if i is None:
        a.layers.insert(a.core() + 1, Layer(material or "mineral_wool", thickness))
    else:
        a.layers[i].thickness = thickness
        if material:
            a.layers[i].material = material
    a.validate(element)
    c.validate()
    if a.to_dict() == before:
        return None
    layer = a.layers[a.insulation()]
    return _done(h, "%s: %s cm of %s (%s m thick)" % (
        element, ("%.1f" % (thickness * 100)).rstrip("0").rstrip("."),
        MATERIALS[layer.material].en.lower(), round(a.thickness, 3)))


def set_structure(h, material: str, element: Optional[str] = None,
                  thickness: Optional[float] = None) -> Optional[str]:
    """The material (and optionally the thickness) of the main layer of an element. Stone on
    the exterior walls also turns the stones of the render on, and anything else off."""
    element = _element(element)
    material = _material(material)
    if MATERIALS[material].group in ("insulation", "membrane"):
        raise ValueError("%s is not a structural material" % material)
    c = _own(h)
    a = c.assembly(element)
    before = a.to_dict()
    core = a.layers[a.core()]
    core.material = material
    if thickness is not None:
        core.thickness = float(thickness)
    a.validate(element)
    c.validate()
    done = []
    if element == "exterior_wall":
        stone = MATERIALS[material].group == "stone"
        if bool(h.stone_walls) != stone:
            h.stone_walls = stone
            done.append("stone walls " + ("on" if stone else "off"))
    if a.to_dict() == before and not done:
        return None
    done.insert(0, "%s: %s (%s m thick)" % (element, a.describe(), round(a.thickness, 3)))
    return _done(h, "; ".join(done))


def set_windows(h, glazing: Optional[str] = None, frame: Optional[str] = None,
                frame_fraction: Optional[float] = None, u: Optional[float] = None,
                g: Optional[float] = None, door_u: Optional[float] = None) -> Optional[str]:
    """The windows of the whole house (and the U of its doors)."""
    c = _own(h)
    w = c.window
    before = (w.to_dict(), c.door_u)
    if glazing is not None or frame is not None:
        w.u = w.g = None  # a new product: its values come from the glazing and the frame
    if glazing is not None:
        w.glazing = glazing
    if frame is not None:
        w.frame = frame
    if frame_fraction is not None:
        w.frame_fraction = float(frame_fraction)
    if u is not None:
        w.u = float(u)
    if g is not None:
        w.g = float(g)
    if door_u is not None:
        c.door_u = float(door_u)
    c.validate()
    if (w.to_dict(), c.door_u) == before:
        return None
    return _done(h, "windows: %s, Uw %.2f W/m2K, g %.2f" % (w.describe(), w.u_window(), w.g_glazing))


def set_site(h, zone: Optional[str] = None, province: Optional[str] = None,
             altitude: Optional[float] = None, north: Optional[float] = None,
             facing: Optional[str] = None, n50: Optional[float] = None,
             q50: Optional[float] = None, ld: Optional[float] = None,
             obstruction: Optional[float] = None) -> Optional[str]:
    """Where the house is: a CTE climate zone, or a province (and altitude); where north is
    (``north`` degrees, or the way its front faces); its airtightness (n50 or q50)."""
    site = copy.deepcopy(effective_site(h))
    before = site.to_dict()
    if province is not None:
        site.province, site.zone = climate.province(province), None
        site.altitude = None if altitude is None else float(altitude)
    elif altitude is not None:
        site.altitude = float(altitude)
    if zone is not None:
        site.zone, site.province, site.altitude = climate.normalize_zone(zone), None, None
    if facing is not None:
        if facing not in FACING:
            raise ValueError("facing is one of %s, not %r" % (", ".join(FACING), facing))
        site.north = FACING[facing]
    if north is not None:
        site.north = float(north) % 360.0
    if n50 is not None:
        site.n50, site.q50 = float(n50), None
    if q50 is not None:
        site.q50, site.n50 = float(q50), None
    if ld is not None:
        site.ld = float(ld)
    if obstruction is not None:
        site.obstruction = float(obstruction)
    site.validate()
    if site.to_dict() == before and h.site is not None:
        return None
    h.site = site
    where = site.province + (" %g m" % site.altitude if site.altitude is not None else "") + ", " \
        if site.province else ""
    text = "site: %sclimate zone %s, north %g deg" % (where, climate.label(site.resolved_zone()), site.north)
    if site.n50 is not None:
        text += ", n50 %g/h" % site.n50
    if site.q50 is not None:
        text += ", q50 %g m3/h m2" % site.q50
    if site.ld is not None:
        text += ", outdoor noise Ld %g dBA" % site.ld
    if site.obstruction is not None:
        text += ", obstructions %g deg" % site.obstruction
    return text


def set_vapour_barrier(h, element: Optional[str] = None, on: bool = True) -> Optional[str]:
    """A vapour barrier (a 1 mm polyethylene sheet) on the warm side of an element: just inside its
    insulation (or its main layer); ``on`` false takes it away."""
    element = _element(element)
    c = _own(h)
    a = c.assembly(element)
    has = [i for i, l in enumerate(a.layers) if l.material == "vapour_barrier"]
    if not on:
        if not has:
            return None
        a.layers = [l for l in a.layers if l.material != "vapour_barrier"]
        return _done(h, "%s without vapour barrier" % element)
    if has:
        return None
    insulation = [i for i, l in enumerate(a.layers) if l.group == "insulation"]
    at = (insulation[-1] if insulation else a.core()) + 1
    a.layers.insert(at, Layer("vapour_barrier", 0.001))
    a.validate(element)
    return _done(h, "%s: vapour barrier inside the %s" % (
        element, MATERIALS[a.layers[at - 1].material].en.lower()))


TOOLS = ("set_assembly", "set_insulation", "set_structure", "set_windows", "set_site", "set_vapour_barrier")


def report(h) -> Dict[str, Any]:
    """The construction of the house as data, with the U value of each element: what the
    get_construction tool returns (plain data, rounded)."""
    from ..physics import thermal

    c, site = effective(h), effective_site(h)
    zone = site.resolved_zone()
    elements = {}
    for e in ELEMENTS:
        a = c.assembly(e)
        layers = []
        for l in a.layers:
            m = MATERIALS.get(l.material)
            layers.append({"material": l.material, "name": m.es if m else "cámara de aire",
                           "thickness": round(float(l.thickness), 4),
                           "lambda": m.lambda_ if m else None,
                           "r": round(l.resistance(POSITION[e]), 3)})
        elements[e] = {"layers": layers, "thickness": round(a.thickness, 4),
                       "r": round(a.resistance(POSITION[e]), 3),
                       "u": round(thermal.element_u(c, e, h), 3), "mass": round(a.mass(), 1)}
    slab = thermal.ground_slab(h)
    elements["ground_floor"]["b_prime"] = round(slab["b_prime"], 2)
    return {
        "explicit": h.construction is not None,
        "elements": elements,
        "window": dict(c.window.to_dict(), u_window=round(c.window.u_window(), 2),
                       g_glazing=round(c.window.g_glazing, 2), description=c.window.describe(1)),
        "door_u": c.door_u,
        "site": dict(site.to_dict(), zone_resolved=zone, zone_label=climate.label(zone)),
    }
