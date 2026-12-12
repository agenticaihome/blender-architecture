"""Stylized material palette (README section 13).

Every material is procedural (no image textures): stone and mortar
(:mod:`.stone`, with the Geometry Nodes of the stone walls), wood (:mod:`.wood`)
and roof tiles (:mod:`.roof`, with the Geometry Nodes of the tiles). The
colours of stone and tiles follow the style of the house.
"""

from .palette import PALETTE, MaterialSpec, get_or_create, get_palette, reset_cache

__all__ = ["PALETTE", "MaterialSpec", "get_or_create", "get_palette", "reset_cache"]
