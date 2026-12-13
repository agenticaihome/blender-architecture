"""Where every piece of furniture stands (pure Python, no bpy).

``furnish(house)`` -> :class:`Interior`: for every room of a ``furnished`` house its pieces in
world coordinates. A room with its own list (``Room.furniture``: pieces placed or moved by
hand) keeps it; a room without one gets the automatic layout of its kind (``Room.kind``, or
from its name: blender/interior/catalogue.py). The automatic layout is deterministic (same
house -> same furniture: no randomness) and is derived like the walls, so it follows the room
when the room is resized or a door moves.

The rules (``_RULES``, one function per kind) place the pieces one by one, each where its
preference says, and only where it *fits*:

* inside the room, between the inner faces of its walls;
* not on another piece, and not in the free space another piece needs in front of it (or all
  around it), nor its own free space on another piece (a nightstand next to its bed, a coffee
  table in front of its sofa and the pieces of a kitchen run are allowed to share it);
* never in the swing of a door (a square as wide as the door, on both sides of an interior
  door);
* nothing taller than the sill in front of a window (a bed, a sofa, a counter or a desk under
  a window is fine; a wardrobe or a fridge is not).

A piece that does not fit is left out and reported (``RoomPlan.missing``): a double bed
becomes a single one first, a small kitchen has no island, a small bathroom a shower instead
of a bath. Rotations are multiples of 90 degrees: every footprint is an axis-aligned rectangle.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

from . import catalogue as cat
from .catalogue import TYPES

Rect = Tuple[float, float, float, float]  # x0, y0, x1, y1

#: The back of a piece against a wall stands this far from the wall.
GAP = 0.02
#: Positions are tried every STEP metres.
STEP = 0.05
#: In front of a window: nothing taller than its sill, this deep.
WINDOW_DEPTH = 0.6
#: The swing of a door reaches its width (+ this) into the room, and this past each side.
DOOR_MARGIN = 0.1
EPS = 1e-6
#: The pieces of a kitchen run: they may stand in each other's free space (an L corner).
RUN = ("counter", "sink", "stove", "fridge")
#: Sides of a room: where the inside is (inward normal) and the rotation of a piece whose back
#: is against that wall.
SIDES = ("south", "east", "north", "west")
ROTATION = {"south": 0, "east": 90, "north": 180, "west": 270}
OPPOSITE = {"south": "north", "north": "south", "east": "west", "west": "east"}


def _r(v: float) -> float:
    return round(float(v), 4)


def overlap(a: Rect, b: Rect) -> bool:
    return min(a[2], b[2]) - max(a[0], b[0]) > EPS and min(a[3], b[3]) - max(a[1], b[1]) > EPS


def inside(a: Rect, b: Rect) -> bool:
    return a[0] >= b[0] - 1e-4 and a[1] >= b[1] - 1e-4 and a[2] <= b[2] + 1e-4 and a[3] <= b[3] + 1e-4


def turn(x: float, y: float, rotation: int) -> Tuple[float, float]:
    """A local vector turned ``rotation`` degrees counter-clockwise (a multiple of 90)."""
    r = int(rotation) % 360
    if r == 90:
        return -y, x
    if r == 180:
        return -x, -y
    if r == 270:
        return y, -x
    return x, y


def local_rect(cx: float, cy: float, rotation: int, lx0: float, ly0: float, lx1: float, ly1: float) -> Rect:
    """A rectangle of a piece's own frame in the world."""
    (ax, ay), (bx, by) = turn(lx0, ly0, rotation), turn(lx1, ly1, rotation)
    return (cx + min(ax, bx), cy + min(ay, by), cx + max(ax, bx), cy + max(ay, by))


# ---------------------------------------------------------------------------
# a placed piece
# ---------------------------------------------------------------------------


@dataclass
class Piece:
    """A piece of furniture in the world: centre (x, y), floor at ``z``, size in its frame."""
    room: str
    level: int
    id: str
    type: str
    x: float
    y: float
    rotation: int
    width: float
    depth: float
    height: float
    z: float = 0.0
    auto: bool = True
    #: The piece it goes with (a nightstand: its bed): they may share free space.
    parent: str = ""

    def footprint(self) -> Rect:
        return local_rect(self.x, self.y, self.rotation, -self.width / 2, -self.depth / 2,
                          self.width / 2, self.depth / 2)

    def clearance(self) -> List[Rect]:
        """The free space it needs: in front of it, or all around it."""
        s = TYPES.get(self.type)
        if s is None:
            return []
        out = []
        if s.front > 0:
            out.append(local_rect(self.x, self.y, self.rotation, -self.width / 2, self.depth / 2,
                                  self.width / 2, self.depth / 2 + s.front))
        if s.around > 0:
            x0, y0, x1, y1 = self.footprint()
            out.append((x0 - s.around, y0 - s.around, x1 + s.around, y1 + s.around))
        return out

    def related(self, other: "Piece") -> bool:
        return (self.parent and self.parent == other.id) or (other.parent and other.parent == self.id) \
            or (self.type in RUN and other.type in RUN)

    def to_dict(self) -> Dict:
        return {"room": self.room, "level": self.level, "id": self.id, "type": self.type,
                "x": _r(self.x), "y": _r(self.y), "z": _r(self.z), "rotation": int(self.rotation),
                "width": _r(self.width), "depth": _r(self.depth), "height": _r(self.height),
                "auto": self.auto, "parent": self.parent}


# ---------------------------------------------------------------------------
# a room: its inside, its doors and windows, its pieces
# ---------------------------------------------------------------------------


@dataclass
class Side:
    name: str
    #: along x (south, north) or y (east, west), from a to b (inner faces of the side walls)
    a: float
    b: float
    #: the inner face of its wall
    face: float

    @property
    def length(self) -> float:
        return self.b - self.a

    @property
    def mid(self) -> float:
        return (self.a + self.b) / 2.0

    def centre(self, t: float, depth: float) -> Tuple[float, float]:
        """Centre of a piece of ``depth`` with its back on this wall, at ``t`` along it."""
        off = GAP + depth / 2.0
        return {"south": (t, self.face + off), "north": (t, self.face - off),
                "west": (self.face + off, t), "east": (self.face - off, t)}[self.name]

    def along(self, x: float, y: float) -> float:
        return x if self.name in ("south", "north") else y


@dataclass
class RoomPlan:
    room: object
    level: int
    kind: str
    base: float
    interior: Rect
    sides: Dict[str, Side]
    #: (rect, side, centre along the side) of the swing of each door
    doors: List[Tuple[Rect, str, float]] = field(default_factory=list)
    #: (rect, sill, side, centre along the side) in front of each window
    windows: List[Tuple[Rect, float, str, float]] = field(default_factory=list)
    pieces: List[Piece] = field(default_factory=list)
    missing: List[str] = field(default_factory=list)
    auto: bool = True

    @property
    def name(self) -> str:
        return self.room.name

    @property
    def width(self) -> float:
        return self.interior[2] - self.interior[0]

    @property
    def depth(self) -> float:
        return self.interior[3] - self.interior[1]

    @property
    def area(self) -> float:
        return max(0.0, self.width) * max(0.0, self.depth)

    @property
    def centre(self) -> Tuple[float, float]:
        x0, y0, x1, y1 = self.interior
        return (x0 + x1) / 2.0, (y0 + y1) / 2.0

    def door_sides(self) -> List[str]:
        return sorted({side for _, side, _ in self.doors})

    def window_width(self, side: str) -> float:
        return sum(r[2] - r[0] if side in ("south", "north") else r[3] - r[1]
                   for r, _, s, _ in self.windows if s == side)

    def new_id(self, type_: str) -> str:
        ids = {p.id for p in self.pieces}
        if type_ not in ids:
            return type_
        n = 2
        while "%s_%d" % (type_, n) in ids:
            n += 1
        return "%s_%d" % (type_, n)

    def piece(self, type_: str, x: float, y: float, rotation: int, size=None, parent: str = "",
              id_: Optional[str] = None, auto: bool = True) -> Piece:
        s = TYPES[type_]
        w, d, h = size or (s.width, s.depth, s.height)
        return Piece(self.name, self.level, id_ or self.new_id(type_), type_, _r(x), _r(y),
                     int(rotation) % 360, float(w), float(d), float(h), self.base, auto, parent)

    def problem(self, p: Piece, skip: Iterable[str] = ()) -> Optional[str]:
        """Why ``p`` does not fit here (None: it fits). ``skip``: ids not in the way."""
        foot = p.footprint()
        if not inside(foot, self.interior):
            return "it does not fit inside the room"
        for clear in p.clearance():
            if not inside(clear, self.interior):
                return "there is no free space in front of it"
        for rect, _, _ in self.doors:
            if overlap(foot, rect):
                return "it would block a door"
        for rect, sill, _, _ in self.windows:
            if p.height > sill + 0.01 and overlap(foot, rect):
                return "it would stand in front of a window"
        skip = set(skip)
        for q in self.pieces:
            if q.id == p.id or q.id in skip:
                continue
            what = cat.name(q.type)
            if overlap(foot, q.footprint()):
                return "it would overlap the %s" % what
            if p.related(q):
                continue
            if any(overlap(foot, c) for c in q.clearance()):
                return "it would stand in the free space of the %s" % what
            if any(overlap(c, q.footprint()) for c in p.clearance()):
                return "the %s is in its free space" % what
        return None

    def add(self, p: Optional[Piece]) -> Optional[Piece]:
        if p is not None:
            self.pieces.append(p)
        return p

    def to_dict(self) -> Dict:
        return {"room": self.name, "level": self.level, "kind": self.kind, "auto": self.auto,
                "pieces": [p.to_dict() for p in self.pieces], "missing": list(self.missing)}


def _side_of(wall, room) -> Optional[str]:
    x0, y0, x1, y1 = room.bounds
    (ax, ay), (bx, by) = wall.start, wall.end
    if abs(ay - by) < 1e-6:
        if abs(ay - y0) < 1e-4:
            return "south"
        if abs(ay - y1) < 1e-4:
            return "north"
    else:
        if abs(ax - x0) < 1e-4:
            return "west"
        if abs(ax - x1) < 1e-4:
            return "east"
    return None


def plan_room(house, floor, room, walls=None) -> RoomPlan:
    """The inside of a room (between the inner faces of its walls), its sides, door swings and
    window fronts, with no pieces yet."""
    walls = walls if walls is not None else floor.walls(base_z=house.base_z(floor.level))
    mine = [(w, _side_of(w, room)) for w in walls if room.name in w.rooms]
    half = {s: float(floor.wall_thickness) / 2.0 for s in SIDES}
    seen = set()
    for w, side in mine:
        if side is None:
            continue
        half[side] = (max(half[side], float(w.thickness) / 2.0) if side in seen
                      else float(w.thickness) / 2.0)
        seen.add(side)
    x0, y0, x1, y1 = room.bounds
    inner = (x0 + half["west"], y0 + half["south"], x1 - half["east"], y1 - half["north"])
    sides = {"south": Side("south", inner[0], inner[2], inner[1]),
             "north": Side("north", inner[0], inner[2], inner[3]),
             "west": Side("west", inner[1], inner[3], inner[0]),
             "east": Side("east", inner[1], inner[3], inner[2])}
    plan = RoomPlan(room, floor.level, cat.kind_of(room.name, room.kind), house.base_z(floor.level),
                    inner, sides)
    for w, side in mine:
        if side is None:
            continue
        s = sides[side]
        lo = min(w.start[0], w.end[0]) if side in ("south", "north") else min(w.start[1], w.end[1])
        inward = 1.0 if side in ("south", "west") else -1.0
        for op in floor.openings_for(w.id):
            u0, u1 = op.span(w.length)
            a, b = lo + u0 - DOOR_MARGIN, lo + u1 + DOOR_MARGIN
            reach = (float(op.width) + DOOR_MARGIN) if op.kind == "door" else WINDOW_DEPTH
            near, far = s.face, s.face + inward * reach
            if side in ("south", "north"):
                rect = (a, min(near, far), b, max(near, far))
            else:
                rect = (min(near, far), a, max(near, far), b)
            if op.kind == "door":
                plan.doors.append((rect, side, (a + b) / 2.0))
            else:
                plan.windows.append((rect, float(op.sill), side, (a + b) / 2.0))
    return plan


# ---------------------------------------------------------------------------
# placing
# ---------------------------------------------------------------------------


def _steps(a: float, b: float) -> List[float]:
    if b < a - EPS:
        return []
    n = int(math.floor((b - a) / STEP + 1e-9))
    out = [a + i * STEP for i in range(n + 1)]
    if b - out[-1] > 1e-6:
        out.append(b)
    return out


def against(plan: RoomPlan, type_: str, sides: Sequence[str], key: Callable[[Side, float], float],
            size=None, parent: str = "", margin: float = 0.0) -> Optional[Piece]:
    """The first place along ``sides`` (in that order; along each side by ``key``) where a piece
    with its back on the wall fits."""
    s = TYPES[type_]
    w, d, h = size or (s.width, s.depth, s.height)
    for name in sides:
        side = plan.sides[name]
        ts = _steps(side.a + w / 2 + margin, side.b - w / 2 - margin)
        for t in sorted(ts, key=lambda t: (round(key(side, t), 6), t)):
            x, y = side.centre(t, d)
            p = plan.piece(type_, x, y, ROTATION[name], (w, d, h), parent)
            if plan.problem(p) is None:
                return p
    return None


def free(plan: RoomPlan, type_: str, target: Tuple[float, float], rotations: Sequence[int],
         size=None, parent: str = "", key=None) -> Optional[Piece]:
    """A free-standing piece: the place nearest to ``target`` (or by ``key``) where it fits."""
    s = TYPES[type_]
    w, d, h = size or (s.width, s.depth, s.height)
    x0, y0, x1, y1 = plan.interior
    tx, ty = target
    best = None
    for rot in rotations:
        fw, fd = (w, d) if rot % 180 == 0 else (d, w)
        for x in _steps(x0 + fw / 2, x1 - fw / 2)[::2] or [(x0 + x1) / 2]:
            for y in _steps(y0 + fd / 2, y1 - fd / 2)[::2] or [(y0 + y1) / 2]:
                score = key(x, y) if key else math.hypot(x - tx, y - ty)
                if best is not None and (round(score, 6), rotations.index(rot)) >= best[0]:
                    continue
                p = plan.piece(type_, x, y, rot, (w, d, h), parent)
                if plan.problem(p) is None:
                    best = ((round(score, 6), rotations.index(rot)), p)
    return best[1] if best else None


def beside(plan: RoomPlan, type_: str, of: Piece, offsets: Sequence[float], forward: float = 0.0,
           rotation: Optional[int] = None, size=None) -> Optional[Piece]:
    """A piece next to ``of``: along its width by each offset (in order), ``forward`` metres in
    front of its centre; the same rotation unless given."""
    s = TYPES[type_]
    w, d, h = size or (s.width, s.depth, s.height)
    rot = of.rotation if rotation is None else rotation
    for off in offsets:
        dx, dy = turn(off, forward, of.rotation)
        p = plan.piece(type_, of.x + dx, of.y + dy, rot, (w, d, h), of.id)
        if plan.problem(p) is None:
            return p
    return None


def centred(target: Optional[float] = None):
    return lambda side, t: abs(t - (side.mid if target is None else target))


def corner(side: Side, t: float) -> float:
    return min(t - side.a, side.b - t)


def far_from_doors(plan: RoomPlan):
    def key(side: Side, t: float) -> float:
        x, y = side.centre(t, 0.5)
        if not plan.doors:
            return corner(side, t)
        return -min(math.hypot(x - (r[0] + r[2]) / 2, y - (r[1] + r[3]) / 2) for r, _, _ in plan.doors)
    return key


def by_doors(plan: RoomPlan, sides: Iterable[str] = SIDES, longest: bool = True) -> List[str]:
    """Sides without a door first, then the longer ones."""
    doors = set(plan.door_sides())
    return sorted(sides, key=lambda s: (s in doors, -plan.sides[s].length if longest else 0,
                                        SIDES.index(s)))


def run(plan: RoomPlan, side_name: str, total: float = 99.0, start: Optional[float] = None) -> float:
    """Counters along a side, in every free stretch (widths 0.4 to 2.4 m); return the length."""
    side = plan.sides[side_name]
    pos, laid = side.a if start is None else start, 0.0
    while pos <= side.b - 0.4 + EPS and laid < total - 0.4 + EPS:
        placed = None
        top = min(2.4, side.b - pos, total - laid)
        for wd in reversed(_steps(0.4, top)):
            x, y = side.centre(pos + wd / 2, 0.6)
            p = plan.piece("counter", x, y, ROTATION[side_name], (wd, 0.6, 0.9))
            if plan.problem(p) is None:
                placed = p
                break
        if placed is None:
            pos += STEP
            continue
        plan.add(placed)
        pos += placed.width
        laid += placed.width
    return laid


# ---------------------------------------------------------------------------
# the rules of each kind of room
# ---------------------------------------------------------------------------


def _want(plan: RoomPlan, piece: Optional[Piece], what: str) -> Optional[Piece]:
    if piece is None:
        plan.missing.append(what)
        return None
    return plan.add(piece)


def bedroom(plan: RoomPlan) -> None:
    doors = plan.door_sides()
    facing = OPPOSITE[doors[0]] if doors else None
    sides = sorted(SIDES, key=lambda s: (s in doors, s != facing, -plan.sides[s].length, SIDES.index(s)))
    bed = against(plan, "bed", sides, centred()) if min(plan.width, plan.depth) >= 2.6 else None
    bed = bed or against(plan, "bed_single", sides, centred()) or \
        against(plan, "bed_single", sides, corner)
    if _want(plan, bed, "bed"):
        for off in (-1, 1):
            plan.add(beside(plan, "nightstand", bed, [off * (bed.width / 2 + 0.25)],
                            forward=0.2 - bed.depth / 2))
    bed_side = next((s for s in SIDES if bed and ROTATION[s] == bed.rotation), None)
    others = by_doors(plan, [s for s in SIDES if s != bed_side]) + ([bed_side] if bed_side else [])
    plan.add(against(plan, "wardrobe", others, corner))
    if plan.area >= 11:
        windows = sorted({s for _, _, s, _ in plan.windows}, key=lambda s: -plan.window_width(s))
        desk = None
        for s in windows:
            centre = max((c for _, _, side, c in plan.windows if side == s), key=lambda c: c)
            desk = desk or against(plan, "desk", [s], centred(centre))
        plan.add(desk or against(plan, "desk", by_doors(plan), corner))


def kitchen(plan: RoomPlan) -> None:
    windows = sorted({s for _, _, s, _ in plan.windows},
                     key=lambda s: (-plan.window_width(s), SIDES.index(s)))
    sink = None
    for s in windows:
        for _, _, side, c in plan.windows:
            if side == s and sink is None:
                sink = against(plan, "sink", [s], centred(c))
    sink = sink or against(plan, "sink", by_doors(plan), centred())
    main = None
    if _want(plan, sink, "sink"):
        main = next(s for s in SIDES if ROTATION[s] == sink.rotation)
        t = plan.sides[main].along(sink.x, sink.y)
        plan.add(against(plan, "stove", [main], lambda side, u: abs(abs(u - t) - 1.1))) or \
            _want(plan, against(plan, "stove", by_doors(plan), corner), "stove")
    else:
        _want(plan, against(plan, "stove", by_doors(plan), centred()), "stove")
    main = main or by_doors(plan)[0]
    adjacent = [s for s in SIDES if s not in (main, OPPOSITE[main])]
    _want(plan, against(plan, "fridge", [main] + by_doors(plan, adjacent) + [OPPOSITE[main]], corner),
          "fridge")
    run(plan, main)
    if min(plan.width, plan.depth) >= 2.4 and plan.area >= 8:
        for s in by_doors(plan, adjacent):
            if run(plan, s, total=2.4) > 0:
                break
    if min(plan.width, plan.depth) >= 3.4 and plan.area >= 12:
        island = free(plan, "island", plan.centre, [ROTATION[main], (ROTATION[main] + 90) % 360])
        if plan.add(island):
            return
    if plan.area >= 8:
        plan.add(free(plan, "dining_table", plan.centre, [0, 90], size=(1.2, 1.9, 0.75)))


def dining(plan: RoomPlan) -> None:
    long_x = plan.width >= plan.depth
    length = 1.8 if max(plan.width, plan.depth) >= 3.6 else 1.2
    table = free(plan, "dining_table", plan.centre, [0, 90] if long_x else [90, 0], size=(length, 2.0, 0.75)) \
        or free(plan, "dining_table", plan.centre, [0, 90], size=(1.0, 1.9, 0.75))
    _want(plan, table, "dining_table")
    plan.add(against(plan, "sideboard", by_doors(plan), centred()))
    plan.add(free(plan, "plant", plan.centre, [0], key=lambda x, y: -math.hypot(x - plan.centre[0],
                                                                               y - plan.centre[1])))


def living(plan: RoomPlan) -> None:
    windows = sorted({s for _, _, s, _ in plan.windows}, key=lambda s: (-plan.window_width(s), SIDES.index(s)))
    view = windows[0] if windows else None
    doors = plan.door_sides()
    order = ([OPPOSITE[view]] if view else []) + sorted(
        [s for s in SIDES if s != (OPPOSITE[view] if view else None)],
        key=lambda s: (s in doors, s == view, -plan.sides[s].length, SIDES.index(s)))
    sofa = against(plan, "sofa", order, centred()) or against(plan, "sofa", order, corner) or \
        against(plan, "sofa", order, centred(), size=(1.5, 0.85, 0.8))
    if _want(plan, sofa, "sofa"):
        table = beside(plan, "coffee_table", sofa, [0.0], forward=sofa.depth / 2 + 0.45 + 0.275)
        if plan.add(table):
            for sign in (1, -1):
                arm = beside(plan, "armchair", table, [sign * (table.width / 2 + 0.3 + 0.425)],
                             rotation=(sofa.rotation + (90 if sign > 0 else 270)) % 360)
                if plan.add(arm):
                    break
        sofa_side = next(s for s in SIDES if ROTATION[s] == sofa.rotation)
        t = plan.sides[OPPOSITE[sofa_side]].along(sofa.x, sofa.y)
        plan.add(against(plan, "tv_unit", [OPPOSITE[sofa_side]], centred(t)))
    plan.add(against(plan, "bookshelf", by_doors(plan), corner))
    if plan.area >= 30:
        sx, sy = (sofa.x, sofa.y) if sofa else plan.centre
        plan.add(free(plan, "dining_table", plan.centre, [0, 90], size=(1.6, 2.0, 0.75),
                      key=lambda x, y: -math.hypot(x - sx, y - sy)))
        plan.add(against(plan, "sideboard", by_doors(plan), far_from_doors(plan)))
    plan.add(_plant(plan))


def _plant(plan: RoomPlan) -> Optional[Piece]:
    x0, y0, x1, y1 = plan.interior
    for cx, cy in ((x0 + 0.3, y0 + 0.3), (x1 - 0.3, y1 - 0.3), (x1 - 0.3, y0 + 0.3), (x0 + 0.3, y1 - 0.3)):
        p = plan.piece("plant", cx, cy, 0)
        if plan.problem(p) is None:
            return p
    return None


def bathroom(plan: RoomPlan) -> None:
    doors = plan.door_sides()
    facing = OPPOSITE[doors[0]] if doors else None
    sides = sorted(SIDES, key=lambda s: (s in doors, s != facing, -plan.sides[s].length, SIDES.index(s)))
    wet = None
    if min(plan.width, plan.depth) >= 1.65 and max(plan.width, plan.depth) >= 2.2:
        wet = against(plan, "bathtub", sides, corner)
    wet = wet or against(plan, "shower", sides, corner)
    _want(plan, wet, "shower")
    _want(plan, against(plan, "toilet", by_doors(plan), corner, margin=0.15), "toilet")
    _want(plan, against(plan, "washbasin", by_doors(plan), centred(), margin=0.05), "washbasin")


def hall(plan: RoomPlan) -> None:
    plan.add(against(plan, "coat_rack", by_doors(plan), corner))
    plan.add(against(plan, "bench", by_doors(plan), centred()) or
             against(plan, "bench", by_doors(plan), centred(), size=(0.8, 0.35, 0.45)))
    plan.add(_plant(plan))


def garage(plan: RoomPlan) -> None:
    rot = [0, 180] if plan.depth >= plan.width else [90, 270]
    _want(plan, free(plan, "car", plan.centre, rot), "car")
    plan.add(against(plan, "workbench", by_doors(plan), centred()))
    plan.add(against(plan, "shelf", by_doors(plan), corner))


def office(plan: RoomPlan) -> None:
    desk = None
    for _, _, side, c in sorted(plan.windows, key=lambda w: (-(w[0][2] - w[0][0] + w[0][3] - w[0][1]),
                                                             SIDES.index(w[2]))):
        desk = desk or against(plan, "desk", [side], centred(c))
    _want(plan, desk or against(plan, "desk", by_doors(plan), centred()), "desk")
    plan.add(against(plan, "bookshelf", by_doors(plan), corner))
    plan.add(against(plan, "armchair", by_doors(plan), corner))


def storage(plan: RoomPlan) -> None:
    for s in by_doors(plan):
        for _ in range(3):
            if len(plan.pieces) >= 6 or not plan.add(against(plan, "shelf", [s], corner)):
                break
    if not plan.pieces:
        _want(plan, against(plan, "shelf", by_doors(plan), corner, size=(0.6, 0.35, 1.8)), "shelf")


def porch(plan: RoomPlan) -> None:
    plan.add(against(plan, "bench", by_doors(plan), centred()))
    plan.add(_plant(plan))
    plan.add(_plant(plan))


_RULES: Dict[str, Callable[[RoomPlan], None]] = {
    "living": living, "kitchen": kitchen, "dining": dining, "bedroom": bedroom,
    "bathroom": bathroom, "hall": hall, "garage": garage, "office": office, "storage": storage,
    "porch": porch, "other": lambda plan: None,
}


def auto(plan: RoomPlan) -> RoomPlan:
    """The automatic layout of the plan's kind (the plan has no pieces yet)."""
    plan.auto = True
    if plan.width > 0.5 and plan.depth > 0.5:
        _RULES.get(plan.kind, lambda p: None)(plan)
    return plan


def explicit(plan: RoomPlan) -> RoomPlan:
    """The pieces of the room's own list, where they are."""
    plan.auto = False
    room = plan.room
    for f in room.furniture or []:
        w, d, h = f.size()
        plan.pieces.append(Piece(room.name, plan.level, f.id, f.type, _r(float(room.x) + float(f.x)),
                                 _r(float(room.y) + float(f.y)), int(f.rotation) % 360, w, d, h,
                                 plan.base, False, f.parent or ""))
    return plan


# ---------------------------------------------------------------------------
# the whole house
# ---------------------------------------------------------------------------


@dataclass
class Interior:
    plans: List[RoomPlan] = field(default_factory=list)

    def pieces(self) -> List[Piece]:
        return [p for plan in self.plans for p in plan.pieces]

    def plan(self, room: str, level: Optional[int] = None) -> Optional[RoomPlan]:
        for p in self.plans:
            if p.name == room and (level is None or p.level == level):
                return p
        return None

    def missing(self) -> List[Tuple[str, str]]:
        return [(plan.name, t) for plan in self.plans for t in plan.missing]

    def to_dict(self) -> Dict:
        return {"rooms": [p.to_dict() for p in self.plans],
                "pieces": sum(len(p.pieces) for p in self.plans),
                "missing": [{"room": r, "type": t} for r, t in self.missing()]}


def room_plan(house, floor, room, walls=None) -> RoomPlan:
    """The plan of one room with its pieces (automatic, or its own list)."""
    plan = plan_room(house, floor, room, walls)
    return explicit(plan) if room.furniture is not None else auto(plan)


def furnish(house) -> Interior:
    """Every piece of furniture of the house (none when it is not ``furnished``)."""
    out = Interior()
    if not getattr(house, "furnished", False):
        return out
    for floor in sorted(house.floors, key=lambda f: f.level):
        walls = floor.walls(base_z=house.base_z(floor.level))
        for room in floor.rooms:
            out.plans.append(room_plan(house, floor, room, walls))
    return out
