"""The houses of the JavaScript tests (web/tests/builder.test.mjs), made by the Python model.

    python3 web/tests/make_fixtures.py     # writes web/tests/fixtures/houses.json

For each house: its JSON (House.to_dict), its walls (House.all_walls) (the JavaScript
derives them again and must find the same ids, ends, owners and thickness) and its roof height
(House.roof_height). test_web.py checks that the file is up to date.
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, REPO)

from blender.model import House, edits, roofs  # noqa: E402

FIXTURE = os.path.join(HERE, "fixtures", "houses.json")


def houses():
    out = {}
    for name in ("cottage", "medieval_house", "small_house"):
        out[name] = House.load(os.path.join(REPO, "examples", name + ".json"))
    box = House.simple(width=10, depth=8)
    out["box"] = box
    split = House.simple(width=10, depth=8)
    edits.create_wall(split, "main", x=4, name="kitchen")
    edits.create_room(split, name="studio", x=10, y=2, width=3, depth=4)  # a partial shared wall
    edits.add_door(split, wall="L0_kitchen:west", position=0.5)
    edits.snap(split)
    out["split"] = split
    two = House.simple(width=9, depth=7, floors=2)
    edits.create_room(two, name="porch", side="west", width=3, depth=7)
    edits.snap(two)
    out["two_floors_west"] = two
    # polygon rooms and angled walls (docs/FREE_FORM.md)
    bay = House.load(os.path.join(REPO, "examples", "cottage.json"))
    edits.create_room(bay, name="mirador", points=[[12, 0], [14, 1.5], [14, 4.5], [12, 6]])
    edits.add_window(bay, wall="L0_mirador:e0", position=0.5, size="small")
    edits.create_wall(bay, "salon", start=[0, 1], end=[7, 5], name="rincon")
    edits.snap(bay)
    out["polygons"] = bay
    ell = House.simple(width=10, depth=8)
    edits.create_room(ell, name="wing", points=[[10, 0], [14, 0], [14, 10], [10, 10]])
    edits.create_room(ell, name="tri", points=[[0, 8], [10, 8], [5, 11]])
    edits.modify_roof(ell, type="hip")
    edits.snap(ell)
    out["hip_ell"] = ell
    return out


def build():
    data = {}
    for name, house in houses().items():
        house.validate()
        walls = [{"id": w.id, "level": w.level, "start": [round(v, 5) for v in w.start],
                  "end": [round(v, 5) for v in w.end], "rooms": list(w.rooms), "exterior": w.exterior,
                  "thickness": round(w.thickness, 5), "base": round(w.base_z, 5)}
                 for w in house.all_walls()]
        data[name] = {"house": house.to_dict(), "walls": walls, "roof_height": round(house.roof_height(), 5),
                      "roof": roofs.geometry(house).to_dict()}
    return data


def main():
    with open(FIXTURE, "w", encoding="utf-8") as handle:
        json.dump(build(), handle, indent=1, sort_keys=True)
        handle.write("\n")


if __name__ == "__main__":
    main()
