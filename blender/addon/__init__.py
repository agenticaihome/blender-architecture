"""AI GLADE Blender addon: the UI of the add-on that the package ``blender`` is.

Registers a property group on the Scene and, in the sidebar (N) of the 3D viewport, tab
AI GLADE, the AI GLADE panel (glade.py: the house, a command box, tools, styles, buildings,
rules, render and animation, through the same path as the web: hub.py) and the parametric
panel (Generate / Load JSON / Save JSON / Clear / live link).

``blender/__init__.py`` holds ``bl_info`` (classic add-on loader) and
``blender/blender_manifest.toml`` the manifest (extensions of 4.2+): the add-on
is the whole package, because the operators import ``..geometry`` and
``..model``.

The addon is a thin shell: all it does is turn panel values into a
:class:`blender.model.House` and hand it to the generator. No geometry logic
lives here.
"""

from __future__ import annotations

from . import glade, operators, panels, properties

_MODULES = (properties, operators, glade, panels)


def register() -> None:
    for module in _MODULES:
        module.register()


def unregister() -> None:
    for module in reversed(_MODULES):
        module.unregister()
