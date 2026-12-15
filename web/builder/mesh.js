// The mesher of the 3D view: House JSON -> triangles, in plain JavaScript (no three.js, no DOM),
// so that it is tested with node and runs every frame of a drag (a cottage takes ~1 ms).
//
// It is a light, stylised copy of what Blender builds (blender/geometry/): floors, walls with the
// holes of their doors and windows, frames, glass, sills, a gable roof over the footprint with its
// gables and ridge, the pad, the path and the trees of blender/environment/layout.py (the server
// sends where they are). The detail is in the textures (web/builder/textures.js), not in the
// triangles. Output: one list of triangles per material, in three.js coordinates
// (X = x east, Y = z up, Z = -y south), positions / normals / uvs (uvs in metres).

import { allWalls, bounds, baseZ, floors, openings, outward, roof, span, totalHeight } from "./model.js";

export const MATERIALS = ["plaster", "stone", "trim", "timber", "floor", "roof", "ridge", "glass", "frame", "door",
                          "plinth", "ground", "pad", "path", "pathstone", "ghost"];

class Parts {
  constructor() {
    this.parts = {};
  }
  part(mat) {
    return (this.parts[mat] ||= { positions: [], normals: [], uvs: [] });
  }
  // A convex planar polygon (model coordinates), facing ``out`` (a point it faces away from) if given.
  poly(mat, pts, away = null, uvf = null) {
    let n = [0, 0, 0];
    for (let i = 0; i < pts.length; i++) {  // Newell
      const a = pts[i], b = pts[(i + 1) % pts.length];
      n[0] += (a[1] - b[1]) * (a[2] + b[2]);
      n[1] += (a[2] - b[2]) * (a[0] + b[0]);
      n[2] += (a[0] - b[0]) * (a[1] + b[1]);
    }
    const len = Math.hypot(...n);
    if (len < 1e-12) return;
    n = n.map((v) => v / len);
    if (away) {
      const c = centroid(pts);
      if ((c[0] - away[0]) * n[0] + (c[1] - away[1]) * n[1] + (c[2] - away[2]) * n[2] < 0) {
        pts = [...pts].reverse();
        n = n.map((v) => -v);
      }
    }
    const p = this.part(mat);
    const ax = Math.abs(n[0]), ay = Math.abs(n[1]), az = Math.abs(n[2]);
    const uv = uvf || (az >= ax && az >= ay ? (q) => [q[0], q[1]] : ax >= ay ? (q) => [q[1] * Math.sign(n[0] || 1), q[2]] : (q) => [-q[0] * Math.sign(n[1] || 1), q[2]]);
    for (let i = 1; i + 1 < pts.length; i++) {
      for (const q of [pts[0], pts[i], pts[i + 1]]) {
        p.positions.push(q[0], q[2], -q[1]);
        p.normals.push(n[0], n[2], -n[1]);
        p.uvs.push(...uv(q));
      }
    }
  }
  // A convex solid given by its faces (any winding: each face is turned to face out).
  solid(mat, faces, uvf = null) {
    const c = centroid(faces.flat());
    for (const f of faces) this.poly(mat, f, c, uvf);
  }
  box(mat, min, max) {
    const [x0, y0, z0] = min, [x1, y1, z1] = max;
    if (x1 - x0 < 1e-6 || y1 - y0 < 1e-6 || z1 - z0 < 1e-6) return;
    this.solid(mat, [
      [[x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0]], [[x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1]],
      [[x0, y0, z0], [x1, y0, z0], [x1, y0, z1], [x0, y0, z1]], [[x0, y1, z0], [x1, y1, z0], [x1, y1, z1], [x0, y1, z1]],
      [[x0, y0, z0], [x0, y1, z0], [x0, y1, z1], [x0, y0, z1]], [[x1, y0, z0], [x1, y1, z0], [x1, y1, z1], [x1, y0, z1]],
    ]);
  }
  // A box rotated by ``angle`` around z, centred on (cx, cy), from z0 to z1.
  rotatedBox(mat, cx, cy, sx, sy, z0, z1, angle) {
    const c = Math.cos(angle), s = Math.sin(angle);
    const corner = (u, v, z) => [cx + u * c - v * s, cy + u * s + v * c, z];
    const q = [[-sx / 2, -sy / 2], [sx / 2, -sy / 2], [sx / 2, sy / 2], [-sx / 2, sy / 2]];
    const bottom = q.map(([u, v]) => corner(u, v, z0)), top = q.map(([u, v]) => corner(u, v, z1));
    this.solid(mat, [bottom, top, ...q.map((_, i) => [bottom[i], bottom[(i + 1) % 4], top[(i + 1) % 4], top[i]])]);
  }
  // Two quads (bottom and top) of the same 4 corners order -> a slab with 6 faces.
  slab(mat, bottom, top, uvf = null) {
    this.solid(mat, [bottom, top, ...bottom.map((_, i) => [bottom[i], bottom[(i + 1) % 4], top[(i + 1) % 4], top[i]])], uvf);
  }
  // A box in the frame of a wall: u along the wall, v across it (outward +), z up.
  wallBox(mat, w, u0, u1, v0, v1, z0, z1) {
    if (w.orient === "H") {
      const s = w.dir;  // +1: v grows to +y (north)
      this.box(mat, [w.lo + u0, w.fixed + Math.min(v0 * s, v1 * s), z0], [w.lo + u1, w.fixed + Math.max(v0 * s, v1 * s), z1]);
    } else {
      const s = w.dir;
      this.box(mat, [w.fixed + Math.min(v0 * s, v1 * s), w.lo + u0, z0], [w.fixed + Math.max(v0 * s, v1 * s), w.lo + u1, z1]);
    }
  }
  arrays() {
    const out = {};
    for (const [mat, p] of Object.entries(this.parts)) {
      out[mat] = { positions: Float32Array.from(p.positions), normals: Float32Array.from(p.normals), uvs: Float32Array.from(p.uvs) };
    }
    return out;
  }
}

function centroid(pts) {
  const c = [0, 0, 0];
  for (const p of pts) { c[0] += p[0]; c[1] += p[1]; c[2] += p[2]; }
  return c.map((v) => v / pts.length);
}

function hash(i, seed = 0) {
  const x = Math.sin(i * 127.1 + seed * 311.7) * 43758.5453;
  return x - Math.floor(x);
}

// The look of a style (names of the materials of each element).
export function look(house) {
  const style = house.house.style;
  const stone = style === "medieval" || !!house.house.stone_walls;
  return { style, wall: stone ? "stone" : "plaster", gable: style === "modern" ? (stone ? "stone" : "plaster") : "timber",
           muntins: style !== "modern", lintels: stone, plinth: !stone };
}

// The whole house: {parts: {material: {positions, normals, uvs}}, trees: [...], box: [[min], [max]]}.
// ``env`` is the "environment" of the server (path, trees, pad); ``options.ground`` false = no
// ground, ``options.roof`` false = no roof (the rooms seen from above). ``options.level``: one
// floor (the floor selector of the view): the floors above it are not built, the ones below are
// "ghost" (one see-through material, no details), and there is no roof.
export function buildHouse(house, env = null, options = {}) {
  const P = new Parts();
  const L = look(house);
  const only = options.level ?? null;
  const above = (level) => only !== null && level > only;
  const ghost = (level) => only !== null && level < only;
  const walls = allWalls(house).filter((w) => !above(w.level));
  for (const w of walls) {
    const n = w.exterior ? outward(w) : [0, 0];
    w.dir = w.orient === "H" ? (n[1] || 1) : (n[0] || 1);
  }
  // floors: one slab per room, the ground floor a little over the ground
  for (const f of floors(house)) {
    if (above(f.level)) continue;
    const z = baseZ(house, f.level);
    for (const r of f.rooms) {
      const [x0, y0, x1, y1] = bounds(r);
      P.box(ghost(f.level) ? "ghost" : "floor", [x0, y0, z - (f.level ? 0.2 : 0.25)], [x1, y1, z + 0.02]);
    }
  }
  // walls, with the holes of their openings
  for (const w of walls) {
    const f = house.floors.find((fl) => fl.level === w.level);
    const t = w.thickness, h = t / 2, z0 = w.base, z1 = w.base + w.height;
    if (ghost(w.level)) { P.wallBox("ghost", w, -h, w.length + h, -h, h, z0, z1); continue; }
    const mat = w.exterior ? L.wall : "plaster";
    const ops = openings(f).filter((op) => op.wall === w.id)
      .map((op) => ({ op, s: span(op, w.length) })).sort((a, b) => a.s[0] - b.s[0]);
    // a stone base course outside the ground floor walls, not across the doors
    const plinth = w.exterior && w.level === 0 && L.plinth
      ? (p, q) => P.wallBox("plinth", w, p, q, h - 0.04, h + 0.03, -0.05, 0.32) : () => {};
    let u = -h;  // the ends overlap the walls they meet: closed corners
    for (const { op, s } of ops) {
      const [a, b] = [Math.max(0, s[0]), Math.min(w.length, s[1])];
      P.wallBox(mat, w, u, a, -h, h, z0, z1);
      plinth(u === -h ? -h - 0.03 : u, a);
      if (op.sill > 0.001) { P.wallBox(mat, w, a, b, -h, h, z0, z0 + op.sill); plinth(a, b); }
      P.wallBox(mat, w, a, b, -h, h, z0 + op.sill + op.height, z1);
      opening(P, L, w, op, a, b, z0);
      u = b;
    }
    P.wallBox(mat, w, u, w.length + h, -h, h, z0, z1);
    plinth(u === -h ? -h - 0.03 : u, w.length + h + 0.03);
  }
  if (house.floors.length && options.roof !== false && only === null) roofOf(P, L, house);  // off: see inside
  if (options.ground !== false) ground(P, house, env);
  const rf = house.floors.length ? roof(house) : null;
  const top = rf ? rf.eave + rf.rise + rf.thickness : totalHeight(house);
  return { parts: P.arrays(), trees: (env && env.trees) || [], walls,
           box: rf ? [[rf.x0, rf.y0, 0], [rf.x1, rf.y1, top]] : [[0, 0, 0], [house.house.width, house.house.depth, top]] };
}

// A door or a window in the hole [a, b] of a wall: frame, glass, muntins, sill, lintel; a door leaf.
function opening(P, L, w, op, a, b, base) {
  const h = w.thickness / 2, z0 = base + op.sill, z1 = z0 + op.height;
  const fw = 0.07;  // frame width
  const out = w.exterior ? h - 0.06 : 0.04;  // where the frame stands across the wall
  const v0 = out - 0.09, v1 = out;
  if (op.type === "window") {
    P.wallBox("frame", w, a, a + fw, v0, v1, z0, z1);
    P.wallBox("frame", w, b - fw, b, v0, v1, z0, z1);
    P.wallBox("frame", w, a, b, v0, v1, z0, z0 + fw);
    P.wallBox("frame", w, a, b, v0, v1, z1 - fw, z1);
    P.wallBox("glass", w, a + fw, b - fw, v0 + 0.035, v0 + 0.05, z0 + fw, z1 - fw);
    if (L.muntins) {
      const m = (a + b) / 2, zm = (z0 + z1) / 2;
      P.wallBox("frame", w, m - 0.022, m + 0.022, v0 + 0.02, v1 - 0.02, z0 + fw, z1 - fw);
      P.wallBox("frame", w, a + fw, b - fw, v0 + 0.02, v1 - 0.02, zm - 0.022, zm + 0.022);
    }
    if (w.exterior) P.wallBox(L.lintels ? "stone" : "trim", w, a - 0.06, b + 0.06, h - 0.02, h + 0.07, z0 - 0.06, z0);
  } else {
    P.wallBox("frame", w, a, a + fw, v0, v1, z0, z1);
    P.wallBox("frame", w, b - fw, b, v0, v1, z0, z1);
    P.wallBox("frame", w, a, b, v0, v1, z1 - fw, z1);
    P.wallBox("door", w, a + fw, b - fw, v0 + 0.02, v0 + 0.07, z0 + 0.01, z1 - fw);
    if (w.exterior) P.wallBox("plinth", w, a - 0.05, b + 0.05, h - 0.02, h + 0.35, base - 0.12, base + 0.02);  // the step
  }
  if (w.exterior && L.lintels) P.wallBox("stone", w, a - 0.12, b + 0.12, h - 0.03, h + 0.02, z1, z1 + 0.16);
}

// The gable roof over the footprint (blender/model/house.py Roof): two slabs from the ridge to
// the eaves (the overhang hangs below the wall top), the ridge, and the gables.
function roofOf(P, L, house) {
  const r = roof(house);
  const ov = r.overhang, th = r.thickness;
  // in the frame (a along the ridge, c across it): a point -> model coordinates
  const X = r.axis === "x" ? (a, c, z) => [a, c, z] : (a, c, z) => [c, a, z];
  const [a0, a1] = r.axis === "x" ? [r.x0 - ov, r.x1 + ov] : [r.y0 - ov, r.y1 + ov];
  const [c0, c1] = r.axis === "x" ? [r.y0, r.y1] : [r.x0, r.x1];
  const cm = (c0 + c1) / 2, zr = r.eave + r.rise;
  const sin = Math.sin((r.pitch * Math.PI) / 180), cos = Math.cos((r.pitch * Math.PI) / 180);
  for (const s of [-1, 1]) {
    const ce = s < 0 ? c0 - ov : c1 + ov, ze = r.eave - r.drop;
    // the top of the slab: ``th`` over the bottom, square to it at the eave; both slabs share
    // the point above the ridge, so they close there
    const bottom = [X(a0, cm, zr), X(a1, cm, zr), X(a1, ce, ze), X(a0, ce, ze)];
    const top = [X(a0, cm, zr + th / cos), X(a1, cm, zr + th / cos),
                 X(a1, ce + s * sin * th, ze + cos * th), X(a0, ce + s * sin * th, ze + cos * th)];
    // the rows of tiles run along the ridge: u along it, v down the slope
    P.slab("roof", bottom, top, (q) => r.axis === "x" ? [q[0], Math.abs(q[1] - cm) / cos] : [q[1], Math.abs(q[0] - cm) / cos]);
  }
  // ridge cap
  const rw = 0.16, rz = zr + th / cos;
  P.solid("ridge", [
    [X(a0 - 0.02, cm - rw, rz - 0.05), X(a1 + 0.02, cm - rw, rz - 0.05), X(a1 + 0.02, cm, rz + 0.09), X(a0 - 0.02, cm, rz + 0.09)],
    [X(a0 - 0.02, cm + rw, rz - 0.05), X(a1 + 0.02, cm + rw, rz - 0.05), X(a1 + 0.02, cm, rz + 0.09), X(a0 - 0.02, cm, rz + 0.09)],
    [X(a0 - 0.02, cm - rw, rz - 0.05), X(a1 + 0.02, cm - rw, rz - 0.05), X(a1 + 0.02, cm + rw, rz - 0.05), X(a0 - 0.02, cm + rw, rz - 0.05)],
    [X(a0 - 0.02, cm - rw, rz - 0.05), X(a0 - 0.02, cm, rz + 0.09), X(a0 - 0.02, cm + rw, rz - 0.05)],
    [X(a1 + 0.02, cm - rw, rz - 0.05), X(a1 + 0.02, cm, rz + 0.09), X(a1 + 0.02, cm + rw, rz - 0.05)],
  ]);
  // gables: a triangle on each end wall line, as thick as the walls
  const t = Math.max(...house.floors.map((f) => f.wall_thickness)) / 2;
  for (const a of r.axis === "x" ? [r.x0, r.x1] : [r.y0, r.y1]) {
    const tri = (d) => [X(a + d, c0 - t, r.eave), X(a + d, c1 + t, r.eave), X(a + d, cm, zr + 0.02)];
    const p = tri(-t), q = tri(t);
    P.solid(L.gable, [p, q, [p[0], p[1], q[1], q[0]], [p[1], p[2], q[2], q[1]], [p[2], p[0], q[0], q[2]]]);
  }
}

// The ground: a disc of grass, the flat pad around the house, the path of stepping stones.
function ground(P, house, env) {
  const rf = house.floors.length ? roof(house) : { x0: 0, y0: 0, x1: house.house.width, y1: house.house.depth };
  const { x0, y0, x1, y1 } = rf;
  const cx = (x0 + x1) / 2, cy = (y0 + y1) / 2;
  const radius = 220;  // past the fog: no edge in sight
  const disc = [];
  for (let i = 0; i < 64; i++) {
    const a = (i / 64) * Math.PI * 2;
    disc.push([cx + Math.cos(a) * radius, cy + Math.sin(a) * radius, -0.01]);
  }
  P.poly("ground", disc, [cx, cy, -10]);
  const pad = (env && env.pad) || [x0 - 1.2, y0 - 1.2, x1 + 1.2, y1 + 1.2];
  P.box("pad", [pad[0], pad[1], -0.06], [pad[2], pad[3], 0.0]);
  const path = (env && env.path) || [];
  let n = 0;
  for (let i = 0; i + 1 < path.length; i++) {
    const [ax, ay] = path[i], [bx, by] = path[i + 1];
    const len = Math.hypot(bx - ax, by - ay), ang = Math.atan2(by - ay, bx - ax);
    const nx = -Math.sin(ang), ny = Math.cos(ang);
    // an earth strip under the stones
    P.poly("path", [[ax - nx * 0.62, ay - ny * 0.62, 0.004], [bx - nx * 0.62, by - ny * 0.62, 0.004],
                    [bx + nx * 0.62, by + ny * 0.62, 0.004], [ax + nx * 0.62, ay + ny * 0.62, 0.004]], [ax, ay, -10]);
    for (let d = 0.4; d < len; d += 0.85) {
      const j = hash(n++, 3), k = hash(n, 7);
      const px = ax + Math.cos(ang) * d + nx * (j - 0.5) * 0.3, py = ay + Math.sin(ang) * d + ny * (j - 0.5) * 0.3;
      P.rotatedBox("pathstone", px, py, 0.62 + k * 0.2, 0.46 + j * 0.16, -0.02, 0.035, ang + (k - 0.5) * 0.5);
    }
  }
}

// Wireframe-free helpers for the overlays of the view: the 12 edges of a box (model coordinates).
export function boxEdges(min, max) {
  const [x0, y0, z0] = min, [x1, y1, z1] = max;
  const c = [[x0, y0, z0], [x1, y0, z0], [x1, y1, z0], [x0, y1, z0], [x0, y0, z1], [x1, y0, z1], [x1, y1, z1], [x0, y1, z1]];
  const e = [[0, 1], [1, 2], [2, 3], [3, 0], [4, 5], [5, 6], [6, 7], [7, 4], [0, 4], [1, 5], [2, 6], [3, 7]];
  return e.flatMap(([a, b]) => [c[a], c[b]]).flatMap(([x, y, z]) => [x, z, -y]);
}
