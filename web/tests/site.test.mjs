// The site of many buildings in the view (web/builder/site.js) = the Python model
// (blender/model/siteplan.py): fixtures/site.json, made by make_fixtures.py.
//   node --test web/tests/site.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import * as SITE from "../builder/site.js";

const F = JSON.parse(readFileSync(new URL("./fixtures/site.json", import.meta.url)));
const close = (a, b, eps = 1e-5) => a.length === b.length && a.every((v, i) => Math.abs(v - b[i]) < eps);
const byId = Object.fromEntries(F.site.buildings.map((b) => [b.id, b]));

test("the fixture is a site of 3 buildings, turned", () => {
  assert.equal(F.site.buildings.length, 3);
  assert.deepEqual(F.site.buildings.map((b) => b.rotation), [0, 90, 30]);
});

test("local <-> site, like Building.to_world / to_local", () => {
  for (const b of F.buildings) {
    const f = SITE.frame(byId[b.id]);
    F.points.forEach((p, i) => {
      assert.ok(close(SITE.toWorld(f, p), b.world[i]), `${b.id} world ${i}`);
      assert.ok(close(SITE.toLocal(f, p), b.local[i]), `${b.id} local ${i}`);
      assert.ok(close(SITE.toLocal(f, SITE.toWorld(f, p)), p), `${b.id} back ${i}`);
    });
  }
});

test("each building placed in the coordinates of another (the view's frame)", () => {
  for (const b of F.buildings) {
    for (const [id, origin] of Object.entries(b.others)) {
      const rel = SITE.relative(byId[b.id], byId[id]);
      assert.ok(close([rel.x, rel.y], origin), `${id} in ${b.id}`);
      assert.ok(Math.abs(rel.r - (byId[id].rotation - byId[b.id].rotation) * Math.PI / 180) < 1e-9);
    }
  }
});

test("footprints and centres, like House.footprint and Building.centre", () => {
  for (const b of F.buildings) {
    const fp = SITE.footprint(byId[b.id].house);
    assert.ok(close(fp, b.footprint), b.id);
    const c = SITE.toWorld(SITE.frame(byId[b.id]), [(fp[0] + fp[2]) / 2, (fp[1] + fp[3]) / 2]);
    assert.ok(close(c, b.centre), b.id);
  }
});

test("a drag in the active building's coordinates is a move of the site", () => {
  const f = SITE.frame(byId.b2);  // turned 90 degrees: its +x is the site's +y
  assert.ok(close(SITE.turn(f, [1, 0]), [0, 1]));
  assert.ok(close(SITE.turn(SITE.frame(null), [2, 3]), [2, 3]));
  assert.ok(SITE.inside(SITE.frame(byId.b1), byId.b1, byId.b1.house, [1, 1]));
  assert.ok(!SITE.inside(SITE.frame(byId.b1), byId.b2, byId.b2.house, [1, 1]));
});
