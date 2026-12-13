"""MCP server of blender-architecture: the interface of the agents (humans use the web editor).

    python3 mcp/server.py                       # stdio (a client starts it as a subprocess)
    python3 mcp/server.py --http 0.0.0.0:8765   # Streamable HTTP on http://<host>:8765/mcp

It is a thin layer (README section 17: MCP -> Python -> Blender). Each tool that changes the
house is a structured command (README section 20) run by `service/app/commands.py` on
`blender/model/edits.py`: checked against its schema, validated after each command, all or
nothing, one step of undo; the tool schemas are `service/app/tools.py`; `interpret` is the rule
parser of `service/app/intents.py`; `service/app/render.py` runs `build_house.py` in headless
Blender. Only the Python standard library: JSON-RPC 2.0 of MCP over newline-delimited stdio,
or over HTTP POST with JSON answers (no server-initiated stream, so GET /mcp is 405).

One house per client: stdio has one; over HTTP each session (Mcp-Session-Id) has its own.
With $EDITOR_ADDR (the live link of the web editor, blender/live.py) every new house is rebuilt
in the open Blender, and a change made there is taken before the next tool changes the house.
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

from app import commands, intents, tools  # noqa: E402
from blender import live  # noqa: E402
from blender.model import House, construction, edits  # noqa: E402
from blender.physics import acoustics, condensation, daylight, energy, energyplus  # noqa: E402
from blender.physics import materials as physics_materials  # noqa: E402
from app.render import Renderer, RenderError  # noqa: E402

VERSION = "1.0.0"
PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
log = logging.getLogger("mcp")

# The tools (and the structured commands, which are the tools that change the house) are
# described once, in service/app/tools.py.
TOOLS, TOOL = tools.TOOLS, tools.TOOL


def g(value):
    return ("%.2f" % float(value)).rstrip("0").rstrip(".")


class ToolError(Exception):
    """A tool that cannot do what it was asked: an MCP result with isError, not a protocol error."""


def check_arguments(tool, arguments):
    try:
        tools.check_arguments(tool["inputSchema"], arguments)
    except tools.ArgumentError as problem:
        raise ToolError(str(problem)) from None


class HouseSession:
    """One house of a client, its undo history, and the live editor.

    Every tool that changes the house is a structured command (README section 20) run by the
    executor (app/commands.py): checked, validated, all or nothing, one undo step."""

    def __init__(self, renderer, examples=None, editor=None, parser=None):
        self.renderer = renderer
        self.examples = examples or os.path.join(REPO, "examples")
        # editor: the live.Pusher of the web editor's Blender (blender/live.py), shared by every
        # session; None without $EDITOR_ADDR
        self.editor = editor
        self.parser = parser or intents.RuleParser()  # see intents.Parser: another one plugs in here
        # not through the setter: a new session does not replace the house of the editor; it
        # takes the editor's house before its first change (from_editor)
        self._house = House.simple(width=10.0, depth=8.0, floors=1, name="house")
        self._house.validate()
        self.history = commands.History()
        self.lock = threading.Lock()

    @property
    def house(self):
        return self._house

    @house.setter
    def house(self, value):
        # every change of the house goes through here (execute, undo, redo): the editor follows
        self._house = value
        if self.editor is not None:
            self.editor.push(value.to_dict())

    def from_editor(self):
        """Adopt the house of the live editor when it is not the one we sent (the house it opened
        with, or the user changed it in Blender: the add-on panel, Load JSON): one undo step,
        before a tool reads or changes the house. Return True if the house changed."""
        if self.editor is None:
            return False
        theirs = self.editor.pull()
        if theirs is None:
            return False
        self.editor.adopted(theirs)  # no need to send it back
        try:
            self.execute([{"action": "set_house_json", "house": theirs}])
        except commands.CommandError:
            return False
        return True

    def execute(self, batch):
        """Run structured commands, all or nothing (app/commands.py); one undo step.
        Return the list of changes; raise CommandError (the house stays) if one is refused."""
        house, changes = commands.execute(self.house, batch, self.examples)
        if house is not self.house:
            self.history.push(self.house, commands.label(batch))
            self.house = house
        return [c for done in changes for c in done]

    def undo_steps(self, steps=1):
        self.house, names = self.history.back(self.house, steps)
        return names

    def redo_steps(self, steps=1):
        self.house, names = self.history.forward(self.house, steps)
        return names

    def summary(self):
        h = self.house
        rooms = sum(len(f.rooms) for f in h.floors)
        return "%s x %s m, %d floor(s), %d room(s), %s" % (
            g(h.width), g(h.depth), len(h.floors), rooms, h.style)

    def call(self, name, arguments):
        tool = TOOL.get(name)
        if tool is None:
            raise KeyError(name)
        check_arguments(tool, arguments)
        with self.lock:
            try:
                self.from_editor()  # the house of the live editor, if it changed
                data = getattr(self, "tool_" + name)(**arguments)
            except commands.CommandError as error:
                raise ToolError(error.text()) from error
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
        data = {"summary": self.summary(), "house": self.house.to_dict(),
                "walls": edits.walls(self.house), "history": self.history.state()}
        if changes is not None:
            data["changes"] = changes
        return data

    def run(self, batch, render=None):
        """Structured commands on the house (one undo step), then the optional render."""
        data = self.state(self.execute(batch))
        if render:
            shot = self.tool_render_house(render)
            data["render"] = {k: shot[k] for k in ("quality", "seconds", "files")}
            data["_image"] = shot["_image"]
        return data

    def __getattr__(self, name):
        # tool_create_room, tool_add_window... -> the command {"action": "create_room", ...}
        if name.startswith("tool_") and name[5:] in tools.COMMAND_TOOLS:
            action = name[5:]
            return lambda render=None, **arguments: self.run([dict(arguments, action=action)], render)
        raise AttributeError(name)

    def tool_execute_commands(self, commands, render=None):
        data = self.run(commands, render)
        data["commands"] = commands
        return data

    def tool_interpret(self, text):
        return self.parser.understand(text, self.house, lang=intents.language(text),
                                      examples=self.examples).to_dict()

    def tool_get_house(self):
        return self.state()

    def tool_condensation_study(self):
        return dict({"summary": self.summary()}, **condensation.study(self.house))

    def tool_daylight_study(self):
        return dict({"summary": self.summary()}, **daylight.study(self.house))

    def tool_acoustic_study(self):
        return dict({"summary": self.summary()}, **acoustics.study(self.house))

    def tool_energy_study(self):
        return dict({"summary": self.summary()}, **energy.study(self.house))

    def tool_get_construction(self, materials=False):
        data = dict({"summary": self.summary()}, **construction.report(self.house))
        if materials:
            data["materials"] = physics_materials.table()
        return data

    def tool_undo(self, steps=1):
        names = self.undo_steps(steps)
        if not names:
            raise ToolError("there is nothing to undo")
        return self.state(["undone: " + ", ".join(names)])

    def tool_redo(self, steps=1):
        names = self.redo_steps(steps)
        if not names:
            raise ToolError("there is nothing to redo")
        return self.state(["redone: " + ", ".join(names)])

    def tool_render_house(self, quality="draft", include_image=True):
        result = self.renderer.render(self.house.to_json(), quality)
        files = {k: result[k] for k in ("png", "json", "blend", "glb") if result.get(k)}
        data = {"summary": self.summary(), "quality": quality,
                "seconds": round(result["seconds"], 1), "files": files}
        if include_image:
            with open(result["png"], "rb") as handle:
                data["_image"] = base64.b64encode(handle.read()).decode()
        return data

    def tool_animate_house(self, quality="draft", speed=1, evening=True):
        if not 0.5 <= float(speed) <= 4:
            raise ToolError("speed must be 0.5-4")
        result = self.renderer.animate(self.house.to_json(), quality, speed=float(speed),
                                       evening=bool(evening))
        return {"summary": self.summary(), "quality": quality,
                "seconds": round(result["seconds"], 1), "frames": int(result["frames"]),
                "fps": int(result["fps"]), "files": {"mp4": result["mp4"], "json": result["json"]}}

    def tool_export_energyplus(self, run=False):
        with self.renderer.lock:
            self.renderer.count += 1
            folder = os.path.join(self.renderer.work, "energyplus-%03d" % self.renderer.count)
        house = self.house
        data = {"summary": self.summary(), "zone": energy.study(house)["zone"], "run": None}
        if run:
            if not energyplus.available():
                raise ToolError("EnergyPlus is not installed here: docker compose --profile energyplus "
                                "run --rm energyplus python3 -m blender.physics.energyplus house.json --run")
            try:
                result = energyplus.run(house, folder)
            except RuntimeError as error:
                raise ToolError(str(error)) from error
            data["files"] = result.pop("files")
            data["run"] = result
        else:
            data["files"] = energyplus.export(house, folder)
        return data

    def tool_export_house(self, formats=("json", "blend", "glb")):
        formats = list(dict.fromkeys(formats)) or ["json"]
        if formats == ["json"]:
            with self.renderer.lock:
                self.renderer.count += 1
                run = os.path.join(self.renderer.work, "export-%03d" % self.renderer.count)
            os.makedirs(run, exist_ok=True)
            path = os.path.join(run, "house.json")
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(self.house.to_json())
            return {"summary": self.summary(), "files": {"json": path}}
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
                                  "headless Blender. Change it with the tools (create_house, "
                                  "create_room, add_window...) or with execute_commands (several "
                                  "structured commands, all or nothing); interpret shows what a "
                                  "sentence means as commands; undo/redo; render_house gives the "
                                  "PNG and the files. When the web editor runs, a human sees each "
                                  "change in Blender and can change the house there: the next "
                                  "tool starts from that house."}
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
    # $EDITOR_ADDR (docker-compose.yml, the Celaut service): the Blender of the web editor
    # follows the house of the tools
    editor = live.Pusher.from_env()

    def make_house():
        return HouseSession(renderer, examples, editor)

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
