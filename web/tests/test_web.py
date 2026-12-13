"""Tests of the web viewer (web/gateway.py) with no chat service: the HTTP side only.

    python3 -m pytest web/tests -q      (needs grpcio-tools: the gateway reads chat.proto)
"""

import hashlib
import importlib.util
import os
import re
import threading
import types
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.dirname(HERE)

pytest.importorskip("grpc_tools")
spec = importlib.util.spec_from_file_location("ba_web_gateway", os.path.join(WEB, "gateway.py"))
gateway = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gateway)
pb = gateway.pb

VIEWER = "/vendor/model-viewer/model-viewer.min.js"
VIEWER_SHA256 = "774edda21e1be2a0934e460ca5943af1fe3f88da130a9f98bd6a9d611576cacf"


@pytest.fixture(scope="module")
def web():
    server = ThreadingHTTPServer(("127.0.0.1", 0), gateway.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield "http://127.0.0.1:%d" % server.server_address[1]
    server.shutdown()
    server.server_close()


def get(url):
    try:
        with urllib.request.urlopen(url, timeout=10) as response:
            return response.status, response.headers.get("Content-Type"), response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.headers.get("Content-Type"), error.read()


def test_page_loads_no_script_from_the_network(web):
    status, _, body = get(web + "/")
    assert status == 200
    sources = re.findall(rb"<script[^>]*\bsrc=\"([^\"]+)\"", body)
    assert sources == [VIEWER.encode()]
    assert not re.search(rb"(src|href)=\"(https?:)?//", body)


def test_viewer_is_served_from_the_vendor_copy(web):
    status, mime, body = get(web + VIEWER)
    assert status == 200 and mime.startswith("text/javascript")
    assert hashlib.sha256(body).hexdigest() == VIEWER_SHA256
    assert os.path.isfile(os.path.join(WEB, "vendor", "model-viewer", "LICENSE"))


@pytest.mark.parametrize("path", ["/vendor/", "/vendor/nope.js", "/vendor/../gateway.py",
                                  "/vendor/%2e%2e/gateway.py", "/vendor/model-viewer/../../index.html"])
def test_vendor_stays_in_its_directory(web, path):
    assert get(web + path)[0] == 404


def test_cards_of_round_12_are_kept_and_ignored():
    """chat.md 5.9: a client that does not know contract/service parts ignores them."""
    sha3 = pb.Hash(type=gateway.SHA3_256_TYPE, value=b"\x07" * 32)
    message = pb.Message(message_id="m1", sequence=2, from_service=True, content=[
        pb.ContentPart(text=pb.TextContent(text="here")),
        pb.ContentPart(contract=pb.ContractCard(artifact_id="c1", title="Pay", reduced_tx=b"\x01\x02")),
        pb.ContentPart(service=pb.ServiceCard(artifact_id="s1", title="Run", service=sha3)),
        pb.ContentPart(file=pb.FileReference(hashes=[sha3], filename="house.glb", size_bytes=3)),
    ])
    data = gateway.to_json(message)
    kinds = [next(iter(part)) for part in data["content"]]
    assert kinds == ["text", "contract", "service", "file"]
    assert data["content"][3]["file"]["url"] == "/files/%s/house.glb" % ("07" * 32)
    assert "url" not in data["content"][2]["service"]


def test_files_are_served_with_byte_ranges_for_the_video(web, monkeypatch):
    """The construction MP4 plays in a <video>, which asks for byte ranges (Safari needs them)."""
    body = bytes(range(256)) * 4

    class Files:
        @staticmethod
        def DownloadFile(request, timeout=None):
            return iter([types.SimpleNamespace(chunk=body[:600]), types.SimpleNamespace(chunk=body[600:])])

    monkeypatch.setattr(gateway.Handler, "mirror", types.SimpleNamespace(files=Files()))
    url = web + "/files/%s/construction.mp4" % ("ab" * 32)

    def fetch(range_=None):
        request = urllib.request.Request(url, headers={"Range": range_} if range_ else {})
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, dict(response.headers), response.read()
        except urllib.error.HTTPError as error:
            return error.code, dict(error.headers), error.read()

    status, headers, data = fetch()
    assert (status, data) == (200, body) and headers["Content-Type"] == "video/mp4"
    assert headers["Accept-Ranges"] == "bytes"
    status, headers, data = fetch("bytes=100-199")
    assert (status, data, headers["Content-Range"]) == (206, body[100:200], "bytes 100-199/1024")
    assert fetch("bytes=1000-")[2] == body[1000:]
    assert fetch("bytes=-24")[2] == body[-24:]
    assert fetch("bytes=5000-")[0] == 416


def test_page_shows_a_video_file_as_a_video():
    with open(os.path.join(WEB, "index.html"), encoding="utf-8") as handle:
        page = handle.read()
    assert 'createElement("video")' in page and "video\\/" in page


def test_editor_page_puts_blender_beside_the_chat(web, monkeypatch):
    monkeypatch.setenv("EDITOR_PORT", "6099")
    status, mime, body = get(web + "/editor")
    assert status == 200 and mime.startswith("text/html")
    assert b'"6099"' in body and b"vnc.html?autoconnect=1" in body and b'src="/?embed=1"' in body
    assert not re.search(rb"<script[^>]*\bsrc=", body)  # no script from anywhere


def test_editor_status_comes_from_the_live_link(web, monkeypatch):
    import json
    import time

    from blender import live

    monkeypatch.delenv("EDITOR_ADDR", raising=False)
    assert json.loads(get(web + "/api/editor")[2]) == {"ok": False, "error": "EDITOR_ADDR is not set"}
    listener = live.Listener(lambda d: {"ok": True, "blender": "5.1.2", "summary": "a house"},
                             "127.0.0.1", 0, timeout=5).start()
    stop = threading.Event()

    def pump():
        while not stop.is_set():
            listener.pump()
            time.sleep(0.01)

    threading.Thread(target=pump, daemon=True).start()
    try:
        monkeypatch.setenv("EDITOR_ADDR", "127.0.0.1:%d" % listener.address[1])
        assert json.loads(get(web + "/api/editor")[2])["summary"] == "a house"
    finally:
        stop.set()
        listener.stop()
    reply = json.loads(get(web + "/api/editor")[2])
    assert reply["ok"] is False and reply["error"]
