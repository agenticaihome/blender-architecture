"""A site of many houses in Blender (README section 24, blender/geometry/site.py): each distinct
house generated once and instanced, far houses as proxies, trees and stones as GN instances.
Run by tests/run_in_blender.py."""

import os
import sys

import bpy

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
if REPO not in sys.path:
    sys.path.insert(0, REPO)

from blender.geometry import site  # noqa: E402
from blender.model import House  # noqa: E402


def _houses():
    a = House.load(os.path.join(REPO, "examples", "small_house.json"))
    b = House.load(os.path.join(REPO, "examples", "small_house.json"))
    b.style = "modern"
    return [a, b]


def _instances():
    dg = bpy.context.evaluated_depsgraph_get()
    return sum(1 for i in dg.object_instances if i.is_instance)


def test_a_site_generates_each_house_once_and_instances_it():
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    places = site.placements(_houses(), 6, spacing=30)
    stats = site.build_site(places, trees=40, decor=80, mode="instanced")
    assert stats["generated"] == 2 and stats["full"] == 6 and stats["proxies"] == 0
    assert stats["trees"] == 40 and stats["decor"] == 80
    empties = [o for o in bpy.data.collections[site.SITE_COLLECTION].objects if o.instance_type == "COLLECTION"]
    assert len(empties) == 6 and len({o.instance_collection.name for o in empties}) == 2
    sources = bpy.data.collections[site.SOURCES_COLLECTION]
    assert not any(c.name == sources.name for c in bpy.context.scene.collection.children)  # not drawn by itself
    bpy.context.view_layer.update()
    assert _instances() > 6 * 20 + 120  # the objects of 6 houses + the trees and stones
    # a house is generated again (the editor's house) without touching the site
    from blender.geometry import generator
    generator.generate_house(_houses()[0], environment=False)
    assert len(bpy.data.collections[site.SITE_COLLECTION].objects) == 8
    site.clear_site()
    assert bpy.data.collections.get(site.SITE_COLLECTION) is None


def test_far_houses_are_proxies_and_naive_generates_every_house():
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    places = site.placements(_houses(), 9, spacing=40)
    stats = site.build_site(places, mode="lod", camera=(-40.0, -40.0, 10.0), lod=50.0)
    assert stats["full"] == 3 and stats["proxies"] == 6 and stats["generated"] == 2
    proxy = bpy.data.collections["AIG_SiteProxy_0"]
    tris = sum(len(p.vertices) - 2 for o in proxy.objects for p in o.data.polygons)
    assert 4 < tris < 200, tris
    assert {o["aig_type"] for o in proxy.objects} == {"proxy"}
    naive = site.build_site(places[:3], mode="naive")
    assert naive["generated"] == 3 and naive["full"] == 3
    site.clear_site()
