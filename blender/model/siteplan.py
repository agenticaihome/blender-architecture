"""A site of many buildings (docs/MULTI_BUILDING.md): pure Python, no bpy.

A :class:`SitePlan` is a list of :class:`Building` (each one today's :class:`House`, placed at
``x, y`` and turned ``rotation`` degrees counter-clockwise about its local origin) on one shared
:class:`Ground` (terrain, trees, garden, climate). One building is one house: a plan of one
building has no ground of its own (the house's environment is the site's) and saves as the
house's JSON, byte for byte; a house JSON loads as a plan of one building ``b1``.

The edits of the site (``add_building``, ``remove_building``, ``move_building``,
``rotate_building``, ``set_active_building``) are here too; the edits of a house stay in
:mod:`.edits` and run on one building's house (service/app/commands.py routes them).
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import geom2d
from .construction import Site
from .house import EPS, SCHEMA_VERSION, House, Terrain, Tree, ValidationError

#: Most buildings in a site (the village bench of #30 is 100).
MAX_BUILDINGS = 200
#: Less than this between the walls of two buildings is a warning (rules.py: buildings_too_close).
MIN_GAP = 3.0
#: The gap add_building leaves between a new building and the one it is placed next to.
DEFAULT_GAP = 6.0
#: How far (metres) a building may be from the origin of the site.
MAX_EXTENT = 2000.0
SIDES = {"north": (0.0, 1.0), "south": (0.0, -1.0), "east": (1.0, 0.0), "west": (-1.0, 0.0)}
#: The house JSON keys that belong to the ground in a site of 2+ buildings.
GROUND_KEYS = ("terrain", "site")
GROUND_HEAD = ("tree_count", "terrain_margin")
#: The environment of an empty house (what a house in a site of 2+ buildings keeps).
_BLANK = House()


def _round(v: float) -> float:
    return round(float(v), 5)


def is_site(data: Any) -> bool:
    """Is this JSON object a site plan of 2+ buildings (not a house)?"""
    return isinstance(data, dict) and isinstance(data.get("buildings"), list)


# ---------------------------------------------------------------------------------------------
# the ground
# ---------------------------------------------------------------------------------------------


@dataclass
class Ground:
    """The environment the buildings share: the same fields the house has for it, so the
    environment edits of :mod:`.edits` (add_tree, create_terrain, set_site...) run on it as on a
    house. Coordinates are the site's."""

    terrain: Terrain = field(default_factory=Terrain)
    tree_count: int = 6
    seed: int = 0
    terrain_margin: float = 6.0
    site: Optional[Site] = None
    #: the plan (set by SitePlan; not part of the value)
    plan: Optional["SitePlan"] = field(default=None, repr=False, compare=False)

    # the environment edits read these of a house
    @property
    def floors(self):  # no rooms of its own: Layout.inside_house is SiteLayout's
        return []

    def layout(self):
        from ..environment.site_layout import SiteLayout  # pure Python, imported late

        return SiteLayout(self.plan)

    def validate(self) -> None:
        self.terrain.validate()
        if self.site is not None:
            try:
                self.site.validate()
            except ValueError as error:
                raise ValidationError(str(error)) from None
        if not 0 <= float(self.terrain_margin) <= 30:
            raise ValidationError("the garden is 0 to 30 m around the buildings")

    def __deepcopy__(self, memo):
        return Ground(copy.deepcopy(self.terrain, memo), int(self.tree_count), int(self.seed),
                      float(self.terrain_margin), copy.deepcopy(self.site, memo), None)


# ---------------------------------------------------------------------------------------------
# a building
# ---------------------------------------------------------------------------------------------


@dataclass
class Building:
    id: str
    house: House
    x: float = 0.0
    y: float = 0.0
    rotation: float = 0.0

    @property
    def name(self) -> str:
        return self.house.name

    @property
    def number(self) -> int:
        return int(self.id[1:])

    def _rot(self) -> Tuple[float, float]:
        a = math.radians(float(self.rotation))
        return math.cos(a), math.sin(a)

    def to_world(self, px: float, py: float) -> Tuple[float, float]:
        c, s = self._rot()
        return (float(self.x) + c * px - s * py, float(self.y) + s * px + c * py)

    def to_local(self, wx: float, wy: float) -> Tuple[float, float]:
        c, s = self._rot()
        dx, dy = wx - float(self.x), wy - float(self.y)
        return (c * dx + s * dy, -s * dx + c * dy)

    def local_centre(self) -> Tuple[float, float]:
        x0, y0, x1, y1 = self.house.footprint()
        return ((x0 + x1) / 2.0, (y0 + y1) / 2.0)

    def centre(self) -> Tuple[float, float]:
        return self.to_world(*self.local_centre())

    def polygons(self) -> List[List[Tuple[float, float]]]:
        """The rooms of every floor, in site coordinates (the outline of the building)."""
        out = []
        for f in self.house.floors:
            for room in f.rooms:
                out.append([self.to_world(px, py) for px, py in room.points])
        return out

    def bounds(self) -> Tuple[float, float, float, float]:
        """Axis-aligned box of the building's footprint (site coordinates)."""
        x0, y0, x1, y1 = self.house.footprint()
        pts = [self.to_world(px, py) for px, py in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        return (min(xs), min(ys), max(xs), max(ys))

    def wall(self) -> float:
        """Half the thickest exterior wall (the walls are centred on the room outlines)."""
        return max((float(w.thickness) for w in self.house.all_walls() if w.exterior), default=0.3) / 2.0

    def absorb_shift(self, dx: float, dy: float) -> None:
        """The house's coordinates moved by (dx, dy) (edits.shift_to_origin): move the building
        back by the same amount, so nothing moves on the site."""
        c, s = self._rot()
        self.x = _round(float(self.x) - (c * dx - s * dy))
        self.y = _round(float(self.y) - (s * dx + c * dy))

    def summary(self) -> Dict[str, Any]:
        cx, cy = self.centre()
        x0, y0, x1, y1 = self.house.footprint()
        return {"id": self.id, "name": self.name, "x": _round(self.x), "y": _round(self.y),
                "rotation": _round(self.rotation), "centre": [round(cx, 3), round(cy, 3)],
                "size": [round(x1 - x0, 3), round(y1 - y0, 3)], "floors": len(self.house.floors),
                "rooms": sum(len(f.rooms) for f in self.house.floors), "style": self.house.style}


def _poly_distance(a: Sequence[Tuple[float, float]], b: Sequence[Tuple[float, float]]) -> float:
    """0 if the polygons touch or overlap, else the shortest distance between them."""
    n, m = len(a), len(b)
    for i in range(n):
        p, q = a[i], a[(i + 1) % n]
        for j in range(m):
            if geom2d._segments_cross(p, q, b[j], b[(j + 1) % m]):
                return 0.0
    if geom2d.contains(a, b[0]) or geom2d.contains(b, a[0]):
        return 0.0
    best = math.inf
    for i in range(n):
        p, q = a[i], a[(i + 1) % n]
        for pt in b:
            best = min(best, geom2d.point_segment_distance(pt, p, q))
    for j in range(m):
        p, q = b[j], b[(j + 1) % m]
        for pt in a:
            best = min(best, geom2d.point_segment_distance(pt, p, q))
    return best


def near_pairs(buildings: Sequence[Building], reach: float,
               only: Optional[Sequence[str]] = None) -> List[Tuple[Building, Building]]:
    """The pairs of buildings whose footprint boxes are closer than ``reach`` metres (a grid of
    cells, not every pair: a site of 200 buildings is not 19900 checks); with ``only``, the pairs
    with at least one of those ids. In the order of the buildings."""
    cell = max(reach, 1.0) * 2.0 + 16.0
    boxes = [b.bounds() for b in buildings]
    grid: Dict[Tuple[int, int], List[int]] = {}
    for k, (x0, y0, x1, y1) in enumerate(boxes):
        for i in range(int(math.floor((x0 - reach) / cell)), int(math.floor((x1 + reach) / cell)) + 1):
            for j in range(int(math.floor((y0 - reach) / cell)), int(math.floor((y1 + reach) / cell)) + 1):
                grid.setdefault((i, j), []).append(k)
    found = set()
    for ks in grid.values():
        for n, i in enumerate(ks):
            for j in ks[n + 1:]:
                found.add((min(i, j), max(i, j)))
    out = []
    for i, j in sorted(found):
        if only is not None and buildings[i].id not in only and buildings[j].id not in only:
            continue
        (ax0, ay0, ax1, ay1), (bx0, by0, bx1, by1) = boxes[i], boxes[j]
        if max(bx0 - ax1, ax0 - bx1, by0 - ay1, ay0 - by1) <= reach:
            out.append((buildings[i], buildings[j]))
    return out


def gap(a: Building, b: Building) -> float:
    """Metres between the outer faces of the walls of two buildings (negative: their walls
    overlap). Room outlines are the wall centre lines, so half of each wall is taken off."""
    ax0, ay0, ax1, ay1 = a.bounds()
    bx0, by0, bx1, by1 = b.bounds()
    box = max(bx0 - ax1, ax0 - bx1, by0 - ay1, ay0 - by1, 0.0)
    walls = a.wall() + b.wall()
    if box - walls > MIN_GAP + 10.0:  # far apart: the boxes are enough
        return box - walls
    d = min((_poly_distance(p, q) for p in a.polygons() for q in b.polygons()), default=box)
    if d == 0.0:
        return -walls
    return d - walls


# ---------------------------------------------------------------------------------------------
# the site plan
# ---------------------------------------------------------------------------------------------


@dataclass
class SitePlan:
    buildings: List[Building]
    active: str = "b1"
    ground: Optional[Ground] = None
    name: str = "site"

    def __post_init__(self):
        if self.ground is not None:
            self.ground.plan = self

    def __deepcopy__(self, memo):
        plan = SitePlan([Building(b.id, copy.deepcopy(b.house, memo), b.x, b.y, b.rotation)
                         for b in self.buildings], self.active,
                        copy.deepcopy(self.ground, memo), self.name)
        return plan

    def shallow(self) -> "SitePlan":
        """A copy to change: new Building objects and ground, the same House objects (copy one
        with :meth:`own` before changing it). Houses are never changed in place once in a plan,
        so plans of an undo history share the buildings nobody changed."""
        plan = SitePlan([Building(b.id, b.house, b.x, b.y, b.rotation) for b in self.buildings],
                        self.active, copy.deepcopy(self.ground), self.name)
        plan._owned = set()
        return plan

    def own(self, b: "Building") -> House:
        """``b``'s house, copied the first time it is changed in this copy of the plan."""
        owned = self.__dict__.setdefault("_owned", set())
        if id(b.house) not in owned:
            b.house = copy.deepcopy(b.house)
            owned.add(id(b.house))
        return b.house

    # -- making one -----------------------------------------------------------------------------
    @classmethod
    def of(cls, house: House) -> "SitePlan":
        """A site plan of one building: ``house`` (not copied)."""
        return cls([Building("b1", house)], "b1", None, house.name)

    @property
    def single(self) -> bool:
        return len(self.buildings) == 1

    @property
    def house(self) -> House:
        """The house of the active building."""
        return self.building().house

    # -- finding a building ---------------------------------------------------------------------
    def building(self, ref: Any = None) -> Building:
        """The building ``ref`` names: its id (``b2``), its name, or its number from 1 (``2``,
        ``"casa 2"``); None: the active one."""
        if ref is None or ref == "":
            ref = self.active
        text = str(ref).strip()
        for b in self.buildings:
            if b.id == text or b.name == text:
                return b
        low = text.lower()
        for b in self.buildings:
            if b.id == low or b.name.lower() == low:
                return b
        number = re.fullmatch(r"(?:(?:building|edificio|casa|house|b)\s*_?)?#?(\d+)", low)
        if number:
            i = int(number.group(1))
            if 1 <= i <= len(self.buildings):
                return self.buildings[i - 1]
        raise ValueError("no building %r; the buildings are %s" % (
            ref, ", ".join("%s (%s)" % (b.id, b.name) for b in self.buildings)))

    def index(self, b: Building) -> int:
        return self.buildings.index(b)

    def next_id(self) -> str:
        return "b%d" % (max((b.number for b in self.buildings), default=0) + 1)

    def unique_name(self, base: str) -> str:
        names = {b.name for b in self.buildings}
        base = re.sub(r"_\d+$", "", base) or "house"
        if base not in names:
            return base
        n = 2
        while "%s_%d" % (base, n) in names:
            n += 1
        return "%s_%d" % (base, n)

    # -- the environment of a building, for the studies and a render of it alone ----------------
    def site_of(self, b: Building) -> Optional[Site]:
        """The climate of a building: the site's, with its own north (the site's north turned by
        the building's rotation: a building turned 90 degrees counter-clockwise has its +y axis
        90 degrees west of the site's)."""
        if self.single:
            return b.house.site
        base = self.ground.site
        if not float(b.rotation) % 360.0:
            return copy.deepcopy(base)
        site = copy.deepcopy(base) if base is not None else Site()
        site.north = round((float(site.north) - float(b.rotation)) % 360.0, 6)
        if site.north >= 360.0:
            site.north = 0.0
        return site

    def standalone(self, ref: Any = None) -> House:
        """One building as a house of its own (a copy): its environment is the site's terrain
        settings (automatic trees) and its climate with its own north. With one building: the
        house itself (no copy)."""
        b = self.building(ref)
        if self.single:
            return b.house
        h = copy.deepcopy(b.house)
        g = self.ground
        h.terrain = copy.deepcopy(g.terrain)
        h.terrain.trees = None
        h.tree_count = int(g.tree_count)
        h.terrain_margin = float(g.terrain_margin)
        h.site = self.site_of(b)
        return h

    # -- one building <-> many ------------------------------------------------------------------
    def expand(self) -> None:
        """One building -> a site: the ground is taken from the house (it is at the origin, so
        its trees by hand are already in site coordinates)."""
        if self.ground is not None:
            return
        h = self.own(self.buildings[0])
        self.ground = Ground(copy.deepcopy(h.terrain), int(h.tree_count), int(h.seed),
                             float(h.terrain_margin), copy.deepcopy(h.site), self)
        self.name = h.name
        _blank_environment(h)

    def collapse(self) -> None:
        """A site of one building -> a house: the ground goes back into it and it moves to the
        origin (its trees by hand turned into its coordinates; trees on it are dropped)."""
        if self.ground is None or not self.single:
            return
        b, g = self.buildings[0], self.ground
        h = self.own(b)
        h.terrain = copy.deepcopy(g.terrain)
        if g.terrain.trees is not None:
            trees = []
            for t in g.terrain.trees:
                lx, ly = b.to_local(float(t.x), float(t.y))
                if any(r.contains(lx, ly, 0.5) for f in h.floors for r in f.rooms):
                    continue
                trees.append(Tree(x=round(lx, 3), y=round(ly, 3), kind=t.kind, scale=t.scale))
            h.terrain.trees = trees
            h.tree_count = len(trees)
        else:
            h.tree_count = int(g.tree_count)
        h.seed = int(g.seed)
        h.terrain_margin = float(g.terrain_margin)
        h.site = self.site_of(b) if (g.site is not None or float(b.rotation) % 360.0) else None
        b.id, b.x, b.y, b.rotation = "b1", 0.0, 0.0, 0.0
        self.active, self.ground = "b1", None

    def normalize(self) -> None:
        """After a change: one building is a house, 2+ share a ground; the houses of a site keep
        no environment of their own."""
        if self.single:
            self.collapse()
            return
        self.expand()
        self.ground.plan = self
        for b in self.buildings:
            _blank_environment(b.house)
            b.x, b.y, b.rotation = _round(b.x), _round(b.y), _round(float(b.rotation) % 360.0)
        if self.active not in {b.id for b in self.buildings}:
            self.active = self.buildings[0].id

    # -- checks ---------------------------------------------------------------------------------
    def validate(self, only: Optional[Sequence[str]] = None) -> None:
        """Raise ValidationError if the site could not be built. ``only``: the ids of the
        buildings that changed (their houses and their overlaps are checked; None: all)."""
        if not self.buildings:
            raise ValidationError("a site has at least one building")
        if len(self.buildings) > MAX_BUILDINGS:
            raise ValidationError("at most %d buildings in a site" % MAX_BUILDINGS)
        ids = [b.id for b in self.buildings]
        if len(set(ids)) != len(ids) or not all(re.fullmatch(r"b[1-9]\d*", i) for i in ids):
            raise ValidationError("building ids are b1, b2... and unique: %s" % ", ".join(ids))
        names = [b.name for b in self.buildings]
        if len(set(names)) != len(names):
            raise ValidationError("two buildings are named %s" % sorted(
                n for n in set(names) if names.count(n) > 1)[0])
        if self.active not in ids:
            raise ValidationError("the active building %r is not in the site" % self.active)
        if self.single:
            b = self.buildings[0]
            if self.ground is not None or b.x or b.y or float(b.rotation) % 360.0:
                raise ValidationError("a site of one building is a house at the origin")
        else:
            if self.ground is None:
                raise ValidationError("a site of %d buildings has no ground" % len(self.buildings))
            self.ground.validate()
        changed = [b for b in self.buildings if only is None or b.id in only]
        for b in changed:
            for value in (b.x, b.y, b.rotation):
                if not math.isfinite(float(value)):
                    raise ValidationError("building %s: x, y and rotation must be finite" % b.id)
            if max(abs(float(b.x)), abs(float(b.y))) > MAX_EXTENT:
                raise ValidationError("building %s is more than %g m from the origin" % (b.id, MAX_EXTENT))
            try:
                b.house.validate()
            except ValidationError as error:
                if self.single:
                    raise
                raise ValidationError("building %s (%s): %s" % (b.id, b.name, error)) from None
        for b, other in near_pairs(self.buildings, 2.0, only):  # (walls < 1 m thick)
            if gap(b, other) < -1e-3:
                if only is not None and b.id not in only:
                    b, other = other, b
                raise ValidationError("building %s (%s) overlaps building %s (%s): their walls cross"
                                      % (b.id, b.name, other.id, other.name))

    # -- JSON -----------------------------------------------------------------------------------
    def to_dict(self) -> Dict[str, Any]:
        if self.single:
            return self.buildings[0].house.to_dict()
        g = self.ground
        data: Dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "site_plan": {"name": self.name, "active": self.active, "seed": int(g.seed),
                          "tree_count": int(g.tree_count), "terrain_margin": _round(g.terrain_margin)},
            "terrain": g.terrain.to_dict(),
        }
        if g.site is not None:
            data["site"] = g.site.to_dict()
        data["buildings"] = [{"id": b.id, "x": _round(b.x), "y": _round(b.y),
                              "rotation": _round(b.rotation), "house": building_house(b.house)}
                             for b in self.buildings]
        return data

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SitePlan":
        if not is_site(data):
            return cls.of(House.from_dict(data))
        version = int(data.get("schema_version", SCHEMA_VERSION))
        if version > SCHEMA_VERSION:
            raise ValidationError("unsupported schema_version %d (this build understands up to %d)"
                                  % (version, SCHEMA_VERSION))
        head = data.get("site_plan") or {}
        items = data["buildings"]
        if not items:
            raise ValidationError("a site has at least one building")
        try:
            site = Site.from_dict(data["site"]) if data.get("site") else None
            terrain = Terrain.from_dict(data.get("terrain") or {})
            buildings = []
            for i, item in enumerate(items):
                if not isinstance(item, dict) or not isinstance(item.get("house"), dict):
                    raise ValidationError("building %d has no house" % (i + 1))
                house = House.from_dict(dict(item["house"]))
                _blank_environment(house)
                buildings.append(Building(str(item.get("id") or "b%d" % (i + 1)), house,
                                          float(item.get("x", 0.0)), float(item.get("y", 0.0)),
                                          float(item.get("rotation", 0.0))))
        except (TypeError, ValueError, KeyError) as error:
            raise ValidationError(str(error)) from None
        tree_count = int(head.get("tree_count", 6))
        if terrain.trees is not None:
            tree_count = len(terrain.trees)
        ground = Ground(terrain, tree_count, int(head.get("seed", 0)),
                        float(head.get("terrain_margin", 6.0)), site)
        plan = cls(buildings, str(head.get("active") or buildings[0].id), ground,
                   str(head.get("name") or buildings[0].house.name))
        if plan.single:  # a "site" of one building is a house
            plan.collapse()
        return plan

    def to_json(self, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent, ensure_ascii=False)

    @classmethod
    def from_json(cls, text: str) -> "SitePlan":
        return cls.from_dict(json.loads(text))

    @classmethod
    def load(cls, path: str) -> "SitePlan":
        with open(path, "r", encoding="utf-8") as handle:
            return cls.from_dict(json.load(handle))

    def save(self, path: str) -> None:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(self.to_json())
            handle.write("\n")

    # -- misc -----------------------------------------------------------------------------------
    def bounds(self) -> Tuple[float, float, float, float]:
        boxes = [b.bounds() for b in self.buildings]
        return (min(b[0] for b in boxes), min(b[1] for b in boxes),
                max(b[2] for b in boxes), max(b[3] for b in boxes))

    def summary(self) -> str:
        if self.single:
            return self.buildings[0].house.summary()
        return "%s: %d buildings (%s), active %s" % (
            self.name, len(self.buildings), ", ".join(b.name for b in self.buildings), self.active)

    def list(self) -> Dict[str, Any]:
        return {"active": self.active, "count": len(self.buildings),
                "buildings": [b.summary() for b in self.buildings]}


def _blank_environment(h: House) -> None:
    """A house in a site of 2+ buildings keeps no environment of its own (the ground has it).
    A house that has none already is not touched (it may be shared by the plans of a history)."""
    if h.terrain != Terrain():
        h.terrain = Terrain()
    if h.site is not None:
        h.site = None
    if h.tree_count != _BLANK.tree_count:
        h.tree_count = _BLANK.tree_count
    if h.terrain_margin != _BLANK.terrain_margin:
        h.terrain_margin = _BLANK.terrain_margin


def building_house(h: House) -> Dict[str, Any]:
    """The JSON of a house of a site: without what belongs to the ground."""
    data = h.to_dict()
    for k in GROUND_KEYS:
        data.pop(k, None)
    for k in GROUND_HEAD:
        data["house"].pop(k, None)
    return data


def key(h: House) -> str:
    """The cache key of a building's geometry: a hash of its house JSON without the ground (a
    change of the terrain or the trees regenerates no building) and without its name (a copy
    is the same geometry: one source, instanced twice)."""
    data = building_house(h)
    data["house"].pop("name", None)
    return hashlib.sha1(json.dumps(data, sort_keys=True).encode()).hexdigest()[:12]


# ---------------------------------------------------------------------------------------------
# the edits of the site (structured commands; service/app/commands.py)
# ---------------------------------------------------------------------------------------------


def g(value: float) -> str:
    return ("%.2f" % float(value)).rstrip("0").rstrip(".")


def _free_spot(plan: SitePlan, b: Building, direction: Tuple[float, float], step: float = 2.0) -> None:
    """Push ``b`` along ``direction`` until it is MIN_GAP clear of every other building."""
    for _ in range(400):
        if all(gap(b, o) >= MIN_GAP - 1e-6 for o in plan.buildings if o is not b):
            return
        b.x, b.y = float(b.x) + direction[0] * step, float(b.y) + direction[1] * step
    raise ValueError("there is no free place for the building")


def _place_centre(b: Building, cx: float, cy: float) -> None:
    """Put ``b`` (its rotation kept) with the centre of its footprint at (cx, cy)."""
    b.x, b.y = 0.0, 0.0
    ox, oy = b.centre()
    b.x, b.y = _round(cx - ox), _round(cy - oy)


def _new_house(plan: SitePlan, examples: str, example=None, style=None, width=None, depth=None,
               floors=None, copy_of=None) -> House:
    from . import edits

    if copy_of is not None:
        return copy.deepcopy(plan.building(copy_of).house)
    h = House.simple(width=10.0, depth=8.0, floors=1, name="house")
    edits.change_house(h, examples, example=example, new=not example, style=style, width=width,
                       depth=depth, floors=floors)
    return h


def add_building(plan: SitePlan, examples: str = "", example: Optional[str] = None,
                 style: Optional[str] = None, width: Optional[float] = None,
                 depth: Optional[float] = None, floors: Optional[int] = None,
                 copy: Optional[str] = None, side: Optional[str] = None, of: Optional[str] = None,
                 x: Optional[float] = None, y: Optional[float] = None,
                 rotation: Optional[float] = None, name: Optional[str] = None,
                 activate: bool = True) -> str:
    """A new building: an example, a new house (style, size, floors) or a copy of another one;
    ``side`` of building ``of`` (default east of the active one, DEFAULT_GAP away, moved on
    until it is clear of every building), or its centre at (``x``, ``y``). It becomes the
    active building unless ``activate`` is False."""
    from . import edits

    if len(plan.buildings) >= MAX_BUILDINGS:
        raise ValueError("a site has at most %d buildings" % MAX_BUILDINGS)
    if (x is None) != (y is None):
        raise ValueError("give both x and y (or neither)")
    if x is not None and side is not None:
        raise ValueError("give a side or x, y, not both")
    if side is not None and side not in SIDES:
        raise ValueError("side is north, south, east or west, not %r" % side)
    if copy is not None and (example or style or width or depth or floors):
        raise ValueError("a copy is the same house: no example, style, size or floors")
    near = plan.building(of if of is not None else copy)
    house = _new_house(plan, examples, example, style, width, depth, floors, copy)
    if name:
        edits.set_name(house, name)  # (checks it)
        if house.name in {o.name for o in plan.buildings}:
            raise ValueError("there is already a building named %s" % house.name)
    else:
        house.name = plan.unique_name(house.name)
    plan.expand()
    turn = float(rotation) if rotation is not None else (float(near.rotation) if copy is not None else 0.0)
    b = Building(plan.next_id(), house, 0.0, 0.0, turn % 360.0)
    plan.buildings.append(b)
    if x is not None:
        _place_centre(b, float(x), float(y))
        where = "at (%s, %s)" % (g(x), g(y))
    else:
        side = side or "east"
        dx, dy = SIDES[side]
        nx0, ny0, nx1, ny1 = near.bounds()
        _place_centre(b, 0.0, 0.0)
        bx0, by0, bx1, by1 = b.bounds()
        ncx, ncy = (nx0 + nx1) / 2.0, (ny0 + ny1) / 2.0
        half_near = (nx1 - nx0) / 2.0 if dx else (ny1 - ny0) / 2.0
        half_new = (bx1 - bx0) / 2.0 if dx else (by1 - by0) / 2.0
        reach = half_near + DEFAULT_GAP + half_new + near.wall() + b.wall()
        _place_centre(b, ncx + dx * reach, ncy + dy * reach)
        _free_spot(plan, b, (dx, dy))
        where = "%s of %s" % (side, near.name)
    if activate:
        plan.active = b.id
    what = "a copy of %s" % near.name if copy is not None else (
        "example %s" % example if example else "%s, %s x %s m" % (house.style, g(house.width), g(house.depth)))
    return "building %s (%s): %s, %s" % (b.id, house.name, what, where)


def remove_building(plan: SitePlan, building: Optional[str] = None) -> str:
    b = plan.building(building)
    if plan.single:
        raise ValueError("the site has only this building (delete_house empties it)")
    plan.buildings.remove(b)
    if plan.active == b.id:
        plan.active = plan.buildings[0].id
    text = "building %s (%s) removed" % (b.id, b.name)
    if plan.single:
        plan.collapse()
        text += "; %s is the only one (a house again)" % plan.buildings[0].name
    return text


def _movable(plan: SitePlan, b: Building) -> None:
    if plan.single:
        raise ValueError("the site has only this building: there is nothing to move it against "
                         "(set_site north turns it on the map)")


def move_building(plan: SitePlan, building: Optional[str] = None, dx: Optional[float] = None,
                  dy: Optional[float] = None, x: Optional[float] = None,
                  y: Optional[float] = None) -> Optional[str]:
    """Move a building by (dx, dy), or its centre to (x, y), site metres (east = +x, north = +y)."""
    b = plan.building(building)
    _movable(plan, b)
    if (x is None) != (y is None):
        raise ValueError("give both x and y (or neither)")
    if x is None and dx is None and dy is None:
        raise ValueError("give dx / dy or x, y")
    if x is not None and (dx is not None or dy is not None):
        raise ValueError("give dx / dy or x, y, not both")
    before = (float(b.x), float(b.y))
    if x is not None:
        _place_centre(b, float(x), float(y))
    else:
        b.x, b.y = _round(float(b.x) + float(dx or 0.0)), _round(float(b.y) + float(dy or 0.0))
    if (float(b.x), float(b.y)) == before:
        return None
    cx, cy = b.centre()
    return "building %s (%s) moved to (%s, %s)" % (b.id, b.name, g(cx), g(cy))


def rotate_building(plan: SitePlan, building: Optional[str] = None, by: Optional[float] = None,
                    rotation: Optional[float] = None) -> Optional[str]:
    """Turn a building about its centre: ``by`` degrees more (counter-clockwise), or to
    ``rotation`` degrees."""
    b = plan.building(building)
    _movable(plan, b)
    if (by is None) == (rotation is None):
        raise ValueError("give by or rotation")
    new = (float(b.rotation) + float(by)) if by is not None else float(rotation)
    new = _round(new % 360.0)
    if new == _round(float(b.rotation) % 360.0):
        return None
    cx, cy = b.centre()
    b.rotation = new
    _place_centre(b, cx, cy)
    return "building %s (%s) turned to %s deg" % (b.id, b.name, g(new))


def set_active_building(plan: SitePlan, building: str) -> Optional[str]:
    b = plan.building(building)
    if plan.active == b.id:
        return None
    plan.active = b.id
    return "working on building %s (%s)" % (b.id, b.name)


SITE_EDITS = {"add_building": add_building, "remove_building": remove_building,
              "move_building": move_building, "rotate_building": rotate_building,
              "set_active_building": set_active_building}
