"""The construction animation (README section 16, Milestone 3).

:mod:`.timeline` is pure Python (the events and their times, from the model),
testable without Blender; :mod:`.animate` turns the events into keyframes. The
submodule that needs ``bpy`` is not imported here, so
``blender.animation.timeline`` imports anywhere.
"""
