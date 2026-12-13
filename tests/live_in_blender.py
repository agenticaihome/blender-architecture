"""The live link in a real Blender (tests/test_live_in_blender.py runs this):

    blender --background --factory-startup --python tests/live_in_blender.py

The add-on is registered from the repository, the link starts on a free port, and a client
thread does what the MCP server does: ping, set_house, get_house, a bad house, then a Pusher with a
window more. A --background Blender runs no timers, so the main thread here calls live.pump(),
the function the timer of a GUI Blender calls every 0.1 s. Prints "[live] OK" at the end.
"""

import os
import sys
import threading
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)

import bpy  # noqa: E402

import blender  # noqa: E402
from blender import live  # noqa: E402
from blender.geometry import generator  # noqa: E402
from blender.model import House, edits  # noqa: E402


def check(condition, text):
    if not condition:
        raise AssertionError(text)


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    blender.register()
    host, port = live.start(host="127.0.0.1", port=0)
    address = "%s:%d" % (host, port)
    print("[live] listening on", address, flush=True)
    replies, problems = {}, []
    small = House.load(os.path.join(REPO, "examples", "small_house.json"))
    bigger = House.from_dict(small.to_dict())
    edits.add_window(bigger)
    bigger.validate()

    def client():
        try:
            replies["ping"] = live.send(address, {"cmd": "ping"})
            replies["set"] = live.send(address, {"cmd": "set_house", "house": small.to_dict()},
                                       timeout=300)
            replies["get"] = live.send(address, {"cmd": "get_house"})
            replies["bad"] = live.send(address, {"cmd": "set_house", "house": {"floors": "no"}})
            pusher = live.Pusher(address)
            pusher.push(bigger.to_dict())
            replies["pushed"] = pusher.wait(300)
            replies["pull"] = pusher.pull()
            replies["ping2"] = live.send(address, {"cmd": "ping"})
            pusher.close()
        except Exception:  # noqa: BLE001
            problems.append(traceback.format_exc())

    thread = threading.Thread(target=client)
    thread.start()
    started = time.monotonic()
    while thread.is_alive() and time.monotonic() - started < 600:
        live.pump()  # what the timer of a GUI Blender does
        time.sleep(0.01)
    thread.join(1)
    check(not problems, "".join(problems))

    scene = bpy.context.scene
    check(replies["ping"]["ok"] and replies["ping"]["blender"] == bpy.app.version_string,
          "ping %s" % replies["ping"])
    check(replies["set"]["ok"] and replies["set"]["objects"] > 10, "set_house %s" % replies["set"])
    check(replies["get"]["house"] == small.to_dict(), "get_house is not the house sent")
    check(not replies["bad"]["ok"] and "invalid house" in replies["bad"]["error"],
          "bad house %s" % replies["bad"])
    check(replies["pushed"] is True, "the Pusher did not reach Blender")
    check(replies["pull"] is None, "pull() after a push must be None (same house)")
    stored = generator.load_model(scene)
    check(stored.to_dict() == bigger.to_dict(), "the scene does not hold the pushed house")
    windows = [o for o in scene.objects if str(o.get("aig_target", "")).startswith("opening:")]
    check(len(windows) > 0, "no openings in the scene")
    check(abs(scene.aig_house.width - bigger.width) < 1e-6, "the panel did not follow the house")
    counts = replies["ping2"]["scene"]
    check(counts["windows"] == sum(len(f.windows) for f in bigger.floors)
          and counts["doors"] == sum(len(f.doors) for f in bigger.floors) and counts["objects"] > 10,
          "ping scene counts %s" % counts)
    print("[live] set_house %.2f s, %d objects; pushed a window: %d opening objects"
          % (replies["set"]["seconds"], replies["set"]["objects"], len(windows)), flush=True)
    live.stop()
    check(live.running() is None, "stop() left the link running")
    blender.unregister()
    print("[live] OK", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001
        traceback.print_exc()
        print("[live] FAIL", flush=True)
        sys.exit(1)
