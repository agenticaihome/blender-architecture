#!/bin/sh
# Entry point of the microVM (service.json -> init.entry_path). nodo does not apply the ENV of the image and
# the guest has no /etc/hosts, so both are set here. Everything runs as an unprivileged user:
#
#   slot 8765  the MCP server of the agents (mcp/server.py, Streamable HTTP on /mcp)
#   slot 8080  the web of the humans (web/gateway.py): the page, noVNC on /novnc/, the files of /work/out
#   inside     the editor (service/editor/start.sh): Xvnc + websockify on 127.0.0.1:6080 + the GUI
#             Blender with the live link on 127.0.0.1:9876, which the MCP server keeps on its house
#
# WEB_EDITOR=0 (an environment variable of the instance) starts no editor and no web: MCP only.
# One MCP session at a time (the instance has one editor); MCP_SESSION_TIMEOUT (seconds, 600 by
# default) releases the session of a client that stopped without closing it.
# No password on the web slot: whoever reaches slot 8080 (the node's port, a `nodo tunnel`) uses
# the editor, as whoever reaches slot 8765 uses the MCP server.
set -u
grep -qs "^127.0.0.1[[:space:]].*localhost" /etc/hosts || printf "127.0.0.1 localhost\n::1 localhost ip6-localhost\n" >> /etc/hosts
chmod 0644 /etc/hosts 2>/dev/null || true
mkdir -p /work /work/home /work/editor /work/out && chown -R 10001:10001 /work && chmod 0700 /work
chmod 1777 /tmp 2>/dev/null || true
repo=/opt/blender-architecture
export REPO_DIR=$repo WORK_DIR=/work/out HOME=/work/home BLENDER_BIN=/opt/blender/blender \
       PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PATH=/usr/local/bin:/usr/bin:/bin LANG=C.UTF-8
as_ba="setpriv --reuid 10001 --regid 10001 --clear-groups --no-new-privs"

if [ "${WEB_EDITOR:-1}" != 0 ]; then
    export EDITOR_ADDR=127.0.0.1:9876
    # the command box of the page and the AI GLADE panel of the editor talk to the MCP server
    # (POST /human) with this secret
    HUMAN_TOKEN=$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n'); export HUMAN_TOKEN
    env AIG_LIVE_HOST=127.0.0.1 AIG_LIVE_PORT=9876 NOVNC_LISTEN=127.0.0.1:6080 EDITOR_WORK=/work/editor \
        AIG_HUB_URL=http://127.0.0.1:8765 \
        EDITOR_HOUSE="${EDITOR_HOUSE:-$repo/examples/cottage.json}" \
        HOME_BUILDER_ZIP=/opt/extensions/home_builder_5-5.2.4.zip \
        $as_ba sh $repo/service/editor/start.sh > /work/editor/start.log 2>&1 &
    env EDITOR_NOVNC=127.0.0.1:6080 MCP_ADDR=127.0.0.1:8765 MCP_URL="${MCP_URL:-slot 8765 /mcp}" \
        OUT_DIR=/work/out WEB_PORT=8080 $as_ba /usr/local/bin/python3 $repo/web/gateway.py &
fi
exec $as_ba /usr/local/bin/python3 $repo/mcp/server.py --http 0.0.0.0:8765
