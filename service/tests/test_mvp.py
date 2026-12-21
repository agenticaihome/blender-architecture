"""README section 27, "Criterio de éxito del MVP": the two sentences, word for word, through
the parser and the executor (the same path as the command box of the web and the MCP tools
interpret + execute_commands)."""

import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, os.path.join(REPO, "service"))
sys.path.insert(0, REPO)

from app import commands as cmds  # noqa: E402
from app import intents  # noqa: E402
from blender.model import House, rules  # noqa: E402

EXAMPLES = os.path.join(REPO, "examples")
FIRST = "Crea una casa de 12 × 10 metros con dos habitaciones, salón, cocina, tejado a dos aguas y tres ventanas."
THEN = "Haz el salón un 20% más grande y mueve la cocina al lado este."
FIRST_EN = ("Create a 12 x 10 m house with two bedrooms, a living room, a kitchen, a gable roof and "
            "three windows.")
THEN_EN = "Make the living room 20% bigger and move the kitchen to the east side."


def run(text, h, lang):
    u = intents.understand(text, h, lang=lang, examples=EXAMPLES)
    assert u.question is None, u.question and u.question.text
    new, changes = cmds.execute(h, u.commands, EXAMPLES)
    return u, new, changes


def errors(h):
    return [(p.code, p.message) for p in rules.check(h) if p.severity == "error"]


def area(r):
    return float(r.width) * float(r.depth)


@pytest.mark.parametrize("first,then,lang,names", [
    (FIRST, THEN, 1, ("salon", "cocina", "dormitorio_1", "dormitorio_2")),
    (FIRST_EN, THEN_EN, 0, ("living", "kitchen", "bedroom_1", "bedroom_2")),
])
def test_the_mvp_sentences(first, then, lang, names):
    living, kitchen, bed1, bed2 = names
    u, h, changes = run(first, House.simple(), lang)
    assert u.commands == [dict({"action": "create_house", "width": 12.0, "depth": 10.0,
                                "layout": ["bedroom", "bedroom", "living", "kitchen"], "windows": 3},
                               **({"language": "es"} if lang else {}))]
    f = h.floor(0)
    assert (h.width, h.depth) == (12.0, 10.0) and h.roof.type == "gable" and len(h.floors) == 1
    assert sorted(r.name for r in f.rooms) == sorted(names)
    assert {r.name: r.kind for r in f.rooms} == {living: "living", kitchen: "kitchen", bed1: "bedroom",
                                                 bed2: "bedroom"}
    assert len(f.windows) == 3
    assert all(f.wall_map()[w.wall].exterior for w in f.windows)
    assert rules.check(h) == []  # no errors, no warnings
    assert f.room(kitchen).x == 0.0  # the kitchen starts on the west side

    before = area(f.room(living))
    u, h2, changes = run(then, h, lang)
    assert u.commands == [{"action": "scale_room", "name": living, "factor": 1.2},
                          {"action": "move_room", "name": kitchen, "side": "east"}]
    f = h2.floor(0)
    assert area(f.room(living)) / before == pytest.approx(1.2, abs=0.03)
    assert f.room(kitchen).x + f.room(kitchen).width == pytest.approx(h2.width)  # east side
    assert len(f.windows) == 3
    assert errors(h2) == [] and rules.check(h2) == []
    # the second sentence is one batch: one undo step brings the first house back
    history = cmds.History()
    history.push(h, cmds.label(u.commands))
    back, _ = history.back(h2)
    assert back.to_dict() == h.to_dict()


@pytest.mark.parametrize("text,lang,expected", [
    ("Haz el salón un 20 % más grande", 1, [{"action": "scale_room", "name": "salon", "factor": 1.2}]),
    ("haz la cocina un 10% más pequeña", 1, [{"action": "scale_room", "name": "cocina", "factor": 0.9}]),
    ("agranda el dormitorio 1 un 15 por ciento", 1, [{"action": "scale_room", "name": "dormitorio_1", "factor": 1.15}]),
    ("make the kitchen 10% smaller", 0, [{"action": "scale_room", "name": "cocina", "factor": 0.9}]),
    ("mueve la cocina al lado este", 1, [{"action": "move_room", "name": "cocina", "side": "east"}]),
    ("lleva el salón al este", 1, [{"action": "move_room", "name": "salon", "side": "east"}]),
    ("move the kitchen to the east", 0, [{"action": "move_room", "name": "cocina", "side": "east"}]),
    ("mueve la cocina 2 m al este", 1, [{"action": "move_room", "name": "cocina", "dx": 2.0, "dy": 0}]),
])
def test_percent_and_side_sentences(text, lang, expected):
    h = run(FIRST, House.simple(), 1)[1]
    u = intents.understand(text, h, lang=lang, examples=EXAMPLES)
    assert u.commands == expected


@pytest.mark.parametrize("text,lang,check", [
    ("Crea una casa de 14 x 11 con tres dormitorios, un baño, salón, cocina y comedor", 1,
     lambda h: {r.kind for r in h.floor(0).rooms} == {"bedroom", "bathroom", "living", "kitchen", "dining", "hall"}),
    ("Crea una casa de 10 x 8 con salón, cocina y un dormitorio", 1,
     lambda h: len(h.floor(0).rooms) == 3 and len(h.floor(0).windows) == 3),
    ("create a house with a living room, a kitchen and two bedrooms", 0,
     lambda h: [r.name for r in h.floor(0).rooms] == ["kitchen", "living", "bedroom_1", "bedroom_2"]),
])
def test_other_programmes_from_sentences(text, lang, check):
    u, h, _ = run(text, House.simple(), lang)
    assert check(h), [(r.name, r.kind) for r in h.floor(0).rooms]
    assert errors(h) == []


def test_a_house_size_in_a_create_sentence_is_not_a_room_resize():
    u, h, _ = run("Crea una casa de 12 × 10 metros con dos habitaciones", House.simple(), 1)
    assert u.commands == [{"action": "create_house", "width": 12.0, "depth": 10.0, "rooms": 2, "language": "es"}]
    assert errors(h) == []
