# Multi-building model (Fase 15+, stacked on PR #30)

Josemi on #30: *"yes, we want a multi-building model!!"*. This is the design of it. The single
house of today stays the unit of design: a **site plan** is a list of houses placed on one piece
of shared ground.

## 1. The model (`blender/model/siteplan.py`, pure Python)

```
SitePlan
  name            the site's name (the name of the first house when it is made from one)
  buildings       [Building]       ordered; at least one
  active          "b2"             the building the tools that name none work on
  ground          Ground | None    the shared environment (None while there is one building)

Building
  id              "b1", "b2", ...  stable inside the site, never reused while the site lives
  house           House            exactly today's House (rooms, walls, roof, stairs, furniture...)
  x, y            metres           where the house's local origin (0, 0) is on the site
  rotation        degrees          counter-clockwise about that origin (seen from above)
  name            = house.name     unique in the site

Ground (only with 2+ buildings)
  terrain         Terrain          size / resolution / relief / path / grass / rocks / trees by hand
                                   (site coordinates)
  tree_count      int              automatic trees (when terrain.trees is None)
  seed            int              of the environment layout
  terrain_margin  float            garden around the buildings
  site            Site | None      the construction.Site of today: climate zone, province,
                                   altitude, north, n50/q50, ld (outdoor noise), obstruction
```

Why `SitePlan` and not `Site`: `Site` is already `blender/model/construction.py:Site` (climate
zone, north, airtightness, noise): those are exactly the *site settings* the issue lists, so they
stay that class and become a field of the shared ground. `blender/model/site.py` (#30) keeps its
role: placements / scatter / LOD keys for the benchmark village.

A building's world transform is `world = R(rotation) · local + (x, y)`. Storing the transform of the
local origin (not of the centre) means a house that grows (a room added east) does not move the
rooms it already had. When an edit moves the house's coordinates (`shift_to_origin`: a room drawn
west of x = 0), the building's `x, y` absorb the shift, so nothing moves on the site.

### One building = one house, byte for byte

* A JSON **without** `buildings` (every house JSON of today) loads as a site plan of one building
  `b1` at (0, 0), rotation 0.
* A site plan with **one** building saves as that house's JSON, unchanged (`to_dict` is
  `house.to_dict()`): the environment, the climate, the trees are the house's own, as today. So
  every test, example, fixture, MCP answer and Blender file of a single house is identical.
* Because of that, the only building of a plan is always at (0, 0), rotation 0 (`move_building` /
  `rotate_building` of the only building are refused: there is nothing to move it against; turn
  the house with `set_site(north=...)` as today).
* **2+ buildings** save as

```json
{"schema_version": 1,
 "site_plan": {"name": "aldea", "active": "b2", "seed": 0, "tree_count": 6, "terrain_margin": 6.0},
 "terrain": {"size": 50, "resolution": 64, "relief": 0.8, "path": true, "grass": true, "rocks": 10},
 "site": {"zone": "D3", "north": 0},
 "buildings": [
   {"id": "b1", "x": 0, "y": 0, "rotation": 0, "house": {"schema_version": 1, "house": {...}, "floors": [...], "roof": {...}}},
   {"id": "b2", "x": 18, "y": 0, "rotation": 90, "house": {...}}]}
```

  Each building's `house` is its house JSON **without** `terrain`, `site`, `house.tree_count` and
  `house.terrain_margin` (they are the ground's); `house.seed` stays (the animation uses it).
* **Going from 1 to 2 buildings** (add_building): the ground is taken from the first house: its
  terrain (trees by hand included: the first house is at the origin, so its coordinates are the
  site's), tree count, seed, garden margin and climate. **Going back to 1** (remove_building): the
  ground goes back into the house that is left: it is moved to the origin (its trees by hand are
  turned into its coordinates; trees on it are dropped), renumbered `b1`, and saves as a plain
  house again. So *add a building, remove it* gives back the same JSON.
* `schema_version` is not raised: a plain house JSON is unchanged, and the site form is a new
  top-level shape (a `buildings` array) that older builds refuse cleanly ("house JSON has no
  floors" would be wrong, so `House.from_dict` names it: "this is a site plan of N buildings").

### Ids, names, addressing

* Ids `b1`, `b2`... are given in order and never reused inside a site (the next is the highest
  + 1), so an agent's reference stays valid after another building is removed.
* Names are the house names (unique; `add_building` names the new one `<style>_2`, `casa_3`...).
* Anything that names a building (`building` argument) accepts its id (`b2`), its name, or its
  1-based number (`2`, "la casa 2").
* Room / wall / opening / stair / furniture ids are per house, as today (`L0_kitchen:south` is
  in the building the command is about).

### Active building, undo, history

* `active` is the building every tool that names none works on (all the tools of today). The web
  view's click and `set_active_building` change it; it is saved in the site JSON.
* Changing the active building is **not** an undo step (it is a selection, like clicking a wall);
  every change to any building is, and there is **one** history for the site: undo takes back the
  last change wherever it was, and brings back the active building of that moment (you see what
  was undone). History labels say where: `b2: create_room`.
* A batch of commands may touch several buildings (each command its own `building`); it is still
  all or nothing and one undo step.

## 2. Validation and rules

* Hard (refused, like today's `House.validate`): every house valid on its own; ids and names
  unique; at most `MAX_BUILDINGS` (= 200, the village bench is 100); **buildings must not
  overlap**: the walls (room outlines grown by half the wall thickness) of two buildings never
  intersect.
* Soft (`rules.py`, warnings, never refused): per building exactly today's rules (each problem
  gets `building`); across buildings:
  * `buildings_too_close` (warning): less than `MIN_GAP` = 3 m between the walls of two buildings
    (the usual minimum separation of Spanish planning rules; a local plan may ask for more);
  * `roofs_overlap` (error severity, still not refused): the eaves of two buildings overlap
    (gap < overhang A + overhang B).
  (The detailed terrain grows to hold every building, so no building is ever off it.)

## 3. Tools (MCP), commands and the parser

* Every tool of today keeps its name, arguments and answers, and works on the active building.
  Every tool that is about one house gets an optional `building` argument (commands too, so one
  batch can edit two buildings). With one building nothing changes, and `building` may be omitted.
* The environment tools (`create_terrain`, `add_tree`, `remove_tree`, `move_tree`,
  `add_vegetation`, `add_path`, `set_site`, and `modify_house`'s `trees` / `seed`) act on the
  shared ground when there are 2+ buildings (their x, y are then site coordinates).
* New commands: `add_building` (`example` / `style` / `width` / `depth` / `floors`, or `copy` of
  another building; `side` north/south/east/west of `of` (default the active one), or `x, y` of its
  centre; `rotation`; `name`; it becomes the active one), `remove_building`, `move_building`
  (`dx, dy`, or `x, y` of its centre), `rotate_building` (`by` or `rotation`, about its centre),
  `set_active_building`. New read-only tool: `list_buildings`.
* `get_house` / `check_house` / the studies / `render_house` / `animate_house` / `export_house` take
  `building`; `get_site` returns the whole site plan JSON. `render_house` with `site: true` renders
  the whole site.
* The parser (`service/app/intents.py`): "añade otra casa al norte" / "add another house to the
  north", "copia la casa" / "copy the house", "mueve la casa 2 diez metros al este" / "move house 2
  10 m east", "gira la casa 2 90 grados", "trabaja en la casa 2" / "work on house 2", "borra la
  casa 2", "lista las casas".

## 4. Blender

* `build_house.py` takes a site JSON too: `blender/geometry/siteplan.py` builds every **distinct**
  house once (`#30`'s `generate_cached`: cache by the hash of the house JSON) and places
  collection instances; identical buildings share one source.
* The live link (`blender/live.py`, `set_house` with a site JSON) keeps that cache between
  updates: an edit regenerates only the building whose hash changed; moving / rotating a building
  only moves its instance; sources nobody uses any more are purged.
* One ground for the site (`blender/environment/site_layout.py`, pure: a `Layout` of many
  buildings): flat pads under every building, one path from each front door (it stops at another
  building's pad), the trees, rocks and grass avoiding every building.
* Renders: the whole site (`render_house(site=true)`, a camera that frames every building) or one
  building (`building`: that house alone, with the site's terrain settings, as today).
  Animation: one building is built (`animate_house(building=...)`), the whole site
  (`site=true`) builds that building among the others, already standing.
* Physics per building (`energy_study`, `acoustic_study`, `daylight_study`,
  `condensation_study`, `export_energyplus`, `get_construction`): `building` argument; each house
  is studied with the site's climate and noise, and its own north (the site's north turned by the
  building's rotation).

## 5. Web 3D view

* Every building is drawn. The active one is the house of today (all the tools, the floor
  selector, the cutaway, the interior, the stairs, the problems work on it, in its own
  coordinates); the others are drawn around it (one InstancedMesh per material for identical
  houses, #30's proxies past `LOD` metres).
* Click another building: it becomes the active one (highlighted outline; the camera keeps its
  place). The *Edificios* bar: add (north / east / south / west), copy, delete, rotate 90°, and
  "Mover" (drag a building on the ground; Esc cancels; the drop is one `move_building`).
* The floor selector is the active building's.

## 6. Open questions

1. **Shared vs per-building terrain pads**: one terrain for the site with a flat pad under each
   building (done). Should buildings be able to sit at different heights (terraced site)?
2. **Site-level vs building-level style**: each building has its own style today (a modern
   house next to a medieval one). Should the site have a default style that new buildings take
   (and "pon todo en estilo escandinavo" change all)?
3. **Max buildings**: 200 (the village bench is 100 at 60 fps instanced). Enough?
4. **Neighbours as obstructions** in the daylight / energy studies: today a building's study
   uses the site's `obstruction` angle; the other buildings could cast it automatically.
5. **One building saves as a plain house** (so its position is always the origin). OK, or
   should a lone building keep a position (e.g. for a site with a fixed road)?
6. **The undo of a selection**: changing the active building is not an undo step; undo brings
   back the active building of the undone step. OK?
7. **Trees of a site**: the ground keeps the house limit of 60 trees (`MAX_TREES`), whatever the
   number of buildings. Raise it per building (e.g. 60 + 10 per building)?
8. **Party walls**: two buildings whose walls touch (a terrace of houses) are allowed with a
   `buildings_too_close` warning (and `roofs_overlap`). Should a shared wall be one wall?
9. **The live editor and big sites**: with the editor open, every change of a 100-building site
   costs Blender 0.7-3.4 s and the web waits for it (`SETTLE`, up to 5 s). Should the web stop
   waiting for the editor on big sites, or the editor draw the ground with less detail?
10. **The Blender add-on panel** works on a house: with a site stored, *Generate* builds the site
    again and *Save JSON* saves the site; its house fields show the active building and do not
    edit the site (that is the web's and the MCP's job). Enough? (The AI GLADE panel, blender/addon/glade.py,
    now lists the buildings, makes one active and edits it through the MCP server.)
