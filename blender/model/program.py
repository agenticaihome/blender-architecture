"""A house from its programme: "two bedrooms, a living room and a kitchen" (README section 27).

``lay_out`` places a list of room kinds inside the footprint of a one-floor house, as an
architect would sketch it first:

* a **day band** on the south (the front): garage, kitchen, dining room, porch, ... and the
  living room at its east end; the entrance is a door in the south wall of the living room;
* a **night band** on the north (the back): bedrooms, bathrooms, offices;
* the depth of each band and the width of each room follow the usual size of its kind
  (``AREA``), on a 10 cm grid, and the plan stays a rectangle (a simple gable roof);
* every room is reached through a door: the night rooms open to the living room when it is
  wide enough to touch all of them (the walls between the night rooms are placed so that each
  one shares at least ``DOOR_WALL`` metres with it), else a **hall** (``HALL`` m deep) runs
  between the bands and they open to it; the day rooms open to their neighbour towards the
  living room;
* the windows: one per room, the bedrooms first, then the living room, the office, the dining
  room, the kitchen, the bathroom (``WINDOW_ORDER``); ``windows=n`` places exactly n (more than
  one per room: the largest rooms get the next ones), on the largest free stretch of an
  exterior wall of the room.

``scale_room`` makes a room n % larger (or smaller) and ``move_to_side`` moves a room to one
side of the house within its row (README section 27, "Haz el salón un 20% más grande y mueve
la cocina al lado este"); both keep the plan a rectangle and every room reachable.

Pure Python, no bpy (blender/model/edits.py calls it).
"""

from __future__ import annotations

import math
from typing import Dict, List, Optional, Sequence, Tuple

from .house import EPS, Door, Floor, House, Room, Window

#: The kinds of room that go in the day band (south) and in the night band (north).
DAY = ("garage", "porch", "kitchen", "dining", "living", "storage", "other")
NIGHT = ("bedroom", "bathroom", "office")
KINDS = DAY + NIGHT
#: The usual area of each kind (m2): the share of its band (blender/model/rules.py MIN_SIZE
#: are the smallest; these are comfortable ones).
AREA: Dict[str, float] = {"living": 22.0, "kitchen": 12.0, "dining": 14.0, "bedroom": 12.0,
                          "bathroom": 5.0, "office": 9.0, "garage": 19.0, "porch": 8.0,
                          "storage": 4.0, "other": 12.0}
#: Room names: (English, Spanish).
NAMES: Dict[str, Tuple[str, str]] = {
    "living": ("living", "salon"), "kitchen": ("kitchen", "cocina"), "dining": ("dining", "comedor"),
    "bedroom": ("bedroom", "dormitorio"), "bathroom": ("bathroom", "bano"),
    "office": ("office", "despacho"), "garage": ("garage", "garaje"), "porch": ("porch", "porche"),
    "storage": ("storage", "trastero"), "other": ("room", "habitacion"), "hall": ("hall", "pasillo")}
#: Which rooms get a window first (when there are fewer windows than rooms).
WINDOW_ORDER = ("bedroom", "living", "office", "dining", "kitchen", "bathroom", "other", "porch",
                "storage", "garage", "hall")
#: The shortest wall a door is put in: 0.9 m door + 0.6 m of wall + 0.3 m each end
#: (blender/model/edits.py _gaps), and 10 cm to spare.
DOOR_WALL = 2.2
#: Depth of the hall between the bands, metres.
HALL = 1.2
#: The narrowest room the layout makes (a window needs 2.6 m: edits.MIN_ROOM).
NARROWEST = 2.6
GRID = 0.1
MAX_ROOMS = 10
#: scale_room: from half to twice the area.
FACTORS = (0.5, 2.0)


def _snap(v: float) -> float:
    return round(round(v / GRID) * GRID, 3)


def _splits(total: float, weights: Sequence[float]) -> List[float]:
    """The cut points (0 .. total) of a length shared out by weights, on the grid."""
    whole = float(sum(weights))
    out, acc = [0.0], 0.0
    for w in weights[:-1]:
        acc += w
        out.append(_snap(total * acc / whole))
    out.append(round(total, 3))
    return out


def _kind(room: Room) -> str:
    from ..interior import catalogue
    return catalogue.kind_of(room.name, room.kind)


def _names(kinds: Sequence[str], lang: int) -> List[str]:
    out, seen = [], {}
    for k in kinds:
        seen[k] = seen.get(k, 0) + 1
    count: Dict[str, int] = {}
    for k in kinds:
        base = NAMES[k][lang]
        if seen[k] == 1:
            out.append(base)
        else:
            count[k] = count.get(k, 0) + 1
            out.append("%s_%d" % (base, count[k]))
    return out


def check_kinds(kinds) -> List[str]:
    if not isinstance(kinds, (list, tuple)) or not kinds:
        raise ValueError("layout is a list of room kinds (%s)" % ", ".join(KINDS))
    kinds = [str(k) for k in kinds]
    bad = [k for k in kinds if k not in KINDS]
    if bad:
        raise ValueError("a room of the layout is %s, not %s" % (", ".join(KINDS), ", ".join(bad)))
    if len(kinds) > MAX_ROOMS:
        raise ValueError("at most %d rooms in a layout" % MAX_ROOMS)
    return kinds


# ---------------------------------------------------------------------------------------------
# the layout
# ---------------------------------------------------------------------------------------------


def _widths(total: float, weights: Sequence[float], least: float) -> List[float]:
    """Weights adjusted so that no share of ``total`` is under ``least`` (when they all fit)."""
    weights = [float(w) for w in weights]
    if least * len(weights) > total:
        return weights
    fixed: set = set()
    for _ in range(len(weights)):
        free = total - least * len(fixed)
        rest = sum(w for i, w in enumerate(weights) if i not in fixed)
        small = {i for i, w in enumerate(weights) if i not in fixed and free * w / rest < least}
        if not small:
            break
        fixed |= small
    free = total - least * len(fixed)
    rest = sum(w for i, w in enumerate(weights) if i not in fixed) or 1.0
    return [least if i in fixed else free * w / rest for i, w in enumerate(weights)]


def _row(names, kinds, x0, x1, y0, y1, cuts=None, least=0.0) -> List[Room]:
    cuts = cuts or _splits(x1 - x0, _widths(x1 - x0, [AREA[k] for k in kinds], least))
    return [Room(name=n, kind=k, x=round(x0 + a, 3), y=y0, width=round(b - a, 3), depth=round(y1 - y0, 3))
            for n, k, a, b in zip(names, kinds, cuts, cuts[1:])]


def _night_cuts(width: float, n: int, hub: Room, x0: float = 0.0,
                weights: Optional[Sequence[float]] = None) -> Optional[List[float]]:
    """Cuts (from x0) of a row of n rooms along ``width`` such that each one shares DOOR_WALL
    with the hub (as close to ``weights``, default even, as that allows); None when the hub is
    too narrow."""
    a, b = float(hub.x) - x0, float(hub.x) + float(hub.width) - x0
    weights = list(weights or [1.0] * n)
    cuts = [0.0]
    for i in range(1, n):
        lo = max(a + DOOR_WALL * i, cuts[-1] + NARROWEST)
        hi = b - DOOR_WALL * (n - i)
        if lo > hi + EPS:
            return None
        cuts.append(_snap(min(max(width * sum(weights[:i]) / sum(weights), lo), hi)))
    cuts.append(round(width, 3))
    for c0, c1 in zip(cuts, cuts[1:]):
        if c1 - c0 < NARROWEST - EPS or min(c1, b) - max(c0, a) < DOOR_WALL - EPS:
            return None
    return cuts


def _bands(kinds: Sequence[str]) -> Tuple[List[str], List[str]]:
    day = sorted((k for k in kinds if k in DAY), key=lambda k: (k == "living", DAY.index(k)))
    night = sorted((k for k in kinds if k in NIGHT), key=NIGHT.index)
    return day, night


def plan(width: float, depth: float, kinds: Sequence[str], lang: int = 0) -> List[Room]:
    """The rooms of a one-floor plan of ``width`` x ``depth`` with these kinds (see the module)."""
    kinds = check_kinds(kinds)
    width, depth = float(width), float(depth)
    day, night = _bands(kinds)
    if not day or not night:  # one band: a row along the longer side
        row = day or night
        names = _names(row, lang)
        if width >= depth:
            rooms = _row(names, row, 0.0, width, 0.0, depth)
        else:
            cuts = _splits(depth, [AREA[k] for k in row])
            rooms = [Room(name=n, kind=k, x=0.0, y=a, width=width, depth=round(b - a, 3))
                     for n, k, a, b in zip(names, row, cuts, cuts[1:])]
        _check_sizes(rooms, width, depth)
        return rooms
    if "living" not in day:  # the hub of the day band: its largest room, at the east end
        day.sort(key=lambda k: AREA[k])
    names = _names(day + night, lang)
    day_names, night_names = names[:len(day)], names[len(day):]
    a_day = sum(AREA[k] for k in day)
    a_night = sum(AREA[k] for k in night)
    y_mid = _snap(depth * a_day / (a_day + a_night))
    y_mid = min(max(y_mid, NARROWEST), depth - NARROWEST)
    rooms = _row(day_names, day, 0.0, width, 0.0, y_mid)
    hub = rooms[-1]
    cuts = _night_cuts(width, len(night), hub)
    if cuts is not None:
        rooms += _row(night_names, night, 0.0, width, y_mid, depth, cuts)
    else:  # a hall between the bands
        hall = NAMES["hall"][lang]
        y_day = _snap((depth - HALL) * a_day / (a_day + a_night))
        y_day = min(max(y_day, NARROWEST), depth - HALL - NARROWEST)
        rooms = _row(day_names, day, 0.0, width, 0.0, y_day)
        rooms.append(Room(name=hall, kind="hall", x=0.0, y=y_day, width=width, depth=HALL))
        rooms += _row(night_names, night, 0.0, width, round(y_day + HALL, 3), depth, least=DOOR_WALL)
    _check_sizes(rooms, width, depth)
    return rooms


def _check_sizes(rooms, width, depth):
    from . import rules
    for r in rooms:
        area, side = rules.MIN_SIZE.get(r.kind or "other", (None, None))
        short = min(float(r.width), float(r.depth))
        if short < (side or 1.5) - EPS or (area and float(r.width) * float(r.depth) < area - EPS):
            raise ValueError("%d rooms do not fit in %s x %s m (%s would be %s x %s m): make the house "
                             "larger or ask for fewer rooms" % (len(rooms), _g(width), _g(depth), r.name,
                                                                _g(r.width), _g(r.depth)))


def _g(v: float) -> str:
    return ("%.2f" % float(v)).rstrip("0").rstrip(".")


def lay_out(h: House, kinds, windows: Optional[int] = None, lang: int = 0) -> str:
    """Lay out the ground floor of a one-floor house again from a list of room kinds (the
    module docstring): rooms, the entrance, interior doors, windows. The furniture follows."""
    kinds = check_kinds(kinds)
    if len(h.floors) != 1:
        raise ValueError("a layout is for a one-floor house (this one has %d floors): use "
                         "bedrooms for more floors" % len(h.floors))
    f = h.floors[0]
    f.rooms = plan(h.width, h.depth, kinds, lang)
    f.doors, f.windows = [], []
    h.stairs = []
    hub = _hub(f)
    _entrance(h, f, hub)
    connect(h, f)
    placed = place_windows(h, f, windows)
    return "layout: %s; %d windows (%s)" % (", ".join("%s %sx%s" % (r.name, _g(r.width), _g(r.depth))
                                                       for r in f.rooms), len(f.windows),
                                            ", ".join(placed) or "none")


def _hub(f: Floor) -> Room:
    """The room everything opens to: the living room, else the largest room."""
    living = [r for r in f.rooms if _kind(r) == "living"]
    return max(living or f.rooms, key=lambda r: (float(r.width) * float(r.depth), r.name))


def _exterior_walls(f: Floor, room: Room, h: House):
    return [w for w in f.walls(base_z=h.base_z(f.level)) if w.exterior and room.name in w.rooms]


def _side_of(room: Room, wall) -> Optional[str]:
    (x0, y0), (x1, y1) = wall.start, wall.end
    if abs(y0 - y1) < EPS:
        return "south" if abs(y0 - float(room.y)) < 1e-3 else \
            "north" if abs(y0 - float(room.y) - float(room.depth)) < 1e-3 else None
    if abs(x0 - x1) < EPS:
        return "west" if abs(x0 - float(room.x)) < 1e-3 else \
            "east" if abs(x0 - float(room.x) - float(room.width)) < 1e-3 else None
    return None


def _entrance(h: House, f: Floor, hub: Room) -> None:
    from . import edits
    order = ("south", "east", "west", "north")
    walls = sorted(_exterior_walls(f, hub, h), key=lambda w: (order.index(_side_of(hub, w) or "north"),
                                                             -w.length))
    for w in walls:
        gaps = list(edits._gaps(f, w, 0.9))
        if gaps:
            centre, _ = max(gaps, key=lambda g: g[1])
            f.doors.append(Door(wall=w.id, position=round(centre / w.length, 4)))
            return
    raise ValueError("the %s has no exterior wall long enough for the entrance" % hub.name)


def connect(h: House, f: Floor) -> List[str]:
    """Doors until every room of the floor is reached from the entrance: each room that is not
    reached gets a door to a reached neighbour, the living room or the hall first, then the
    longest shared wall. Return the doors made ("salon-cocina")."""
    from ..interior.edits import _door_spots
    made = []
    for _ in range(len(f.rooms) + 1):
        walls = f.walls(base_z=h.base_z(f.level))
        inner = [w for w in walls if not w.exterior and len(w.rooms) == 2]
        linked: Dict[str, set] = {}
        for w in inner:
            if any(d.wall == w.id for d in f.doors):
                a, b = w.rooms
                linked.setdefault(a, set()).add(b)
                linked.setdefault(b, set()).add(a)
        start = {n for w in walls if w.exterior and any(d.wall == w.id for d in f.doors) for n in w.rooms}
        if not start:
            start = {_hub(f).name}
        reached, todo = set(start), list(start)
        while todo:
            for n in sorted(linked.get(todo.pop(), ())):
                if n not in reached:
                    reached.add(n)
                    todo.append(n)
        if len(reached) == len(f.rooms):
            break
        kinds = {r.name: _kind(r) for r in f.rooms}

        def rank(w):
            inside = w.rooms[0] if w.rooms[0] in reached else w.rooms[1]
            return (kinds[inside] not in ("living", "hall"), -w.length, w.id)
        options = sorted((w for w in inner if (w.rooms[0] in reached) != (w.rooms[1] in reached)), key=rank)
        door = next((d for w in options for d in _door_spots(h, f, w)), None)
        if door is None:
            break
        made.append("%s-%s" % door)
    return made


def place_windows(h: House, f: Floor, n: Optional[int] = None) -> List[str]:
    """Windows on the exterior walls: one per room in WINDOW_ORDER (n None: every room but the
    hall, storage and garage), then the largest rooms again. Return the rooms that got one."""
    from . import edits
    rooms = sorted(f.rooms, key=lambda r: (WINDOW_ORDER.index(_kind(r)) if _kind(r) in WINDOW_ORDER
                                           else len(WINDOW_ORDER), r.name))
    if n is None:
        n = sum(1 for r in rooms if _kind(r) not in ("hall", "storage", "garage"))
    n = int(n)
    if not 0 <= n <= 30:
        raise ValueError("windows is 0 to 30")
    got: List[str] = []
    rounds = [rooms] + [sorted(f.rooms, key=lambda r: (-float(r.width) * float(r.depth), r.name))] * 4
    for batch in rounds:
        for r in batch:
            if len(got) >= n:
                return got
            try:
                edits._add_opening(h, "window", None, None, room=r.name, level=f.level)
            except ValueError:
                continue
            got.append(r.name)
    if len(got) < n:
        raise ValueError("only %d windows fit on the exterior walls, not %d" % (len(got), n))
    return got


# ---------------------------------------------------------------------------------------------
# scale a room / move it to a side
# ---------------------------------------------------------------------------------------------


def _grow(f: Floor, room: Room, axis: str, sign: int, d: float):
    """Move the wall of ``room`` on (axis, sign) by d metres; the rooms beyond it move with it
    and the rooms that cross (or end on) its line stretch, so the plan stays as it was around
    it (a rectangle stays a rectangle). Return (pushed, stretched) rooms; changes ``f``."""
    pushed, stretched = [], []
    lo = "x" if axis == "x" else "y"
    size = "width" if axis == "x" else "depth"

    def a(r):
        return float(getattr(r, lo))

    def b(r):
        return float(getattr(r, lo)) + float(getattr(r, size))
    line = b(room) if sign > 0 else a(room)
    for r in f.rooms:
        if r is room:
            continue
        if sign > 0:
            if a(r) >= line - EPS:
                setattr(r, lo, a(r) + d)
                pushed.append(r)
            elif b(r) >= line - EPS:
                setattr(r, size, float(getattr(r, size)) + d)
                stretched.append(r)
        else:
            if b(r) <= line + EPS:
                setattr(r, lo, a(r) - d)
                pushed.append(r)
            elif a(r) <= line + EPS:
                setattr(r, lo, a(r) - d)
                setattr(r, size, float(getattr(r, size)) + d)
                stretched.append(r)
    if sign < 0:
        setattr(room, lo, a(room) - d)
    setattr(room, size, float(getattr(room, size)) + d)
    return pushed, stretched


def scale_room(h: House, name: str, factor: float, level: Optional[int] = None) -> Optional[str]:
    """The room's area times ``factor`` (1.2: 20 % larger), by moving ONE of its walls: the one
    that changes the other rooms least. The rooms beyond that wall move with it; the rooms
    across its line (in the other rows) stretch by as much, so the plan keeps its outline (a
    rectangular house stays rectangular and its roof simple). Ties: the shorter side of the
    room grows (it stays squarer), then north, east, west, south. Doors and windows stay on
    their walls; a room cut off gets a door again."""
    import copy

    from . import edits
    factor = float(factor)
    if not FACTORS[0] <= factor <= FACTORS[1]:
        raise ValueError("factor is %g to %g (1.2: 20 %% larger)" % FACTORS)
    f, room = edits.find_room(h, name, level)
    if room.is_polygon:
        raise ValueError("room %s has corners at any angle: resize it with resize_room" % name)
    if abs(factor - 1.0) < 1e-6:
        return None
    best = None
    order = {("y", 1): 0, ("x", 1): 1, ("x", -1): 2, ("y", -1): 3}
    short = "x" if float(room.width) <= float(room.depth) else "y"
    for axis, sign in sorted(order, key=lambda k: (k[0] != short, order[k])):
        side = float(room.width if axis == "x" else room.depth)
        d = _snap(side * factor) - side
        if abs(d) < EPS:
            continue
        trial = copy.deepcopy(f)
        troom = trial.room(name)
        pushed, stretched = _grow(trial, troom, axis, sign, d)
        if any(min(float(r.width), float(r.depth)) < edits.MIN_ROOM_SIDE - EPS for r in trial.rooms):
            continue
        if any(a.overlaps(b) for i, a in enumerate(trial.rooms) for b in trial.rooms[i + 1:]):
            continue
        cost = sum(abs(d) * float(r.depth if axis == "x" else r.width) for r in stretched)
        key = (round(cost, 6), axis != short, order[(axis, sign)])
        if best is None or key < best[0]:
            best = (key, axis, sign, d)
    if best is None:
        raise ValueError("room %s cannot be %d %% %s here" % (name, round(abs(factor - 1) * 100),
                                                               "larger" if factor > 1 else "smaller"))
    _, axis, sign, d = best
    before = float(room.width) * float(room.depth)
    out = {}

    def change():
        out["pushed"], out["stretched"] = _grow(f, room, axis, sign, d)
    removed = edits._with_openings(h, change)
    edits._fit_footprint(h)
    _shrink_footprint(h)
    removed += rebalance(h, f)
    made = connect(h, f)
    side = {("y", 1): "north", ("x", 1): "east", ("x", -1): "west", ("y", -1): "south"}[(axis, sign)]
    text = "room %s %s x %s m (%s m2, %+d %%; its %s wall moved %s m)" % (
        name, _g(room.width), _g(room.depth), _g(float(room.width) * float(room.depth)),
        round((float(room.width) * float(room.depth) / before - 1) * 100), side, _g(abs(d)))
    if out["pushed"]:
        text += "; moved %s" % ", ".join(r.name for r in out["pushed"])
    if out["stretched"]:
        text += "; %s %s to keep the plan" % ("stretched" if d > 0 else "shortened",
                                             ", ".join(r.name for r in out["stretched"]))
    if made:
        text += "; doors %s" % ", ".join(made)
    return edits._note(text, removed)


def _shrink_footprint(h: House) -> None:
    """The declared footprint is the box of the rooms again (after a room got smaller)."""
    x1 = max(float(r.x) + float(r.width) for f in h.floors for r in f.rooms)
    y1 = max(float(r.y) + float(r.depth) for f in h.floors for r in f.rooms)
    h.width, h.depth = round(x1, 3), round(y1, 3)


def _row_of(f: Floor, room: Room, axis: str) -> List[Room]:
    """The rooms in a row with ``room`` along ``axis``: the same span across it, side by side."""
    if axis == "x":
        same = [r for r in f.rooms if not r.is_polygon and abs(float(r.y) - float(room.y)) < 1e-3
                and abs(float(r.depth) - float(room.depth)) < 1e-3]
        key, size = "x", "width"
    else:
        same = [r for r in f.rooms if not r.is_polygon and abs(float(r.x) - float(room.x)) < 1e-3
                and abs(float(r.width) - float(room.width)) < 1e-3]
        key, size = "y", "depth"
    same.sort(key=lambda r: float(getattr(r, key)))
    i = same.index(room)
    lo = hi = i
    while lo > 0 and abs(float(getattr(same[lo - 1], key)) + float(getattr(same[lo - 1], size))
                         - float(getattr(same[lo], key))) < 1e-3:
        lo -= 1
    while hi < len(same) - 1 and abs(float(getattr(same[hi], key)) + float(getattr(same[hi], size))
                                     - float(getattr(same[hi + 1], key))) < 1e-3:
        hi += 1
    return same[lo:hi + 1]


def rebalance(h: House, f: Floor) -> List[str]:
    """When the living room (the hub) no longer touches each room of the row beside it by
    DOOR_WALL (it moved, or grew), move the walls between the rooms of that row so it does
    again (keeping their order and, as far as it can, their proportions; a wall moves only
    within the row). Those rooms would else open to the kitchen. Return the openings removed."""
    from . import edits
    hub = _hub(f)
    if hub.is_polygon:
        return []
    removed: List[str] = []
    for line in (float(hub.y) + float(hub.depth), float(hub.y)):
        north = line > float(hub.y) + EPS
        row = [r for r in f.rooms if r is not hub and not r.is_polygon and
               abs((float(r.y) if north else float(r.y) + float(r.depth)) - line) < 1e-3]
        if len(row) < 2 or len({(round(float(r.y), 3), round(float(r.depth), 3)) for r in row}) > 1:
            continue
        row.sort(key=lambda r: float(r.x))
        if any(abs(float(p.x) + float(p.width) - float(q.x)) > 1e-3 for p, q in zip(row, row[1:])):
            continue
        a, b = float(hub.x), float(hub.x) + float(hub.width)
        if all(min(b, float(r.x) + float(r.width)) - max(a, float(r.x)) >= DOOR_WALL - EPS for r in row):
            continue
        x0 = float(row[0].x)
        total = float(row[-1].x) + float(row[-1].width) - x0
        cuts = _night_cuts(total, len(row), hub, x0, [float(r.width) for r in row])
        if cuts is None:
            continue
        names = {r.name for r in row}
        walls = {w.id: w for w in f.walls(base_z=h.base_z(f.level))}
        f.doors = [d for d in f.doors if not (d.wall in walls and not walls[d.wall].exterior
                                              and set(walls[d.wall].rooms) & names)]

        def change(row=row, cuts=cuts, x0=x0):
            for r, c0, c1 in zip(row, cuts, cuts[1:]):
                r.x, r.width = round(x0 + c0, 3), round(c1 - c0, 3)
        removed += edits._with_openings(h, change)
    return removed


MIRROR = {"north": "south", "south": "north", "east": "west", "west": "east"}


def move_to_side(h: House, name: str, side: str, level: Optional[int] = None) -> Optional[str]:
    """Move a room to the ``side`` (east, west, north, south) end of its row: the rooms between
    slide over to make room, so the plan keeps its outline. Its windows and its door to the
    outside go with it (on the same side of the room, or the opposite one when that side is now
    inside); the interior doors of the rooms that moved are made again."""
    from . import edits
    if side not in MIRROR:
        raise ValueError("side is north, south, east or west, not %s" % side)
    f, room = edits.find_room(h, name, level)
    if room.is_polygon:
        raise ValueError("room %s has corners at any angle: move it with x / y" % name)
    axis = "x" if side in ("east", "west") else "y"
    row = _row_of(f, room, axis)
    if len(row) < 2:
        raise ValueError("room %s has no row of rooms to move along (to the %s): move it with x / y "
                         "or dx / dy" % (name, side))
    key, size = ("x", "width") if axis == "x" else ("y", "depth")
    end = row[-1] if side in ("east", "north") else row[0]
    if end is room:
        return None
    others = [r for r in row if r is not room]
    order = others + [room] if side in ("east", "north") else [room] + others
    start = float(getattr(row[0], key))
    places, at = {}, start
    for r in order:
        places[r.name] = at
        at += float(getattr(r, size))
    moved = [r for r in row if abs(places[r.name] - float(getattr(r, key))) > EPS]
    # what goes with the rooms: their exterior openings, as (room, side, fraction along it)
    walls = {w.id: w for w in f.walls(base_z=h.base_z(f.level))}
    names = {r.name for r in moved}
    carried, interior = [], []
    for kind, items in (("door", f.doors), ("window", f.windows)):
        for op in list(items):
            w = walls.get(op.wall)
            if w is None or not set(w.rooms) & names:
                continue
            items.remove(op)
            if not w.exterior:
                interior.append(op)
                continue
            r = next(r for r in moved if r.name in w.rooms)
            s = _side_of(r, w)
            (x0, y0), (x1, y1) = w.start, w.end
            t = float(op.position)
            px, py = x0 + (x1 - x0) * t, y0 + (y1 - y0) * t
            frac = (px - float(r.x)) / float(r.width) if s in ("south", "north") else (py - float(r.y)) / float(r.depth)
            carried.append((kind, op, r, s, frac))
    for r in moved:
        setattr(r, key, round(places[r.name], 3))
    dropped = []
    for kind, op, r, s, frac in carried:
        if not _put(h, f, kind, op, r, [s, MIRROR[s]], frac):
            dropped.append("%s of %s" % (kind, r.name))
    dropped += rebalance(h, f)
    made = connect(h, f)
    text = "room %s to the %s (moved %s)" % (name, side, ", ".join(r.name for r in moved if r is not room) or "-")
    if made:
        text += "; doors %s" % ", ".join(made)
    return edits._note(text, dropped)


def _put(h: House, f: Floor, kind: str, op, room: Room, sides: Sequence[str], frac: float) -> bool:
    """Put an opening back on an exterior wall of ``room``: on the first of ``sides`` that is
    outside, at ``frac`` along it (slid into the wall if needed), else the largest free stretch."""
    from . import edits
    walls = _exterior_walls(f, room, h)
    for s in sides:
        on = [w for w in walls if _side_of(room, w) == s]
        if not on:
            continue
        if s in ("south", "north"):
            p = float(room.x) + frac * float(room.width)
        else:
            p = float(room.y) + frac * float(room.depth)
        for w in sorted(on, key=lambda w: abs(_mid(w, s) - p)):
            lo, hi = (w.start[0], w.end[0]) if s in ("south", "north") else (w.start[1], w.end[1])
            half = float(op.width) / 2.0 + 0.3
            if hi - lo < 2 * half:
                continue
            u = min(max(p, lo + half), hi - half)
            op.wall, op.position = w.id, round((u - lo) / (hi - lo), 4)
            spans = [o.span(w.length) for o in f.openings_for(w.id)]
            a, b = op.span(w.length)
            if any(min(b, y) > max(a, x) - 0.2 for x, y in spans):
                continue
            (f.doors if kind == "door" else f.windows).append(op)
            return True
    for w in sorted(walls, key=lambda w: -w.length):
        gaps = list(edits._gaps(f, w, float(op.width)))
        if gaps:
            centre, _ = max(gaps, key=lambda g: g[1])
            op.wall, op.position = w.id, round(centre / w.length, 4)
            (f.doors if kind == "door" else f.windows).append(op)
            return True
    return False


def _mid(w, s) -> float:
    return (w.start[0] + w.end[0]) / 2 if s in ("south", "north") else (w.start[1] + w.end[1]) / 2
