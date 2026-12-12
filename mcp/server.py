"""MCP server of blender-architecture: the house of the chat as tools for an MCP client.

    python3 mcp/server.py                       # stdio (a client starts it as a subprocess)
    python3 mcp/server.py --http 0.0.0.0:8765   # Streamable HTTP on http://<host>:8765/mcp

It is a thin layer (README section 17: MCP -> Python -> Blender). The tools call the code of the
chat service, not a copy of it: `service/app/architect.py` changes and validates the house
(`Architect.change`, `load`, `revert`, the same checks and limits as a chat sentence) and
`service/app/render.py` runs `build_house.py` in headless Blender. Only the Python standard
library: JSON-RPC 2.0 of MCP over newline-delimited stdio, or over HTTP POST with JSON
answers (no server-initiated stream, so GET /mcp is 405).

One house per client: stdio has one; over HTTP each session (Mcp-Session-Id) has its own.
Renders go to WORK_DIR (docker-compose.yml: ./out/mcp/<date-time>/render-NNN/).
"""

import argparse
import base64
import json
import logging
import os
import sys
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.environ.get("REPO_DIR") or os.path.dirname(HERE)
for path in (os.path.join(REPO, "service"), REPO):
    if path not in sys.path:
        sys.path.insert(0, path)

from app import architect as arch  # noqa: E402
from blender.model import edits  # noqa: E402
from app.render import ANIMATION, QUALITY, Renderer, RenderError  # noqa: E402

VERSION = "0.2.0"
PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
log = logging.getLogger("mcp")

# -- the tools ----------------------------------------------------------------------------

NUMBER = {"type": "number"}
CHANGES = {
    "width": dict(NUMBER, description="Footprint along X in metres (5 to 40)."),
    "depth": dict(NUMBER, description="Footprint along Y in metres (5 to 40)."),
    "area": dict(NUMBER, description="Built area in m2 (20 to 1200), shared by the floors; "
                                     "ignored when width or depth is given."),
    "floors": {"type": "integer", "description": "Number of floors (1 to 4)."},
    "rooms": {"type": "integer", "description": "Lay out each floor again as a row of N rooms (1 to 8)."},
    "bedrooms": {"type": "integer", "description": "Lay out again: a living room (and a kitchen "
                                                   "with 2+ floors) and N bedrooms (1 to 8)."},
    "floor_height": dict(NUMBER, description="Height of each floor in metres (2.4 to 4.5)."),
    "roof_pitch": dict(NUMBER, description="Pitch of the gable roof in degrees (10 to 60)."),
    "style": {"type": "string", "enum": ["cottage", "medieval", "modern"]},
    "stone_walls": {"type": "boolean"},
    "trees": {"type": "integer", "description": "Trees around the house (0 to 60)."},
    "seed": {"type": "integer", "description": "Seed of the environment (another layout)."},
    "add_windows": {"type": "integer", "description": "Windows to add on the largest free walls."},
    "remove_windows": {"type": "integer", "description": "Windows to remove."},
    "name": {"type": "string", "description": "Name of the house: letters, digits, _ or -."},
}
HOUSE_OUT = {"type": "object", "properties": {
    "summary": {"type": "string"}, "changes": {"type": "array", "items": {"type": "string"}},
    "house": {"type": "object"},
    "walls": {"type": "array", "items": {"type": "object"},
              "description": "The walls (derived from the rooms): id, level, exterior, rooms, "
                             "length, start, end and how many windows and doors they have."},
    "render": {"type": "object", "description": "With render: quality, seconds and files."}},
    "required": ["summary", "house", "walls"]}
FILES_OUT = {"type": "object", "properties": {
    "summary": {"type": "string"}, "quality": {"type": "string"}, "seconds": {"type": "number"},
    "files": {"type": "object", "additionalProperties": {"type": "string"}}},
    "required": ["summary", "files"]}

ANIMATION_OUT = {"type": "object", "properties": {
    "summary": {"type": "string"}, "quality": {"type": "string"}, "seconds": {"type": "number"},
    "frames": {"type": "integer"}, "fps": {"type": "integer"},
    "files": {"type": "object", "additionalProperties": {"type": "string"}}},
    "required": ["summary", "files", "frames", "fps"]}

TOOLS = [
    {"name": "get_house", "title": "Get the house",
     "description": "The current house: a summary and its JSON model (mcp/schemas/house_schema.json).",
     "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
     "outputSchema": HOUSE_OUT, "annotations": {"readOnlyHint": True}},
    {"name": "create_house", "title": "Create a house",
     "description": "Start a new house: 10 x 8 m with one floor, or an example, then apply the "
                    "optional changes. The old house can come back with undo.",
     "inputSchema": {"type": "object", "properties": dict(
         {"example": {"type": "string", "enum": arch.EXAMPLES}}, **CHANGES),
         "additionalProperties": False},
     "outputSchema": HOUSE_OUT},
    {"name": "modify_house", "title": "Modify the house",
     "description": "Change the house. Every change is checked (House.validate) before it is "
                    "kept; if one fails, the house stays as it was and the tool returns an error.",
     "inputSchema": {"type": "object", "properties": CHANGES, "additionalProperties": False},
     "outputSchema": HOUSE_OUT},
    {"name": "set_house_json", "title": "Load a house JSON",
     "description": "Replace the house by a house model (the JSON of get_house or examples/*.json).",
     "inputSchema": {"type": "object", "properties": {"house": {"type": "object"}},
                     "required": ["house"], "additionalProperties": False},
     "outputSchema": HOUSE_OUT},
    {"name": "undo", "title": "Undo", "description": "Undo the last change of the house.",
     "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
     "outputSchema": HOUSE_OUT},
    {"name": "render_house", "title": "Render the house",
     "description": "Build the house in headless Blender and render it with Cycles on the CPU. "
                    "draft: 640x480, 8 samples (seconds); normal: 1024x768, 24; high: 1600x1200, 64. "
                    "Writes house.png, house.json, house.blend and house.glb; returns their paths "
                    "and the PNG.",
     "inputSchema": {"type": "object", "properties": {
         "quality": {"type": "string", "enum": list(QUALITY), "default": "draft"},
         "include_image": {"type": "boolean", "default": True}}, "additionalProperties": False},
     "outputSchema": FILES_OUT},
    {"name": "animate_house", "title": "Animate the construction",
     "description": "Render the construction of the house (README section 16) as an MP4 video: "
                    "foundations, walls course by course (stone by stone with stone walls), "
                    "windows, doors, the roof tiled from the eaves up, then the garden grows on "
                    "the bare earth and (evening, default true) the sun sets and the windows "
                    "light up. Cycles on the CPU; draft: 480x360, 4 samples, 24 fps (180-250 "
                    "frames, about 1.5 min on 8 CPUs); normal: 640x480, 8; high: 960x720, "
                    "16. speed 2 = half the frames. Writes house.mp4 and house.json.",
     "inputSchema": {"type": "object", "properties": {
         "quality": {"type": "string", "enum": list(ANIMATION), "default": "draft"},
         "speed": {"type": "number", "minimum": 0.5, "maximum": 4, "default": 1},
         "evening": {"type": "boolean", "default": True}},
         "additionalProperties": False},
     "outputSchema": ANIMATION_OUT},
    {"name": "export_house", "title": "Export the house",
     "description": "Write the house as files: json (no Blender), blend (Blender scene) and glb "
                    "(binary glTF). blend and glb come from a draft render.",
     "inputSchema": {"type": "object", "properties": {"formats": {
         "type": "array", "items": {"type": "string", "enum": ["json", "blend", "glb"]},
         "default": ["json", "blend", "glb"]}}, "additionalProperties": False},
     "outputSchema": FILES_OUT},
]
# -- the tools of README section 18: rooms, walls, openings, roof, environment ----------------
# They call blender.model.edits (the same functions as the sentences of the chat) through
# Architect.apply: the change is kept only if House.validate() passes, and undo goes back.

LEVEL = {"type": "integer", "minimum": 0, "description": "Floor level (0 = ground floor)."}
ROOM = {"type": "string", "description": "Room name (see house.floors[].rooms)."}
WALL = {"type": "string", "description": "Wall id, such as L0_living:south (see walls)."}
POSITION = dict(NUMBER, minimum=0, maximum=1,
                description="Along the wall: 0 = its start, 1 = its end (default: the middle "
                            "of its largest free part).")
RENDER = {"type": "string", "enum": list(QUALITY),
          "description": "Render the house after the change (as render_house) and return the PNG."}


def _tool(name, title, description, properties, required=()):
    properties = dict(properties, render=RENDER)
    schema = {"type": "object", "properties": properties, "additionalProperties": False}
    if required:
        schema["required"] = list(required)
    return {"name": name, "title": title, "description": description, "inputSchema": schema,
            "outputSchema": HOUSE_OUT}


ROOF = {"pitch": dict(NUMBER, description="Degrees, 10 to 60."),
        "overhang": dict(NUMBER, description="Metres past the walls, 0 to 2."),
        "thickness": dict(NUMBER, description="Metres, 0.05 to 0.5."),
        "ridge_axis": {"type": "string", "enum": ["auto", "x", "y"],
                       "description": "auto: along the longer side of the house."}}
MODEL_TOOLS = [
    _tool("delete_house", "Delete the house",
          "Throw the house away and start again from the default one (10 x 8 m, one floor). "
          "undo brings it back.", {}),
    # rooms
    _tool("create_room", "Create a room",
          "A new rectangular room. Without x and y it is built on to the east side of its floor. "
          "The footprint of the house grows to hold it; the new room must not overlap another.",
          {"name": dict(ROOM, description="Name: a letter, then letters, digits, _ or - "
                                          "(default room_N)."),
           "level": LEVEL, "x": dict(NUMBER, description="West side, metres (>= 0)."),
           "y": dict(NUMBER, description="South side, metres (>= 0)."),
           "width": dict(NUMBER, description="Along X, metres (1.5 to 40, default 4)."),
           "depth": dict(NUMBER, description="Along Y, metres (1.5 to 40, default 3).")}),
    _tool("delete_room", "Delete a room",
          "Remove a room (not the last one of its floor), with the doors and windows of the walls "
          "that go with it.", {"name": ROOM, "level": LEVEL}, ["name"]),
    _tool("resize_room", "Resize a room",
          "New width and/or depth; the south-west corner stays. Doors and windows keep their place.",
          {"name": ROOM, "level": LEVEL, "width": NUMBER, "depth": NUMBER}, ["name"]),
    _tool("move_room", "Move a room",
          "Move a room to (x, y) or by (dx, dy) metres. Doors and windows go with its walls.",
          {"name": ROOM, "level": LEVEL, "x": NUMBER, "y": NUMBER, "dx": NUMBER, "dy": NUMBER},
          ["name"]),
    # walls
    _tool("create_wall", "Create a wall",
          "A wall across a room, at x (it runs south-north) or at y (west-east): the room is split "
          "in two and the part east / north of the wall is a new room.",
          {"room": ROOM, "level": LEVEL, "x": NUMBER, "y": NUMBER,
           "name": dict(ROOM, description="Name of the new room (default <room>_2).")}, ["room"]),
    _tool("modify_wall", "Modify a wall",
          "offset: move the wall that many metres (+ = east for a south-north wall, north for a "
          "west-east one); the rooms on both sides follow. thickness (0.1 to 0.6 m) and height "
          "(2.4 to 4.5 m) are the ones of the whole floor of the wall.",
          {"wall": WALL, "offset": NUMBER, "thickness": NUMBER, "height": NUMBER}, ["wall"]),
    _tool("delete_wall", "Delete a wall",
          "Remove an interior wall: its two rooms become one (they must make a rectangle). "
          "Exterior walls close the house: move them, or delete their room.",
          {"wall": WALL}, ["wall"]),
    # openings
    _tool("add_window", "Add a window",
          "A window on a wall (default: the largest free part of an exterior wall).",
          {"wall": WALL, "position": POSITION, "width": NUMBER, "height": NUMBER,
           "sill": dict(NUMBER, description="Height of its bottom above the floor, metres.")}),
    _tool("remove_window", "Remove a window",
          "The window of the wall nearest to position (default: the last window of the house).",
          {"wall": WALL, "position": POSITION}),
    _tool("add_door", "Add a door",
          "A door on a wall (default: the largest free part of an exterior wall of the ground "
          "floor). On an interior wall it joins two rooms.",
          {"wall": WALL, "position": POSITION, "width": NUMBER, "height": NUMBER}),
    _tool("remove_door", "Remove a door",
          "The door of the wall nearest to position (default: the last door of the house).",
          {"wall": WALL, "position": POSITION}),
    # roof
    _tool("create_roof", "Create the roof",
          "A new roof over the whole house, with the default values for what is not given. Only "
          "gable roofs exist yet (README section 12).",
          dict({"type": {"type": "string", "enum": ["gable"]}}, **ROOF)),
    _tool("modify_roof", "Modify the roof", "Change some values of the roof.",
          dict({"type": {"type": "string", "enum": ["gable"]}}, **ROOF)),
    # environment
    _tool("create_terrain", "Create the terrain",
          "A new terrain (README section 14), with the default values for what is not given: "
          "size 50 m, resolution 64, relief 0.8 m, a path, grass, 10 rocks.",
          {"size": dict(NUMBER, description="Side of the terrain, metres (10 to 400)."),
           "resolution": {"type": "integer", "description": "Grid cells per side (8 to 256)."},
           "relief": dict(NUMBER, description="Height of the hills, metres (0 to 10)."),
           "path": {"type": "boolean"}, "grass": {"type": "boolean"},
           "rocks": {"type": "integer", "description": "0 to 500."},
           "garden": dict(NUMBER, description="Garden around the house, metres (0 to 30).")}),
    _tool("add_tree", "Add trees",
          "More trees in the garden (at most 60); where they stand comes from the seed.",
          {"count": {"type": "integer", "minimum": 1, "default": 1}}),
    _tool("add_vegetation", "Add vegetation",
          "Grass and flowers on or off (default on), and how many rocks and trees.",
          {"grass": {"type": "boolean"}, "rocks": {"type": "integer"},
           "trees": {"type": "integer"}}),
    _tool("add_path", "Add the path",
          "The path from the front door to the edge of the terrain (path false takes it away).",
          {"path": {"type": "boolean", "default": True}}),
]
_at = [t["name"] for t in TOOLS].index("create_house") + 1
TOOLS[_at:_at] = MODEL_TOOLS[:1]  # delete_house after create_house
_at = [t["name"] for t in TOOLS].index("undo") + 1
TOOLS[_at:_at] = MODEL_TOOLS[1:]  # then the model tools, before render / animate / export
TOOL = {t["name"]: t for t in TOOLS}
MODEL_NAMES = {t["name"] for t in MODEL_TOOLS} - {"delete_house"}
TYPES = {"number": (int, float), "integer": (int,), "string": (str,), "boolean": (bool,),
         "object": (dict,), "array": (list,)}


class ToolError(Exception):
    """A tool that cannot do what it was asked: an MCP result with isError, not a protocol error."""


def check_arguments(tool, arguments):
    schema = tool["inputSchema"]
    if not isinstance(arguments, dict):
        raise ToolError("arguments must be an object")
    for name in schema.get("required", []):
        if name not in arguments:
            raise ToolError("missing argument: %s" % name)
    for name, value in arguments.items():
        spec = schema["properties"].get(name)
        if spec is None:
            raise ToolError("unknown argument: %s" % name)
        kinds = TYPES[spec["type"]]
        if spec["type"] == "integer" and isinstance(value, float) and value.is_integer():
            value = arguments[name] = int(value)  # 2.0 from a client that has only numbers
        if isinstance(value, bool) and bool not in kinds or not isinstance(value, kinds):
            raise ToolError("%s must be of type %s" % (name, spec["type"]))
        if "enum" in spec and value not in spec["enum"]:
            raise ToolError("%s must be one of %s" % (name, ", ".join(spec["enum"])))
        if spec["type"] == "array":
            allowed = spec["items"].get("enum")
            if allowed and any(v not in allowed for v in value):
                raise ToolError("%s items must be among %s" % (name, ", ".join(allowed)))


class HouseSession:
    """One house of a client: an Architect of the chat (same rules), with no chat around it."""

    def __init__(self, renderer, examples=None):
        self.architect = arch.Architect(renderer, examples_dir=examples)
        self.renderer = renderer
        self.lock = threading.Lock()

    def call(self, name, arguments):
        tool = TOOL.get(name)
        if tool is None:
            raise KeyError(name)
        check_arguments(tool, arguments)
        with self.lock:
            try:
                data = getattr(self, "tool_" + name)(**arguments)
            except (ValueError, KeyError, TypeError) as error:  # ValidationError is a ValueError
                raise ToolError(str(error)) from error
            except RenderError as error:
                raise ToolError("the render failed: %s" % error) from error
        image = data.pop("_image", None)
        content = [{"type": "text", "text": json.dumps(data, indent=1)}]
        if image:
            content.append({"type": "image", "mimeType": "image/png", "data": image})
        return {"content": content, "structuredContent": data, "isError": False}

    def state(self, changes=None):
        a = self.architect
        data = {"summary": a.summary(), "house": a.house.to_dict(), "walls": edits.walls(a.house)}
        if changes is not None:
            data["changes"] = changes
        return data

    def edit(self, operation, render=None, **arguments):
        """One operation of blender.model.edits on the house, kept if the house validates."""
        changes = self.architect.apply(lambda h: [c for c in [operation(h, **arguments)] if c])
        data = self.state(changes)
        if render:
            shot = self.tool_render_house(render)
            data["render"] = {k: shot[k] for k in ("quality", "seconds", "files")}
            data["_image"] = shot["_image"]
        return data

    def tool_delete_house(self, render=None):
        return self.edit(lambda h: arch.new_house(h), render)

    def __getattr__(self, name):
        # tool_create_room, tool_add_window... -> blender.model.edits.create_room...
        if name.startswith("tool_") and name[5:] in MODEL_NAMES:
            operation = getattr(edits, name[5:])
            return lambda render=None, **arguments: self.edit(operation, render, **arguments)
        raise AttributeError(name)

    def tool_get_house(self):
        return self.state()

    def tool_create_house(self, example=None, **changes):
        return self.state(self.architect.change(example=example, new=not example, **changes))

    def tool_modify_house(self, **changes):
        return self.state(self.architect.change(**changes))

    def tool_set_house_json(self, house):
        self.architect.load(house)
        return self.state(["loaded"])

    def tool_undo(self):
        if not self.architect.revert():
            raise ToolError("there is nothing to undo")
        return self.state(["undone"])

    def tool_render_house(self, quality="draft", include_image=True):
        result = self.renderer.render(self.architect.house.to_json(), quality)
        files = {k: result[k] for k in ("png", "json", "blend", "glb") if result.get(k)}
        data = {"summary": self.architect.summary(), "quality": quality,
                "seconds": round(result["seconds"], 1), "files": files}
        if include_image:
            with open(result["png"], "rb") as handle:
                data["_image"] = base64.b64encode(handle.read()).decode()
        return data

    def tool_animate_house(self, quality="draft", speed=1, evening=True):
        if not 0.5 <= float(speed) <= 4:
            raise ToolError("speed must be 0.5-4")
        result = self.renderer.animate(self.architect.house.to_json(), quality, speed=float(speed),
                                       evening=bool(evening))
        return {"summary": self.architect.summary(), "quality": quality,
                "seconds": round(result["seconds"], 1), "frames": int(result["frames"]),
                "fps": int(result["fps"]), "files": {"mp4": result["mp4"], "json": result["json"]}}

    def tool_export_house(self, formats=("json", "blend", "glb")):
        formats = list(dict.fromkeys(formats)) or ["json"]
        if formats == ["json"]:
            with self.renderer.lock:
                self.renderer.count += 1
                run = os.path.join(self.renderer.work, "export-%03d" % self.renderer.count)
            os.makedirs(run, exist_ok=True)
            path = os.path.join(run, "house.json")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(self.architect.house.to_json())
            return {"summary": self.architect.summary(), "files": {"json": path}}
        data = self.tool_render_house("draft", include_image=False)
        missing = [f for f in formats if f not in data["files"]]
        if missing:
            raise ToolError("Blender did not write: %s" % ", ".join(missing))
        data["files"] = {f: data["files"][f] for f in formats}
        return data


# -- JSON-RPC 2.0 of MCP --------------------------------------------------------------------

def error(id_, code, message):
    return {"jsonrpc": "2.0", "id": id_, "error": {"code": code, "message": message}}


def handle(house, message):
    """One JSON-RPC message of the client -> the answer, or None for a notification/response."""
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
        return error(None, -32600, "invalid request")
    method, id_ = message.get("method"), message.get("id")
    if method is None:  # a response of the client (we send no requests): nothing to do
        return None
    if "id" not in message:  # a notification: notifications/initialized, cancelled, ...
        return None
    params = message.get("params") or {}
    if method == "initialize":
        asked = params.get("protocolVersion")
        result = {"protocolVersion": asked if asked in PROTOCOLS else PROTOCOLS[0],
                  "capabilities": {"tools": {"listChanged": False}},
                  "serverInfo": {"name": "blender-architecture", "title": "blender-architecture",
                                 "version": VERSION},
                  "instructions": "Design a small house (blender.model.House) and render it in "
                                  "headless Blender. Change it with create_house/modify_house; "
                                  "render_house gives the PNG and the files."}
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        try:
            result = house.call(params.get("name"), params.get("arguments") or {})
        except KeyError:
            return error(id_, -32602, "unknown tool: %s" % params.get("name"))
        except ToolError as problem:
            result = {"content": [{"type": "text", "text": str(problem)}], "isError": True}
    else:
        return error(id_, -32601, "method not found: %s" % method)
    return {"jsonrpc": "2.0", "id": id_, "result": result}


def answer(house, body):
    """A parsed body (one message or a batch) -> the answer body, or None."""
    if isinstance(body, list):
        out = [r for r in (handle(house, m) for m in body) if r is not None]
        return out or None
    return handle(house, body)


def serve_stdio(make_house, stdin=sys.stdin, stdout=sys.stdout):
    house = make_house()
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            body = json.loads(line)
        except ValueError:
            reply = error(None, -32700, "parse error")
        else:
            reply = answer(house, body)
        if reply is not None:
            stdout.write(json.dumps(reply) + "\n")
            stdout.flush()


class Handler(BaseHTTPRequestHandler):
    """Streamable HTTP (MCP 2025-03-26 and later) with JSON answers only."""

    server_version = "blender-architecture-mcp"
    protocol_version = "HTTP/1.1"
    make_house = None
    sessions = {}
    lock = threading.Lock()

    def log_message(self, fmt, *args):
        log.debug("%s " + fmt, self.address_string(), *args)

    def reply(self, status, body=None, headers=()):
        data = b"" if body is None else json.dumps(body).encode()
        self.send_response(status)
        if body is not None:
            self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data)

    def allowed(self):
        """Only /mcp, and no page of another site (DNS rebinding): Origin must be local."""
        if urlsplit(self.path).path != "/mcp":
            self.reply(404, error(None, -32600, "the endpoint is /mcp"))
            return False
        origin = self.headers.get("Origin")
        if origin and urlsplit(origin).hostname not in ("localhost", "127.0.0.1", "::1"):
            self.reply(403, error(None, -32600, "origin not allowed"))
            return False
        return True

    def do_GET(self):
        if self.allowed():
            self.reply(405, headers=[("Allow", "POST, DELETE")])

    def do_DELETE(self):
        if self.allowed():
            with self.lock:
                gone = self.sessions.pop(self.headers.get("Mcp-Session-Id", ""), None)
            self.reply(204 if gone else 404)

    def do_POST(self):
        if not self.allowed():
            return
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"null")
        except ValueError:
            return self.reply(400, error(None, -32700, "parse error"))
        messages = body if isinstance(body, list) else [body]
        starts = any(isinstance(m, dict) and m.get("method") == "initialize" for m in messages)
        sid = self.headers.get("Mcp-Session-Id")
        headers = []
        with self.lock:
            if starts:
                sid = uuid.uuid4().hex
                self.sessions[sid] = self.make_house()
                headers.append(("Mcp-Session-Id", sid))
            elif not sid:
                return self.reply(400, error(None, -32600, "Mcp-Session-Id header required"))
            house = self.sessions.get(sid)
        if house is None:
            return self.reply(404, error(None, -32600, "unknown session"))
        out = answer(house, body)
        if out is None:
            return self.reply(202, headers=headers)
        self.reply(200, out, headers)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--http", metavar="HOST:PORT", help="Streamable HTTP instead of stdio")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, stream=sys.stderr,
                        format="%(asctime)s %(name)s %(levelname)s %(message)s")
    # Outside a container: the build_house.py of this checkout, renders in ./out/mcp.
    renderer = Renderer(script=os.environ.get("BUILD_HOUSE") or os.path.join(REPO, "build_house.py"),
                        work=os.environ.get("WORK_DIR") or os.path.join(REPO, "out", "mcp"))
    os.makedirs(renderer.work, exist_ok=True)
    examples = os.path.join(REPO, "examples")

    def make_house():
        return HouseSession(renderer, examples)

    if not args.http:
        log.info("MCP on stdio; renders in %s", renderer.work)
        return serve_stdio(make_house)
    host, _, port = args.http.rpartition(":")
    Handler.make_house = staticmethod(make_house)
    server = ThreadingHTTPServer((host or "0.0.0.0", int(port)), Handler)
    server.daemon_threads = True
    log.info("MCP on http://%s:%s/mcp; renders in %s", host or "0.0.0.0", port, renderer.work)
    server.serve_forever()


if __name__ == "__main__":
    main()
