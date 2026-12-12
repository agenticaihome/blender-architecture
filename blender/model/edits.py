"""Operations on the house model (README section 18), in pure Python (no bpy).

The tools of the MCP server (rooms, walls, openings, roof, environment) and the
sentences of the chat both call these functions, so there is one copy of every
change. Each one changes a :class:`House` in place and returns a short text of
what it did (``None`` when nothing changed), or raises ``ValueError`` with the
reason. They do not validate the whole house: the caller runs them on a copy
and keeps it only if ``House.validate()`` passes (``Architect.apply``).

Walls are derived from the rooms (``Floor.walls``), so the wall operations are
room operations: ``create_wall`` splits a room in two, ``delete_wall`` joins
the two rooms of an interior wall, ``modify_wall`` moves the wall (the rooms on
both sides follow) or changes the thickness / height of its floor.

Doors and windows stay where they were: an opening keeps its wall while the
wall id exists (its position is relative to the wall); when a change renames
the wall (a new neighbour splits it) the opening finds the wall that is now
under it, and when its wall is gone (or a window ends up inside the house) it
is removed and the text says so.
"""

from __future__ import annotations

import math
import re
from typing import Dict, List, Optional, Tuple

from .house import EPS, Door, Floor, House, Roof, Room, Terrain, Window

#: Limits of the edits (the chat uses the same ones).
MAX_SIDE = 40.0
MIN_ROOM_SIDE = 1.5
MAX_TREES = 60
NAME = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,39}")


def g(value: float) -> str:
    return ("%.2f" % float(value)).rstrip("0").rstrip(".")


# ---------------------------------------------------------------------------
# lookups
# ---------------------------------------------------------------------------


def floor_at(h: House, level: int) -> Floor:
    try:
        return h.floor(int(level))
    except KeyError:
        levels = ", ".join(str(f.level) for f in sorted(h.floors, key=lambda f: f.level))
        raise ValueError("there is no floor %s (floors: %s)" % (level, levels)) from None


def find_room(h: House, name: str, level: Optional[int] = None) -> Tuple[Floor, Room]:
    floors = [floor_at(h, level)] if level is not None else sorted(h.floors, key=lambda f: f.level)
    found = [(f, r) for f in floors for r in f.rooms if r.name == name]
    if not found:
        names = ", ".join("%s (floor %d)" % (r.name, f.level) for f in floors for r in f.rooms)
        raise ValueError("there is no room %r; the rooms are %s" % (name, names))
    if len(found) > 1:
        raise ValueError("room %r is on floors %s: say which level"
                         % (name, ", ".join(str(f.level) for f, _ in found)))
    return found[0]


def find_wall(h: House, wall_id: str):
    """(floor, Wall) of a wall id such as ``L0_living:south`` (see ``walls``)."""
    for f in h.floors:
        wall = f.wall_map(base_z=h.base_z(f.level)).get(wall_id)
        if wall is not None:
            return f, wall
    raise ValueError("there is no wall %r; the walls are listed by get_house (walls)" % wall_id)


def walls(h: House) -> List[Dict]:
    """Every wall with what is on it: what a client needs to name a wall."""
    out = []
    for f in sorted(h.floors, key=lambda f: f.level):
        for wall in f.walls(base_z=h.base_z(f.level)):
            out.append({
                "id": wall.id, "level": f.level, "exterior": wall.exterior,
                "rooms": list(wall.rooms), "length": round(wall.length, 3),
                "start": [round(wall.start[0], 3), round(wall.start[1], 3)],
                "end": [round(wall.end[0], 3), round(wall.end[1], 3)],
                "windows": sum(1 for w in f.windows if w.wall == wall.id),
                "doors": sum(1 for d in f.doors if d.wall == wall.id),
            })
    return out


# ---------------------------------------------------------------------------
# keeping the doors and windows in place
# ---------------------------------------------------------------------------


def _line(wall) -> Tuple[str, float, float, float]:
    """(orientation, fixed coordinate, lo, hi) of a derived wall."""
    (x0, y0), (x1, y1) = wall.start, wall.end
    if abs(y1 - y0) < EPS:
        return "H", y0, min(x0, x1), max(x0, x1)
    return "V", x0, min(y0, y1), max(y0, y1)


def _anchors(h: House) -> Dict[int, Tuple[str, Tuple[str, float, float]]]:
    """Where every opening is now: id(opening) -> (wall id, (orientation, fixed, u))."""
    out = {}
    for f in h.floors:
        walls_by_id = f.wall_map()
        for op in f.openings:
            wall = walls_by_id.get(op.wall)
            if wall is None:
                continue
            orient, fixed, lo, hi = _line(wall)
            out[id(op)] = (op.wall, (orient, fixed, lo + float(op.position) * (hi - lo)))
    return out


def _reattach(h: House, anchors) -> List[str]:
    """Put every opening back on a wall after the rooms changed; return what was removed.

    An opening stays at the same place of the world if a wall still runs there (a room
    that grows or is split keeps its windows where they were); otherwise, if its wall
    still exists (the wall itself moved), at the same relative position on it."""
    removed = []
    for f in h.floors:
        current = f.walls()
        by_id = {w.id: w for w in current}
        for kind, items in (("door", f.doors), ("window", f.windows)):
            kept = []
            for op in items:
                old_id, place = anchors.get(id(op), (op.wall, None))
                wall = None
                if place is not None:
                    orient, fixed, u = place
                    for candidate in current:
                        c_orient, c_fixed, lo, hi = _line(candidate)
                        if c_orient == orient and abs(c_fixed - fixed) < 1e-4 \
                                and lo - EPS <= u <= hi + EPS:
                            wall = candidate
                            op.wall = candidate.id
                            op.position = min(1.0, max(0.0, (u - lo) / (hi - lo)))
                            break
                if wall is None:
                    wall = by_id.get(op.wall)
                if wall is None or (kind == "window" and not wall.exterior):
                    removed.append("%s on %s" % (kind, old_id))
                    continue
                # a shorter wall: slide the opening back inside it, or drop it
                length, half = wall.length, float(op.width) / 2.0 + 0.05
                if 2 * half > length:
                    removed.append("%s on %s" % (kind, old_id))
                    continue
                op.position = min(1.0 - half / length, max(half / length, float(op.position)))
                kept.append(op)
            items[:] = kept
    return removed


def _with_openings(h: House, change) -> List[str]:
    """Run ``change()`` (which moves rooms) and keep the openings on their walls."""
    anchors = _anchors(h)
    change()
    return _reattach(h, anchors)


def _note(text: str, removed: List[str]) -> str:
    if removed:
        text += " (removed: %s)" % ", ".join(removed)
    return text


def _fit_footprint(h: House) -> None:
    """Rooms start at (0, 0); the declared footprint grows to hold them all."""
    for f in h.floors:
        for r in f.rooms:
            if float(r.x) < -EPS or float(r.y) < -EPS:
                raise ValueError("room %r would start at (%s, %s): the house starts at (0, 0), "
                                 "so x and y are 0 or more" % (r.name, g(r.x), g(r.y)))
    x1 = max(float(r.x) + float(r.width) for f in h.floors for r in f.rooms)
    y1 = max(float(r.y) + float(r.depth) for f in h.floors for r in f.rooms)
    if x1 > MAX_SIDE + EPS or y1 > MAX_SIDE + EPS:
        raise ValueError("the house would be %s x %s m; a side is at most %g m"
                         % (g(max(x1, h.width)), g(max(y1, h.depth)), MAX_SIDE))
    h.width, h.depth = max(float(h.width), x1), max(float(h.depth), y1)


def _side(value, label: str) -> float:
    value = float(value)
    if not MIN_ROOM_SIDE <= value <= MAX_SIDE:
        raise ValueError("%s must be %g to %g m, not %s" % (label, MIN_ROOM_SIDE, MAX_SIDE, g(value)))
    return value


def _clear_of(f: Floor, room: Room) -> None:
    for other in f.rooms:
        if other is not room and room.overlaps(other):
            raise ValueError("room %r would overlap room %r on floor %d"
                             % (room.name, other.name, f.level))


# ---------------------------------------------------------------------------
# rooms
# ---------------------------------------------------------------------------


def create_room(h: House, name: Optional[str] = None, level: int = 0, x: Optional[float] = None,
                y: Optional[float] = None, width: float = 4.0, depth: float = 3.0) -> str:
    """A new rectangular room; without x/y it is built on to the east side of the floor."""
    f = floor_at(h, level)
    if name is None:
        n = len(f.rooms) + 1
        while any(r.name == "room_%d" % n for r in f.rooms):
            n += 1
        name = "room_%d" % n
    if not NAME.fullmatch(str(name)):
        raise ValueError("a room name is a letter, then up to 39 letters, digits, _ or -")
    if any(r.name == name for r in f.rooms):
        raise ValueError("floor %d already has a room %r" % (f.level, name))
    width, depth = _side(width, "the width of a room"), _side(depth, "the depth of a room")
    if x is None and y is None:
        x0, y0, x1, y1 = f.bounds()
        x, y = x1, y0  # built on to the east, flush with the south wall
    room = Room(name=name, x=float(x or 0.0), y=float(y or 0.0), width=width, depth=depth)
    _clear_of(f, room)
    removed = _with_openings(h, lambda: f.rooms.append(room))
    _fit_footprint(h)
    return _note("room %s %s x %s m at (%s, %s) on floor %d"
                 % (name, g(width), g(depth), g(room.x), g(room.y), f.level), removed)


def delete_room(h: House, name: str, level: Optional[int] = None) -> str:
    f, room = find_room(h, name, level)
    if len(f.rooms) == 1:
        raise ValueError("room %r is the only room of floor %d" % (name, f.level))
    removed = _with_openings(h, lambda: f.rooms.remove(room))
    return _note("deleted room %s" % name, removed)


def resize_room(h: House, name: str, width: Optional[float] = None, depth: Optional[float] = None,
                level: Optional[int] = None) -> Optional[str]:
    """New width / depth; the south-west corner (x, y) stays."""
    f, room = find_room(h, name, level)
    width = float(room.width) if width is None else _side(width, "the width of a room")
    depth = float(room.depth) if depth is None else _side(depth, "the depth of a room")
    if abs(width - float(room.width)) < EPS and abs(depth - float(room.depth)) < EPS:
        return None

    def change():
        room.width, room.depth = width, depth

    removed = _with_openings(h, change)
    _clear_of(f, room)
    _fit_footprint(h)
    return _note("room %s %s x %s m" % (name, g(width), g(depth)), removed)


def move_room(h: House, name: str, x: Optional[float] = None, y: Optional[float] = None,
              dx: float = 0.0, dy: float = 0.0, level: Optional[int] = None) -> Optional[str]:
    """To (x, y), or by (dx, dy) metres."""
    f, room = find_room(h, name, level)
    nx = (float(room.x) if x is None else float(x)) + float(dx or 0.0)
    ny = (float(room.y) if y is None else float(y)) + float(dy or 0.0)
    if abs(nx - float(room.x)) < EPS and abs(ny - float(room.y)) < EPS:
        return None

    def change():
        room.x, room.y = nx, ny

    removed = _with_openings(h, change)
    _clear_of(f, room)
    _fit_footprint(h)
    return _note("room %s at (%s, %s)" % (name, g(nx), g(ny)), removed)


# ---------------------------------------------------------------------------
# walls
# ---------------------------------------------------------------------------


def create_wall(h: House, room: str, x: Optional[float] = None, y: Optional[float] = None,
                name: Optional[str] = None, level: Optional[int] = None) -> str:
    """A wall across ``room``: at ``x`` (runs north-south) or ``y`` (runs east-west).

    The room is split in two; the new part (east or north of the wall) is ``name``.
    """
    if (x is None) == (y is None):
        raise ValueError("give x (a wall from south to north) or y (from west to east)")
    f, r = find_room(h, room, level)
    x0, y0, x1, y1 = r.bounds
    name = name or "%s_2" % r.name
    if not NAME.fullmatch(str(name)):
        raise ValueError("a room name is a letter, then up to 39 letters, digits, _ or -")
    if any(o.name == name for o in f.rooms):
        raise ValueError("floor %d already has a room %r" % (f.level, name))
    at, lo, hi = (float(x), x0, x1) if x is not None else (float(y), y0, y1)
    if not lo + MIN_ROOM_SIDE - EPS <= at <= hi - MIN_ROOM_SIDE + EPS:
        raise ValueError("the wall must leave %g m on each side: %s is %s between %s and %s"
                         % (MIN_ROOM_SIDE, "x" if x is not None else "y", g(at),
                            g(lo + MIN_ROOM_SIDE), g(hi - MIN_ROOM_SIDE)))

    def change():
        if x is not None:
            new = Room(name=name, x=at, y=y0, width=x1 - at, depth=y1 - y0)
            r.width = at - x0
        else:
            new = Room(name=name, x=x0, y=at, width=x1 - x0, depth=y1 - at)
            r.depth = at - y0
        f.rooms.append(new)

    removed = _with_openings(h, change)
    return _note("wall across %s at %s = %s (new room %s)"
                 % (room, "x" if x is not None else "y", g(at), name), removed)


def delete_wall(h: House, wall: str) -> str:
    """Take an interior wall away: its two rooms become one (they must make a rectangle)."""
    f, w = find_wall(h, wall)
    if w.exterior:
        raise ValueError("%s is an exterior wall: move it with modify_wall, or delete its room"
                         % wall)
    a, b = (f.room(name) for name in w.rooms)
    ax0, ay0, ax1, ay1 = a.bounds
    bx0, by0, bx1, by1 = b.bounds
    same_x = abs(ax0 - bx0) < EPS and abs(ax1 - bx1) < EPS
    same_y = abs(ay0 - by0) < EPS and abs(ay1 - by1) < EPS
    if not (same_x or same_y):
        raise ValueError("rooms %s and %s do not make a rectangle together, so the wall "
                         "between them cannot go" % (a.name, b.name))

    def change():
        a.x, a.y = min(ax0, bx0), min(ay0, by0)
        a.width, a.depth = max(ax1, bx1) - a.x, max(ay1, by1) - a.y
        f.rooms.remove(b)
        # the openings of the wall that goes have nowhere to stay
        f.doors[:] = [d for d in f.doors if d.wall != wall]
        f.windows[:] = [o for o in f.windows if o.wall != wall]

    gone = [("door on %s" % wall) for d in f.doors if d.wall == wall]
    removed = gone + _with_openings(h, change)
    return _note("deleted wall %s (rooms %s and %s are now %s)" % (wall, a.name, b.name, a.name),
                 removed)


def modify_wall(h: House, wall: str, offset: Optional[float] = None,
                thickness: Optional[float] = None, height: Optional[float] = None) -> Optional[str]:
    """Move a wall ``offset`` metres (+ = east for a wall from south to north, north for one
    from west to east): the rooms on both sides follow, and so does the rest of the straight
    wall it is part of. ``thickness`` and ``height`` are the ones of its whole floor (the
    model has one of each per floor)."""
    f, w = find_wall(h, wall)
    done = []
    if offset:
        orient, fixed, lo, hi = _line(w)
        offset = float(offset)
        # every room edge on the straight line of the wall that touches it (and so on):
        # the rooms stay rectangles and no gap opens between them
        on_line = []
        for r in f.rooms:
            x0, y0, x1, y1 = r.bounds
            a, b = (x0, x1) if orient == "H" else (y0, y1)
            low_side, high_side = (y0, y1) if orient == "H" else (x0, x1)
            if abs(low_side - fixed) < EPS:
                on_line.append((r, "low", a, b))
            elif abs(high_side - fixed) < EPS:
                on_line.append((r, "high", a, b))
        moved, grown = [], True
        while grown:
            grown = False
            for item in on_line:
                r, side, a, b = item
                if item not in moved and min(b, hi) - max(a, lo) >= -EPS:
                    moved.append(item)
                    lo, hi, grown = min(lo, a), max(hi, b), True
        moved = [(r, side) for r, side, _, _ in moved]

        def change():
            for r, side in moved:
                if orient == "H":
                    if side == "low":
                        r.y, r.depth = float(r.y) + offset, float(r.depth) - offset
                    else:
                        r.depth = float(r.depth) + offset
                else:
                    if side == "low":
                        r.x, r.width = float(r.x) + offset, float(r.width) - offset
                    else:
                        r.width = float(r.width) + offset
            for r, _ in moved:
                if min(float(r.width), float(r.depth)) < MIN_ROOM_SIDE - EPS:
                    raise ValueError("room %s would be %s x %s m (at least %g m a side)"
                                     % (r.name, g(r.width), g(r.depth), MIN_ROOM_SIDE))

        removed = _with_openings(h, change)
        for r, _ in moved:
            _clear_of(f, r)
        _fit_footprint(h)
        done.append(_note("moved wall %s %s m" % (wall, g(offset)), removed))
    if thickness is not None:
        thickness = float(thickness)
        if not 0.1 <= thickness <= 0.6:
            raise ValueError("a wall is 0.1 to 0.6 m thick")
        if abs(thickness - float(f.wall_thickness)) > EPS:
            f.wall_thickness = thickness
            done.append("walls of floor %d %s m thick" % (f.level, g(thickness)))
    if height is not None:
        height = float(height)
        if not 2.4 <= height <= 4.5:
            raise ValueError("a floor is 2.4 to 4.5 m high")
        if abs(height - float(f.height)) > EPS:
            f.height = height
            done.append("floor %d %s m high" % (f.level, g(height)))
    return "; ".join(done) or None


# ---------------------------------------------------------------------------
# doors and windows
# ---------------------------------------------------------------------------


def _gaps(f: Floor, wall, width: float):
    """Free stretches of a wall (centre in metres, length) where ``width`` fits."""
    spans = sorted(op.span(wall.length) for op in f.openings_for(wall.id))
    edges = [0.3] + [x for s in spans for x in s] + [wall.length - 0.3]
    for lo, hi in zip(edges[0::2], edges[1::2]):
        if hi - lo >= width + 0.6:
            yield (lo + hi) / 2.0, hi - lo


def _add_opening(h: House, kind: str, wall: Optional[str], position: Optional[float],
                 **size) -> str:
    cls = Door if kind == "door" else Window
    probe = cls(wall="probe", **{k: float(v) for k, v in size.items() if v is not None})
    if wall is not None:
        f, w = find_wall(h, wall)
        candidates = [(f, w)]
    elif position is not None:
        raise ValueError("a position is along a wall: give the wall too")
    else:
        floors = sorted(h.floors, key=lambda f: f.level)
        if kind == "door":
            floors = floors[:1]  # a door to the outside is on the ground floor
        candidates = [(f, w) for f in floors for w in f.walls(base_z=h.base_z(f.level))
                      if w.exterior]
    best = None
    for f, w in candidates:
        if position is not None:
            best = (0.0, f, w, float(position))
            break
        for centre, gap in _gaps(f, w, float(probe.width)):
            if best is None or gap > best[0]:
                best = (gap, f, w, centre / w.length)
    if best is None:
        raise ValueError("no %s has room for one more %s"
                         % ("wall" if wall is None else "free part of " + wall, kind))
    _, f, w, at = best
    if not 0.0 <= at <= 1.0:
        raise ValueError("position is 0 (start of the wall) to 1 (end), not %s" % g(at))
    probe.wall, probe.position = w.id, round(at, 4)
    (f.doors if kind == "door" else f.windows).append(probe)
    return "a %s on %s" % (kind, w.id)


def add_window(h: House, wall: Optional[str] = None, position: Optional[float] = None,
               width: Optional[float] = None, height: Optional[float] = None,
               sill: Optional[float] = None) -> str:
    """A window; without a wall, in the largest free part of an exterior wall; without a
    position, in the largest free part of the wall."""
    return _add_opening(h, "window", wall, position, width=width, height=height, sill=sill)


def add_door(h: House, wall: Optional[str] = None, position: Optional[float] = None,
             width: Optional[float] = None, height: Optional[float] = None) -> str:
    """A door; without a wall, on the largest free part of an exterior wall of the ground floor."""
    return _add_opening(h, "door", wall, position, width=width, height=height)


def _remove_opening(h: House, kind: str, wall: Optional[str], position: Optional[float]):
    pools = [(f, f.doors if kind == "door" else f.windows)
             for f in sorted(h.floors, key=lambda f: -f.level)]
    if wall is None:
        for f, items in pools:
            if items:
                items.pop()
                return "one %s less" % kind
        return None
    find_wall(h, wall)
    on = [(items, op) for _, items in pools for op in items if op.wall == wall]
    if not on:
        raise ValueError("wall %s has no %s" % (wall, kind))
    target = 0.5 if position is None else float(position)
    items, op = min(on, key=lambda item: abs(float(item[1].position) - target))
    items.remove(op)
    return "removed the %s at %s of %s" % (kind, g(op.position), wall)


def remove_window(h: House, wall: Optional[str] = None, position: Optional[float] = None):
    """The window of ``wall`` nearest to ``position``; without a wall, the last window."""
    return _remove_opening(h, "window", wall, position)


def remove_door(h: House, wall: Optional[str] = None, position: Optional[float] = None):
    """The door of ``wall`` nearest to ``position``; without a wall, the last door."""
    return _remove_opening(h, "door", wall, position)


# ---------------------------------------------------------------------------
# roof
# ---------------------------------------------------------------------------


def _roof_values(pitch=None, overhang=None, thickness=None, ridge_axis=None) -> Dict:
    values = {}
    if pitch is not None:
        if not 10 <= float(pitch) <= 60:
            raise ValueError("the roof pitch is 10 to 60 degrees")
        values["pitch"] = float(pitch)
    if overhang is not None:
        if not 0 <= float(overhang) <= 2:
            raise ValueError("the overhang is 0 to 2 m")
        values["overhang"] = float(overhang)
    if thickness is not None:
        if not 0.05 <= float(thickness) <= 0.5:
            raise ValueError("the roof is 0.05 to 0.5 m thick")
        values["thickness"] = float(thickness)
    if ridge_axis is not None:
        if ridge_axis not in ("auto", "x", "y"):
            raise ValueError("ridge_axis is auto, x or y")
        values["ridge_axis"] = ridge_axis
    return values


def _roof_text(roof: Roof) -> str:
    return "%s roof, pitch %s, overhang %s m, ridge %s" % (
        roof.type, g(roof.pitch), g(roof.overhang), roof.ridge_axis)


def create_roof(h: House, type: str = "gable", pitch: float = 35.0, overhang: float = 0.5,
                thickness: float = 0.15, ridge_axis: str = "auto") -> str:
    """A new roof over the whole house (only gable roofs exist yet: README section 12)."""
    if type not in Roof.SUPPORTED:
        raise ValueError("only %s roofs exist yet, not %s" % (", ".join(Roof.SUPPORTED), type))
    values = _roof_values(pitch, overhang, thickness, ridge_axis)
    h.roof = Roof(type=type, material=h.roof.material, **values)
    return _roof_text(h.roof)


def modify_roof(h: House, type: Optional[str] = None, pitch=None, overhang=None, thickness=None,
                ridge_axis=None) -> Optional[str]:
    if type is not None and type not in Roof.SUPPORTED:
        raise ValueError("only %s roofs exist yet, not %s" % (", ".join(Roof.SUPPORTED), type))
    values = _roof_values(pitch, overhang, thickness, ridge_axis)
    if type is not None:
        values["type"] = type
    changed = {k: v for k, v in values.items() if getattr(h.roof, k) != v}
    if not changed:
        return None
    for key, value in changed.items():
        setattr(h.roof, key, value)
    return _roof_text(h.roof)


# ---------------------------------------------------------------------------
# environment
# ---------------------------------------------------------------------------


def create_terrain(h: House, size: float = 50.0, resolution: int = 64, relief: float = 0.8,
                   path: bool = True, grass: bool = True, rocks: int = 10,
                   garden: Optional[float] = None) -> str:
    """A new terrain (README section 14); ``garden`` is the margin of trees and grass."""
    terrain = Terrain(size=float(size), resolution=int(resolution), relief=float(relief),
                      path=bool(path), grass=bool(grass), rocks=int(rocks))
    terrain.validate()
    if garden is not None:
        if not 0 <= float(garden) <= 30:
            raise ValueError("the garden is 0 to 30 m around the house")
        h.terrain_margin = float(garden)
    h.terrain = terrain
    return "terrain %s m, relief %s m, %s, %s, %d rocks" % (
        g(size), g(relief), "path" if path else "no path", "grass" if grass else "no grass",
        int(rocks))


def add_tree(h: House, count: int = 1) -> str:
    """More trees in the garden (where they stand comes from the seed)."""
    count = int(count)
    if count < 1:
        raise ValueError("add 1 or more trees")
    if int(h.tree_count) + count > MAX_TREES:
        raise ValueError("the garden has %d trees; at most %d" % (int(h.tree_count), MAX_TREES))
    h.tree_count = int(h.tree_count) + count
    return "%d trees" % h.tree_count


def add_vegetation(h: House, grass: Optional[bool] = True, rocks: Optional[int] = None,
                   trees: Optional[int] = None) -> Optional[str]:
    """Grass and flowers on or off, how many rocks and trees."""
    done = []
    if grass is not None and bool(grass) != bool(h.terrain.grass):
        h.terrain.grass = bool(grass)
        done.append("grass" if grass else "no grass")
    if rocks is not None:
        if not 0 <= int(rocks) <= 500:
            raise ValueError("0 to 500 rocks")
        if int(rocks) != int(h.terrain.rocks):
            h.terrain.rocks = int(rocks)
            done.append("%d rocks" % int(rocks))
    if trees is not None:
        if not 0 <= int(trees) <= MAX_TREES:
            raise ValueError("0 to %d trees" % MAX_TREES)
        if int(trees) != int(h.tree_count):
            h.tree_count = int(trees)
            done.append("%d trees" % int(trees))
    return ", ".join(done) or None


def add_path(h: House, path: bool = True) -> Optional[str]:
    """The path from the front door to the edge of the terrain (``False`` takes it away)."""
    if bool(path) == bool(h.terrain.path):
        return None
    h.terrain.path = bool(path)
    return "path" if path else "no path"
