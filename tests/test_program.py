"""A house from its programme of rooms (blender/model/program.py, README section 27)."""

import copy
import math
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)

from blender.model import House, edits, program, rules  # noqa: E402

MVP = ["bedroom", "bedroom", "living", "kitchen"]


def mvp(lang=1, windows=3):
    h = House.simple(width=10, depth=8)
    edits.change_house(h, "", new=True, width=12, depth=10, layout=MVP, windows=windows,
                       language=("en", "es")[lang])
    edits.snap(h)
    h.validate()
    return h


def area(r):
    return float(r.width) * float(r.depth)


def door_links(h, level=0):
    f = h.floor(level)
    walls = f.wall_map()
    out = set()
    for d in f.doors:
        w = walls[d.wall]
        if len(w.rooms) == 2:
            out.add(frozenset(w.rooms))
    return out


def plan_is_a_rectangle(h, level=0):
    f = h.floor(level)
    x0, y0, x1, y1 = f.bounds()
    assert sum(area(r) for r in f.rooms) == pytest.approx((x1 - x0) * (y1 - y0), abs=1e-3)
    assert not any(a.overlaps(b) for i, a in enumerate(f.rooms) for b in f.rooms[i + 1:])
    assert (x1 - x0, y1 - y0) == pytest.approx((h.width, h.depth))


def no_problems(h):
    problems = rules.check(h)
    assert problems == [], [(p.code, p.message) for p in problems]


def test_the_mvp_layout_fills_the_footprint_with_its_kinds():
    h = mvp()
    f = h.floor(0)
    assert [(r.name, r.kind) for r in f.rooms] == [
        ("cocina", "kitchen"), ("salon", "living"), ("dormitorio_1", "bedroom"), ("dormitorio_2", "bedroom")]
    plan_is_a_rectangle(h)
    assert (h.width, h.depth) == (12.0, 10.0)
    day = [r for r in f.rooms if r.kind in program.DAY]
    night = [r for r in f.rooms if r.kind in program.NIGHT]
    assert max(r.y + r.depth for r in day) <= min(r.y for r in night) + 1e-6  # day south, night north
    assert f.room("salon").x + f.room("salon").width == pytest.approx(12.0)  # living at the east end
    no_problems(h)


def test_the_mvp_layout_has_an_entrance_doors_to_every_room_and_three_windows():
    h = mvp()
    f = h.floor(0)
    walls = f.wall_map()
    outside = [d for d in f.doors if walls[d.wall].exterior]
    assert len(outside) == 1 and walls[outside[0].wall].rooms == ("salon",)
    assert walls[outside[0].wall].start[1] == pytest.approx(0.0)  # in the south wall
    assert door_links(h) == {frozenset(p) for p in (("salon", "cocina"), ("salon", "dormitorio_1"),
                                                    ("salon", "dormitorio_2"))}
    assert len(f.windows) == 3
    assert all(walls[w.wall].exterior for w in f.windows)
    assert sorted(walls[w.wall].rooms[0] for w in f.windows) == ["dormitorio_1", "dormitorio_2", "salon"]
    entrances, seen = rules.reachable(h)
    assert seen == {(0, r.name) for r in f.rooms}


def test_english_names_and_a_window_per_room_by_default():
    h = mvp(lang=0, windows=None)
    names = [r.name for r in h.floor(0).rooms]
    assert names == ["kitchen", "living", "bedroom_1", "bedroom_2"]
    assert len(h.floor(0).windows) == 4
    no_problems(h)


@pytest.mark.parametrize("kinds,size", [
    (["bedroom"] * 3 + ["bathroom", "living", "kitchen", "dining"], (14, 11)),
    (["living", "kitchen", "bedroom"], (10, 8)),
    (["living", "kitchen"], (9, 6)),
    (["bedroom", "bedroom", "office", "living", "kitchen", "bathroom"], (14, 12)),
    (["garage", "living", "kitchen", "bedroom", "bedroom"], (16, 10)),
])
def test_other_programmes_are_coherent(kinds, size):
    h = House.simple(width=10, depth=8)
    edits.change_house(h, "", new=True, width=size[0], depth=size[1], layout=kinds)
    edits.snap(h)
    h.validate()
    assert sorted(r.kind for r in h.floor(0).rooms if r.kind != "hall") == sorted(kinds)
    plan_is_a_rectangle(h)
    no_problems(h)


def test_a_hall_when_the_living_room_cannot_reach_every_night_room():
    h = House.simple()
    edits.change_house(h, "", new=True, width=14, depth=11,
                       layout=["bedroom"] * 3 + ["bathroom", "living", "kitchen", "dining"])
    f = h.floor(0)
    hall = [r for r in f.rooms if r.kind == "hall"]
    assert len(hall) == 1 and hall[0].width == 14 and hall[0].depth == program.HALL
    links = door_links(h)
    for r in f.rooms:
        if r.kind in program.NIGHT:
            assert frozenset((r.name, hall[0].name)) in links


def test_a_programme_that_does_not_fit_or_more_floors_is_refused():
    h = House.simple()
    with pytest.raises(ValueError, match="do not fit"):
        edits.change_house(h, "", width=6, depth=5, layout=["bedroom"] * 4 + ["living", "kitchen"])
    h = House.simple(floors=2)
    with pytest.raises(ValueError, match="one-floor"):
        edits.change_house(h, "", layout=MVP)
    with pytest.raises(ValueError, match="room of the layout"):
        edits.change_house(House.simple(), "", layout=["ballroom"])


def test_window_count_without_a_layout():
    h = mvp()
    edits.change_house(h, "", windows=6)
    assert len(h.floor(0).windows) == 6
    no_problems(h)
    edits.change_house(h, "", windows=0)
    assert h.floor(0).windows == []


def test_scale_room_makes_the_living_room_20_percent_larger_and_keeps_the_rectangle():
    h = mvp()
    before = area(h.floor(0).room("salon"))
    text = edits.scale_room(h, "salon", 1.2)
    edits.snap(h)
    h.validate()
    assert area(h.floor(0).room("salon")) / before == pytest.approx(1.2, abs=0.03)
    assert "+20 %" in text and "north wall" in text and "stretched cocina" in text
    plan_is_a_rectangle(h)
    assert len(h.floor(0).windows) == 3
    no_problems(h)


def test_scale_room_prefers_no_stretch_and_can_shrink():
    h = House.simple(width=10, depth=6)
    edits.change_house(h, "", layout=["living", "kitchen"])  # a row: growing along it stretches nothing
    kitchen = copy.deepcopy(h.floor(0).room("kitchen"))
    edits.scale_room(h, "living", 1.25)
    assert h.floor(0).room("living").depth == pytest.approx(6.0)
    assert h.floor(0).room("kitchen").width == pytest.approx(kitchen.width)  # pushed, not stretched
    plan_is_a_rectangle(h)
    edits.scale_room(h, "kitchen", 0.8)
    plan_is_a_rectangle(h)
    no_problems(h)
    with pytest.raises(ValueError, match="factor"):
        edits.scale_room(h, "kitchen", 3)
    assert edits.scale_room(h, "kitchen", 1.0) is None


def test_move_to_side_swaps_the_kitchen_east_with_its_windows_and_doors():
    h = mvp()
    edits.scale_room(h, "salon", 1.2)
    text = edits.move_room(h, "cocina", side="east")
    edits.snap(h)
    h.validate()
    f = h.floor(0)
    assert f.room("cocina").x + f.room("cocina").width == pytest.approx(h.width)
    assert f.room("salon").x == pytest.approx(0.0)
    assert "moved salon" in text
    walls = f.wall_map()
    outside = [d for d in f.doors if walls[d.wall].exterior]
    assert [walls[d.wall].rooms for d in outside] == [("salon",)]  # the entrance went with the living room
    assert len(f.windows) == 3 and all(walls[w.wall].exterior for w in f.windows)
    # the bedrooms open to the living room again (the wall between them moved), not to the kitchen
    links = door_links(h)
    assert frozenset(("salon", "dormitorio_1")) in links and frozenset(("salon", "dormitorio_2")) in links
    assert not any("cocina" in pair and any(n.startswith("dormitorio") for n in pair) for pair in links)
    plan_is_a_rectangle(h)
    no_problems(h)
    assert edits.move_room(h, "cocina", side="east") is None  # already there
    with pytest.raises(ValueError, match="no row"):
        edits.move_room(h, "dormitorio_1", side="north")
    with pytest.raises(ValueError, match="not both"):
        edits.move_room(h, "cocina", side="west", dx=1)


def test_bedrooms_that_do_not_fit_in_a_row_get_two_bands_and_rows_get_doors():
    h = House.simple(width=10, depth=8)
    edits.change_house(h, "", bedrooms=3)
    assert {r.kind for r in h.floor(0).rooms} == {"living", "bedroom"}
    no_problems(h)
    h = House.simple(width=12, depth=10)
    edits.change_house(h, "", rooms=2)
    assert not [p for p in rules.check(h) if p.code == "room_unreachable"]


def test_layout_round_trips_through_json():
    h = mvp()
    again = House.from_dict(h.to_dict())
    again.validate()
    assert again.to_dict() == h.to_dict()
    assert math.isclose(again.area, 120.0)
