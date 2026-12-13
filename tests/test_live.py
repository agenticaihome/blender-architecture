"""The live link (blender/live.py) with no Blender: the socket protocol, the queue that Blender's
main thread runs, and the Pusher of the MCP server.

The Blender side (the real generator behind the link) is tests/test_live_in_blender.py.
"""

import json
import os
import socket
import sys
import threading
import time

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
EXAMPLES = os.path.join(REPO, "examples")
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from blender import live  # noqa: E402
from blender.model import House  # noqa: E402


class FakeBlender:
    """A Listener whose queue a 'main thread' (here a thread) runs, as the Blender timer does."""

    def __init__(self, port=0):
        self.house = None
        self.calls = []
        self.listener = live.Listener(self.handle, "127.0.0.1", port, timeout=5.0).start()
        self.address = "127.0.0.1:%d" % self.listener.address[1]
        self.running = True
        self.main = threading.Thread(target=self.loop, daemon=True)
        self.main.start()

    def loop(self):
        while self.running:
            self.listener.pump()
            time.sleep(0.01)

    def handle(self, data):
        self.calls.append(data["cmd"])
        if data["cmd"] == "get_house":
            return {"ok": True, "house": self.house}
        if data["cmd"] == "set_house":
            house = House.from_dict(data["house"])
            house.validate()
            self.house = house.to_dict()
            return {"ok": True, "summary": house.summary(), "objects": 1, "seconds": 0.0}
        if data["cmd"] == "boom":
            raise RuntimeError("generator crashed")
        return live.error("unknown")

    def close(self):
        self.running = False
        self.listener.stop()


@pytest.fixture
def blender():
    fake = FakeBlender()
    yield fake
    fake.close()


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_requests_run_in_the_pumping_thread(blender):
    house = House.load(os.path.join(EXAMPLES, "small_house.json"))
    reply = live.send(blender.address, {"cmd": "set_house", "house": house.to_dict()})
    assert reply["ok"] and reply["summary"] == house.summary()
    assert live.send(blender.address, {"cmd": "get_house"})["house"] == house.to_dict()
    assert blender.calls == ["set_house", "get_house"]


def test_bad_requests_get_an_error_not_a_crash(blender):
    with socket.create_connection(("127.0.0.1", blender.listener.address[1]), timeout=5) as conn:
        reader = conn.makefile("rb")
        for line, expected in ((b"not json\n", "bad JSON"), (b"[1, 2]\n", '"cmd"'),
                               (b'{"cmd": "boom"}\n', "RuntimeError: generator crashed")):
            conn.sendall(line)
            reply = json.loads(reader.readline())
            assert reply["ok"] is False and expected in reply["error"], reply
        # the same connection still works after the errors
        conn.sendall(b'{"cmd": "get_house"}\n')
        assert json.loads(reader.readline()) == {"ok": True, "house": None}


def test_no_pump_means_a_timeout_and_stop_answers_the_waiting():
    listener = live.Listener(lambda data: {"ok": True}, "127.0.0.1", 0, timeout=0.3).start()
    address = "127.0.0.1:%d" % listener.address[1]
    try:
        reply = live.send(address, {"cmd": "ping"})
        assert reply["ok"] is False and "timeout" in reply["error"]
        assert listener.pump() == 1  # the late request still runs, nobody waits for it
    finally:
        listener.stop()


def test_pusher_sends_the_newest_house_once(blender):
    pusher = live.Pusher(blender.address)
    small = House.load(os.path.join(EXAMPLES, "small_house.json"))
    cottage = House.load(os.path.join(EXAMPLES, "cottage.json"))
    pusher.push(small.to_dict())
    pusher.push(cottage.to_dict())  # latest wins: small may never be sent
    assert pusher.wait(10)
    assert blender.house == cottage.to_dict()
    pushes = pusher.pushes
    pusher.push(cottage.to_dict())  # the same house again: nothing to send
    assert pusher.wait(1) and pusher.pushes == pushes
    assert pusher.connected and pusher.last_error is None
    pusher.close()


def test_pusher_waits_for_an_editor_that_starts_later():
    port = free_port()
    pusher = live.Pusher("127.0.0.1:%d" % port, retry_max=0.2)
    house = House.load(os.path.join(EXAMPLES, "cottage.json"))
    pusher.push(house.to_dict())
    time.sleep(0.4)
    assert not pusher.connected and pusher.last_error
    late = FakeBlender(port)
    try:
        assert pusher.wait(10)
        assert late.house == house.to_dict()
    finally:
        late.close()
        pusher.close()


def test_pull_returns_only_a_house_the_editor_changed(blender):
    pusher = live.Pusher(blender.address)
    assert pusher.pull() is None  # the editor has no house
    small = House.load(os.path.join(EXAMPLES, "small_house.json")).to_dict()
    blender.house = small  # the house the editor opened with
    assert pusher.pull() == small
    pusher.push(small)
    assert pusher.wait(10)
    assert pusher.pull() is None  # it has ours
    cottage = House.load(os.path.join(EXAMPLES, "cottage.json")).to_dict()
    blender.house = cottage  # the user loaded another house in Blender
    assert pusher.pull() == cottage
    pusher.close()


def test_pull_with_mine_gives_the_house_another_session_sent(blender):
    """The Pusher is shared by the sessions of a server: what the session before sent is
    "ours" for the Pusher, but new for the next session (or the web's command box)."""
    pusher = live.Pusher(blender.address)
    small = House.load(os.path.join(EXAMPLES, "small_house.json")).to_dict()
    cottage = House.load(os.path.join(EXAMPLES, "cottage.json")).to_dict()
    pusher.push(cottage)  # the first session's last house
    assert pusher.wait(10)
    assert pusher.pull() is None and pusher.pull(mine=cottage) is None
    assert pusher.pull(mine=small) == cottage  # a new session, with its default house
    pusher.close()


def test_pull_without_an_editor_is_quick():
    pusher = live.Pusher("127.0.0.1:%d" % free_port())
    started = time.monotonic()
    assert pusher.pull() is None
    assert time.monotonic() - started < 1.0
    pusher.close()


@pytest.mark.parametrize("name", ["small_house.json", "cottage.json", "medieval_house.json"])
def test_the_json_of_a_house_survives_the_link(name):
    """What the editor stores (from_dict -> to_dict) is what was sent: pull() compares them."""
    house = House.load(os.path.join(EXAMPLES, name))
    sent = json.loads(json.dumps(house.to_dict()))
    assert live.canonical(House.from_dict(sent).to_dict()) == live.canonical(sent)


def test_parse_address():
    assert live.parse_address("editor:9876") == ("editor", 9876)
    assert live.parse_address(":1234") == ("127.0.0.1", 1234)


def test_pull_ignores_the_editor_while_our_house_is_on_its_way(blender):
    """A get_house answered before our set_house reached Blender returns a stale house: the
    MCP session must not adopt it (that would undo its own change)."""
    slow = blender.handle

    def handle(data):
        if data["cmd"] == "set_house":
            time.sleep(0.3)
        return slow(data)

    blender.listener.handle = handle
    pusher = live.Pusher(blender.address)
    blender.house = House.load(os.path.join(EXAMPLES, "small_house.json")).to_dict()
    cottage = House.load(os.path.join(EXAMPLES, "cottage.json")).to_dict()
    pusher.push(cottage)
    time.sleep(0.1)  # set_house is in Blender's queue now
    assert pusher.sending and pusher.pull() is None
    assert pusher.wait(10) and blender.house == cottage and pusher.pull() is None
    pusher.close()
