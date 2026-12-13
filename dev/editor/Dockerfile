# The `editor` of docker-compose.yml (profile "editor"): the whole Blender 5.1 window, the same
# binary as the Celaut service, on a virtual X display, in the browser through noVNC
# (service/editor/start.sh; web/gateway.py proxies noVNC on http://localhost:8080/novnc/).
#
#   Xvnc (TigerVNC: X server + VNC in one, no GPU)  <-  Blender GUI (OpenGL on Mesa llvmpipe)
#   websockify + noVNC on port 6080                ->  the web container
#
# The programs of the editor and Home Builder 5 ($HOME_BUILDER_ZIP, pinned by its sha256) are in
# the image of the service (.service/Dockerfile): this image is the development image
# (dev/Dockerfile) with the display. The add-on (blender/) is built from /src at each start.
FROM dev
ENV DISPLAY=:1 EDITOR_GEOMETRY=1600x900
EXPOSE 6080
CMD ["sh", "service/editor/start.sh"]
