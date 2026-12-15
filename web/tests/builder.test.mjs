// Tests of the 3D view's pure modules (web/builder/model.js, web/builder/mesh.js), with node:
//
//     node --test web/tests/builder.test.mjs      (node 18 or newer; no package)
//
// fixtures/houses.json is made by the Python model (web/tests/make_fixtures.py): the walls the
// JavaScript derives must be the Python ones.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import * as M from "../builder/model.js";
import { boxEdges, buildHouse, look } from "../builder/mesh.js";

const fixtures = JSON.parse(readFileSync(new URL("./fixtures/houses.json", import.meta.url)));
const close = (a, b, eps = 1e-4) => Math.abs(a - b) < eps;

test("the walls are derived from the rooms as in Python (ids, ends, owners, thickness)", () => {
  for (const [name, fx] of Object.entries(fixtures)) {
    const mine = M.allWalls(fx.house);
    assert.equal(mine.length, fx.walls.length, name);
    mine.forEach((w, i) => {
      const py = fx.walls[i];
      assert.equal(w.id, py.id, name);
      assert.deepEqual(w.rooms, py.rooms, `${name} ${w.id}`);
      assert.equal(w.exterior, py.exterior, `${name} ${w.id}`);
      assert.ok(close(w.thickness, py.thickness) && close(w.base, py.base), `${name} ${w.id}`);
      for (const k of [0, 1]) assert.ok(close(w.start[k], py.start[k]) && close(w.end[k], py.end[k]), `${name} ${w.id}`);
    });
  }
});

test("the roof is the Python roof (ridge height over the footprint; any plan: the server's faces)", () => {
  for (const [name, fx] of Object.entries(fixtures)) {
    if (fx.roof.legacy) assert.ok(close(M.roof(fx.house).rise, fx.roof_height), name);
    else {
      const out = buildHouse(fx.house, { roof: fx.roof });
      const top = Math.max(...out.roof.faces.flatMap((f) => f.points.map((p) => p[2])));
      assert.ok(close(top - fx.roof.eave, fx.roof_height, 1e-3), name);
    }
  }
});

test("snap: to a room edge within reach, else to the grid", () => {
  assert.deepEqual(M.snap(4.31, [0, 4, 10]), [4, 4]);
  assert.deepEqual(M.snap(5.13, [0, 4, 10]), [5.25, null]);
  assert.deepEqual(M.snap(-0.2, [0]), [0, 0]);
  const box = fixtures.box.house;
  // drawn from just off the east wall: the west side snaps onto it
  const rect = M.snapRect([10.2, 1.1], [13.9, 4.6], box);
  assert.deepEqual([rect.x0, rect.y0, rect.x1, rect.y1], [10, 1, 14, 4.5]);
  // a tiny drag still gives the smallest room, from where it started
  const tiny = M.snapRect([12, 2], [12.3, 2.2], box);
  assert.ok(tiny.x1 - tiny.x0 >= M.MIN_SIDE && tiny.y1 - tiny.y0 >= M.MIN_SIDE && tiny.x0 === 12);
});

test("draw a room: create_room; west or south of the house it shifts the house", () => {
  const box = fixtures.box.house;
  const east = M.drawRoom(box, { x0: 10, y0: 0, x1: 14, y1: 3 });
  assert.deepEqual(east.command, { action: "create_room", name: "room_2", level: 0, x: 10, y: 0, width: 4, depth: 3 });
  assert.deepEqual(east.shift, { dx: 0, dy: 0 });
  assert.equal(M.floorAt(east.preview, 0).rooms.length, 2);
  assert.equal(M.floorAt(box, 0).rooms.length, 1, "the house itself is not changed");
  const west = M.drawRoom(box, { x0: -3, y0: -1, x1: 0, y1: 4 });
  assert.equal(west.command.x, -3);
  assert.deepEqual(west.shift, { dx: 3, dy: 1 });
  assert.equal(M.rectProblem({ x0: 8, y0: 2, x1: 12, y1: 5 }, box), "it would overlap room main");
  assert.match(M.rectProblem({ x0: 10, y0: 0, x1: 41, y1: 3 }, box), /at most 40 m/);
  assert.equal(M.rectProblem({ x0: 10, y0: 0, x1: 14, y1: 3 }, box), null);
});

test("drag a wall: modify_wall; the rooms on its line follow; too small is refused", () => {
  const split = fixtures.split.house;
  const walls = M.allWalls(split);
  const inner = walls.find((w) => w.id === "L0_kitchen:west");
  const moved = M.moveWall(split, inner, 1);
  assert.deepEqual(moved.command, { action: "modify_wall", wall: "L0_kitchen:west", offset: 1 });
  const rooms = Object.fromEntries(M.floorAt(moved.preview, 0).rooms.map((r) => [r.name, r]));
  assert.equal(rooms.main.width, 5);
  assert.equal(rooms.kitchen.x, 5);
  assert.equal(rooms.kitchen.width, 5);
  assert.equal(moved.problem, null);
  assert.match(M.moveWall(split, inner, 5).problem, /at least 1.5 m/);
  const west = walls.find((w) => w.id === "L0_main:west");
  const out = M.moveWall(split, west, -2);
  assert.deepEqual(out.shift, { dx: 2, dy: 0 });
  assert.equal(M.floorAt(out.preview, 0).rooms.find((r) => r.name === "main").width, 6);
});

test("windows and doors: placed on a wall, never on top of another, slid as one batch", () => {
  const box = fixtures.box.house;
  const walls = M.allWalls(box);
  const north = walls.find((w) => w.id === "L0_main:north");  // has a window at 0.5 (5 m)
  assert.match(M.addOpening(box, north, 5, "window").problem, /there is a window/);
  const added = M.addOpening(box, north, 1.2, "window");
  assert.deepEqual(added.command, { action: "add_window", wall: "L0_main:north", position: 0.12 });
  // clamped so that it keeps END_GAP of wall
  assert.equal(M.addOpening(box, north, 0, "window").command.position, M.placeOpening(M.floorAt(box, 0), north, 0, "window").position);
  assert.ok(M.placeOpening(M.floorAt(box, 0), north, 0, "window").u >= M.END_GAP + 0.7 - 1e-9);
  const split = fixtures.split.house;
  const inner = M.allWalls(split).find((w) => w.id === "L0_kitchen:west");
  assert.match(M.addOpening(split, inner, 3, "window").problem, /outside wall/);
  assert.equal(M.addOpening(split, inner, 5, "door").command.action, "add_door");
  const window = M.openings(M.floorAt(box, 0)).find((o) => o.wall === north.id);
  const slid = M.slideOpening(box, north, window, 7.5);
  assert.deepEqual(slid.commands, [
    { action: "remove_window", wall: "L0_main:north", position: 0.5 },
    { action: "add_window", wall: "L0_main:north", position: 0.75, width: 1.4, height: 1.2, sill: 0.9 }]);
  assert.equal(M.slideOpening(box, north, window, 5).same, true);
});

test("roof pitch, delete", () => {
  const box = fixtures.box.house;
  assert.deepEqual(M.setPitch(box, 80).command, { action: "modify_roof", pitch: 60 });
  assert.deepEqual(M.setPitch(box, 22.4).command, { action: "modify_roof", pitch: 22 });
  assert.match(M.deleteCommand(box, { kind: "room", name: "main", level: 0 }).problem, /only room/);
  const split = fixtures.split.house;
  assert.deepEqual(M.deleteCommand(split, { kind: "room", name: "studio", level: 0 }).command,
                   { action: "delete_room", name: "studio", level: 0 });
  assert.deepEqual(M.deleteCommand(box, { kind: "window", wall: "L0_main:east", position: 0.5, level: 0 }).command,
                   { action: "remove_window", wall: "L0_main:east", position: 0.5 });
});

test("pick: the ray finds the roof, a wall, a window, a floor, the ground", () => {
  const box = fixtures.box.house;
  const down = [0, 0, -1];
  assert.equal(M.pick(box, [5, 4, 50], down).kind, "roof");
  assert.equal(M.pick(box, [5, 4, 50], down, null, { roofOn: false }).kind, "room");
  assert.equal(M.pick(box, [20, 20, 50], down).kind, "ground");
  // from the south, level: the south wall (door at 0.5: 5 m, 0.9 wide, 2.1 high)
  const wall = M.pick(box, [2, -10, 1.5], [0, 1, 0], null, { roofOn: false });
  assert.equal(wall.kind, "wall");
  assert.equal(wall.wall.id, "L0_main:south");
  assert.ok(close(wall.u, 2));
  assert.equal(M.pick(box, [5, -10, 1.0], [0, 1, 0]).kind, "door");
  assert.equal(M.pick(box, [5, 20, 1.5], [0, -1, 0]).kind, "window");
  // the roof from the side, under the ridge
  const rf = M.roof(box);
  assert.equal(M.pick(box, [5, -20, rf.eave + 0.5], [0, 1, -0.02]).kind, "roof");
});

test("the mesh: every material of the house, finite triangles, holes for the openings", () => {
  for (const [name, fx] of Object.entries(fixtures)) {
    const env = { trees: [{ kind: "tree_round", x: -5, y: -5, scale: 1, rotation: 0 }], path: [[5, -1.2], [5, -12]], pad: [-1.2, -1.2, 11.2, 9.2], garden: 12, roof: fx.roof };
    const out = buildHouse(fx.house, env);
    const windows = fx.house.floors.some((f) => f.windows.length);
    for (const need of ["floor", "roof", "ridge", "ground", "pad", "path", "pathstone", look(fx.house).wall, ...(windows ? ["glass", "frame"] : [])]) assert.ok(out.parts[need], `${name} ${need}`);
    for (const [mat, p] of Object.entries(out.parts)) {
      assert.equal(p.positions.length % 9, 0, `${name} ${mat}`);
      assert.equal(p.positions.length, p.normals.length);
      assert.equal(p.uvs.length / 2, p.positions.length / 3);
      assert.ok(p.positions.every(Number.isFinite) && p.uvs.every(Number.isFinite), `${name} ${mat}`);
      for (let i = 0; i < p.normals.length; i += 3) assert.ok(close(Math.hypot(p.normals[i], p.normals[i + 1], p.normals[i + 2]), 1, 1e-3));
    }
    assert.equal(out.trees.length, 1);
    // three.js axes: Y up, Z = -y; the walls stand between 0 and the eaves
    const wall = out.parts[look(fx.house).wall].positions;
    let top = -Infinity;
    for (let i = 1; i < wall.length; i += 3) top = Math.max(top, wall[i]);
    assert.ok(close(top, M.totalHeight(fx.house), 1e-3), name);
  }
  // the window of the box house leaves a hole: no wall triangle crosses its middle
  const box = buildHouse(fixtures.box.house, null);
  const p = box.parts.plaster.positions;  // the north window: x 4.3-5.7, z 0.9-2.1 at y = 8 (Z = -8)
  for (let i = 0; i < p.length; i += 9) {
    const xs = [p[i], p[i + 3], p[i + 6]], ys = [p[i + 1], p[i + 4], p[i + 7]], zs = [p[i + 2], p[i + 5], p[i + 8]];
    const onWall = zs.every((z) => Math.abs(z + 8) < 0.2);
    const inside = Math.min(...xs) < 5 && Math.max(...xs) > 5 && Math.min(...ys) < 1.5 && Math.max(...ys) > 1.5;
    assert.ok(!(onWall && inside), "a wall triangle covers the window");
  }
});

test("the mesh is fast enough to be rebuilt every frame of a drag", () => {
  const cottage = fixtures.cottage.house;
  buildHouse(cottage);
  const t0 = performance.now();
  for (let i = 0; i < 50; i++) buildHouse(cottage);
  const ms = (performance.now() - t0) / 50;
  console.log(`# buildHouse(cottage): ${ms.toFixed(2)} ms`);
  assert.ok(ms < 8, `${ms} ms`);
});

test("boxEdges: 12 edges in three.js axes", () => {
  const e = boxEdges([0, 0, 0], [1, 2, 3]);
  assert.equal(e.length, 12 * 2 * 3);
  assert.deepEqual(e.slice(0, 6), [0, 0, -0, 1, 0, -0]);
});

test("polygon rooms (docs/FREE_FORM.md): angled walls picked in their own frame, polygon floors, outward", () => {
  const fx = fixtures.polygons;
  const f = M.floorAt(fx.house, 0);
  const bay = M.deriveWalls(f).find((w) => w.id === "L0_mirador:e0");  // (12, 0) -> (14, 1.5)
  assert.ok(close(bay.length, 2.5));
  const [nx, ny] = M.outward(bay, f);
  assert.ok(close(nx, 0.6) && close(ny, -0.8), `${nx} ${ny}`);
  // a ray from outside the bay towards the middle of its angled wall hits that wall
  const mid = M.wallPoint(bay, 0.6);
  const hit = M.pick(fx.house, [mid[0] + nx * 10, mid[1] + ny * 10, 1.0], [-nx, -ny, 0], null, { roofOn: false });
  assert.equal(hit.wall.id, "L0_mirador:e0");
  assert.ok(close(hit.u, 0.6, 0.2));
  // from above, the point of a polygon room is that room (not its box)
  const rincon = f.rooms.find((r) => r.name === "rincon");
  const inRincon = [6, 0.5];  // under the cut from (0, 1) to (7, 5): rincon is on its right
  assert.ok(M.inside(rincon.points, ...inRincon));
  const down = M.pick(fx.house, [inRincon[0], inRincon[1], 30], [0, 0, -1], null, { roofOn: false });
  assert.equal(down.kind, "room");
  assert.equal(down.room.name, "rincon");
  // the mesh has the polygon floors (triangles inside the room)
  const out = buildHouse(fx.house, null, { roof: false, ground: false });
  assert.ok(out.parts.floor.positions.length > 0);
});

test("any roof: faces from the server, picked, previewed at another pitch", () => {
  const fx = fixtures.hip_ell;
  assert.equal(fx.roof.type, "hip");
  assert.ok(!fx.roof.legacy && fx.roof.faces.every((f) => f.kind === "slope"));
  const t = M.rayFaces(fx.roof.faces, [5, 4, 50], [0, 0, -1]);
  assert.ok(t !== null && 50 - t > fx.roof.eave);
  const hit = M.pick(fx.house, [5, 4, 50], [0, 0, -1], null, { roofFaces: fx.roof });
  assert.equal(hit.kind, "roof");
  const steeper = buildHouse(fx.house, { roof: fx.roof }, { pitch: fx.house.roof.pitch + 10 });
  const flat = buildHouse(fx.house, { roof: fx.roof });
  assert.ok(steeper.box[1][2] > flat.box[1][2] + 0.3);
  // L-shaped gable: the polygons fixture has gable faces (vertical) -> gable walls in the mesh
  const gable = fixtures.polygons.roof;
  if (!gable.legacy) assert.ok(gable.faces.some((f) => f.kind === "gable"));
});

test("drawing at any angle: corners snap to 15° and 0.25 m (Shift: free), polygon room, cut, angled wall drag", () => {
  const box = fixtures.box.house;  // main 10 x 8
  const c = M.snapCorner([10, 0], [12.1, 1.3], box, 0);
  assert.equal(c.snapped, "angle");
  assert.equal(c.angle % 15, 0);
  assert.ok(close(c.length % 0.25, 0, 1e-9) && close(Math.hypot(c.p[0] - 10, c.p[1]), c.length, 1e-4));
  assert.deepEqual(M.snapCorner([10, 0], [10.2, 7.85], box, 0).p, [10, 8]);  // a room corner within reach
  const free = M.snapCorner([10, 0], [12.13, 1.37], box, 0, true);
  assert.equal(free.snapped, null);
  const bay = M.drawPolygon(box, [[10, 0], [12, 1.5], [12, 4.5], [10, 6]], 0);
  assert.equal(bay.problem, null);
  assert.equal(bay.command.action, "create_room");
  assert.equal(bay.command.points.length, 4);
  assert.match(M.drawPolygon(box, [[5, 2], [14, 2], [14, 5]], 0).problem, /overlap room main/);
  assert.match(M.drawPolygon(box, [[11, 0], [14, 3], [14, 0], [11, 3]], 0).problem, /cross|small/);
  const cut = M.cutRoom(box, [0, 1], [10, 6], 0);
  assert.equal(cut.command.action, "create_wall");
  assert.equal(cut.command.room, "main");
  assert.deepEqual(cut.command.start, [0, 1]);
  const poly = fixtures.polygons.house;
  const e0 = M.deriveWalls(M.floorAt(poly, 0)).find((w) => w.id === "L0_mirador:e0");
  const moved = M.moveWall(poly, e0, 0.3);
  assert.equal(moved.command.action, "modify_wall");
  assert.deepEqual(moved.rooms, ["mirador"]);
  const before = M.floorAt(poly, 0).rooms.find((r) => r.name === "mirador");
  const after = M.floorAt(moved.preview, 0).rooms.find((r) => r.name === "mirador");
  assert.ok(Math.abs(M.polyArea(after.points)) > Math.abs(M.polyArea(M.corners(before))));
});
