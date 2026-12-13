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
      assert.ok(closeAll(plan.interior, py.interior, 1e-4), `${name} ${py.room}`);
      assert.equal(plan.doors.length, py.doors.length, `${name} ${py.room} doors`);
      plan.doors.forEach((r, i) => assert.ok(closeAll(r, py.doors[i], 1e-4), `${name} ${py.room} door ${i}`));
      assert.equal(plan.windows.length, py.windows.length, `${name} ${py.room} windows`);
      plan.windows.forEach(([r, sill], i) => assert.ok(closeAll(r, py.windows[i][0], 1e-4) && sill === py.windows[i][1]));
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
