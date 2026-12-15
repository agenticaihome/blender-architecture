// Tests of the furniture of the 3D view (web/builder/furniture.js, and its part of mesh.js), with node:
//
//     node --test web/tests/furniture.test.mjs
//
// fixtures/furniture.json is made by Python (web/tests/make_fixtures.py, blender/interior/): the
// catalogue, the boxes of every piece, the plans of furnished rooms and whether a moved piece fits
// must be the same here.

import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import * as F from "../builder/furniture.js";
import * as M from "../builder/model.js";
import { CUT, buildHouse } from "../builder/mesh.js";

const fx = JSON.parse(readFileSync(new URL("./fixtures/furniture.json", import.meta.url)));
const close = (a, b, eps = 2e-4) => Math.abs(a - b) < eps;
const closeAll = (a, b, eps) => a.length === b.length && a.every((v, i) => close(v, b[i], eps));

test("the catalogue is the Python one", () => {
  assert.deepEqual(Object.keys(F.TYPES).sort(), Object.keys(fx.types).sort());
  for (const [t, v] of Object.entries(fx.types)) assert.deepEqual(F.TYPES[t].slice(0, 6), v, t);
  assert.deepEqual(F.KIND_TYPES, fx.kind_types);
  assert.deepEqual(F.MATERIALS, fx.materials);
});

test("the boxes of every piece are the Python boxes", () => {
  for (const [key, { size, boxes }] of Object.entries(fx.boxes)) {
    const type = key.split("@")[0];
    const mine = F.boxes(type, ...size);
    assert.equal(mine.length, boxes.length, key);
    mine.forEach(([m, a, b], i) => {
      assert.equal(m, boxes[i][0], `${key} ${i}`);
      assert.ok(closeAll(a, boxes[i][1]) && closeAll(b, boxes[i][2]), `${key} ${i}: ${a} ${b} vs ${boxes[i][1]} ${boxes[i][2]}`);
    });
  }
});

test("the plan of a room (inside, door swings, window fronts) is the Python plan", () => {
  for (const [name, h] of Object.entries(fx.houses)) {
    for (const py of h.plans) {
      const f = M.floorAt(h.house, py.level);
      const room = f.rooms.find((r) => r.name === py.room);
      const plan = F.planRoom(f, room, M.deriveWalls(f, M.baseZ(h.house, f.level)));
      assert.ok(closeAll(plan.interior.flat(), py.interior.flat(), 1e-4), `${name} ${py.room}`);
      assert.equal(plan.doors.length, py.doors.length, `${name} ${py.room} doors`);
      plan.doors.forEach((r, i) => assert.ok(closeAll(r.flat(), py.doors[i].flat(), 1e-4), `${name} ${py.room} door ${i}`));
      assert.equal(plan.windows.length, py.windows.length, `${name} ${py.room} windows`);
      plan.windows.forEach(([r, sill], i) => assert.ok(closeAll(r.flat(), py.windows[i][0].flat(), 1e-4) && sill === py.windows[i][1]));
    }
  }
});

test("every piece of the automatic layout fits, and a moved piece fits or not as in Python", () => {
  let checked = 0, refused = 0;
  for (const [name, h] of Object.entries(fx.houses)) {
    const plans = {};
    for (const py of h.plans) {
      const f = M.floorAt(h.house, py.level);
      plans[py.level + "/" + py.room] = F.planRoom(f, f.rooms.find((r) => r.name === py.room), M.deriveWalls(f, M.baseZ(h.house, f.level)));
    }
    for (const room of h.interior.rooms) {
      const plan = plans[room.level + "/" + room.room];
      for (const p of room.pieces) assert.equal(F.problem(plan, p, room.pieces), null, `${name} ${p.id}`);
    }
    for (const { piece, problem } of h.probes) {
      const room = h.interior.rooms.find((r) => r.room === piece.room && r.level === piece.level);
      const mine = F.problem(plans[piece.level + "/" + piece.room], piece, room.pieces);
      assert.equal(mine, problem, `${name} ${piece.id} at ${piece.x}, ${piece.y} turned ${piece.rotation}`);
      checked++;
      if (problem) refused++;
    }
  }
  assert.ok(checked > 200 && refused > 50 && refused < checked, `${checked} probes, ${refused} refused`);
});

test("snap: onto the grid and back against the wall it is near; facing: back to the nearest wall", () => {
  const plan = { interior: [0.125, 0.125, 3.875, 3.875], doors: [], windows: [] };
  const bed = { type: "bed", width: 1.6, depth: 2.0, height: 0.55, rotation: 0, x: 2, y: 2 };
  assert.deepEqual(F.snapPiece(plan, bed, 2.012, 1.31), [2, 1.145]);  // the back on the south wall (gap 0.02)
  assert.deepEqual(F.snapPiece(plan, bed, 2.012, 1.9), [2, 1.9]);  // far from the walls: the grid
  assert.deepEqual(F.snapPiece(plan, bed, 1.99, 1.93, 0.25, [1.975, 1.975]), [1.975, 1.925]);  // the move on the grid
  assert.equal(F.facing(plan, 0.5, 2), 270);
  assert.equal(F.facing(plan, 2, 3.6), 180);
  assert.equal(F.facing(plan, 3.7, 1.0), 90);
});

test("the mesh draws the pieces, and the cutaway cuts the walls and leaves out the roof", () => {
  const h = fx.houses.cottage;
  const pieces = h.interior.rooms.flatMap((r) => r.pieces);
  const full = buildHouse(h.house, null, { pieces });
  assert.ok(full.parts.f_wood && full.parts.f_fabric && full.parts.roof);
  const cut = buildHouse(h.house, null, { pieces, cut: CUT, top: 0 });
  assert.ok(!cut.parts.roof && cut.parts.f_wood);
  let top = 0;
  for (const name of ["stone", "plaster"]) {
    const p = cut.parts[name];
    if (!p) continue;
    for (let i = 1; i < p.positions.length; i += 3) top = Math.max(top, p.positions[i]);
  }
  assert.ok(top <= CUT + 1e-6, `walls up to ${top}`);
  const bare = buildHouse(h.house, null, {});
  assert.ok(!bare.parts.f_wood);
});

test("a ray picks the piece it meets first", () => {
  const pieces = fx.houses.cottage.interior.rooms.flatMap((r) => r.pieces);
  const bed = pieces.find((p) => p.type === "bed");
  const hit = F.pickPiece(pieces, [bed.x, bed.y, 10], [0, 0, -1], M.rayBox);
  assert.equal(hit.piece.id, "bed");
  assert.ok(close(hit.t, 10 - bed.height, 1e-6));
  assert.equal(F.pickPiece(pieces, [-5, -5, 10], [0, 0, -1], M.rayBox), null);
});

test("polygon rooms: the plan is a polygon, pieces against an angled wall take its angle and fit", () => {
  const h = fx.houses.polygon_rooms;
  const rooms = Object.fromEntries(h.interior.rooms.map((r) => [r.room, r]));
  const f = M.floorAt(h.house, 0), walls = M.deriveWalls(f, 0);
  const plan = (name) => F.planRoom(f, f.rooms.find((r) => r.name === name), walls);
  const ell = plan("dormitorio");
  assert.equal(ell.interior.length, 6);
  assert.ok(rooms.dormitorio.pieces.some((p) => p.type === "bed"));
  const office = plan("despacho");
  const desk = rooms.despacho.pieces.find((p) => p.type === "desk");
  assert.ok(desk && !F.rightAngle(desk.rotation), `desk turned ${desk && desk.rotation}`);
  assert.ok(Math.abs(desk.rotation - office.sides[2].rotation) < 1e-6);  // its back on the angled wall
  // a piece across the inner corner of the L does not fit, though its box is inside the box of the room
  const across = { ...rooms.dormitorio.pieces[0], id: "x", type: "wardrobe", width: 1.2, depth: 0.6, height: 2, rotation: 0, x: 13.2, y: 3.2 };
  assert.equal(F.problem(ell, across, []), "it does not fit inside the room");
  // dragged near the angled wall: facing turns it to the wall, the snap puts its back on the wall (gap 0.02)
  const s = office.sides[2], t = (s.a + s.b) / 2 - 1.2;  // 1.2 m from the middle of the angled wall, 0.3 m in
  const [gx, gy] = [t * s.u[0] + (s.c + 0.3) * s.n[0], t * s.u[1] + (s.c + 0.3) * s.n[1]];
  const rot = F.facing(office, gx, gy);
  assert.ok(Math.abs(rot - s.rotation) < 1e-6);
  const piece = { type: "bookshelf", width: 0.9, depth: 0.35, height: 1.9, rotation: rot, x: gx, y: gy };
  const [x, y] = F.snapPiece(office, piece, gx, gy);
  const d = Math.min(...F.corners(F.footprint({ ...piece, x, y })).map(([px, py]) => px * s.n[0] + py * s.n[1] - s.c));
  assert.ok(Math.abs(d - F.GAP) < 1e-3, `back ${d} from the wall`);
  assert.equal(F.problem(office, { ...piece, x, y, id: "b" }, []), null);  // inside, off the door
});

test("a turned piece: its boxes are slabs, a ray picks it in its own frame", () => {
  const p = { id: "desk", type: "desk", width: 1.2, depth: 0.6, height: 0.75, rotation: 30, x: 2, y: 2, z: 0 };
  const parts = F.worldBoxes(p);
  assert.ok(parts.every((b) => b[3] && b[3].length === 4));
  const built = buildHouse(fx.houses.cottage.house, null, { pieces: [p] });
  assert.ok(built.parts.f_wood);
  const hit = F.pickPiece([p], [2.5, 2.2, 10], [0, 0, -1], M.rayBox);
  assert.equal(hit && hit.piece.id, "desk");
  assert.equal(F.pickPiece([p], [2.75, 1.5, 10], [0, 0, -1], M.rayBox), null);  // in its box, not in it
  assert.equal(F.rotation(-90), 270);
  assert.equal(F.rotation(26.56505), 26.565);
});
