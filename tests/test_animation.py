"""The construction timeline (README section 16): pure Python, no Blender."""

import os

import pytest

from blender.animation import timeline as tl
from blender.model import House

BUILD = ("BUILD_FOUNDATION", "BUILD_WALL", "ADD_WINDOW", "ADD_DOOR", "BUILD_ROOF")
EXAMPLES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "examples")


def example(name):
    return House.load(os.path.join(EXAMPLES, name + ".json"))


def test_every_element_of_the_model_has_an_event():
    house = example("medieval_house")
    events = tl.plan(house)
    targets = {e.target for e in events}
    for storey in house.floors:
        assert tl.floor_target(storey.level) in targets
        for wall in storey.walls(base_z=house.base_z(storey.level)):
            assert tl.wall_target(wall.id) in targets
        for i, _ in enumerate(storey.openings):
            assert tl.opening_target(storey.level, i) in targets
    for part in tl.ROOF_PARTS:
        assert tl.roof_target(part) in targets
    building = [e for e in events if e.kind in BUILD]
    assert len({e.target for e in building}) == len(building)  # one construction event per target


def test_order_of_readme_16_storey_by_storey():
    house = example("medieval_house")
    assert len(house.floors) == 2
    events = tl.plan(house)

    def first(kind, level):
        return min(e.start for e in events if e.kind == kind and e.level == level)

    def last_end(kind, level):
        return max(e.end for e in events if e.kind == kind and e.level == level)

    for level in (0, 1):
        assert first("BUILD_FOUNDATION", level) < first("BUILD_WALL", level)
        for kind in ("ADD_WINDOW", "ADD_DOOR"):
            if any(e.kind == kind and e.level == level for e in events):
                assert first(kind, level) > first("BUILD_WALL", level)
    # the upper floor is laid once the walls below are (almost) up; the roof comes last
    assert first("BUILD_FOUNDATION", 1) >= first("BUILD_WALL", 0) + 0.5 * (
        last_end("BUILD_WALL", 0) - first("BUILD_WALL", 0))
    roof = [e for e in events if e.kind == "BUILD_ROOF"]
    assert [e.detail["part"] for e in roof] == ["gable", "slab", "ridge"]
    assert min(e.start for e in roof) > max(e.start for e in events if e.kind in BUILD[:-1])
    assert events == sorted(events, key=lambda e: e.start)


def test_windows_before_doors_on_each_storey():
    house = example("cottage")
    events = tl.plan(house)
    windows = [e.start for e in events if e.kind == "ADD_WINDOW" and e.level == 0]
    doors = [e.start for e in events if e.kind == "ADD_DOOR" and e.level == 0]
    assert windows and doors and max(windows) < min(doors)


def test_plan_is_deterministic_and_follows_the_model():
    a, b = tl.plan(example("cottage")), tl.plan(example("cottage"))
    assert a == b
    bigger = example("cottage")
    bigger.floor(0).windows.append(type(bigger.floor(0).windows[0])(
        wall=bigger.floor(0).windows[0].wall, position=0.15, width=0.6, height=0.8))
    assert tl.summary(tl.plan(bigger))["ADD_WINDOW"] == tl.summary(a)["ADD_WINDOW"] + 1


def test_speed_and_fps_change_the_frames_not_the_order():
    house = example("small_house")
    slow = tl.plan(house, tl.Timing())
    fast = tl.plan(house, tl.Timing(speed=2.0))
    assert [e.target for e in slow] == [e.target for e in fast]
    assert tl.total_seconds(fast, tl.Timing(speed=2.0)) == pytest.approx(
        tl.total_seconds(slow) / 2.0)
    for fps in (12, 24):
        frames = tl.to_frames(slow, fps)
        assert min(a for _, a, _ in frames) > 1  # frame 1 is the empty site
        assert all(b > a for _, a, b in frames)
        first, end = tl.frame_range(slow, tl.Timing(fps=fps))
        assert first == 1 and end > max(b for _, _, b in frames)  # the finished house is held
    assert tl.frame_range(slow, tl.Timing(fps=24))[1] == pytest.approx(
        2 * tl.frame_range(slow, tl.Timing(fps=12))[1], abs=2)


def test_default_animation_is_short():
    # the service renders it on CPUs: a few seconds of video
    for name in ("small_house", "cottage", "medieval_house"):
        seconds = tl.total_seconds(tl.plan(example(name)))
        assert 3.0 < seconds < 11.0, (name, seconds)
        bare = tl.total_seconds(tl.plan(example(name), tl.Timing(growth=False, evening=False)))
        assert 3.0 < bare < seconds - 1.5, (name, bare)


def test_garden_grows_after_the_roof_then_the_evening():
    house = example("cottage")
    events = tl.plan(house)
    start = {e.kind: e.start for e in events}
    roof_end = max(e.end for e in events if e.kind == "BUILD_ROOF")
    assert start["GROW_GRASS"] < roof_end <= start["GROW_GRASS"] + 0.5  # overlaps the ridge a bit
    assert start["GROW_GRASS"] < start["GROW_TREE"] < start["ADD_DECORATION"] < start["SUNSET"]
    assert tl.day_end(events) <= start["SUNSET"] + 1e-9
    lights = [e for e in events if e.kind == "LIGHT_WINDOW"]
    windows = [(f.level, i) for f in house.floors for i, op in enumerate(f.openings)
               if op.kind == "window"]
    assert sorted(e.target for e in lights) == sorted(tl.opening_target(l, i) for l, i in windows)
    assert all(e.start > start["SUNSET"] for e in lights)
    assert len({e.start for e in lights}) == len(lights)  # one after another
    assert max(e.end for e in events) < tl.total_seconds(events)


def test_growth_and_evening_can_be_left_out():
    house = example("small_house")
    kinds = set(tl.summary(tl.plan(house, tl.Timing(growth=False, evening=False))))
    assert kinds == {"BUILD_FOUNDATION", "BUILD_WALL", "ADD_WINDOW", "ADD_DOOR", "BUILD_ROOF"}
    kinds = set(tl.summary(tl.plan(house, tl.Timing(evening=False))))
    assert "GROW_TREE" in kinds and "SUNSET" not in kinds and "LIGHT_WINDOW" not in kinds


@pytest.mark.parametrize("bad", [{"fps": 0}, {"speed": 0}, {"wall": -1}, {"overlap": 0.95},
                                 {"nope": 1}])
def test_timing_is_validated(bad):
    with pytest.raises(ValueError):
        tl.Timing.from_dict(bad)


def test_timing_round_trip():
    timing = tl.Timing(fps=12, speed=1.5, wall=2.0)
    assert tl.Timing.from_dict(timing.to_dict()) == timing


def test_the_camera_orbit_is_slow_constant_and_an_argument():
    timing = tl.Timing()
    assert 0 < timing.orbit <= 15  # degrees per second: a slow orbit
    assert tl.orbit_degrees(1, 241, timing) == pytest.approx(100.0)  # 10 s at 24 fps
    assert tl.orbit_degrees(1, 121, timing) == pytest.approx(50.0)  # constant speed
    assert tl.orbit_degrees(1, 241, tl.Timing(orbit=0)) == 0.0
    assert tl.orbit_degrees(1, 10000, tl.Timing(orbit=90)) == 360.0
    with pytest.raises(ValueError):
        tl.Timing.from_dict({"orbit": 91})
    # the camera is not part of the house model (decision 1 of the review of #9)
    assert "orbit" not in example("cottage").to_dict()
