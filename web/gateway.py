"""The web of blender-architecture: Blender in the browser for humans (the agents use the MCP server).

One port (Python standard library only) gives the browser:

    GET  /                     the page (web/index.html): the 3D view to build the house with the
                               mouse (web/builder/), the Blender window of the editor one click
                               away, the command box and a panel of the renders and exports in ./out
    GET  /novnc/<path>         the noVNC of the editor: its files from NOVNC_DIR (the novnc
                               package, /usr/share/novnc; else proxied from websockify) and, with
                               Upgrade: websocket, the VNC stream of websockify (EDITOR_NOVNC,
                               host:port). So the page, Blender and the files share one port (a
                               Celaut slot, an ssh -L, a `nodo tunnel`) and the browser keeps its
                               connections: through a `nodo tunnel` each TCP connection is a new
                               stream that the node opens and charges
    POST /api/command          the command box: {"text": "añade una ventana a la cocina"} or
                               {"undo": 1} / {"redo": 1}, passed to the MCP server (POST /human
                               with $HUMAN_TOKEN): the rule parser (interpret), then the commands
                               (execute_commands) on the house of the active MCP session, which
                               the editor's Blender rebuilds
    GET  /builder/<file>       the 3D view of the page (web/builder/: plain ES modules) and
    GET  /vendor/<file>        its library (three.js, web/vendor/three/), gzipped
    GET  /api/house?since=v    the 3D view: the house of the active MCP session (POST /human
                               {"builder"}), its walls, path and trees, and its version; with
                               since = that version only {"same": true} (the view polls it)
    POST /api/build            the 3D view: {"commands": [structured commands]} made with the
                               mouse, or {"undo": 1} / {"redo": 1}: run by the MCP server's
                               executor on that house (one undo step each); the answer is the
                               canonical house, or why it was refused
    GET  /api/status           the live link of the editor's Blender (EDITOR_ADDR, blender/live.py)
                               and whether the MCP server (MCP_ADDR) is up
    GET  /api/files            the newest folders of ./out with their files (PNG, MP4, glTF, ...)
    GET  /out/<path>           a file of ./out (read only; byte ranges for the <video>) or a folder

    NOVNC_DIR=/usr/share/novnc EDITOR_ADDR=editor:9876 EDITOR_NOVNC=editor:6080 MCP_ADDR=mcp:8765 HUMAN_TOKEN=... \\
        OUT_DIR=./out WEB_PORT=8080 python3 web/gateway.py
"""

import gzip
import html
import json
import logging
import mimetypes
import os
import re
import socket
import sys
import threading
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)
from blender import live  # noqa: E402  (plain Python: the client of the live link)

RANGE = re.compile(r"bytes=(\d*)-(\d*)")
#: The files of a render, an animation or an export that the page lists.
SHOWN = (".png", ".mp4", ".glb", ".blend", ".json", ".idf", ".epw", ".csv", ".htm", ".html", ".err")
#: How many folders of ./out the page lists (the newest first).
FOLDERS = 30
#: Headers of one hop that a proxy does not pass on.
HOP = {"connection", "keep-alive", "proxy-connection", "transfer-encoding", "upgrade", "te", "trailer"}
#: The files of web/builder/ and web/vendor/ read so far: (path, mtime, size) -> (raw, gzipped).
STATIC = {}
log = logging.getLogger("web")


def env(name, default=""):
    return os.environ.get(name, default).strip()


def editor_status():
    """The ping of the live Blender (the editor), or why there is none."""
    address = env("EDITOR_ADDR")
    if not address:
        return {"ok": False, "error": "EDITOR_ADDR is not set"}
    try:
        return live.send(address, {"cmd": "ping"}, timeout=2.0)
    except (OSError, ValueError) as error:
        return {"ok": False, "error": str(error)}


def mcp_status():
    """Whether the MCP server listens (a TCP connection to MCP_ADDR), and its URL for the page."""
    address = env("MCP_ADDR")
    url = env("MCP_URL") or "http://localhost:8765/mcp"
    if not address:
        return {"ok": None, "url": url}
    try:
        with socket.create_connection(live.parse_address(address), timeout=1.0):
            return {"ok": True, "url": url}
    except OSError as error:
        return {"ok": False, "url": url, "error": str(error)}


def command(body, timeout=900):
    """The command box (and the 3D view) -> the MCP server (POST /human): (HTTP status, answer)."""
    address, token = env("MCP_ADDR"), env("HUMAN_TOKEN")
    if not address or not token:
        return 503, {"error": "the command box needs MCP_ADDR and HUMAN_TOKEN"}
    host, port = live.parse_address(address)
    request = urllib.request.Request("http://%s:%d/human" % (host, port), data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", "X-Human-Token": token})
    try:
        # a sentence may ask for a render ("render"): a draft takes seconds, a high one minutes
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return 200, json.loads(response.read())
    except urllib.error.HTTPError as problem:
        try:
            return problem.code, json.loads(problem.read())
        except ValueError:
            return problem.code, {"error": "the MCP server answered %d" % problem.code}
    except (OSError, ValueError) as problem:
        return 502, {"error": "the MCP server (%s) does not answer: %s" % (address, problem)}


def list_files(root, limit=FOLDERS):
    """The folders of ``root`` that hold shown files, the newest first, with their files."""
    folders = []
    for folder, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if not d.startswith((".", "__"))]
        shown = [f for f in files if f.lower().endswith(SHOWN) and not f.startswith(".")]
        if not shown:
            continue
        items, newest = [], 0.0
        for name in sorted(shown):
            path = os.path.join(folder, name)
            try:
                stat = os.stat(path)
            except OSError:
                continue
            newest = max(newest, stat.st_mtime)
            rel = os.path.relpath(path, root).replace(os.sep, "/")
            items.append({"name": name, "url": "/out/" + rel, "size": stat.st_size})
        if items:
            rel = os.path.relpath(folder, root).replace(os.sep, "/")
            folders.append({"folder": "" if rel == "." else rel, "time": newest, "files": items})
    folders.sort(key=lambda f: f["time"], reverse=True)
    return folders[:limit]


class Handler(BaseHTTPRequestHandler):
    server_version = "blender-architecture-web"
    protocol_version = "HTTP/1.1"
    out_dir = os.path.realpath(env("OUT_DIR", "/out"))

    def log_message(self, fmt, *args):
        log.debug("%s " + fmt, self.address_string(), *args)

    def reply(self, status, body, mime="application/json; charset=utf-8", headers=(), cache="no-store"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        elif isinstance(body, str):
            body = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path in ("/", "/index.html"):
            with open(os.path.join(HERE, "index.html"), "rb") as handle:
                return self.reply(200, handle.read(), "text/html; charset=utf-8")
        if path.startswith(("/builder/", "/vendor/")):
            return self.static(path)
        if path == "/api/house":  # the 3D view: the canonical house, or "same" for its version
            since = parse_qs(urlsplit(self.path).query).get("since", [None])[0]
            status, answer = command({"builder": {"since": since} if since else {}}, timeout=30)
            return self.reply(status, answer)
        if path == "/editor":  # the page of PR #20: Blender is the page now
            return self.reply(301, b"", headers=[("Location", "/")])
        if path == "/novnc" or path.startswith("/novnc/"):
            if self.headers.get("Upgrade", "").lower() != "websocket" and self.novnc_file(path):
                return None
            return self.proxy()
        if path == "/api/status":
            return self.reply(200, {"editor": editor_status(), "mcp": mcp_status()})
        if path == "/api/files":
            return self.reply(200, {"folders": list_files(self.out_dir)})
        if path.startswith("/out/"):
            return self.out_file(path)
        self.reply(404, {"error": "not found"})

    do_HEAD = do_GET

    def do_POST(self):
        path = self.path.split("?", 1)[0]
        if path not in ("/api/command", "/api/build"):
            return self.reply(404, {"error": "not found"})
        # only this page: a page of another site cannot send JSON here without a CORS preflight
        # (which gets no answer), and its Origin is not this host
        origin = self.headers.get("Origin")
        if origin and origin.split("://", 1)[-1].rstrip("/") != self.headers.get("Host", ""):
            return self.reply(403, {"error": "origin not allowed"})
        if not self.headers.get("Content-Type", "").startswith("application/json"):
            return self.reply(415, {"error": "send application/json"})
        try:
            size = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(size) if 0 < size <= 65536 else b"x")
        except ValueError:
            return self.reply(400, {"error": "a JSON object: {\"text\"} or {\"undo\": 1} or {\"redo\": 1}"})
        if not isinstance(body, dict):
            return self.reply(400, {"error": "a JSON object"})
        if path == "/api/build":  # the 3D view: structured commands made with the mouse, undo, redo
            status, answer = command({"builder": {k: body[k] for k in ("commands", "undo", "redo", "since")
                                                  if k in body}}, timeout=120)
            return self.reply(status, answer)
        status, answer = command({k: body[k] for k in ("text", "undo", "redo") if k in body})
        self.reply(status, answer)

    # -- the 3D view (web/builder/) and its libraries (web/vendor/) -----------------------------

    def static(self, path):
        """A file of web/builder/ or web/vendor/ (three.js): cached, gzipped once in memory."""
        root = os.path.realpath(HERE)
        target = os.path.realpath(os.path.join(root, unquote(path).lstrip("/")))
        allowed = tuple(os.path.join(root, d) + os.sep for d in ("builder", "vendor"))
        if not target.startswith(allowed) or not os.path.isfile(target) or os.sep + "tests" + os.sep in target:
            return self.reply(404, {"error": "not found"})
        mime = self.mime(target)
        if mime.startswith("text/") or mime == "application/javascript":
            mime += "; charset=utf-8"
        stat = os.stat(target)
        key = (target, stat.st_mtime_ns, stat.st_size)
        body = STATIC.get(key)
        if body is None:
            with open(target, "rb") as handle:
                raw = handle.read()
            body = STATIC[key] = (raw, gzip.compress(raw, 6))
        headers = [("Vary", "Accept-Encoding")]
        # web/builder/ changes with the code (dev/reload.py does not restart for it): revalidate
        cache = "max-age=86400" if "/vendor/" in target else "no-cache"
        if "gzip" in self.headers.get("Accept-Encoding", ""):
            return self.reply(200, body[1], mime, headers + [("Content-Encoding", "gzip")], cache=cache)
        self.reply(200, body[0], mime, headers, cache=cache)

    # -- noVNC of the editor -------------------------------------------------------------------

    def novnc_file(self, path):
        """Serve /novnc/<file> from NOVNC_DIR (kept connection, cached); False to proxy it."""
        root = env("NOVNC_DIR", "/usr/share/novnc")
        if not root or not os.path.isfile(os.path.join(root, "vnc.html")):
            return False
        root = os.path.realpath(root)
        rel = unquote(path[len("/novnc"):]).lstrip("/") or "vnc.html"
        target = os.path.realpath(os.path.join(root, rel))
        if not target.startswith(root + os.sep) or not os.path.isfile(target):
            self.reply(404, {"error": "not found"})
            return True
        with open(target, "rb") as handle:
            body = handle.read()
        mime = self.mime(target)
        if mime.startswith("text/") or mime in ("application/javascript", "image/svg+xml"):
            mime += "; charset=utf-8"
        self.reply(200, body, mime, cache="max-age=3600")
        return True

    def proxy(self):
        """/novnc/<path> -> http://EDITOR_NOVNC/<path>: one request, or a WebSocket kept open.

        The request goes on with "Connection: close" (or "Upgrade"), then the bytes of both
        sides are copied until one of them closes: the answer of websockify (HTTP/1.0 files)
        or the whole VNC stream."""
        address = env("EDITOR_NOVNC")
        if not address:
            return self.reply(503, {"error": "EDITOR_NOVNC is not set: no editor"})
        try:
            upstream = socket.create_connection(live.parse_address(address), timeout=5.0)
        except OSError as error:
            return self.reply(502, {"error": "the editor (noVNC at %s) is not running: %s" % (address, error)})
        upgrade = self.headers.get("Upgrade", "").lower() == "websocket"
        path = self.path[len("/novnc"):] or "/"
        if not path.startswith("/"):
            path = "/" + path
        lines = ["%s %s HTTP/1.1" % (self.command, path)]
        lines += ["%s: %s" % (k, v) for k, v in self.headers.items() if k.lower() not in HOP]
        lines += ["Upgrade: websocket", "Connection: Upgrade"] if upgrade else ["Connection: close"]
        self.close_connection = True
        try:
            upstream.sendall(("\r\n".join(lines) + "\r\n\r\n").encode("latin-1"))
            upstream.settimeout(None)
            client = self.connection
            client.settimeout(None)

            def up():  # browser -> editor (the rest of a body, the frames of the WebSocket)
                try:
                    while True:
                        data = self.rfile.read1(65536)
                        if not data:
                            break
                        upstream.sendall(data)
                except OSError:
                    pass
                finally:
                    try:
                        upstream.shutdown(socket.SHUT_WR)
                    except OSError:
                        pass

            threading.Thread(target=up, daemon=True).start()
            while True:  # editor -> browser
                data = upstream.recv(65536)
                if not data:
                    break
                client.sendall(data)
        except OSError:
            pass
        finally:
            upstream.close()
            try:
                self.connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    # -- ./out -----------------------------------------------------------------------------------

    def out_file(self, path):
        """A file of ./out, or a list of the entries of a folder of it."""
        root = self.out_dir
        target = os.path.realpath(os.path.join(root, unquote(path[len("/out/"):])))
        if target != root and not target.startswith(root + os.sep):
            return self.reply(404, {"error": "not found"})
        if os.path.isdir(target):
            if not path.endswith("/"):
                return self.reply(301, b"", headers=[("Location", path + "/")])
            rows = "".join('<li><a href="%s%s">%s%s</a></li>' % (
                html.escape(name), "/" if os.path.isdir(os.path.join(target, name)) else "",
                html.escape(name), "/" if os.path.isdir(os.path.join(target, name)) else "")
                for name in sorted(os.listdir(target), reverse=True))
            return self.reply(200, "<!doctype html><title>%s</title><h3>%s</h3><ul>%s</ul>" % (
                html.escape(path), html.escape(path), rows), "text/html; charset=utf-8")
        if not os.path.isfile(target):
            return self.reply(404, {"error": "not found"})
        with open(target, "rb") as handle:
            body = handle.read()
        name = os.path.basename(target)
        headers = [("Content-Disposition", 'inline; filename="%s"' % name), ("Accept-Ranges", "bytes")]
        # a <video> (the construction MP4) asks for byte ranges to seek; Safari needs them to play
        wanted = RANGE.fullmatch(self.headers.get("Range") or "")
        if wanted and (wanted.group(1) or wanted.group(2)) and body:
            first = int(wanted.group(1)) if wanted.group(1) else max(0, len(body) - int(wanted.group(2)))
            last = int(wanted.group(2)) if wanted.group(1) and wanted.group(2) else len(body) - 1
            last = min(last, len(body) - 1)
            if first > last:
                return self.reply(416, b"", self.mime(name), [("Content-Range", "bytes */%d" % len(body))])
            return self.reply(206, body[first:last + 1], self.mime(name),
                              headers + [("Content-Range", "bytes %d-%d/%d" % (first, last, len(body)))])
        self.reply(200, body, self.mime(name), headers)

    @staticmethod
    def mime(name):
        if name.endswith(".glb"):
            return "model/gltf-binary"
        if name.endswith(".blend"):
            return "application/x-blender"
        if name.endswith((".idf", ".epw", ".err")):
            return "text/plain; charset=utf-8"
        if name.endswith((".js", ".mjs")):  # a module script needs a JavaScript type
            return "application/javascript"
        if name.endswith(".css"):
            return "text/css"
        return mimetypes.guess_type(name)[0] or "application/octet-stream"


def main():
    logging.basicConfig(level=logging.INFO, stream=sys.stderr,
                        format="%(asctime)s %(name)s %(levelname)s %(message)s")
    port = int(env("WEB_PORT", "8080"))
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    server.daemon_threads = True
    log.info("web on http://localhost:%d: editor %s (noVNC %s), MCP %s, files %s", port,
             env("EDITOR_ADDR") or "-", env("EDITOR_NOVNC") or "-", env("MCP_ADDR") or "-",
             Handler.out_dir)
    server.serve_forever()


if __name__ == "__main__":
    main()
