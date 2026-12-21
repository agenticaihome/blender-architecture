"""Scene property group driving the panel.

These are the *authoring* parameters (README section 26's ``create_house``).
They are deliberately a small subset - the full model is richer than what the
panel exposes, which is why Load JSON exists.
"""

from __future__ import annotations

import bpy
from bpy.props import (
    BoolProperty,
    EnumProperty,
    FloatProperty,
    IntProperty,
    StringProperty,
)
from bpy.types import PropertyGroup, Scene


_ROOMS = [("ANY", "(any)", "where it fits")]


def _room_items(self, context):
    """The rooms of the house in the scene, "level:name" (kept in a module list: Blender needs
    the strings of a dynamic enum to stay alive)."""
    global _ROOMS
    items = [("ANY", "(any)", "where it fits")]
    try:
        from ..geometry import generator
        site = generator.load_site(context.scene) if context and context.scene else None
    except Exception:  # noqa: BLE001  (a broken model: no rooms)
        site = None
    if site is not None:
        for f in sorted(site.house.floors, key=lambda f: f.level):
            for r in f.rooms:
                items.append(("%d:%s" % (f.level, r.name), "%s (floor %d)" % (r.name, f.level), ""))
    _ROOMS = items
    return _ROOMS


class AIG_HouseProperties(PropertyGroup):
    name: StringProperty(
        name="Name",
        description="Name of the house",
        default="house",
    )
    width: FloatProperty(
        name="Width",
        description="House footprint along X, in metres",
        default=10.0,
        min=2.0,
        soft_max=40.0,
        unit="LENGTH",
    )
    depth: FloatProperty(
        name="Depth",
        description="House footprint along Y, in metres",
        default=8.0,
        min=2.0,
        soft_max=40.0,
        unit="LENGTH",
    )
    floors: IntProperty(
        name="Floors",
        description="Number of storeys",
        default=1,
        min=1,
        max=4,
    )
    floor_height: FloatProperty(
        name="Floor Height",
        description="Height of one storey, in metres",
        default=2.8,
        min=2.0,
        soft_max=5.0,
        unit="LENGTH",
    )
    wall_thickness: FloatProperty(
        name="Wall Thickness",
        default=0.25,
        min=0.05,
        soft_max=1.0,
        unit="LENGTH",
    )
    roof_type: EnumProperty(
        name="Roof",
        description="Roof style (Milestone 1 implements gable only)",
        items=[("gable", "Gable (dos aguas)", "Two sloped planes meeting at a ridge")],
        default="gable",
    )
    roof_pitch: FloatProperty(
        name="Pitch",
        description="Roof pitch in degrees",
        default=35.0,
        min=5.0,
        max=85.0,
    )
    roof_overhang: FloatProperty(
        name="Overhang",
        default=0.5,
        min=0.0,
        soft_max=2.0,
        unit="LENGTH",
    )
    style: EnumProperty(
        name="Style",
        items=[
            ("cottage", "Cottage", "Sandstone walls, terracotta tiles, timber-framed gables"),
            ("medieval", "Medieval", "Grey stone walls, slate tiles, timber-framed gables"),
            ("modern", "Modern", "Plaster walls, dark tiles, single-pane windows"),
            ("fantasy", "Fantasy", "Pastel render, blue tiles, red door, teal frames, a steep roof"),
            ("scandinavian", "Scandinavian", "Falu red walls, white frames, black tiles, birch furniture"),
        ],
        default="cottage",
    )
    stone_walls: BoolProperty(
        name="Stone Walls",
        description=(
            "Real stones on the exterior walls, laid by Geometry Nodes "
            "(one mesh per wall)"
        ),
        default=False,
    )
    environment: BoolProperty(
        name="Environment",
        description="Also generate terrain and trees",
        default=True,
    )
    tree_count: IntProperty(name="Trees", default=6, min=0, max=60)
    seed: IntProperty(name="Seed", default=0, min=0)
    # -- the AI GLADE panel (blender/addon/glade.py) --------------------------------------------
    say: StringProperty(
        name="Say",
        description="A sentence in Spanish or English: \"añade un dormitorio al este\", "
                    "\"make the kitchen 1 m wider\", \"estilo medieval\", \"deshaz\"",
        default="",
    )
    target_room: EnumProperty(
        name="Room",
        description="The room the tool buttons work on (none: where it fits)",
        items=_room_items,
    )
    hub_url: StringProperty(
        name="MCP server",
        description="The MCP server the panel shares the house and its history with (empty: "
                    "$AIG_HUB_URL; none: this scene only)",
        default="",
    )
    repo_dir: StringProperty(
        name="Repository",
        description="Without an MCP server: the repository (its parser) for the sentences "
                    "(empty: $REPO_DIR)",
        subtype="DIR_PATH",
        default="",
    )
    json_path: StringProperty(
        name="JSON",
        description="House JSON file to load or save",
        subtype="FILE_PATH",
        default="",
    )


_CLASSES = (AIG_HouseProperties,)


def register() -> None:
    for cls in _CLASSES:
        bpy.utils.register_class(cls)
    Scene.aig_house = bpy.props.PointerProperty(type=AIG_HouseProperties)


def unregister() -> None:
    if hasattr(Scene, "aig_house"):
        del Scene.aig_house
    for cls in reversed(_CLASSES):
        bpy.utils.unregister_class(cls)
