"""The AI GLADE panel in Blender (blender/addon/glade.py), without an MCP server: the buttons,
the command box (with the repository's parser), undo / redo, styles, the rules, render,
animation, and every panel drawn. Run by tests/run_in_blender.py."""

from __future__ import annotations

import os
import sys
import types

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from blender import addon  # noqa: E402
from blender.addon import glade  # noqa: E402
from blender.geometry import generator  # noqa: E402
from blender.model import House  # noqa: E402

ICONS = set(bpy.types.UILayout.bl_rna.functions["label"].parameters["icon"].enum_items.keys())


class FakeLayout:
    """Records what a panel draws; checks every icon is one of Blender's."""

    def __init__(self, log):
        self.log = log

    def _icon(self, kw):
        icon = kw.get("icon")
        assert icon is None or icon in ICONS, "no icon %r" % icon

    def label(self, text="", icon=None, **kw):
        self._icon({"icon": icon})
        self.log.append(("label", text))

    def operator(self, idname, text="", icon=None, **kw):
        self._icon({"icon": icon})
        assert hasattr(bpy.ops.aig, idname.split(".")[1]) or idname.startswith("aig.") is False, idname
        self.log.append(("operator", idname, text))
        return type("Props", (), {})()

    def prop(self, data, name, **kw):
        assert hasattr(data, name), name
        self.log.append(("prop", name))

    def row(self, **kw):
        return self

    column = box = row

    def grid_flow(self, **kw):
        return self

    def separator(self, **kw):
        pass


def draw_all(context):
    log = []
    for cls in (glade.AIG_PT_glade, glade.AIG_PT_glade_tools, glade.AIG_PT_glade_style,
                glade.AIG_PT_glade_buildings, glade.AIG_PT_glade_check, glade.AIG_PT_glade_render,
                glade.AIG_PT_glade_settings):
        cls.draw(types.SimpleNamespace(layout=FakeLayout(log)), context)  # (a Panel is not made by hand)
    return log


def _setup():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    try:
        addon.register()
    except (ValueError, RuntimeError):  # already registered by an earlier test
        pass
    scene = bpy.context.scene
    props = scene.aig_house
    props.hub_url, props.repo_dir, props.environment = "", REPO, False
    os.environ.pop("AIG_HUB_URL", None)
    glade.STATE.update(job=None, answer=None, history=None, problems=None, render=None, hub=None, key=None)
    house = House.load(os.path.join(REPO, "examples", "cottage.json"))
    generator.generate_house(house, scene=scene, environment=False)
    return scene, props


def rooms(scene):
    return [r.name for f in generator.load_model(scene).floors for r in f.rooms]


def test_glade_panel_buttons_command_box_and_undo_on_this_scene():
    scene, props = _setup()
    log = draw_all(bpy.context)
    assert ("label", "this scene (no MCP server)") in log
    assert any(e[0] == "operator" and e[1] == "aig.say" for e in log)
    texts = [e[2] for e in log if e[0] == "operator" and e[1] == "aig.style"]
    assert texts == ["Cottage", "Medieval", "Moderna", "Fantasía", "Nórdica"]

    before = len(scene.objects)
    assert "FINISHED" in bpy.ops.aig.tool(kind="room")
    assert len(rooms(scene)) == 4 and len(scene.objects) > before
    assert glade.STATE["history"]["undo"] == 1

    props.target_room = "0:salon"
    windows = sum(len(f.windows) for f in generator.load_model(scene).floors)
    bpy.ops.aig.tool(kind="window")
    assert sum(len(f.windows) for f in generator.load_model(scene).floors) == windows + 1

    props.say = "añade un dormitorio al norte"
    bpy.ops.aig.say()
    assert glade.STATE["answer"]["error"] is None, glade.STATE["answer"]
    assert "dormitorio_2" in rooms(scene)

    bpy.ops.aig.style(style="medieval")
    assert generator.load_model(scene).style == "medieval"
    assert glade.STATE["history"]["undo"] == 4

    bpy.ops.aig.history(direction="undo", steps=2)
    assert generator.load_model(scene).style == "cottage" and "dormitorio_2" not in rooms(scene)
    bpy.ops.aig.history(direction="redo")
    assert "dormitorio_2" in rooms(scene)
    log = draw_all(bpy.context)
    assert ("operator", "aig.history", "Undo (3)") in log and ("operator", "aig.history", "Redo (1)") in log

    props.say = "pon el tejado a 90 grados"
    bpy.ops.aig.say()
    assert glade.STATE["answer"]["error"]  # refused: the house stays
    assert ("label", glade.STATE["answer"]["error"]) in draw_all(bpy.context)


def test_glade_panel_check_render_animate_and_buildings():
    scene, props = _setup()
    bpy.ops.aig.check()
    assert {p.code for p in glade.STATE["problems"]} == {"room_unreachable"}  # the cottage: no inner doors
    log = draw_all(bpy.context)
    assert any(e[0] == "label" and "ninguna puerta" in e[1] or "no door" in e[1] for e in log if e[0] == "label")
    bpy.ops.aig.render()
    assert os.path.getsize(glade.STATE["render"]) > 0
    bpy.ops.aig.animate()
    assert scene.frame_end > scene.frame_start + 10
    assert any(obj.animation_data for obj in scene.objects)
    # a site of two buildings: the panel lists them, a click makes one active
    props.say = "añade otra casa al este"
    bpy.ops.aig.say()
    assert glade.STATE["answer"]["error"] is None, glade.STATE["answer"]
    site = generator.load_site(scene)
    assert len(site.buildings) == 2
    log = draw_all(bpy.context)
    assert sum(1 for e in log if e[0] == "operator" and e[1] == "aig.building") == 2
    bpy.ops.aig.building(building="b1")
    assert generator.load_site(scene).active == "b1"
    addon.unregister()
