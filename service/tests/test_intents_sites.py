"""The parser's sentences about the buildings of a site (docs/MULTI_BUILDING.md)."""

import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO, "service"))
sys.path.insert(0, REPO)

from app import commands as cmds  # noqa: E402
from app import intents  # noqa: E402
from blender.model import House  # noqa: E402
from blender.model.siteplan import SitePlan  # noqa: E402

EXAMPLES = os.path.join(REPO, "examples")
ES, EN = 1, 0


def site(n=2):
    plan = SitePlan.of(House.load(os.path.join(EXAMPLES, "cottage.json")))
    for _ in range(n - 1):
        plan, _ = cmds.execute(plan, [{"action": "add_building", "side": "east",
                                       "of": plan.buildings[-1].id}], EXAMPLES)
    return plan


TABLE = [
    ("añade otra casa al norte", ES, [{"action": "add_building", "side": "north"}]),
    ("add another house to the north", EN, [{"action": "add_building", "side": "north"}]),
    ("add a building east of house 1", EN, [{"action": "add_building", "side": "east", "of": "1"}]),
    ("construye otra casa moderna al sur", ES, [{"action": "add_building", "side": "south", "style": "modern"}]),
    ("copia la casa", ES, [{"action": "add_building", "copy": "b2"}]),
    ("copy house 1 to the west", EN, [{"action": "add_building", "copy": "1", "side": "west"}]),
    ("mueve la casa 2 diez metros al este", ES, [{"action": "move_building", "building": "2", "dx": 10.0}]),
    ("move house 2 10 m north", EN, [{"action": "move_building", "building": "2", "dy": 10.0}]),
    ("mueve la casa 3 metros al oeste", ES, [{"action": "move_building", "dx": -3.0}]),
    ("gira la casa 2 90 grados", ES, [{"action": "rotate_building", "building": "2", "by": 90.0}]),
    ("rotate building 2 45 degrees clockwise", EN, [{"action": "rotate_building", "building": "2", "by": -45.0}]),
    ("gira la casa", ES, [{"action": "rotate_building", "by": 90.0}]),
    ("trabaja en la casa 2", ES, [{"action": "set_active_building", "building": "2"}]),
    ("work on house 1", EN, [{"action": "set_active_building", "building": "1"}]),
    ("selecciona el edificio b1", ES, [{"action": "set_active_building", "building": "b1"}]),
    ("borra la casa 2", ES, [{"action": "remove_building", "building": "2"}]),
    ("delete building 2", EN, [{"action": "remove_building", "building": "2"}]),
]


@pytest.mark.parametrize("text, lang, expected", TABLE, ids=[t[0] for t in TABLE])
def test_building_sentences(text, lang, expected):
    plan = site(2)
    u = intents.understand(text, plan.house, lang=lang, examples=EXAMPLES, plan=plan)
    assert u.question is None and u.commands == expected
    for command in u.commands:
        cmds.check(command)


def test_the_sentences_run():
    plan = site(2)
    for text in ("añade otra casa al norte", "mueve la casa 2 diez metros al este", "gira la casa 2 90 grados",
                 "trabaja en la casa 1", "copia la casa", "borra la casa 3"):
        u = intents.understand(text, plan.house, lang=ES, examples=EXAMPLES, plan=plan)
        plan, _ = cmds.execute(plan, u.commands, EXAMPLES)
    assert [b.id for b in plan.buildings] == ["b1", "b2", "b4"]


def test_in_building_n_the_rest_is_about_it():
    plan = site(2)  # b2 active
    u = intents.understand("en la casa 1, añade una ventana al salón", plan.house, lang=ES,
                           examples=EXAMPLES, plan=plan)
    assert u.commands and all(c["building"] == "b1" for c in u.commands)
    assert u.commands[0]["action"] == "add_window" and u.commands[0].get("room") == "salon"
    new, _ = cmds.execute(plan, u.commands, EXAMPLES)
    assert new.building("b2").house is plan.building("b2").house


def test_list_and_house_sentences_unchanged():
    plan = site(2)
    u = intents.understand("lista las casas", plan.house, lang=ES, examples=EXAMPLES, plan=plan)
    assert u.buildings and not u.commands and u.to_dict()["other"]["buildings"]
    # sentences of a house are the same as before
    for text in ("añade una ventana a la cocina", "mueve la cocina 1 m al este", "quita la puerta",
                 "crea una casa nueva", "gira la cama"):
        a = intents.understand(text, plan.house, lang=ES, examples=EXAMPLES, plan=plan)
        b = intents.understand(text, plan.house, lang=ES, examples=EXAMPLES)
        assert a.to_dict() == b.to_dict(), text
