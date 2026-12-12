"""Tiny helpers to build node trees (shaders and Geometry Nodes) from Python.

Blender node sockets share names ("Value", "Min", "Result"...) and only some of
them are enabled for the node's current data type, so sockets are looked up by
name among the *enabled* ones, optionally by type. Values passed as inputs can
be plain Python values (set as the default value) or output sockets (linked).

    g = Graph(tree)
    noise = g.node("ShaderNodeTexNoise", Vector=coords, Scale=4.0)
    mixed = g.math("MULTIPLY", g.out(noise, "Factor"), 0.5)
"""

from __future__ import annotations

from typing import Any, Optional

import bpy

#: Socket types of the ``type`` argument, by short name.
TYPES = {
    "float": "VALUE",
    "int": "INT",
    "bool": "BOOLEAN",
    "vector": "VECTOR",
    "color": "RGBA",
    "geometry": "GEOMETRY",
    "rotation": "ROTATION",
    "shader": "SHADER",
}


def _enabled(socket) -> bool:
    return bool(getattr(socket, "enabled", True)) and not getattr(socket, "is_unavailable", False)


def socket(sockets, key, kind: Optional[str] = None):
    """Find a socket by index, identifier or name (enabled ones first)."""
    if isinstance(key, int):
        live = [s for s in sockets if _enabled(s)]
        return live[key]
    wanted = TYPES.get(kind, kind) if kind else None
    for strict in (True, False):
        for s in sockets:
            if s.identifier != key and s.name != key:
                continue
            if strict and not _enabled(s):
                continue
            if wanted and s.type != wanted:
                continue
            return s
    raise KeyError(f"no socket {key!r} ({kind or 'any'}) in {[s.identifier for s in sockets]}")


class Graph:
    """Wraps a node tree; every helper returns a node or an output socket."""

    def __init__(self, tree):
        self.tree = tree
        self.nodes = tree.nodes
        self.links = tree.links
        self._column = 0

    # -- generic -------------------------------------------------------------
    def node(self, idname: str, props: Optional[dict] = None, **inputs: Any):
        node = self.nodes.new(idname)
        node.location = (self._column * 180, 0)
        self._column += 1
        for name, value in (props or {}).items():
            setattr(node, name, value)
        for name, value in inputs.items():
            self.set(node, name.replace("__", " "), value)
        return node

    def set(self, node, name, value, kind: Optional[str] = None):
        target = socket(node.inputs, name, kind)
        self.feed(target, value)
        return node

    def feed(self, target, value) -> None:
        if value is None:
            return
        if isinstance(value, bpy.types.NodeSocket):
            self.links.new(value, target)
        elif isinstance(value, bpy.types.Node):
            self.links.new(socket(value.outputs, 0), target)
        else:
            target.default_value = value

    @staticmethod
    def out(node, key=0, kind: Optional[str] = None):
        return socket(node.outputs, key, kind)

    # -- maths -----------------------------------------------------------------
    def math(self, op: str, a=None, b=None, c=None):
        node = self.node("ShaderNodeMath", {"operation": op})
        for index, value in enumerate((a, b, c)):
            if value is not None:
                self.feed(node.inputs[index], value)
        return node.outputs[0]

    def vmath(self, op: str, a=None, b=None, scale=None):
        node = self.node("ShaderNodeVectorMath", {"operation": op})
        self.feed(node.inputs[0], a)
        self.feed(node.inputs[1], b)
        if scale is not None:
            self.feed(socket(node.inputs, "Scale"), scale)
        kind = "float" if op in ("DOT_PRODUCT", "LENGTH", "DISTANCE") else "vector"
        return self.out(node, 0 if kind == "vector" else "Value", kind)

    def xyz(self, x=0.0, y=0.0, z=0.0):
        return self.out(self.node("ShaderNodeCombineXYZ", X=x, Y=y, Z=z))

    def split(self, vector):
        node = self.node("ShaderNodeSeparateXYZ", Vector=vector)
        return node.outputs[0], node.outputs[1], node.outputs[2]

    def random(self, kind: str, low, high, seed=0, id_=None):
        """Random Value; ``kind`` is FLOAT, FLOAT_VECTOR, INT or BOOLEAN."""
        node = self.node("FunctionNodeRandomValue", {"data_type": kind})
        short = {"FLOAT": "float", "FLOAT_VECTOR": "vector", "INT": "int", "BOOLEAN": "bool"}[kind]
        if kind != "BOOLEAN":
            self.set(node, "Min", low, short)
            self.set(node, "Max", high, short)
        self.set(node, "Seed", seed)
        if id_ is not None:
            self.set(node, "ID", id_)
        return self.out(node, "Value", short)

    def mix_color(self, factor, a, b, blend: str = "MIX"):
        node = self.node("ShaderNodeMix", {"data_type": "RGBA", "blend_type": blend})
        self.set(node, "Factor", factor, "float")
        self.set(node, "A", a, "color")
        self.set(node, "B", b, "color")
        return self.out(node, "Result", "color")

    def ramp(self, factor, stops):
        """Colour ramp; ``stops`` is a list of ``(position, rgba)``."""
        node = self.node("ShaderNodeValToRGB")
        elements = node.color_ramp.elements
        while len(elements) > len(stops):
            elements.remove(elements[-1])
        while len(elements) < len(stops):
            elements.new(1.0)
        for element, (position, color) in zip(elements, stops):
            element.position = position
            element.color = color
        self.feed(node.inputs[0], factor)
        return self.out(node, "Color")


def new_geometry_group(name: str):
    """A Geometry Nodes group with a Geometry input and output (replaced if present)."""
    old = bpy.data.node_groups.get(name)
    if old is not None:
        bpy.data.node_groups.remove(old)
    tree = bpy.data.node_groups.new(name, "GeometryNodeTree")
    tree.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    tree.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    return tree


def add_input(tree, name: str, socket_type: str, default=None, low=None, high=None):
    item = tree.interface.new_socket(name, in_out="INPUT", socket_type=socket_type)
    if default is not None:
        item.default_value = default
    if low is not None:
        item.min_value = low
    if high is not None:
        item.max_value = high
    return item


def set_modifier_input(modifier, name: str, value) -> bool:
    """Set a Geometry Nodes modifier input by its interface name."""
    for item in modifier.node_group.interface.items_tree:
        if getattr(item, "in_out", None) == "INPUT" and item.name == name:
            modifier[item.identifier] = value
            return True
    return False


def get_modifier_input(modifier, name: str):
    for item in modifier.node_group.interface.items_tree:
        if getattr(item, "in_out", None) == "INPUT" and item.name == name:
            return modifier[item.identifier]
    raise KeyError(name)


def new_material(name: str):
    """A material with an empty node tree (except the output), replaced if present."""
    mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.node_tree.nodes.clear()
    return mat


def principled(g: Graph, color, roughness=0.8, normal=None, **extra):
    """Principled BSDF wired to a Material Output; returns the BSDF node."""
    bsdf = g.node("ShaderNodeBsdfPrincipled")
    g.set(bsdf, "Base Color", color)
    g.set(bsdf, "Roughness", roughness)
    if normal is not None:
        g.set(bsdf, "Normal", normal)
    for name, value in extra.items():
        try:
            g.set(bsdf, name.replace("_", " "), value)
        except KeyError:
            pass
    output = g.node("ShaderNodeOutputMaterial")
    g.links.new(bsdf.outputs[0], output.inputs["Surface"])
    return bsdf


def bump(g: Graph, height, strength=0.3, distance=0.02):
    node = g.node("ShaderNodeBump", Strength=strength, Distance=distance, Height=height)
    return g.out(node, "Normal")
