"""The AI GLADE panel (README section 22): the house, a command box, tools, styles, buildings,
the rules, render and animation, in the sidebar (N) of the 3D viewport, tab AI GLADE.

Everything it changes goes the way of the web's command box (blender/addon/hub.py): with the
MCP server of the editor, the same parser, executor and history as the web page and the
agents (undo here takes back a change of the web too), and the house comes back through the
live link; without one, on this scene with a history of its own.
"""

from __future__ import annotations

import os
from typing import Dict, List, Optional

import bpy
from bpy.props import EnumProperty, IntProperty, StringProperty
from bpy.types import Operator, Panel

from . import hub as hub_mod

STYLES = ("cottage", "medieval", "modern", "fantasy", "scandinavian")
STYLE_NAMES = {"cottage": "Cottage", "medieval": "Medieval", "modern": "Moderna", "fantasy": "Fantasía",
               "scandinavian": "Nórdica"}
TOOLS = (("room", "Room", "MESH_PLANE"), ("window", "Window", "MESH_GRID"), ("door", "Door", "MESH_CUBE"),
         ("stair", "Stair", "IPO_CONSTANT"), ("terrace", "Terrace", "SNAP_FACE"))
#: The state of the panel (not saved with the file): the request running, the last answer, the
#: history (undo / redo counts), the problems of the last check, the last render.
STATE: Dict[str, object] = {"job": None, "answer": None, "history": None, "problems": None, "render": None,
                            "hub": None, "key": None, "refresh": None}


def _edits():
    from ..model import edits
    return edits


def terraces_supported() -> bool:
    return hasattr(_edits(), "add_terrace")


def hub(props=None):
    """The hub for the panel's settings (made again when they change)."""
    props = props or bpy.context.scene.aig_house
    key = (props.hub_url or os.environ.get("AIG_HUB_URL", ""), props.repo_dir)
    if STATE["hub"] is None or STATE["key"] != key:
        STATE["hub"] = hub_mod.make(props.hub_url, os.environ.get("HUMAN_TOKEN", ""), props.repo_dir)
        STATE["key"], STATE["history"] = key, None
    return STATE["hub"]


def site(scene=None):
    from ..geometry import generator
    return generator.load_site(scene or bpy.context.scene)


def house_json(scene=None) -> Optional[Dict]:
    s = site(scene)
    return s.to_dict() if s is not None else None


def summary(scene=None) -> List[str]:
    s = site(scene)
    if s is None:
        return ["No house yet: Generate House, or say \"crea una casa\""]
    h = s.house
    rooms = sum(len(f.rooms) for f in h.floors)
    out = [h.summary().split(", ")[0] + ", %d floor(s), %d room(s)" % (len(h.floors), rooms),
           "%d windows · %d doors · %d stairs%s · %s" % (
               sum(len(f.windows) for f in h.floors), sum(len(f.doors) for f in h.floors), len(h.stairs),
               " · %d terraces" % len(getattr(h, "terraces", []) or []) if terraces_supported() else "",
               h.style)]
    if not s.single:
        out.append("site: %d buildings, active %s" % (len(s.buildings), s.active))
    return out


def _redraw():
    for window in getattr(bpy.context.window_manager, "windows", []):
        for area in window.screen.areas:
            area.tag_redraw()


def apply(answer: Dict) -> None:
    """An answer arrived: a local hub's house goes into the scene (a remote one's comes through
    the live link); the problems are checked again."""
    STATE["answer"] = answer
    if answer.get("history") is not None:
        STATE["history"] = answer["history"]
    if answer.get("render"):
        files = answer["render"].get("files") or {}
        STATE["render"] = files.get("png") or next(iter(files.values()), None)
    data = answer.get("house")
    if data is not None and not getattr(STATE["hub"], "shared", False):
        from .. import live
        done = live.blender_handler()({"cmd": "set_house", "house": data})
        if not done.get("ok"):
            answer["error"] = done.get("error")
    if STATE["problems"] is not None:
        check()
    _redraw()


def _poll():
    job = STATE["job"]
    if job is None:
        return None
    if not job.done:
        return 0.15
    STATE["job"] = None
    apply(job.answer or {})
    return None


def start(fn, what: str, wait: bool = False) -> None:
    """A request of the hub in a thread; its answer is applied by a timer (or now: ``wait``,
    for scripts and tests)."""
    job = hub_mod.Job(fn, what)
    STATE["job"] = job
    if wait or bpy.app.background:
        job.thread.join()
        _poll()
    elif not bpy.app.timers.is_registered(_poll):
        bpy.app.timers.register(_poll, first_interval=0.1)


def check() -> List:
    from ..model import rules
    s = site()
    STATE["problems"] = [] if s is None else (rules.check(s.house) if s.single else rules.check_site(s))
    return STATE["problems"]


def run(commands: List[Dict], what: str) -> None:
    h = hub()
    data = house_json()
    start(lambda: h.run(commands, data), what)


# ---------------------------------------------------------------------------------------------
# operators
# ---------------------------------------------------------------------------------------------


class _Busy:
    @classmethod
    def poll(cls, context):
        return STATE["job"] is None


class AIG_OT_say(_Busy, Operator):
    bl_idname = "aig.say"
    bl_label = "Say"
    bl_description = ("Run the sentence of the command box (Spanish or English): the same parser and "
                      "executor as the web page, one undo step")

    text: StringProperty(name="Text", default="")

    def execute(self, context):
        props = context.scene.aig_house
        text = (self.text or props.say).strip()
        if not text:
            self.report({"WARNING"}, "write a sentence first")
            return {"CANCELLED"}
        h, data = hub(props), house_json(context.scene)
        start(lambda: h.say(text, data), text)
        return {"FINISHED"}


class AIG_OT_history(_Busy, Operator):
    bl_idname = "aig.history"
    bl_label = "Undo / Redo"
    bl_description = "Undo or redo the last change (shared with the web page and the agents through the MCP server)"

    direction: EnumProperty(items=[("undo", "Undo", ""), ("redo", "Redo", "")], default="undo")
    steps: IntProperty(default=1, min=1, max=20)

    def execute(self, context):
        h, data, steps = hub(context.scene.aig_house), house_json(context.scene), self.steps
        fn = h.undo if self.direction == "undo" else h.redo
        start(lambda: fn(data, steps), self.direction)
        return {"FINISHED"}


def _target(props):
    value = props.target_room
    if not value or ":" not in value:  # "ANY": where it fits
        return None, None
    level, name = value.split(":", 1)
    return name, int(level)


def tool_commands(kind: str, room: Optional[str], level: Optional[int]) -> List[Dict]:
    """The command of a tool button, with sensible defaults (the room chosen, else the house)."""
    at = {"room": room, "level": level} if room else {}
    if kind == "room":
        return [dict({"action": "create_room", "side": "east"}, **({"level": level} if level else {}))]
    if kind == "window":
        return [dict({"action": "add_window"}, **at)]
    if kind == "door":
        return [dict({"action": "add_door"}, **at)]
    if kind == "stair":
        return [dict({"action": "add_stair", "type": "straight"}, **at)]
    if kind == "terrace":
        return [dict({"action": "add_terrace", "door": True}, **({"room": room} if room else {}))]
    raise ValueError(kind)


class AIG_OT_tool(_Busy, Operator):
    bl_idname = "aig.tool"
    bl_label = "Add"
    bl_description = "Add a room (east side), a window, a door, a stair or a terrace (to the room chosen, else where it fits)"

    kind: EnumProperty(items=[(k, label, "") for k, label, _ in TOOLS], default="room")

    def execute(self, context):
        if self.kind == "terrace" and not terraces_supported():
            self.report({"WARNING"}, "this version has no terraces")
            return {"CANCELLED"}
        room, level = _target(context.scene.aig_house)
        run(tool_commands(self.kind, room, level), self.kind)
        return {"FINISHED"}


class AIG_OT_style(_Busy, Operator):
    bl_idname = "aig.style"
    bl_label = "Style"
    bl_description = "Dress the house in this style (walls, roof, windows, furniture): one undo step"

    style: EnumProperty(items=[(s, STYLE_NAMES[s], "") for s in STYLES], default="cottage")

    def execute(self, context):
        context.scene.aig_house.style = self.style
        run([{"action": "modify_house", "style": self.style}], "style " + self.style)
        return {"FINISHED"}


class AIG_OT_building(_Busy, Operator):
    bl_idname = "aig.building"
    bl_label = "Active building"
    bl_description = "Work on this building (the tools, the styles and the sentences change it)"

    building: StringProperty(default="")

    def execute(self, context):
        run([{"action": "set_active_building", "building": self.building}], "building " + self.building)
        return {"FINISHED"}


class AIG_OT_check(Operator):
    bl_idname = "aig.check"
    bl_label = "Check"
    bl_description = "The architectural rules on the house (blender/model/rules.py): errors, warnings"

    def execute(self, context):
        found = check()
        self.report({"INFO"}, "%d problem(s)" % len(found))
        _redraw()
        return {"FINISHED"}


def out_dir() -> str:
    path = os.environ.get("WORK_DIR") or os.path.join(bpy.app.tempdir or "/tmp", "ai_glade")
    os.makedirs(path, exist_ok=True)
    return path


class AIG_OT_render(_Busy, Operator):
    bl_idname = "aig.render"
    bl_label = "Render"
    bl_description = ("A draft render: by the MCP server when there is one (its files in out/), "
                      "else of this scene with Workbench")

    def execute(self, context):
        h = hub(context.scene.aig_house)
        if h.shared:
            start(lambda: h.say("render draft"), "render")
            return {"FINISHED"}
        scene = context.scene
        from ..geometry import generator
        if site(scene) is None:
            self.report({"WARNING"}, "no house to render")
            return {"CANCELLED"}
        if scene.camera is None:
            generator.setup_camera_and_light(site(scene).house, scene=scene)
        engine = scene.render.engine
        scene.render.engine = "BLENDER_WORKBENCH"
        scene.render.filepath = os.path.join(out_dir(), "ai_glade_render.png")
        try:
            bpy.ops.render.render(write_still=True)
        finally:
            scene.render.engine = engine
        STATE["render"] = scene.render.filepath
        _redraw()
        return {"FINISHED"}


class AIG_OT_animate(Operator):
    bl_idname = "aig.animate"
    bl_label = "Animate"
    bl_description = "The construction of the house on the timeline of this scene (README section 16), then play it"

    def execute(self, context):
        from ..animation import animate as animate_mod, timeline
        s = site(context.scene)
        if s is None or not s.single:
            self.report({"WARNING"}, "animate a house (one building)")
            return {"CANCELLED"}
        done = animate_mod.animate_house(s.house, context.scene, timeline.Timing(orbit=False))
        context.scene.frame_set(int(done["frame_start"]))
        STATE["answer"] = {"changes": ["construction: frames %d-%d at %d fps" % (
            done["frame_start"], done["frame_end"], done["fps"])]}
        if context.screen is not None and not context.screen.is_animation_playing:
            bpy.ops.screen.animation_play()
        _redraw()
        return {"FINISHED"}


class AIG_OT_hub_state(Operator):
    bl_idname = "aig.hub_state"
    bl_label = "Refresh"
    bl_description = "Ask the history (undo / redo) again"

    def execute(self, context):
        h = hub(context.scene.aig_house)
        start(h.state, "state")
        return {"FINISHED"}


# ---------------------------------------------------------------------------------------------
# panels
# ---------------------------------------------------------------------------------------------


class AIG_PT_glade_base:
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "AI GLADE"


class AIG_PT_glade(AIG_PT_glade_base, Panel):
    bl_idname = "AIG_PT_glade"
    bl_label = "AI GLADE"
    bl_order = 0

    def draw(self, context):
        layout = self.layout
        props = context.scene.aig_house
        box = layout.box()
        for i, text in enumerate(summary(context.scene)):
            box.label(text=text, icon="HOME" if i == 0 else "BLANK1")
        h = hub(props)
        box.label(text="shared with the web and the agents (MCP)" if h.shared else "this scene (no MCP server)",
                  icon="LINKED" if h.shared else "UNLINKED")
        row = layout.row(align=True)
        row.prop(props, "say", text="")
        row.operator("aig.say", text="", icon="PLAY")
        if STATE["job"] is not None:
            layout.label(text="working: %s" % STATE["job"].what, icon="SORTTIME")
        for icon, text in hub_mod.lines(STATE["answer"]):
            layout.label(text=text, icon=icon)
        history = STATE["history"] or {}
        row = layout.row(align=True)
        op = row.operator("aig.history", text="Undo (%d)" % history.get("undo", 0), icon="LOOP_BACK")
        op.direction = "undo"
        op = row.operator("aig.history", text="Redo (%d)" % history.get("redo", 0), icon="LOOP_FORWARDS")
        op.direction = "redo"
        row.operator("aig.hub_state", text="", icon="FILE_REFRESH")


class AIG_PT_glade_tools(AIG_PT_glade_base, Panel):
    bl_idname = "AIG_PT_glade_tools"
    bl_parent_id = "AIG_PT_glade"
    bl_label = "Tools"

    def draw(self, context):
        layout = self.layout
        layout.prop(context.scene.aig_house, "target_room", text="Room")
        grid = layout.grid_flow(columns=3, align=True)
        for kind, label, icon in TOOLS:
            if kind == "terrace" and not terraces_supported():
                continue
            grid.operator("aig.tool", text=label, icon=icon).kind = kind


class AIG_PT_glade_style(AIG_PT_glade_base, Panel):
    bl_idname = "AIG_PT_glade_style"
    bl_parent_id = "AIG_PT_glade"
    bl_label = "Style"

    def draw(self, context):
        s = site(context.scene)
        current = s.house.style if s is not None else context.scene.aig_house.style
        grid = self.layout.grid_flow(columns=3, align=True)
        for style in STYLES:
            grid.operator("aig.style", text=STYLE_NAMES[style], depress=(style == current)).style = style


class AIG_PT_glade_buildings(AIG_PT_glade_base, Panel):
    bl_idname = "AIG_PT_glade_buildings"
    bl_parent_id = "AIG_PT_glade"
    bl_label = "Buildings"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        s = site(context.scene)
        if s is None:
            self.layout.label(text="no house")
            return
        col = self.layout.column(align=True)
        for b in s.buildings:
            text = "%s  %s  (%g, %g)" % (b.id, b.house.name, round(b.x, 1), round(b.y, 1))
            col.operator("aig.building", text=text, depress=(b.id == s.active),
                         icon="HOME" if b.id == s.active else "BLANK1").building = b.id
        self.layout.label(text="add more: \"añade otra casa al este\"", icon="INFO")


class AIG_PT_glade_check(AIG_PT_glade_base, Panel):
    bl_idname = "AIG_PT_glade_check"
    bl_parent_id = "AIG_PT_glade"
    bl_label = "Check"

    def draw(self, context):
        layout = self.layout
        layout.operator("aig.check", icon="VIEWZOOM")
        found = STATE["problems"]
        if found is None:
            return
        if not found:
            layout.label(text="no problems", icon="CHECKMARK")
            return
        es = context.preferences.view.language.startswith("es")
        for p in found[:10]:
            layout.label(text=(p.es if es else p.message), icon="ERROR" if p.severity == "error" else "INFO")
        if len(found) > 10:
            layout.label(text="... %d more" % (len(found) - 10))


class AIG_PT_glade_render(AIG_PT_glade_base, Panel):
    bl_idname = "AIG_PT_glade_render"
    bl_parent_id = "AIG_PT_glade"
    bl_label = "Render & Animate"

    def draw(self, context):
        row = self.layout.row(align=True)
        row.operator("aig.render", icon="RENDER_STILL")
        row.operator("aig.animate", icon="RENDER_ANIMATION")
        if STATE["render"]:
            self.layout.label(text=os.path.basename(str(STATE["render"])), icon="IMAGE_DATA")


class AIG_PT_glade_settings(AIG_PT_glade_base, Panel):
    bl_idname = "AIG_PT_glade_settings"
    bl_parent_id = "AIG_PT_glade"
    bl_label = "Connection"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        props = context.scene.aig_house
        self.layout.prop(props, "hub_url")
        self.layout.prop(props, "repo_dir")


_CLASSES = (AIG_OT_say, AIG_OT_history, AIG_OT_tool, AIG_OT_style, AIG_OT_building, AIG_OT_check,
            AIG_OT_render, AIG_OT_animate, AIG_OT_hub_state,
            AIG_PT_glade, AIG_PT_glade_tools, AIG_PT_glade_style, AIG_PT_glade_buildings,
            AIG_PT_glade_check, AIG_PT_glade_render, AIG_PT_glade_settings)


#: Seconds between two reads of the shared history (undo / redo counts) while the panel works
#: through the MCP server: a change of the web or of an agent shows here too.
REFRESH = 4.0


def _refresh():
    """Read the history again (a cheap POST /human {}) in a thread of its own, so the buttons stay
    free; the counts change when the answer is in."""
    try:
        props = bpy.context.scene.aig_house
    except AttributeError:
        return REFRESH
    h = hub(props)
    if not h.shared:
        return REFRESH
    job = STATE.get("refresh")
    if job is not None and job.done:
        history = (job.answer or {}).get("history")
        if history is not None and history != STATE["history"]:
            STATE["history"] = history
            _redraw()
        STATE["refresh"] = job = None
    if job is None and STATE["job"] is None:
        STATE["refresh"] = hub_mod.Job(h.state, "history")
    return REFRESH


def register() -> None:
    for cls in _CLASSES:
        bpy.utils.register_class(cls)
    if not bpy.app.background and not bpy.app.timers.is_registered(_refresh):
        bpy.app.timers.register(_refresh, first_interval=2.0, persistent=True)


def unregister() -> None:
    for fn in (_poll, _refresh):
        if bpy.app.timers.is_registered(fn):
            bpy.app.timers.unregister(fn)
    for cls in reversed(_CLASSES):
        bpy.utils.unregister_class(cls)
    STATE.update(job=None, answer=None, history=None, problems=None, render=None, hub=None, key=None,
                 refresh=None)
