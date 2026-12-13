"""The live link (blender/live.py) on a real Blender: tests/live_in_blender.py sends houses to
a running Blender through the socket and checks the scene. Skipped without Blender."""

import os
import shutil
import subprocess

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
BLENDER = os.environ.get("BLENDER_BIN") or shutil.which("blender")


@pytest.mark.skipif(not BLENDER or not os.path.exists(BLENDER), reason="no Blender binary")
def test_live_link_rebuilds_the_house_in_blender(tmp_path):
    out = subprocess.run(
        [BLENDER, "--background", "--factory-startup", "--python",
         os.path.join(HERE, "live_in_blender.py")],
        capture_output=True, text=True, timeout=900, env=dict(os.environ, HOME=str(tmp_path)))
    lines = [line for line in out.stdout.splitlines() if line.startswith("[live]")]
    assert out.returncode == 0 and lines and lines[-1] == "[live] OK", \
        "\n".join(lines) + out.stdout[-3000:] + out.stderr[-2000:]
