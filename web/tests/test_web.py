"""Tests of the web (web/gateway.py): the page, ./out, the status and the noVNC proxy.

    python3 -m pytest web/tests -q
"""

import importlib.util
import json
import os
import re
import socket
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.dirname(HERE)

spec = importlib.util.spec_from_file_location("ba_web_gateway", os.path.join(WEB, "gateway.py"))
gateway = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gateway)


@pytest.fixture
def out(tmp_path, monkeypatch):
    root = tmp_path / "out"
    root.mkdir()
    monkeypatch.setattr(gateway.Handler, "out_dir", os.path.realpath(str(root)))
    return root


@pytest.fixture(scope="module")
def web():
    server = ThreadingHTTPServer(("127.0.0.1", 0), gateway.Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield "http://127.0.0.1:%d" % server.server_address[1]
    server.shutdown()
    server.server_close()


def get(url, headers=None):
    request = urllib.request.Request(url, headers=headers or {})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            return response.status, dict(response.headers), response.read()
    except urllib.error.HTTPError as error:
        return error.code, dict(error.headers), error.read()


def test_the_page_is_blender_and_loads_nothing_from_the_network(web):
    status, headers, body = get(web + "/")
    assert status == 200 and headers["Content-Type"].startswith("text/html")
    assert not re.search(rb"<script[^>]*\bsrc=", body)  # no script file from anywhere
    assert not re.search(rb"(src|href)=\"(https?:)?//", body)
    assert b"novnc/vnc.html?autoconnect=1" in body and b"path=novnc/websockify" in body
    assert b"api/files" in body and b"api/status" in body
    assert b"chat" not in body.lower()


def test_the_old_editor_page_goes_to_the_page(web):
    request = urllib.request.Request(web + "/editor", method="GET")
    opener = urllib.request.build_opener(type("NoRedirect", (urllib.request.HTTPRedirectHandler,), {
        "redirect_request": lambda *a, **k: None}))
    with pytest.raises(urllib.error.HTTPError) as info:
        opener.open(request, timeout=10)
    assert info.value.code == 301 and info.value.headers["Location"] == "/"


def test_the_files_of_out_newest_first(web, out):
    old = out / "mcp" / "20261213-100000" / "render-001"
    new = out / "mcp" / "20261213-100000" / "render-002"
    for folder in (old, new):
        folder.mkdir(parents=True)
        (folder / "house.png").write_bytes(b"\x89PNG")
        (folder / "house.json").write_text("{}")
        (folder / "notes.txt").write_text("not shown")
    (new / "construction.mp4").write_bytes(b"\x00" * 10)
    os.utime(old / "house.png", (1000, 1000))
    os.utime(old / "house.json", (1000, 1000))
    (out / ".hidden").mkdir()
    (out / ".hidden" / "x.png").write_bytes(b"x")
    folders = json.loads(get(web + "/api/files")[2])["folders"]
    assert [f["folder"] for f in folders] == ["mcp/20261213-100000/render-002", "mcp/20261213-100000/render-001"]
    assert [x["name"] for x in folders[0]["files"]] == ["construction.mp4", "house.json", "house.png"]
    url = folders[0]["files"][2]["url"]
    assert url == "/out/mcp/20261213-100000/render-002/house.png"
    status, headers, body = get(web + url)
    assert (status, body, headers["Content-Type"]) == (200, b"\x89PNG", "image/png")


def test_out_is_served_with_byte_ranges_for_the_video(web, out):
    """The construction MP4 plays in a <video>, which asks for byte ranges (Safari needs them)."""
    body = bytes(range(256)) * 4
    (out / "construction.mp4").write_bytes(body)
    url = web + "/out/construction.mp4"
    status, headers, data = get(url)
    assert (status, data) == (200, body) and headers["Content-Type"] == "video/mp4"
    assert headers["Accept-Ranges"] == "bytes"
    status, headers, data = get(url, {"Range": "bytes=100-199"})
    assert (status, data, headers["Content-Range"]) == (206, body[100:200], "bytes 100-199/1024")
    assert get(url, {"Range": "bytes=1000-"})[2] == body[1000:]
    assert get(url, {"Range": "bytes=-24"})[2] == body[-24:]
    assert get(url, {"Range": "bytes=5000-"})[0] == 416


@pytest.mark.parametrize("path", ["/out/../gateway.py", "/out/%2e%2e/gateway.py", "/out/nope.png",
                                  "/vendor/model-viewer/model-viewer.min.js", "/api/events", "/files/x"])
def test_nothing_else_is_served(web, out, path):
    assert get(web + path)[0] == 404


def test_the_status_of_the_editor_and_the_mcp_server(web, monkeypatch):
    from blender import live

    monkeypatch.delenv("EDITOR_ADDR", raising=False)
    monkeypatch.delenv("MCP_ADDR", raising=False)
    monkeypatch.delenv("MCP_URL", raising=False)
    data = json.loads(get(web + "/api/status")[2])
    assert data["editor"] == {"ok": False, "error": "EDITOR_ADDR is not set"}
    assert data["mcp"] == {"ok": None, "url": "http://localhost:8765/mcp"}

    listener = live.Listener(lambda d: {"ok": True, "blender": "5.1.2", "summary": "a house"},
                             "127.0.0.1", 0, timeout=5).start()
    stop = threading.Event()

    def pump():
        while not stop.is_set():
            listener.pump()
            time.sleep(0.01)

    threading.Thread(target=pump, daemon=True).start()
    mcp = socket.socket()
    mcp.bind(("127.0.0.1", 0))
    mcp.listen()
    try:
        monkeypatch.setenv("EDITOR_ADDR", "127.0.0.1:%d" % listener.address[1])
        monkeypatch.setenv("MCP_ADDR", "127.0.0.1:%d" % mcp.getsockname()[1])
        monkeypatch.setenv("MCP_URL", "http://127.0.0.1:9999/mcp")
        data = json.loads(get(web + "/api/status")[2])
        assert data["editor"]["summary"] == "a house"
        assert data["mcp"] == {"ok": True, "url": "http://127.0.0.1:9999/mcp"}
    finally:
        stop.set()
        listener.stop()
        mcp.close()
    data = json.loads(get(web + "/api/status")[2])
    assert data["editor"]["ok"] is False and data["editor"]["error"]
    assert data["mcp"]["ok"] is False


# -- the proxy to noVNC (websockify of the editor) ---------------------------------------------


class FakeNoVNC:
    """websockify as the gateway sees it: files over HTTP/1.0, and a WebSocket that echoes."""

    def __init__(self):
        self.requests = []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                fake.requests.append((self.path, dict(self.headers)))
                if self.headers.get("Upgrade", "").lower() == "websocket":
                    self.send_response(101)
                    self.send_header("Upgrade", "websocket")
                    self.send_header("Connection", "Upgrade")
                    self.end_headers()
                    self.wfile.flush()
                    while True:  # the "VNC stream": echo
                        data = self.connection.recv(1024)
                        if not data:
                            return
                        self.connection.sendall(data.upper())
                body = b"<html>noVNC " + self.path.encode() + b"</html>"
                self.send_response(200 if self.path.startswith("/vnc.html") else 404)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.address = "127.0.0.1:%d" % self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def test_novnc_files_and_websocket_go_through_the_gateway(web, monkeypatch):
    fake = FakeNoVNC()
    monkeypatch.setenv("EDITOR_NOVNC", fake.address)
    try:
        status, headers, body = get(web + "/novnc/vnc.html?autoconnect=1")
        assert (status, body) == (200, b"<html>noVNC /vnc.html?autoconnect=1</html>")
        path, sent = fake.requests[-1]
        assert path == "/vnc.html?autoconnect=1" and sent["Connection"] == "close"
        assert get(web + "/novnc/app/nope.js")[0] == 404

        host, port = web.rsplit("/", 1)[1].split(":")
        with socket.create_connection((host, int(port)), timeout=10) as conn:
            conn.sendall(b"GET /novnc/websockify HTTP/1.1\r\nHost: x\r\nUpgrade: websocket\r\n"
                         b"Connection: Upgrade\r\nSec-WebSocket-Key: abc\r\n\r\n")
            head = b""
            while b"\r\n\r\n" not in head:
                head += conn.recv(1024)
            assert head.startswith(b"HTTP/1.0 101") or head.startswith(b"HTTP/1.1 101")
            for frame in (b"vnc frame one", b"two"):
                conn.sendall(frame)
                got = b""
                while len(got) < len(frame):
                    got += conn.recv(1024)
                assert got == frame.upper()
        path, sent = fake.requests[-1]
        assert path == "/websockify" and sent["Upgrade"] == "websocket" and sent["Sec-WebSocket-Key"] == "abc"
    finally:
        fake.close()


def test_novnc_without_the_editor(web, monkeypatch):
    monkeypatch.delenv("EDITOR_NOVNC", raising=False)
    assert get(web + "/novnc/vnc.html")[0] == 503
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    monkeypatch.setenv("EDITOR_NOVNC", "127.0.0.1:%d" % port)  # nobody listens there
    status, _, body = get(web + "/novnc/vnc.html")
    assert status == 502 and b"not running" in body
