#!/bin/sh
# The editor: Blender's whole window in the browser. The `editor` service of docker-compose.yml
# and, inside the Celaut service, service/start.sh run it.
#
#   Xvnc :1        a virtual X display that is also a VNC server (5901, only inside the machine)
#   websockify     noVNC (the VNC client in a web page) + WebSocket -> VNC, on $NOVNC_LISTEN
#                  (web/gateway.py proxies it on /novnc/: the page and Blender share one port)
#   blender        the GUI on that display, OpenGL on the CPU (Mesa llvmpipe), with the add-on
#                  built from $REPO_DIR/blender, Home Builder 5 when its zip is there, the house
#                  and the live link (blender/live.py) on $AIG_LIVE_PORT for the MCP tools
#
# Blender starts again if it quits (File > Quit, a crash).
set -eu
repo="${REPO_DIR:-/src}"
display="${DISPLAY:-:1}"
export DISPLAY="$display"
geometry="${EDITOR_GEOMETRY:-1600x900}"
width="${geometry%x*}"
height="${geometry#*x}"
listen="${NOVNC_LISTEN:-0.0.0.0:6080}"
work="${EDITOR_WORK:-/tmp/editor}"
# Blender tries Wayland first: with a runtime directory and no Wayland socket it goes to X11 quietly
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/tmp/xdg-runtime-$(id -u)}"
mkdir -p "$work" /tmp/.X11-unix "$XDG_RUNTIME_DIR" 2>/dev/null || true
chmod 0700 "$XDG_RUNTIME_DIR"
rm -f "/tmp/.X${display#:}-lock" "/tmp/.X11-unix/X${display#:}"

# -SecurityTypes None: no VNC password, so it only listens inside the machine (localhost); the
# browser reaches it through websockify (compose: 127.0.0.1 of the host only).
Xvnc "$display" -geometry "$geometry" -depth 24 -SecurityTypes None -localhost -rfbport 5901 \
    -AlwaysShared -desktop "blender-architecture" >"$work/xvnc.log" 2>&1 &
i=0
until [ -S "/tmp/.X11-unix/X${display#:}" ]; do
    i=$((i + 1)); [ "$i" -lt 100 ] || { cat "$work/xvnc.log"; exit 1; }
    sleep 0.1
done
websockify --web /usr/share/novnc "$listen" localhost:5901 >"$work/websockify.log" 2>&1 &

# No window manager: when the page resizes the display (noVNC resize=remote, RandR of Xvnc), this
# loop gives Blender's window the new size of the screen.
(
    while sleep 1; do
        size="$(xdotool getdisplaygeometry 2>/dev/null)" || continue
        for window in $(xdotool search --onlyvisible --class blender 2>/dev/null); do
            [ "$(xdotool getwindowgeometry "$window" 2>/dev/null | sed -n 's/.*Geometry: //p')" = "$(echo "$size" | tr ' ' x)" ] \
                || xdotool windowmove "$window" 0 0 windowsize "$window" $size 2>/dev/null || true
        done
    done
) &

# The add-on as a user installs it: the extension zip made from blender/ by Blender itself.
blender="${BLENDER_BIN:-blender}"
rm -f "$work"/ai_glade_house-*.zip
"$blender" --background --factory-startup --command extension build \
    --source-dir "$repo/blender" --output-dir "$work" >"$work/build.log" 2>&1 \
    || { cat "$work/build.log"; exit 1; }
addon="$(ls "$work"/ai_glade_house-*.zip)"
echo "[editor] noVNC on $listen (display $display, ${width}x${height})"

while true; do
    "$blender" --window-geometry 0 0 "$width" "$height" --no-window-focus \
        --python "$repo/service/editor/startup.py" -- "$addon" 2>&1 | tee "$work/blender.log" || true
    echo "[editor] Blender quit: starting it again"
    sleep 1
done
