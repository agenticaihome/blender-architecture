#!/bin/sh
# Entrypoint of the development containers (docker-compose.yml): it runs the command as the owner
# of the repository, so the files in ./out are not owned by root.
set -eu
cd /src
owner=$(stat -c %u /src):$(stat -c %g /src)
mkdir -p /out
[ "$(id -u)" = 0 ] && chown "$owner" /out 2>/dev/null || true
export HOME=/tmp/home
mkdir -p "$HOME" && chmod 0777 "$HOME"
if [ "$(id -u)" = 0 ] && [ "${owner%%:*}" != 0 ]; then
    exec setpriv --reuid "${owner%%:*}" --regid "${owner##*:}" --clear-groups "$@"
fi
exec "$@"
