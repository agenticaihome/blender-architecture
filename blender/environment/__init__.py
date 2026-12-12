"""The environment of the house (README sections 14 and 15): terrain, grass, trees, rocks.

:mod:`.layout` is pure Python (heights, the path, the zones, where each prop
stands), testable without Blender; :mod:`.terrain`, :mod:`.vegetation` and
:mod:`.assets` turn it into meshes and Geometry Nodes. The submodules that need
``bpy`` are not imported here, so ``blender.environment.layout`` imports anywhere.
"""
