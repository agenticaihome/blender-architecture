"""The way of the AI GLADE panel (blender/addon/hub.py) without an MCP server: this scene's house
with the repository's parser, or the add-on's model alone. (With the MCP server:
mcp/tests/test_mcp_server.py::test_the_glade_panel_shares_the_history_with_the_web.)"""

import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)

from blender.model import House  # noqa: E402

# blender/addon/__init__.py imports bpy: load hub.py alone, as a module of blender.addon
_spec = importlib.util.spec_from_file_location("blender.addon.hub", os.path.join(REPO, "blender", "addon", "hub.py"))
hub = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(hub)


def cottage():
    return House.load(os.path.join(REPO, "examples", "cottage.json")).to_dict()


def rooms(data):
    return [r["name"] for f in data["floors"] for r in f["rooms"]]


def test_make_picks_the_mcp_server_when_there_is_an_address(monkeypatch):
    monkeypatch.delenv("AIG_HUB_URL", raising=False)
    assert isinstance(hub.make(), hub.LocalHub) and not hub.make().shared
    monkeypatch.setenv("AIG_HUB_URL", "http://mcp:8765/")
    monkeypatch.setenv("HUMAN_TOKEN", "t")
    remote = hub.make()
    assert isinstance(remote, hub.RemoteHub) and remote.shared and remote.url == "http://mcp:8765"
    assert remote.token == "t"
    gone = hub.RemoteHub("http://127.0.0.1:9", "t", timeout=2).say("hola")
    assert gone["error"].startswith("no MCP server at")


def test_local_sentences_with_the_repository_one_undo_step_each():
    local = hub.LocalHub(REPO)
    house = cottage()
    said = local.say("añade un dormitorio al este", house)
    assert said["error"] is None and said["house"] and "dormitorio_2" in rooms(said["house"])
    assert said["commands"][0]["action"] == "create_room"
    assert said["history"] == {"undo": 1, "redo": 0, "last": "create_room", "next": None}
    back = local.undo(said["house"])
    assert back["house"] == house and back["history"]["redo"] == 1
    again = local.redo(back["house"])
    assert again["house"] == said["house"]
    asked = local.say("pon ventanas en el salón", house)
    assert asked["question"] and asked["house"] is None
    bad = local.say("pon el tejado a 90 grados", house)
    assert bad["error"] and bad["house"] is None
    undone = local.say("deshaz", said["house"])
    assert undone["house"] == house


def test_local_tool_buttons_with_the_model_alone():
    local = hub.LocalHub("/nonexistent")
    assert local.service() is None
    house = cottage()
    done = local.run([{"action": "add_window", "room": "salon"}, {"action": "modify_house", "style": "modern"}], house)
    assert done["error"] is None and done["house"]["house"]["style"] == "modern"
    assert sum(len(f["windows"]) for f in done["house"]["floors"]) == sum(len(f["windows"]) for f in house["floors"]) + 1
    assert done["history"]["last"] == "add_window (+1)"
    refused = local.run([{"action": "modify_roof", "pitch": 90}], house)
    assert refused["error"].startswith("command 1 (modify_roof)") and refused["house"] is None
    assert local.say("añade una ventana", house)["error"].startswith("sentences need")
    assert local.run([{"action": "create_room"}], None)["error"].startswith("there is no house")


def test_the_lines_of_an_answer():
    assert hub.lines(None) == []
    out = hub.lines({"error": "no", "changes": ["a"], "notes": [["n", "n_es"]],
                     "question": {"text": ["Which?", "¿Cuál?"], "options": [{"label": "1", "say": "pon 1"}]},
                     "warnings": [{"severity": "error", "message": "w"}]})
    assert out == [("ERROR", "no"), ("QUESTION", "Which?"), ("DOT", "pon 1"), ("CHECKMARK", "a"),
                   ("INFO", "n"), ("ERROR", "w")]
