"""Where the houses, trees and stones of a site go (README section 24, blender/model/site.py)."""

import math
import os

from blender.model import House
from blender.model import site

EXAMPLES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "examples")


def test_placements_on_a_grid_cycling_the_houses():
    a, b = House.simple(10, 8), House.simple(12, 9)
    places = site.placements([a, b], 9, spacing=30)
    assert len(places) == 9 and [p[0] for p in places[:3]] == [a, b, a]
    assert sorted({p[1] for p in places}) == [-30, 0, 30] and sorted({p[2] for p in places}) == [-30, 0, 30]
    assert all(p[3] in (0, 90, 180, 270) for p in places)
    assert site.placements([a], 9, spacing=30) == site.placements([a], 9, spacing=30)  # seeded


def test_the_key_is_the_house():
    a, b = House.simple(10, 8), House.simple(10, 8)
    assert site.key(a) == site.key(b)
    b.style = "modern"
    assert site.key(a) != site.key(b)


def test_scatter_keeps_off_the_houses():
    h = House.load(os.path.join(EXAMPLES, "cottage.json"))
    places = site.placements([h], 16, spacing=32)
    props = site.scatter(500, ("tree_round", "rock"), places, margin=3.0, seed=4)
    assert len(props) == 500
    r = site.footprint_radius(h) + 3.0
    assert all(math.hypot(p["x"] - x, p["y"] - y) >= r for p in props for _, x, y, _ in places)
    assert {p["kind"] for p in props} == {"tree_round", "rock"}
    assert props == site.scatter(500, ("tree_round", "rock"), places, margin=3.0, seed=4)


def test_lod_split_by_distance_to_the_camera():
    h = House.simple(10, 8)
    places = site.placements([h], 9, spacing=40)
    near = site.lod_split(places, (-40.0, -40.0, 0.0), 50.0)
    assert near.count(True) == 3 and near[0] is True and near[-1] is False
