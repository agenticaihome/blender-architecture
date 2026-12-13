#!/bin/sh
# The Home Builder 5 experiment (dev/editor/homebuilder_spike.py) on a second virtual display of
# the editor container; the images go to ./out/homebuilder/:
#   docker compose --profile editor exec editor sh dev/editor/homebuilder_spike.sh [house.json]
set -eu
export XDG_RUNTIME_DIR=/tmp/xdg-runtime HOME=/tmp/hb-spike-home
mkdir -p "$HOME" /tmp/editor
Xvnc :3 -geometry 1600x900 -depth 24 -SecurityTypes None -localhost -rfbport 5903 \
    >/tmp/editor/xvnc-hb.log 2>&1 &
xvnc=$!
trap 'kill $xvnc 2>/dev/null || true' EXIT
until [ -S /tmp/.X11-unix/X3 ]; do sleep 0.1; done
DISPLAY=:3 blender --factory-startup --window-geometry 0 0 1600 900 \
    --python /src/dev/editor/homebuilder_spike.py -- "$@" 2>&1 | grep -E '^\[hb\]|Error|Traceback|line [0-9]'
