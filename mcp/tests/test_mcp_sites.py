"""MCP tools of a site of many buildings (docs/MULTI_BUILDING.md): the new tools, the
``building`` argument, the active building, one history, the web view and the command box.
The tools of before are tested unchanged in test_mcp_server.py (a house = a site of one)."""

import importlib.util
import json
import os

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
spec = importlib.util.spec_from_file_location("ba_mcp_server_sites", os.path.join(REPO, "mcp", "server.py"))
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)
spec_t = importlib.util.spec_from_file_location("ba_mcp_tests_main", os.path.join(HERE, "test_mcp_server.py"))
main = importlib.util.module_from_spec(spec_t)
spec_t.loader.exec_module(main)

from blender.model import House  # noqa: E402
from blender.model.siteplan import SitePlan  # noqa: E402

EXAMPLES = os.path.join(REPO, "examples")


@pytest.fixture
def session(tmp_path):
    s = server.HouseSession(main.FakeRenderer(str(tmp_path)), EXAMPLES)
    s.execute([{"action": "create_house", "example": "cottage"}])
    return s


def call(session, tool, **arguments):
    reply = server.handle(session, {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                    "params": {"name": tool, "arguments": arguments}})
    return reply["result"]


def ok(session, tool, **arguments):
    result = call(session, tool, **arguments)
    assert not result["isError"], result["content"][0]["text"]
    return result["structuredContent"]


def test_a_house_is_a_site_of_one_building(session):
    assert ok(session, "list_buildings") == {"active": "b1", "count": 1, "buildings": [
        dict(ok(session, "list_buildings")["buildings"][0])]}
    house = ok(session, "get_house")
    assert "site" not in house and "building" not in house
    assert ok(session, "get_site")["site"] == house["house"]
    assert ok(session, "get_house", building="b1")["house"] == house["house"]


def test_add_select_edit_one_building_undo(session):
    cottage = ok(session, "get_house")["house"]
    added = ok(session, "add_building", side="north")
    assert added["building"] == "b2" and added["site"]["count"] == 2
    assert added["changes"] == ["building b2 (house): cottage, 10 x 8 m, north of cottage"]
    # the tools of before work on the active building (b2)
    ok(session, "add_window")
    b2 = ok(session, "get_house", building="b2")["house"]
    assert ok(session, "get_house", building="b1")["house"] == cottage
    # set_active_building: not an undo step
    history = session.history.state()["undo"]
    ok(session, "set_active_building", building="1")
    assert session.history.state()["undo"] == history and session.plan.active == "b1"
    ok(session, "create_room", side="east")
    assert ok(session, "get_house", building="b2")["house"] == b2
    assert session.history.state()["last"] == "b1: create_room"
    ok(session, "undo")
    assert ok(session, "get_house", building="b1")["house"] == cottage
    ok(session, "undo", steps=2)  # the window of b2, then the building
    assert ok(session, "list_buildings")["count"] == 1
    assert ok(session, "get_house")["house"] == cottage


def test_building_argument_and_errors(session):
    ok(session, "add_building", side="east")
    moved = ok(session, "move_building", building="b2", dx=5)
    assert moved["changes"][0].startswith("building b2 (house) moved to")
    bad = call(session, "add_window", building="b7")
    assert bad["isError"] and "no building 'b7'" in bad["content"][0]["text"]
    over = call(session, "move_building", building="b2", x=6, y=5)
    assert over["isError"] and "overlaps" in over["content"][0]["text"]
    ok(session, "rotate_building", building="b2", by=90)
    assert ok(session, "list_buildings")["buildings"][1]["rotation"] == 90
    ok(session, "execute_commands", commands=[{"action": "add_door", "building": "b1"},
                                              {"action": "add_window", "building": "b2"}])
    assert session.history.state()["last"] == "b1: add_door (+1)"


def test_studies_renders_and_exports_per_building(session):
    ok(session, "add_building", side="east")
    ok(session, "set_site", zone="D3", north=0)
    ok(session, "rotate_building", building="b2", by=90)
    a = ok(session, "daylight_study", building="b1")
    b = ok(session, "daylight_study", building="b2")
    assert a["summary"] != b["summary"]
    assert ok(session, "energy_study")["zone"] == ok(session, "energy_study", building="b1")["zone"]
    ok(session, "acoustic_study", building="b2")
    ok(session, "condensation_study")
    ok(session, "get_construction", building="1")
    # a render of one building is its house alone, with its own north
    ok(session, "render_house", building="b2", include_image=False)
    sent, _ = session.renderer.calls[-1]
    assert "buildings" not in sent and sent["site"]["north"] == 270 and sent["site"]["zone"] == "D3"
    # the whole site
    ok(session, "render_house", site=True, include_image=False)
    sent, _ = session.renderer.calls[-1]
    assert len(sent["buildings"]) == 2 and sent["site_plan"]["active"] == "b2"
    ok(session, "animate_house", site=True, building="b1")
    assert session.renderer.calls[-1][0]["site_plan"]["active"] == "b1"
    files = ok(session, "export_house", formats=["json"])["files"]
    assert "buildings" in json.load(open(files["json"]))
    files = ok(session, "export_house", formats=["json"], building="b1")["files"]
    assert json.load(open(files["json"]))["house"]["name"] == "cottage"


def test_check_house_of_a_site(session):
    ok(session, "add_building", side="east")
    ok(session, "move_building", building="b2", dx=-4)
    whole = ok(session, "check_house")
    codes = {p["code"] for p in whole["problems"]}
    assert "buildings_too_close" in codes
    mine = ok(session, "check_house", building="b1")
    assert all(p.get("building") == "b1" or p.get("other") == "b1" for p in mine["problems"])
    warned = ok(session, "move_building", building="b2", dx=1)
    assert "problems" in warned


def test_view_of_a_site(session):
    view = session.view()
    assert "site" not in view and view["environment"]["path"]
    session.execute([{"action": "add_building", "side": "east"}, {"action": "add_building", "copy": "b2"}])
    view = session.view()
    site = view["site"]
    assert site["active"] == "b3" and [b["id"] for b in site["buildings"]] == ["b1", "b2", "b3"]
    # each distinct house once, the active one not (it is view["house"])
    keys = {b["key"] for b in site["buildings"] if b["id"] != "b3"}
    assert set(site["houses"]) == keys
    env = view["environment"]
    assert env["paths"] and len(env["pads"]) == 2 and env["path"] == []
    assert view["house"]["house"]["name"] == session.house.name
    assert session.view(view["version"]) == dict(session.view(view["version"]), same=True)
    session.execute([{"action": "move_building", "building": "b1", "dx": -3}])
    assert session.view(view["version"]).get("same") is None  # another building moved


def test_command_box_speaks_of_buildings(session):
    out = session.command("añade otra casa al norte")
    assert out["error"] is None and out["changes"][0].startswith("building b2")
    out = session.command("en la casa 1, añade una ventana al salón")
    assert out["error"] is None and out["commands"][0]["building"] == "b1"
    out = session.command("trabaja en la casa 1")
    assert session.plan.active == "b1" and out["error"] is None
    out = session.command("mueve la casa 2 diez metros al este")
    assert out["error"] is None and out["commands"] == [{"action": "move_building", "building": "2", "dx": 10.0}]
    out = session.command("lista las casas")
    assert out["buildings"]["count"] == 2 and out["error"] is None
    out = session.command("copia la casa")
    assert out["error"] is None and len(session.plan.buildings) == 3
    out = session.command("borra la casa 3")
    assert out["error"] is None and len(session.plan.buildings) == 2


def test_editor_gets_the_site(tmp_path):
    class Editor:
        def __init__(self):
            self.pushed = []

        def push(self, house):
            self.pushed.append(house)

        def pull(self, mine=None, timeout=1.0):
            return None

        def settle(self, timeout=5.0):
            return True

        def adopted(self, house):
            pass

    editor = Editor()
    s = server.HouseSession(main.FakeRenderer(str(tmp_path)), EXAMPLES, editor)
    s.execute([{"action": "create_house", "example": "cottage"}])
    assert "buildings" not in editor.pushed[-1]
    s.execute([{"action": "add_building"}])
    assert len(editor.pushed[-1]["buildings"]) == 2
    s.undo_steps()
    assert editor.pushed[-1] == House.load(os.path.join(EXAMPLES, "cottage.json")).to_dict()
    assert SitePlan.from_dict(editor.pushed[-1]).single
