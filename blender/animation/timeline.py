"""The construction timeline (README section 16): events, not hand-made keyframes.

Pure Python (no ``bpy``): from a :class:`~blender.model.House` it plans *what* is
built and *when*, as a list of events

    BUILD_FOUNDATION  the floor slabs of a storey
    BUILD_WALL        a wall, course by course (stone by stone with ``stone_walls``)
    ADD_WINDOW        a window (frame, glass, bars, sill and lintel)
    ADD_DOOR          a door (jambs, leaf and lintel)
    BUILD_ROOF        the gables, then the slabs tile row by tile row, then the ridge
    GROW_GRASS        the bare earth of the building site turns into grass and flowers
    GROW_TREE         the trees and bushes of the garden grow
    ADD_DECORATION    the stepping stones of the path and the mushrooms
    SUNSET            the sun goes down, the sky turns to dusk (Milestone 3 "Lighting effects")
    LIGHT_WINDOW      a window lights up

in the order of README section 16 "Construcción": foundations -> walls -> windows
-> doors (storey by storey) -> roof -> vegetation -> decoration, then the evening. :mod:`.animate` turns each event into
keyframes on the objects that the generator tagged with the same target. The
plan only reads the model, so it is the same every time: the animation is
regenerated with the house, like everything else (README section 3).

    events = plan(house)                 # seconds
    frames = to_frames(events, fps=24)   # first frame 1
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields
from typing import Any, Dict, List, Optional, Tuple

#: Event kinds, in the order of README section 16.
EVENTS = (
    "BUILD_FOUNDATION",
    "BUILD_WALL",
    "ADD_WINDOW",
    "ADD_DOOR",
    "BUILD_ROOF",
    "GROW_GRASS",
    "GROW_TREE",
    "ADD_DECORATION",
    "SUNSET",
    "LIGHT_WINDOW",
)


@dataclass
class Timing:
    """Durations in seconds; ``speed`` divides them all (2 = twice as fast)."""

    fps: int = 24
    speed: float = 1.0
    #: the empty site before the first stone, and the finished house at the end
    lead: float = 0.3
    hold: float = 0.6
    foundation: float = 0.6
    #: one wall; the walls of a storey start ``wall_stagger`` apart
    wall: float = 1.4
    wall_stagger: float = 0.12
    #: one window or door; they appear ``opening_stagger`` apart
    opening: float = 0.35
    opening_stagger: float = 0.12
    #: the gables rise, the slabs are tiled from the eaves up, then the ridge cap
    gable: float = 0.5
    roof: float = 1.2
    ridge: float = 0.35
    #: how much a step may start before the previous one ends (0-1 of its length)
    overlap: float = 0.25
    #: the garden grows after the roof (README 16: tejado -> vegetación -> decoración)
    growth: bool = True
    grow: float = 1.2
    decoration: float = 0.4
    #: then the evening: the sun sets and the windows light up one by one
    evening: bool = True
    sunset: float = 1.4
    light: float = 0.3
    light_stagger: float = 0.12
    #: the camera orbits the house at this many degrees per second of video, at a
    #: constant speed during the whole animation, and stops on the view of the static
    #: render (0 = fixed camera)
    orbit: float = 10.0

    def validate(self) -> None:
        if not 1 <= int(self.fps) <= 60:
            raise ValueError("fps must be 1-60")
        if not 0.1 <= float(self.speed) <= 10.0:
            raise ValueError("speed must be 0.1-10")
        for f in fields(self):
            if f.name in ("growth", "evening"):
                continue
            if f.name == "orbit":
                if not 0.0 <= float(self.orbit) <= 90.0:
                    raise ValueError("orbit must be 0-90 degrees per second")
                continue
            if f.name not in ("fps", "speed") and not 0.0 <= float(getattr(self, f.name)) <= 30.0:
                raise ValueError(f"{f.name} must be 0-30 s")
        if self.overlap > 0.9:
            raise ValueError("overlap must be 0-0.9")

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Optional[Dict[str, Any]]) -> "Timing":
        names = {f.name for f in fields(cls)}
        unknown = set(data or {}) - names
        if unknown:
            raise ValueError(f"unknown timing field(s): {sorted(unknown)}")
        timing = cls(**(data or {}))
        timing.validate()
        return timing


@dataclass
class Event:
    """One construction step: ``kind`` on ``target`` from ``start`` for ``duration``."""

    kind: str
    target: str
    start: float
    duration: float
    level: int = 0
    #: extra data for the animator (e.g. the part of the roof)
    detail: Dict[str, Any] = field(default_factory=dict)

    @property
    def end(self) -> float:
        return self.start + self.duration


# Targets: the generator tags every object with the same strings (see
# blender.geometry.generator.tag_targets), so the animator finds them.
def floor_target(level: int) -> str:
    return f"floor:{level}"


def wall_target(wall_id: str) -> str:
    return f"wall:{wall_id}"


def opening_target(level: int, index: int) -> str:
    return f"opening:{level}:{index}"


ROOF_PARTS = ("gable", "slab", "ridge")


def roof_target(part: str) -> str:
    return f"roof:{part}"


#: the environment and the sky (blender.animation.animate finds them by name)
GRASS_TARGET = "env:grass"
TREES_TARGET = "env:trees"
DECORATION_TARGET = "env:decoration"
SKY_TARGET = "sky"


def plan(house, timing: Optional[Timing] = None) -> List[Event]:
    """The construction events of ``house``, sorted by start time (seconds)."""
    timing = timing or Timing()
    timing.validate()
    k = 1.0 / float(timing.speed)
    keep = 1.0 - float(timing.overlap)
    events: List[Event] = []
    t = timing.lead * k

    for storey in sorted(house.floors, key=lambda f: f.level):
        level = storey.level
        base_z = house.base_z(level)
        events.append(Event("BUILD_FOUNDATION", floor_target(level), t, timing.foundation * k, level))
        t += timing.foundation * k * keep

        walls = storey.walls(base_z=base_z)
        # the walls go up together, a little apart: like a crew working all round
        end = t
        for i, wall in enumerate(walls):
            start = t + i * timing.wall_stagger * k
            events.append(Event("BUILD_WALL", wall_target(wall.id), start, timing.wall * k, level))
            end = max(end, start + timing.wall * k)
        t = t + (end - t) * keep if walls else t

        # windows, then doors (README 16): openings in the order of the model
        openings = list(storey.openings)
        order = [i for i, op in enumerate(openings) if op.kind == "window"] + \
                [i for i, op in enumerate(openings) if op.kind == "door"]
        end = t
        for n, index in enumerate(order):
            kind = "ADD_DOOR" if openings[index].kind == "door" else "ADD_WINDOW"
            start = t + n * timing.opening_stagger * k
            events.append(Event(kind, opening_target(level, index), start, timing.opening * k, level))
            end = max(end, start + timing.opening * k)
        t = t + (end - t) * keep if order else t

    top = max((f.level for f in house.floors), default=0)
    for part, length in (("gable", timing.gable), ("slab", timing.roof), ("ridge", timing.ridge)):
        events.append(Event("BUILD_ROOF", roof_target(part), t, length * k, top, {"part": part}))
        t += length * k * keep
    t = max(e.end for e in events) - timing.ridge * k * timing.overlap

    if timing.growth:
        events.append(Event("GROW_GRASS", GRASS_TARGET, t, timing.grow * k))
        events.append(Event("GROW_TREE", TREES_TARGET, t + 0.15 * timing.grow * k, timing.grow * k))
        t += 1.15 * timing.grow * k * keep
        events.append(Event("ADD_DECORATION", DECORATION_TARGET, t, timing.decoration * k))
        t += timing.decoration * k
    # the evening starts on the finished house: the day's last frame is the static scene
    t = max(t, max(e.end for e in events))

    if timing.evening:
        events.append(Event("SUNSET", SKY_TARGET, t, timing.sunset * k))
        lights = t + 0.45 * timing.sunset * k
        windows = [(storey.level, i) for storey in sorted(house.floors, key=lambda f: f.level)
                   for i, op in enumerate(storey.openings) if op.kind == "window"]
        # one window after another, in an order that looks like people moving about
        windows.sort(key=lambda w: (hash_unit(house.seed, w[0] * 100 + w[1]), w))
        for n, (level, index) in enumerate(windows):
            events.append(Event("LIGHT_WINDOW", opening_target(level, index),
                                lights + n * timing.light_stagger * k, timing.light * k, level))
    events.sort(key=lambda e: (e.start, EVENTS.index(e.kind) if e.kind in EVENTS else 99))
    return events


def hash_unit(seed: int, index: int) -> float:
    """A stable number in [0, 1) (Python's ``hash`` is salted per process)."""
    x = (int(seed) * 2654435761 + int(index) * 40503 + 12345) & 0xFFFFFFFF
    x ^= x >> 15
    x = (x * 2246822519) & 0xFFFFFFFF
    x ^= x >> 13
    return x / 4294967296.0


def day_end(events: List[Event]) -> float:
    """When the house and the garden are finished, before the evening (seconds)."""
    day = [e.end for e in events if e.kind not in ("SUNSET", "LIGHT_WINDOW")]
    return max(day, default=0.0)


def total_seconds(events: List[Event], timing: Optional[Timing] = None) -> float:
    timing = timing or Timing()
    last = max((e.end for e in events), default=0.0)
    return last + timing.hold / float(timing.speed)


def frame_of(seconds: float, fps: int) -> int:
    """Frame number of a time; the animation starts at frame 1 (the empty site)."""
    return 1 + int(round(seconds * fps))


def to_frames(events: List[Event], fps: int) -> List[Tuple[Event, int, int]]:
    """``(event, first_frame, last_frame)``; every event lasts at least one frame."""
    out = []
    for e in events:
        a = frame_of(e.start, fps)
        b = max(a + 1, frame_of(e.end, fps))
        out.append((e, a, b))
    return out


def frame_range(events: List[Event], timing: Optional[Timing] = None) -> Tuple[int, int]:
    """First and last frame of the whole animation (the hold included)."""
    timing = timing or Timing()
    return 1, frame_of(total_seconds(events, timing), int(timing.fps))


def orbit_degrees(frame_start: int, frame_end: int, timing: Optional[Timing] = None) -> float:
    """How far (degrees) the camera turns from the first to the last frame (at most 360)."""
    timing = timing or Timing()
    seconds = max(0, int(frame_end) - int(frame_start)) / float(timing.fps)
    return min(360.0, float(timing.orbit) * seconds)


def summary(events: List[Event]) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    for e in events:
        counts[e.kind] = counts.get(e.kind, 0) + 1
    return counts
