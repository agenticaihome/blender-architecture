# Free-form walls and general roofs — design note (PR #22, review points 2 and 6)

**Resumen (ES):** una habitación pasa a ser un **polígono cerrado de lados rectos** (cualquier
ángulo); el rectángulo sigue siendo el caso común y el JSON de antes carga y se guarda igual,
byte a byte. Las paredes se siguen derivando de las habitaciones, ahora lado a lado: dos
habitaciones que comparten un lado comparten una pared, y las puertas y ventanas siguen siendo
"pared + posición 0–1". El tejado deja de ser un solo dos aguas sobre el rectángulo que lo
envuelve todo: se calcula con el **esqueleto recto** (*straight skeleton*) del contorno de la
casa, así que una planta en L tiene un tejado en L; tipos `gable` (dos aguas por ala, el de
siempre en un rectángulo), `hip` (a cuatro aguas / limatesas) y `flat`. Blender, la vista web y
los estudios físicos usan el mismo cálculo (Python puro). Las paredes curvas quedan fuera.

![an L-shaped cottage with an angled bay: a gable roof per wing, hips over the bay, trees placed by hand](preview_free_form.png)

## 1. Rooms: a closed polygon

```json
{"name": "salon", "x": 0, "y": 0, "width": 7, "depth": 6}                       // as before
{"name": "mirador", "x": 7, "y": 0, "width": 3, "depth": 6,
 "points": [[7, 0], [9, 1.5], [9, 4.5], [7, 6]]}                                // new
```

* `points` (optional): the corners, counter-clockwise (a clockwise list is turned on load),
  straight edges between consecutive points, closed (last → first). At least 3 points, no
  self-intersection, no repeated or collinear points (collinear middle points are dropped).
* With `points`, `x, y, width, depth` are its **bounding box** (written for old readers and for
  the tools that think in boxes; recomputed on load).
* Without `points` the room is the rectangle, exactly as today. A polygon that *is* an
  axis-aligned rectangle is stored as a rectangle (no `points`): rectangles stay the common case
  and every old JSON round-trips unchanged (`schema_version` stays 1: the change is additive).
* Validation: area ≥ 2 m², every edge ≥ 0.3 m, no two rooms of a floor overlap (polygon
  intersection area, via ear-clipping triangles + convex clipping), the room stays in the
  footprint box `[0, width] × [0, depth]` (the house still starts at (0, 0):
  `edits.shift_to_origin` moves every room, polygon or not).

## 2. Walls: derived per edge

`Floor.walls` keeps its algorithm, generalised from "horizontal / vertical lines" to "any line":

1. every edge of every room (4 for a rectangle, n for a polygon);
2. grouped by their infinite line: direction angle mod 180° (rounded to 1e-6 rad) + signed
   offset of the line; axis-aligned lines keep the old keys `H|y` and `V|x`;
3. split at every end point found on the line (T-junctions, partial shared walls);
4. identical pieces merged: **one wall with two owners = an interior wall shared by two rooms**.

Wall ids: axis-aligned edges keep the compass side (`L0_salon:south`, `…_0/_1` when split), so
**every existing id is unchanged**; an angled edge is `e<i>` (its index in the room's
`points`): `L0_mirador:e1`. A wall stays `start → end` + thickness + height; openings stay
`wall id + position 0–1 + width`, so doors and windows work on angled walls with no change.

## 3. Roofs: the straight skeleton of the outline

* Outline = the union of the rooms of the largest floor (normally the ground floor), by edge
  cancellation (shared edges cancel, what is left is the outer loop). Courtyards (holes) are
  covered (limit, said in the docs).
* `blender/model/roofs.py` (pure Python): the straight skeleton of that polygon (wavefront with
  edge and split events, so non-convex L/T/U and non-orthogonal plans work), every face is one
  roof plane at the roof pitch. The eaves are the outline pushed out by `overhang` and dropped
  by `overhang × tan(pitch)` (as today: the overhang hangs below the wall top).
* `type`:
  * `gable` (default, as today): on a single rectangle, **exactly the old roof** (same code
    path, same numbers, `ridge_axis` honoured). On any other plan: the skeleton, with the end
    triangle of every wing (an edge whose two corners are convex) turned into a vertical gable
    by running the ridge out to that wall: one gable roof per wing, the wings meeting in
    valleys.
  * `hip`: the skeleton as is (every eave slopes; a rectangle gets the classic hip roof).
  * `flat`: one slab over the outline (pitch ignored, a 2° fall is not modelled), a parapet.
* Output: `[{kind: slope|gable, points: [[x, y, z]…]}]` + ridges/hips/valleys as segments. It
  feeds Blender (one slab per face, tiles laid in each face's own frame: along the eave, down
  the slope), the web view (the server sends the faces with the house: the browser never
  re-implements the skeleton), and the physics envelope (slope area, gable walls and their
  orientation come from the faces).
* New edits/tools: `create_roof` / `modify_roof` `type: gable | hip | flat`; the web view has
  a roof-type picker; sentences "tejado a cuatro aguas", "tejado plano", "hip roof".

## 4. Edits and tools

| tool | change |
| --- | --- |
| `create_room` | + `points` (instead of x/y/width/depth) |
| `create_wall` | + `start`, `end`: split a room along any straight line (both ends on its edges); `x` / `y` as today |
| `delete_wall` | merges the two rooms of a shared wall: rectangles as today, any polygons by union |
| `modify_wall` | `offset` moves the room corners on that line along the wall's normal (any angle; + = the right of start → end for an angled wall); a rectangle stays a rectangle |
| `move_room` | translates the polygon |
| `resize_room` | on a polygon room scales it to the new box (from its south-west corner) |
| `create_roof` / `modify_roof` | `type: gable | hip | flat` |
| RuleParser | "tejado a cuatro aguas / plano / a dos aguas", "hip / flat / gable roof" (polygon rooms are drawn, not described in words) |

## 5. Impact list (what changes where)

| area | change |
| --- | --- |
| `blender/model/house.py` | `Room.points`, polygon helpers (area, contains, overlap), per-edge wall derivation |
| `blender/model/roofs.py` (new) | outline, straight skeleton, gable/hip/flat faces |
| `blender/model/edits.py` | the tools above; `snap` rounds polygon points to 1 mm |
| Blender generator | walls already use start/end/angle; outward side by point-in-polygon; floor slabs = polygon prisms; roof = one slab per face (tiles in each face's frame), gables from the faces; stones GN unchanged (wall-local) |
| openings | unchanged (wall + position) |
| terrain pad / path | pad = box around the outline (as today); the path starts at the front door (any wall angle) |
| physics | envelope: wall orientation from the wall normal (any angle → 8 sectors), room area = polygon area, roof areas and gables from the faces; acoustics/daylight use room area/volume (polygon) |
| MCP / RuleParser | tool schemas above; roof-type sentences |
| web | `deriveWalls` port (JSON fixtures from Python keep both equal), wall boxes in each wall's frame, polygon floors, picking of oriented walls and polygon rooms, a Polygon tool (click corners, 15° angle snapping, Shift = free), roof faces from the server, roof-type picker |
| interiors (#23) | furniture layout is by rectangles: on a polygon room it uses the room's axis-aligned walls only (rebase of #23 after #22) |

## 6. Out of scope

**Curved walls.** They would need arc edges (e.g. a DXF-style `bulge` per edge), segmented
meshes, openings on arcs and a skeleton of curved outlines. The polygon representation leaves
room for it (an optional `bulge` per edge) but nothing of it is in this PR.
