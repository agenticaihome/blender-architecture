# The `editor` of docker-compose.yml (profile "editor"): the whole Blender 5.1 window, the same
# binary as the Celaut service, on a virtual X display, in the browser through noVNC.
#
#   Xvnc (TigerVNC: X server + VNC in one, no GPU)  <-  Blender GUI (OpenGL on Mesa llvmpipe)
#   websockify + noVNC on port 6080                ->  http://localhost:6080/vnc.html
#
# On top of the development image (dev/Dockerfile, built from the image of the service): the
# Celaut image itself does not change. The add-on (blender/) is built from /src at each start.
FROM dev
# Debian bookworm packages from a snapshot (as the service image does). A later one than the
# service's: the python base image already has perl-base deb12u4, newer than the perl of
# 20261004, and TigerVNC needs perl.
ARG EDITOR_SNAPSHOT=20261210T000000Z
RUN sed -i -E "s|/archive/(debian[a-z-]*)/[0-9T]+Z|/archive/\\1/${EDITOR_SNAPSHOT}|" /etc/apt/sources.list.d/debian.sources \
    && apt-get -o Acquire::Retries=5 update \
    && apt-get -o Acquire::Retries=5 install --no-install-recommends -y \
        tigervnc-standalone-server novnc python3-websockify \
        libgl1-mesa-dri libglx-mesa0 libegl-mesa0 libxkbcommon-x11-0 libxcursor1 libxinerama1 \
        libxrandr2 x11-xserver-utils xdotool \
    && rm -rf /var/lib/apt/lists/*

# Home Builder 5 (Andrew Peel, GPL-3.0-or-later, https://extensions.blender.org/add-ons/home-builder-5/):
# rooms, parametric cabinets, doors and windows, 2D layouts. 5.2.4 is the newest release and asks
# for Blender >= 5.1.0 (5.1.0 asks for >= 5.0.0); the linux-x64 build carries its Pillow wheel.
# The URL is the one of the extensions API (download/sha256:...): it redirects to the media
# server; the hash pins the file.
ARG HOME_BUILDER_VERSION=5.2.4
ARG HOME_BUILDER_SHA256=298d8ddcd943e5149897db770e4f13afdf75e6a3b26a513f6a71ff56fe07879a
RUN mkdir -p /opt/extensions && python3 - <<EOF
import hashlib, urllib.request
url = ("https://extensions.blender.org/download/sha256:${HOME_BUILDER_SHA256}/"
       "add-on-home-builder-5-v${HOME_BUILDER_VERSION}-linux-x64.zip")
path = "/opt/extensions/home_builder_5-${HOME_BUILDER_VERSION}.zip"
request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (blender-architecture build)"})
data = urllib.request.urlopen(request, timeout=300).read()
digest = hashlib.sha256(data).hexdigest()
assert digest == "${HOME_BUILDER_SHA256}", "Home Builder 5: sha256 %s" % digest
open(path, "wb").write(data)
print("Home Builder 5 ${HOME_BUILDER_VERSION}:", len(data), "bytes")
EOF

ENV DISPLAY=:1 EDITOR_GEOMETRY=1600x900 HOME_BUILDER_ZIP=/opt/extensions/home_builder_5-${HOME_BUILDER_VERSION}.zip
EXPOSE 6080
CMD ["sh", "dev/editor/start.sh"]
