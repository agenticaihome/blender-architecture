"""Trees placed by hand (terrain.trees, PR #22 review point 5): model, layout and edits."""

import copy
import json
import os
import sys

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from blender.environment.layout import Layout  # noqa: E402
from blender.model import House, edits  # noqa: E402
from blender.model.house import Tree, ValidationError  # noqa: E402

EXAMPLES = os.path.join(REPO, "examples")


def cottage():
    return House.load(os.path.join(EXAMPLES, "cottage.json"))


def run(h, operation, *args, **kwargs):
    work = copy.deepcopy(h)
    text = operation(work, *args, **kwargs)
    work.validate()
    again = House.from_json(work.to_json())
    again.validate()
    assert again.to_dict() == work.to_dict()
    return work, text


@pytest.mark.parametrize("name", ["cottage", "medieval_house", "small_house"])
def test_old_json_round_trip_unchanged(name):
    raw = json.load(open(os.path.join(EXAMPLES, name + ".json")))
    h = House.from_dict(raw)
    assert h.terrain.trees is None
    assert "trees" not in h.to_dict()["terrain"]
    assert House.from_dict(h.to_dict()).to_dict() == h.to_dict()


def test_auto_trees_unchanged_without_a_list():
    h = cottage()
    lay = Layout(h)
    assert lay.trees() == lay.auto_trees(h.tree_count)
    assert len(lay.trees()) == h.tree_count


def test_a_tree_exactly_where_it_was_clicked():
    h = cottage()
    before = [(round(t["x"], 3), round(t["y"], 3)) for t in Layout(h).trees()]
    h2, text = run(h, edits.add_tree, x=16.5, y=-3.25)
    trees = Layout(h2).trees()
    assert (16.5, -3.25) in [(t["x"], t["y"]) for t in trees]
    # the automatic trees stay where they were
    assert [(round(t["x"], 3), round(t["y"], 3)) for t in trees[:-1]] == before
    assert h2.tree_count == len(before) + 1 == len(h2.terrain.trees)
    assert "16.5" in text


def test_tree_list_serialises_and_counts():
    h = cottage()
    h.terrain.trees = [Tree(1.0, -4.0), Tree(-5.0, 2.0, kind="tree_pine", scale=1.2)]
    d = House.from_dict(h.to_dict())
    assert d.tree_count == 2
    assert d.terrain.trees[1].kind == "tree_pine"
    assert d.to_dict()["terrain"]["trees"] == [{"x": 1.0, "y": -4.0},
                                              {"x": -5.0, "y": 2.0, "kind": "tree_pine", "scale": 1.2}]
    lay = Layout(d)
    got = lay.trees()
    assert [(t["x"], t["y"]) for t in got] == [(1.0, -4.0), (-5.0, 2.0)]
    assert got[1]["kind"] == "tree_pine" and got[1]["scale"] == 1.2
    assert lay.trees() == got  # deterministic


def test_tree_short_list_form():
    data = cottage().to_dict()
    data["terrain"]["trees"] = [[3, -2]]
    h = House.from_dict(data)
    assert (h.terrain.trees[0].x, h.terrain.trees[0].y) == (3.0, -2.0)


def test_no_tree_on_the_house_or_off_the_terrain():
    h = cottage()
    with pytest.raises(ValueError, match="on the house"):
        edits.add_tree(copy.deepcopy(h), x=3, y=3)
    with pytest.raises(ValueError, match="outside the terrain"):
        edits.add_tree(copy.deepcopy(h), x=300, y=3)
    with pytest.raises(ValueError):
        edits.add_tree(copy.deepcopy(h), x=3)
    bad = cottage()
    bad.terrain.trees = [Tree(1, -3, kind="palm")]
    with pytest.raises(ValidationError):
        bad.validate()


def test_remove_and_move_a_tree():
    h, _ = run(cottage(), edits.add_tree, x=16.5, y=-3.25)
    n = h.tree_count
    h2, _ = run(h, edits.move_tree, x=16.4, y=-3.2, to_x=-6, to_y=-6)
    assert (-6.0, -6.0) in [(t.x, t.y) for t in h2.terrain.trees]
    h3, _ = run(h2, edits.remove_tree, x=-6.2, y=-6.1)
    assert h3.tree_count == n - 1
    assert (-6.0, -6.0) not in [(t.x, t.y) for t in h3.terrain.trees]
    with pytest.raises(ValueError, match="no tree within"):
        edits.remove_tree(copy.deepcopy(h3), x=-6, y=-6, reach=0.5)
    h4, _ = run(h3, edits.remove_tree, count=2)
    assert h4.tree_count == n - 3


def test_counts_keep_placed_trees():
    h, _ = run(cottage(), edits.add_tree, x=16.5, y=-3.25)
    h2, _ = run(h, edits.add_tree, count=3)  # more, where the garden has room
    assert h2.tree_count == h.tree_count + 3
    assert (16.5, -3.25) in [(t.x, t.y) for t in h2.terrain.trees]
    h3, _ = run(h2, edits.add_vegetation, trees=2)
    assert h3.tree_count == 2 and len(h3.terrain.trees) == 2
    # without a list a count stays automatic
    h4, _ = run(cottage(), edits.add_vegetation, trees=9)
    assert h4.terrain.trees is None and len(Layout(h4).trees()) == 9


def test_placed_trees_follow_the_house_shift():
    h, _ = run(cottage(), edits.add_tree, x=-5, y=-5)
    # a room west of the house: the whole house moves east, the tree stays on its ground
    h2, _ = run(h, edits.create_room, name="porch", x=-3, y=0, width=3, depth=3)
    assert (-2.0, -5.0) in [(t.x, t.y) for t in h2.terrain.trees]


def test_terrain_change_keeps_trees():
    h, _ = run(cottage(), edits.add_tree, x=16.5, y=-3.25)
    h2, _ = run(h, edits.create_terrain, relief=2.0)
    assert h2.terrain.trees == h.terrain.trees


def test_fantasy_style():
    h, text = run(cottage(), edits.set_style, "fantasía".replace("í", "i"))
    assert h.style == "fantasy" and h.roof.pitch >= edits.FANTASY_PITCH and "fantasy" in text
    steep = cottage()
    steep.roof.pitch = 55
    h2, _ = run(steep, edits.set_style, "fantasy")
    assert h2.roof.pitch == 55  # never flatter
    with pytest.raises(ValueError, match="fantasy"):
        edits.set_style(cottage(), "baroque")
