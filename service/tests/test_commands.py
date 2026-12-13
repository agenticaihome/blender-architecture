"""Tests of the structured commands (README section 20): schemas, executor, undo / redo."""

import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO, "service"))
sys.path.insert(0, REPO)

from app import commands as cmds  # noqa: E402
from app import tools  # noqa: E402
from blender.model import House  # noqa: E402

EXAMPLES = os.path.join(REPO, "examples")


def cottage():
    return House.load(os.path.join(EXAMPLES, "cottage.json"))


def test_the_commands_are_the_tools_that_change_the_house():
    """One source of truth: each command schema is the input schema of its MCP tool."""
    assert set(tools.COMMAND_TOOLS) >= {"create_house", "modify_house", "resize_room", "add_window",
                                        "modify_roof", "create_terrain", "add_path"}
    assert not set(tools.COMMAND_TOOLS) & {"get_house", "render_house", "undo", "execute_commands"}
    for name, schema in tools.COMMAND_SCHEMAS.items():
        tool = tools.TOOL[name]["inputSchema"]
        assert schema["properties"]["action"] == {"type": "string", "const": name}
        assert set(schema["properties"]) - {"action"} == set(tool["properties"]) - {"render"}
        assert schema["required"] == ["action"] + tool.get("required", [])
    items = tools.TOOL["execute_commands"]["inputSchema"]["properties"]["commands"]["items"]["oneOf"]
    assert [s["properties"]["action"]["const"] for s in items] == tools.COMMAND_TOOLS


def test_the_readme_example_command():
    h = cottage()
    new, changes = cmds.execute(h, {"action": "resize_room", "name": "dormitorio", "depth_delta": 1.5}, EXAMPLES)
    assert new.floor(0).room("dormitorio").depth == 5.5 and h.floor(0).room("dormitorio").depth == 4
    assert changes == [["room dormitorio 12 x 5.5 m"]]


@pytest.mark.parametrize("command, reason", [
    ({"action": "paint_house"}, "unknown action 'paint_house'"),
    ({"name": "salon"}, "unknown action None"),
    ({"action": "resize_room", "width": 5}, "missing argument: name"),
    ({"action": "resize_room", "name": "salon", "colour": "red"}, "unknown argument: colour"),
    ({"action": "add_window", "count": "two"}, "count must be of type integer"),
    ({"action": "add_window", "size": "huge"}, "size must be one of small, medium, large"),
    ({"action": "resize_room", "name": "garage", "width": 5}, "there is no room 'garage'"),
    ({"action": "modify_house", "floors": 9}, "a house has 1 to 4 floors"),
    ({"action": "resize_room", "name": "salon", "width_delta": 2}, "would overlap room 'cocina'"),
    ({"action": "modify_roof", "pitch": 80}, "the roof pitch is 10 to 60 degrees"),
])
def test_a_refused_command_leaves_the_house_unchanged(command, reason):
    h = cottage()
    before = h.to_dict()
    with pytest.raises(cmds.CommandError) as error:
        cmds.execute(h, [command], EXAMPLES)
    assert reason in str(error.value) and error.value.index == 0
    assert h.to_dict() == before


def test_a_batch_is_all_or_nothing():
    h = cottage()
    before = h.to_dict()
    batch = [{"action": "create_room", "name": "porche", "width": 4, "depth": 2, "side": "south"},
             {"action": "add_door", "room": "porche"},
             {"action": "modify_roof", "pitch": 95}]
    with pytest.raises(cmds.CommandError) as error:
        cmds.execute(h, batch, EXAMPLES)
    assert error.value.index == 2 and error.value.action == "modify_roof"
    assert str(error.value).startswith("command 3 (modify_roof): ")
    assert h.to_dict() == before  # the porch and its door are not kept either
    new, changes = cmds.execute(h, batch[:2], EXAMPLES)
    assert [r.name for r in new.floor(0).rooms][-1] == "porche" and len(changes) == 2
    new.validate()
    House.from_json(new.to_json()).validate()


def test_a_command_with_no_change_keeps_the_same_house():
    h = cottage()
    new, changes = cmds.execute(h, [{"action": "add_path", "path": True}], EXAMPLES)
    assert new is h and changes == [[]]


def test_reasons_in_spanish():
    with pytest.raises(cmds.CommandError) as error:
        cmds.execute(cottage(), [{"action": "resize_room", "name": "salon", "width_delta": 2}], EXAMPLES)
    assert error.value.text(1) == "orden 1 (resize_room): la habitación 'salon' se solaparía con 'cocina' en la planta 0"
    for reason, spanish in [
        ("there is no room 'x'; the rooms are a (floor 0), b (floor 1)",
         "no hay ninguna habitación 'x'; las habitaciones son a (planta 0), b (planta 1)"),
        ("no room salon has room for one more window", "no cabe otra ventana en las paredes de salon"),
        ("the roof pitch is 10 to 60 degrees", "la pendiente del tejado es de 10 a 60 grados"),
        ("something new", "something new"),
    ]:
        assert cmds.spanish(reason) == spanish


def test_history_undo_redo_and_its_bound():
    history = cmds.History(limit=3)
    houses = list("abcde")
    current = houses[0]
    for i, h in enumerate(houses[1:]):
        history.push(current, "change %d" % i)
        current = h
    assert len(history.undo) == 3 and history.state()["last"] == "change 3"
    current, names = history.back(current, 2)
    assert current == "c" and names == ["change 3", "change 2"] and history.state()["redo"] == 2
    current, names = history.forward(current, 5)
    assert current == "e" and names == ["change 2", "change 3"]
    current, names = history.back(current, 9)
    assert current == "b" and len(names) == 3  # the bound: the first change is forgotten
    history.push(current, "new")
    assert history.redo == [] and history.state()["next"] is None
