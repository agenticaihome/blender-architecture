#!/bin/sh
# The viewport benchmark (dev/editor/bench.py) on a second virtual display of the editor
# container, so it does not disturb the Blender of the browser:
#   docker compose --profile editor exec editor sh dev/editor/bench.sh [house.json]
set -eu
export XDG_RUNTIME_DIR=/tmp/xdg-runtime
Xvnc :2 -geometry "${EDITOR_GEOMETRY:-1600x900}" -depth 24 -SecurityTypes None -localhost \
    -rfbport 5902 >/tmp/editor/xvnc-bench.log 2>&1 &
xvnc=$!
trap 'kill $xvnc 2>/dev/null || true' EXIT
until [ -S /tmp/.X11-unix/X2 ]; do sleep 0.1; done
w="${EDITOR_GEOMETRY:-1600x900}"
DISPLAY=:2 blender --factory-startup --window-geometry 0 0 "${w%x*}" "${w#*x}" \
    --python /src/dev/editor/bench.py -- "$@" 2>&1 | grep '^\[bench\]'
