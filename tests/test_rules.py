"""The architectural rules (README section 21, blender/model/rules.py): one test per rule, pure
Python (no Blender)."""

import copy
import os

import pytest

from blender.model import Door, Furniture, House, Room, Window, edits, rules, stair_edits

HERE = os.path.dirname(os.path.abspath(__file__))
EXAMPLES = os.path.join(os.path.dirname(HERE), "examples")


def codes(h):
    return [p.code for p in rules.check(h)]


def only(h, code):
    return [p for p in rules.check(h) if p.code == code]


def two_rooms(gap=0.0, a=("salon", 5.0, 6.0), b=("cocina", 4.0, 6.0)):
    """Two rooms side by side (``gap`` between them), a door to the outside in the first and a
    door between them when they touch."""
    h = House.simple(width=a[1] + b[1] + gap, depth=max(a[2], b[2]))
    f = h.floors[0]
    f.rooms = [Room(a[0], 0, 0, a[1], a[2]), Room(b[0], a[1] + gap, 0, b[1], b[2])]
    f.doors = [Door(wall="L0_%s:south" % a[0])]
    f.windows = []
    if gap == 0:
        f.doors.append(Door(wall="L0_%s:west" % b[0]))  # (the id: the first owner by name)
    h.validate()
    return h


def test_a_simple_house_has_no_problems():
    h = House.simple(10, 8)
    assert rules.check(h) == []
    assert rules.report(h) == {"ok": True, "counts": {"error": 0, "warning": 0, "info": 0}, "problems": []}
    assert rules.summary([]) == "no problems" and rules.summary([], 1) == "sin problemas"
    assert codes(two_rooms()) == []


def test_every_problem_says_where_in_two_languages():
    h = House.load(os.path.join(EXAMPLES, "cottage.json"))
    for p in rules.check(h):
        d = p.to_dict()
        assert d["severity"] in rules.SEVERITIES and d["code"] in rules.RULES
        assert d["message"] and d["es"] and d["message"] != d["es"]
        assert isinstance(d["level"], int) and len(d["at"]) == 2


# -- rooms ---------------------------------------------------------------------------------------

def test_room_too_small_and_too_narrow_by_kind():
    h = two_rooms(b=("bano", 1.0, 2.0))
    small, narrow = only(h, "room_too_small"), only(h, "room_too_narrow")
    assert [(p.room, p.value, p.limit, p.severity) for p in small] == [("bano", 2.0, 2.5, "warning")]
    assert [(p.room, p.value, p.limit) for p in narrow] == [("bano", 1.0, 1.2)]
    assert small[0].at == (5.5, 1.0) and "bathroom" in small[0].message and "2.5 m2" in small[0].es
    # the kind given wins over the name: a 2 m2 storage room is fine
    h.floors[0].rooms[1].kind = "storage"
    assert not only(h, "room_too_small") and not only(h, "room_too_narrow")
    # a bedroom of 2.0 x 2.5
    h = two_rooms(b=("dormitorio", 2.0, 2.5))
    assert [p.value for p in only(h, "room_too_small")] == [5.0] and not only(h, "room_too_narrow")


def test_a_span_longer_than_8_m_needs_a_beam():
    assert codes(House.simple(12, 8)) == []
    p, = only(House.simple(12, 9), "span_too_long")
    assert (p.room, p.value, p.limit, p.severity) == ("main", 9.0, rules.MAX_SPAN, "warning")


def test_rooms_closer_than_a_wall_overlap_and_a_narrow_gap_is_lost():
    assert not only(two_rooms(0.0), "walls_overlap")
    p, = only(two_rooms(0.1), "walls_overlap")
    assert p.severity == "warning" and abs(p.value - 0.1) < 1e-9 and p.limit == 0.25
    assert abs(p.at[0] - 5.05) < 1e-9 and 0 <= p.at[1] <= 6
    p, = only(two_rooms(0.4), "narrow_gap")
    assert p.severity == "info" and abs(p.value - 0.4) < 1e-9 and not only(two_rooms(0.4), "walls_overlap")
    assert not only(two_rooms(0.6), "narrow_gap")


# -- openings ------------------------------------------------------------------------------------

def test_an_opening_too_close_to_the_end_of_its_wall():
    h = House.simple(10, 8)
    h.floors[0].windows = [Window(wall="L0_main:north", position=0.055, width=1.0)]  # 0.05 m from the corner
    h.validate()
    p, = only(h, "opening_near_corner")
    assert p.opening == {"kind": "window", "index": 0} and p.wall == "L0_main:north"
    assert abs(p.value - 0.05) < 1e-9 and abs(p.limit - 0.225) < 1e-9
    h.floors[0].windows[0].position = 0.08  # 0.3 m
    assert not only(h, "opening_near_corner")


def test_two_openings_too_close():
    h = House.simple(10, 8)
    h.floors[0].windows = [Window(wall="L0_main:north", position=0.3, width=1.0),
                           Window(wall="L0_main:north", position=0.41, width=1.0)]  # 0.1 m of wall
    h.validate()
    p, = only(h, "openings_too_close")
    assert abs(p.value - 0.1) < 1e-9 and p.limit == rules.PIER and abs(p.at[0] - 3.55) < 1e-9
    h.floors[0].windows[1].position = 0.45
    assert not only(h, "openings_too_close")


def test_doors_too_narrow_or_too_low():
    h = House.simple(10, 8)
    h.floors[0].doors[0].width, h.floors[0].doors[0].height = 0.6, 1.8
    assert sorted(codes(h)) == ["door_too_low", "door_too_narrow"]


def test_a_window_in_an_interior_wall():
    h = two_rooms()
    h.floors[0].windows = [Window(wall="L0_cocina:west", position=0.5, width=1.0)]
    h.floors[0].doors = [h.floors[0].doors[0], Door(wall="L0_cocina:west", position=0.15)]
    h.validate()
    p, = only(h, "window_interior")
    assert p.severity == "info" and "cocina" in p.message


# -- access --------------------------------------------------------------------------------------

def test_no_door_to_the_outside():
    h = House.simple(10, 8)
    h.floors[0].doors = []
    p, = rules.check(h)
    assert (p.code, p.severity, p.level, p.at) == ("no_entrance", "error", 0, (5.0, 4.0))


def test_a_room_no_door_reaches_and_the_door_that_fixes_it():
    h = two_rooms()
    h.floors[0].doors.pop()  # the door between them
    p, = rules.check(h)
    assert (p.code, p.room, p.severity) == ("room_unreachable", "cocina", "error")
    door = edits.add_door(h, wall="L0_cocina:west")
    assert door and rules.check(h) == []
    # the examples have no interior doors: auto_furnish connects the rooms
    h = House.load(os.path.join(EXAMPLES, "cottage.json"))
    assert sorted(p.room for p in only(h, "room_unreachable")) == ["cocina", "dormitorio"]
    from blender.interior import edits as interior_edits
    interior_edits.connect(h)
    assert not only(h, "room_unreachable")


def test_a_floor_no_stair_reaches_then_a_stair():
    h = House.simple(10, 8, floors=2)
    p, = rules.check(h)
    assert (p.code, p.level, p.room) == ("floor_unreachable", 1, None)
    stair_edits.add_stair(h, "straight", room="main", level=0)
    h.validate()
    assert rules.check(h) == []


def test_a_door_to_the_void_upstairs():
    h = House.simple(10, 8, floors=2)
    stair_edits.add_stair(h, "straight", room="main", level=0)
    h.floors[1].doors.append(Door(wall="L1_upper_1:south"))
    h.validate()
    p, = rules.check(h)
    assert (p.code, p.level, p.severity) == ("door_to_void", 1, "warning")


def test_furniture_placed_by_hand_on_a_stair():
    h = House.simple(10, 8, floors=2)
    stair_edits.add_stair(h, "straight", room="main", level=0)
    s = h.stairs[0]
    h.furnished = True
    h.floors[0].rooms[0].furniture = [Furniture(type="armchair", id="armchair", x=s.x, y=s.y)]
    h.floors[1].rooms[0].furniture = []
    h.validate()  # the hard rule does not look at furniture (the automatic layout moves away)
    p, = rules.check(h)
    assert (p.code, p.stair, p.room, p.severity) == ("stair_blocked", s.id, "main", "warning")
    assert "armchair" in p.message


# -- surfaces ------------------------------------------------------------------------------------

def test_an_upper_room_over_nothing():
    h = House.simple(10, 8, floors=2)
    h.floors[0].rooms[0].width = 6.0
    stair_edits.add_stair(h, "straight", room="main", level=0)
    h.validate()
    p, = only(h, "overhang")
    assert (p.level, p.room, p.severity) == (1, "upper_1", "warning") and abs(p.value - 32.0) < 1e-6
    assert p.at[0] > 6.0  # the marker is over the part with nothing under it


# -- the whole -----------------------------------------------------------------------------------

def test_a_house_that_breaks_a_hard_rule_is_invalid():
    h = two_rooms()
    h.floors[0].rooms[1].x = 4.0  # overlaps the salon
    problems = rules.check(h)
    assert problems[0].code == "invalid" and "overlap" in problems[0].message
    assert not rules.report(h, problems)["ok"]


def test_added_tells_what_an_edit_broke():
    h = two_rooms()
    before = rules.check(h)
    after_house = copy.deepcopy(h)
    after_house.floors[0].doors.pop()
    new = rules.added(before, rules.check(after_house))
    assert [p.code for p in new] == ["room_unreachable"]
    assert rules.added(rules.check(after_house), rules.check(after_house)) == []
    assert rules.summary(rules.check(after_house)) == "1 error"
    assert rules.summary(rules.check(after_house), 1) == "1 error"
    assert rules.summary(rules.check(House.load(os.path.join(EXAMPLES, "cottage.json"))), 1) == "2 errores"


def test_errors_come_first_and_every_rule_is_documented():
    h = two_rooms(b=("bano", 1.0, 2.0))
    h.floors[0].doors.pop()
    severities = [p.severity for p in rules.check(h)]
    assert severities == sorted(severities, key=rules.SEVERITIES.index) and severities[0] == "error"
    readme = open(os.path.join(os.path.dirname(HERE), "README.md"), encoding="utf-8").read()
    for code in rules.RULES:
        assert "`%s`" % code in readme, code
