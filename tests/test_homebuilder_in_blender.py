"""Home Builder 5 (.service/Dockerfile puts its zip in the image of the Celaut service, so in
every compose image too: $HOME_BUILDER_ZIP) registers in our Blender 5.1 with no window, and
one of its walls can be made from Python.

Skipped where the zip is not there (outside the images):
    docker compose run --rm blender pytest tests/test_homebuilder_in_blender.py
"""

import hashlib
import os
import re
import shutil
import subprocess

import pytest

BLENDER = os.environ.get("BLENDER_BIN") or shutil.which("blender")
ZIP = os.environ.get("HOME_BUILDER_ZIP", "")

SCRIPT = r"""
import sys, bpy
bpy.ops.extensions.package_install_files(filepath=sys.argv[-1], repo="user_default", enable_on_install=True)
name = next(n for n in bpy.context.preferences.addons.keys() if n.endswith(".home_builder_5"))
print("[hbtest] enabled", name)
for op in ("home_builder_walls.draw_walls", "home_builder_layouts.create_plan_view",
           "home_builder_doors_windows.place_window", "home_builder_layouts.generate_2d_plan"):
    group, _, fn = op.partition(".")
    assert hasattr(getattr(bpy.ops, group), fn), op
    print("[hbtest] operator", op)
hb_types = sys.modules[name + ".hb_types"]
wall = hb_types.GeoNodeWall()
wall.create("Wall")
wall.set_input("Length", 4.0)
wall.set_input("Thickness", 0.3)
wall.set_input("Height", 2.7)
bpy.context.view_layer.update()
mesh = wall.obj.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh()
xs = [v.co.x for v in mesh.vertices]
ys = [v.co.y for v in mesh.vertices]
zs = [v.co.z for v in mesh.vertices]
print("[hbtest] wall %.2f x %.2f x %.2f, IS_WALL_BP=%s" % (max(xs) - min(xs), max(ys) - min(ys),
      max(zs) - min(zs), wall.obj.get("IS_WALL_BP")))
assert abs(max(xs) - min(xs) - 4.0) < 1e-4 and abs(max(ys) - min(ys) - 0.3) < 1e-4
assert abs(max(zs) - min(zs) - 2.7) < 1e-4 and wall.obj.get("IS_WALL_BP")
print("[hbtest] OK")
"""


@pytest.mark.skipif(not BLENDER or not os.path.exists(BLENDER) or not os.path.exists(ZIP),
                    reason="no Blender or no Home Builder zip ($HOME_BUILDER_ZIP: the images)")
def test_home_builder_registers_and_makes_a_wall_headless(tmp_path):
    script = tmp_path / "hb.py"
    script.write_text(SCRIPT)
    out = subprocess.run([BLENDER, "--background", "--factory-startup", "--python", str(script),
                          "--", ZIP], capture_output=True, text=True, timeout=600,
                         env=dict(os.environ, HOME=str(tmp_path)))
    lines = [line for line in out.stdout.splitlines() if line.startswith("[hbtest]")]
    assert out.returncode == 0 and lines and lines[-1] == "[hbtest] OK", \
        "\n".join(lines) + out.stdout[-3000:] + out.stderr[-2000:]


DOCKERFILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".service", "Dockerfile")


@pytest.mark.skipif(not os.path.exists(ZIP), reason="no Home Builder zip ($HOME_BUILDER_ZIP: the images)")
def test_the_service_image_has_the_pinned_home_builder():
    """The zip in the image is the one pinned by .service/Dockerfile, and the editor's start
    (service/start.sh) points at it."""
    text = open(DOCKERFILE).read()
    version = re.search(r"ARG HOME_BUILDER_VERSION=(\S+)", text).group(1)
    digest = re.search(r"ARG HOME_BUILDER_SHA256=([0-9a-f]{64})", text).group(1)
    assert ZIP == "/opt/extensions/home_builder_5-%s.zip" % version
    with open(ZIP, "rb") as handle:
        assert hashlib.sha256(handle.read()).hexdigest() == digest
    start = open(os.path.join(os.path.dirname(DOCKERFILE), "..", "service", "start.sh")).read()
    assert "HOME_BUILDER_ZIP=%s" % ZIP in start
