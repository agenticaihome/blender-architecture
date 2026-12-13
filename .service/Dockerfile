# Celaut service of blender-architecture: one microVM with Blender 5.1 and its two interfaces:
#   - the MCP server of the agents (mcp/server.py, Streamable HTTP, slot 8765): the house tools,
#     headless Blender renders;
#   - the web of the humans (web/gateway.py, slot 8080): the GUI Blender of the editor on a virtual
#     display (Xvnc + noVNC, OpenGL on the CPU) with our add-on and Home Builder 5, which rebuilds
#     every house the tools make, and a command box (the rule parser of the MCP server).
# The Dockerfile only builds the file system: CMD/ENTRYPOINT/EXPOSE/ENV are ignored by nodo; the start
# is service.json -> init.entry_path (/opt/blender-architecture/start.sh) and the port is service.json -> api.
# The COPY origins of the project start with "./": the packer rewrites them to service/... (docs/PACKING.md).

# The python base image already has perl-base deb12u4, newer than the perl of an older snapshot,
# and TigerVNC needs perl: a snapshot of 2026-12-10 or later.
ARG DEBIAN_SNAPSHOT=20261210T000000Z

# --- Blender: the official linux-x64 build, checked by its sha256 (5.1, the series the repository was tested with) ---
# download.blender.org answers 403 to some clients, so a mirror is tried first; the checksum makes the source
# irrelevant. There is no official Linux arm64 build, so the service is linux/amd64 only.
FROM debian:bookworm-slim@sha256:88200866dfff7ea7f5cbcb6ec7c8a701889efe6fe859fe64d6990e4b07ea4171 AS blender
ARG DEBIAN_SNAPSHOT
RUN sed -i \
      -e "s|^URIs: http://deb.debian.org/debian\$|URIs: http://snapshot.debian.org/archive/debian/${DEBIAN_SNAPSHOT}|" \
      -e "s|^URIs: http://deb.debian.org/debian-security\$|URIs: http://snapshot.debian.org/archive/debian-security/${DEBIAN_SNAPSHOT}|" \
      -e '/^URIs: /a Check-Valid-Until: no' \
      /etc/apt/sources.list.d/debian.sources \
    && apt-get -o Acquire::Retries=5 update \
    && apt-get -o Acquire::Retries=5 install --no-install-recommends -y curl ca-certificates xz-utils \
    && rm -rf /var/lib/apt/lists/*
ARG BLENDER_VERSION=5.1.2
ARG BLENDER_SERIES=5.1
ARG BLENDER_SHA256=aaccb355f50183979b698bcce7467103a76261b5fa59f4972295842662a285fb
RUN f="blender-${BLENDER_VERSION}-linux-x64.tar.xz" \
    && for url in "https://mirrors.ocf.berkeley.edu/blender/release/Blender${BLENDER_SERIES}/$f" \
                  "https://download.blender.org/release/Blender${BLENDER_SERIES}/$f"; do \
         curl -fsSL --retry 5 -o /tmp/blender.tar.xz "$url" \
           && echo "${BLENDER_SHA256}  /tmp/blender.tar.xz" | sha256sum -c - && break; \
         rm -f /tmp/blender.tar.xz; \
       done \
    && test -s /tmp/blender.tar.xz \
    && mkdir /opt/blender && tar -xJf /tmp/blender.tar.xz --strip-components=1 -C /opt/blender \
    && rm /tmp/blender.tar.xz \
    # GPU kernels of Cycles (CUDA, HIP, oneAPI): the microVM has no GPU. The CPU kernels are in the binary.
    && rm -rf "/opt/blender/${BLENDER_SERIES}/scripts/addons_core/cycles/lib" \
    && rm -rf /opt/blender/${BLENDER_SERIES}/python/lib/python3*/test

# --- Home Builder 5 for the editor (Andrew Peel, GPL-3.0-or-later, https://extensions.blender.org/add-ons/home-builder-5/):
# rooms, parametric cabinets, doors and windows, 2D layouts; service/editor/startup.py enables it in the GUI
# Blender ($HOME_BUILDER_ZIP; EDITOR_HOME_BUILDER=0 leaves it off). 5.2.4 asks for Blender >= 5.1.0; the linux-x64
# build carries its Pillow wheel. The URL is the one of the extensions API (download/sha256:...): it redirects to
# the media server; the hash pins the file.
ARG HOME_BUILDER_VERSION=5.2.4
ARG HOME_BUILDER_SHA256=298d8ddcd943e5149897db770e4f13afdf75e6a3b26a513f6a71ff56fe07879a
RUN mkdir -p /opt/extensions \
    && curl -fsSL --retry 5 -A "Mozilla/5.0 (blender-architecture build)" \
         -o "/opt/extensions/home_builder_5-${HOME_BUILDER_VERSION}.zip" \
         "https://extensions.blender.org/download/sha256:${HOME_BUILDER_SHA256}/add-on-home-builder-5-v${HOME_BUILDER_VERSION}-linux-x64.zip" \
    && echo "${HOME_BUILDER_SHA256}  /opt/extensions/home_builder_5-${HOME_BUILDER_VERSION}.zip" | sha256sum -c - \
    && chmod -R a+rX /opt/extensions

# --- The image ---
FROM python:3.11-slim-bookworm@sha256:94a8fee35252d06ab75856f15f12c7bae67b10e8a6da93c7fded82b2610926cd
ARG DEBIAN_SNAPSHOT
# The X11/GL libraries that the official Blender binary links, also in --background mode, and
# the editor: TigerVNC (X server + VNC), noVNC + websockify, Mesa (llvmpipe: OpenGL on the CPU),
# xdotool (no window manager: it keeps Blender's window the size of the screen).
RUN sed -i \
      -e "s|^URIs: http://deb.debian.org/debian\$|URIs: http://snapshot.debian.org/archive/debian/${DEBIAN_SNAPSHOT}|" \
      -e "s|^URIs: http://deb.debian.org/debian-security\$|URIs: http://snapshot.debian.org/archive/debian-security/${DEBIAN_SNAPSHOT}|" \
      -e '/^URIs: /a Check-Valid-Until: no' \
      /etc/apt/sources.list.d/debian.sources \
    && apt-get -o Acquire::Retries=5 update \
    && apt-get -o Acquire::Retries=5 install --no-install-recommends -y \
        libx11-6 libxi6 libxxf86vm1 libxfixes3 libxrender1 libxkbcommon0 libsm6 libice6 \
        libgl1 libegl1 libglx0 libwayland-client0 libwayland-cursor0 libwayland-egl1 libdecor-0-0 \
        tigervnc-standalone-server novnc python3-websockify \
        libgl1-mesa-dri libglx-mesa0 libegl-mesa0 libxkbcommon-x11-0 libxcursor1 libxinerama1 \
        libxrandr2 x11-xserver-utils xdotool \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 ba \
    && useradd --uid 10001 --gid 10001 --no-create-home --shell /usr/sbin/nologin ba
COPY --from=blender /opt/blender /opt/blender
RUN ln -s /opt/blender/blender /usr/local/bin/blender
COPY --from=blender /opt/extensions /opt/extensions
# (for docker and the development image; nodo does not apply ENV: start.sh sets it in the microVM)
ENV HOME_BUILDER_ZIP=/opt/extensions/home_builder_5-5.2.4.zip

# The repository: the parametric model, the generator, the headless builder, the examples, the
# MCP server, the web and the editor. Only the Python standard library: no pip package.
COPY ./blender /opt/blender-architecture/blender
COPY ./build_house.py /opt/blender-architecture/build_house.py
COPY ./examples /opt/blender-architecture/examples
COPY ./service /opt/blender-architecture/service
COPY ./mcp /opt/blender-architecture/mcp
COPY ./web /opt/blender-architecture/web
COPY ./service/start.sh /opt/blender-architecture/start.sh
RUN sed -i 's/\r$//' /opt/blender-architecture/start.sh /opt/blender-architecture/service/editor/start.sh \
    && chmod 0755 /opt/blender-architecture/start.sh \
    && rm -rf /opt/blender-architecture/mcp/tests /opt/blender-architecture/web/tests \
    && find /opt/blender-architecture -name '__pycache__' -prune -exec rm -rf {} + \
    && chmod -R a+rX /opt/blender-architecture

# Smoke test at build time: Blender starts, the generator builds a house, Cycles (not a fallback engine)
# renders 1 sample; the MCP server and the web import; the editor's programs are there. A missing
# library fails the build here, not on the node.
RUN blender --background --factory-startup --python /opt/blender-architecture/build_house.py -- \
        /opt/blender-architecture/examples/small_house.json --render /tmp/smoke.png \
        --engine CYCLES --samples 1 --width 64 --height 48 > /tmp/smoke.log 2>&1 \
    || { tail -40 /tmp/smoke.log; exit 1; }; \
    test -s /tmp/smoke.png && grep -E "^\[build_house\] (rendering with CYCLES|wrote)" /tmp/smoke.log \
    && grep -q "rendering with CYCLES" /tmp/smoke.log \
    && rm -rf /tmp/smoke.png /tmp/smoke.log \
    && REPO_DIR=/opt/blender-architecture python3 /opt/blender-architecture/mcp/server.py --help > /dev/null \
    && python3 -c "import importlib.util as u; s = u.spec_from_file_location('web', '/opt/blender-architecture/web/gateway.py'); s.loader.exec_module(u.module_from_spec(s))" \
    && command -v Xvnc websockify xdotool > /dev/null && test -f /usr/share/novnc/vnc.html \
    && HOME=/tmp/hb-smoke blender --background --factory-startup --python-expr "import bpy, sys; \
bpy.ops.extensions.package_install_files(filepath='$HOME_BUILDER_ZIP', repo='user_default', enable_on_install=True); \
sys.exit(0 if any(n.endswith('.home_builder_5') for n in bpy.context.preferences.addons.keys()) else 1)" \
         > /tmp/hb-smoke.log 2>&1 || { tail -30 /tmp/hb-smoke.log; exit 1; }; \
    rm -rf /tmp/hb-smoke /tmp/hb-smoke.log
