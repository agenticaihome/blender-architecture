// The house model on the client side, in plain JavaScript (no three.js, no DOM): what the 3D view
// needs to draw the house and to turn a mouse gesture into structured commands.
//
// The server is the only one that changes the house (blender/model/edits.py through the
// executor of service/app/commands.py). What is here is (1) reading the House JSON: the walls
// derived from the rooms exactly as Floor.walls does (web/tests/fixtures/walls.json, made by
// Python, keeps both the same), the roof, the footprint; (2) snapping and hit tests; (3) the
// structured command of a gesture, and a *preview* of it: a copy of the house changed the way
// the server will change it, drawn while the mouse moves; on release the server answers with
// the canonical house (or why not) and the view shows that.
//
// Coordinates are the model's: x east, y north, z up, metres.

export const EPS = 1e-6;
//: Limits of blender/model/edits.py (MIN_ROOM_SIDE, MAX_SIDE) and of the roof pitch.
export const MIN_SIDE = 1.5;
export const MAX_SIDE = 40;
export const PITCH = [10, 60];
//: Snap: to a room edge within REACH metres, else to a STEP grid.
export const STEP = 0.25;
export const REACH = 0.4;
//: An opening keeps this much wall at each end (edits._gaps uses 0.3).
export const END_GAP = 0.3;
export const WINDOW = { width: 1.4, height: 1.2, sill: 0.9 };
export const DOOR = { width: 0.9, height: 2.1, sill: 0 };

const r5 = (v) => Math.round(v * 1e5) / 1e5;
const cmp = (a, b) => (a < b ? -1 : a > b ? 1 : 0);
function cmpTuple(a, b) {
  for (let i = 0; i < Math.min(a.length, b.length); i++) {
    const c = cmp(a[i], b[i]);
    if (c) return c;
  }
  return a.length - b.length;
}

export function clone(house) {
  return JSON.parse(JSON.stringify(house));
}

export function bounds(room) {
  return [room.x, room.y, room.x + room.width, room.y + room.depth];
}

export function floors(house) {
  return [...house.floors].sort((a, b) => a.level - b.level);
}

export function floorAt(house, level) {
  return house.floors.find((f) => f.level === level);
}

export function baseZ(house, level) {
  return house.floors.filter((f) => f.level < level).reduce((s, f) => s + f.height, 0);
}

export function totalHeight(house) {
  return house.floors.reduce((s, f) => s + f.height, 0);
}

export function footprint(house) {
  const rooms = house.floors.flatMap((f) => f.rooms);
  if (!rooms.length) return [0, 0, house.house.width, house.house.depth];
  const b = rooms.map(bounds);
  return [Math.min(...b.map((v) => v[0])), Math.min(...b.map((v) => v[1])),
          Math.max(...b.map((v) => v[2])), Math.max(...b.map((v) => v[3]))];
}

function thicknessOf(floor, owners) {
  if (owners >= 2 && floor.interior_wall_thickness != null) return floor.interior_wall_thickness;
  return floor.wall_thickness;
}

// Floor.walls of blender/model/house.py: the edges of the rooms, grouped by line, split at every
// end point of the line, identical pieces merged into one wall with two owners; the same ids.
export function deriveWalls(floor, base = 0) {
  const groups = new Map();
  for (const room of floor.rooms) {
    const [x0, y0, x1, y1] = bounds(room);
    for (const [side, orient, fixed, a, b] of [["south", "H", y0, x0, x1], ["north", "H", y1, x0, x1],
                                              ["west", "V", x0, y0, y1], ["east", "V", x1, y0, y1]]) {
      const key = orient + "|" + r5(fixed);
      if (!groups.has(key)) groups.set(key, { orient, fixed: r5(fixed), segments: [] });
      groups.get(key).segments.push([room.name, side, r5(a), r5(b)]);
    }
  }
  const atomic = new Map();
  for (const { orient, fixed, segments } of groups.values()) {
    const breaks = [...new Set(segments.flatMap(([, , a, b]) => [a, b]))].sort((p, q) => p - q);
    for (const [name, side, a, b] of segments) {
      const inner = breaks.filter((v) => a - EPS <= v && v <= b + EPS);
      for (let i = 0; i + 1 < inner.length; i++) {
        const lo = inner[i], hi = inner[i + 1];
        if (hi - lo <= EPS) continue;
        const key = [orient, fixed, lo, hi].join("|");
        if (!atomic.has(key)) atomic.set(key, { key: [orient, fixed, lo, hi], owners: [] });
        atomic.get(key).owners.push([name, side]);
      }
    }
  }
  const walls = [];
  for (const { key: [orient, fixed, lo, hi], owners } of [...atomic.values()].sort((p, q) => cmpTuple(p.key, q.key))) {
    owners.sort(cmpTuple);
    const [room, side] = owners[0];
    walls.push({
      id: room + ":" + side, orient, fixed, lo, hi,
      start: orient === "H" ? [lo, fixed] : [fixed, lo],
      end: orient === "H" ? [hi, fixed] : [fixed, hi],
      height: floor.height, thickness: thicknessOf(floor, owners.length),
      level: floor.level, base, rooms: owners.map(([n]) => n),
      sides: owners.map(([, s]) => s), exterior: owners.length < 2,
    });
  }
  const counts = {};
  for (const w of walls) counts[w.id] = (counts[w.id] || 0) + 1;
  const running = {};
  for (const w of walls) {
    if (counts[w.id] > 1) {
      const i = running[w.id] || 0;
      running[w.id] = i + 1;
      w.id = `L${floor.level}_${w.id}_${i}`;
    } else {
      w.id = `L${floor.level}_${w.id}`;
    }
    w.length = w.hi - w.lo;
  }
  return walls;
}

export function allWalls(house) {
  return floors(house).flatMap((f) => deriveWalls(f, baseZ(house, f.level)));
}

// The outward direction of an exterior wall (away from its room), as [nx, ny].
export function outward(wall) {
  const side = wall.sides[0];
  return { south: [0, -1], north: [0, 1], west: [-1, 0], east: [1, 0] }[side];
}

export function openings(floor) {
  return [...floor.doors.map((d, i) => ({ ...d, type: "door", index: i })),
          ...floor.windows.map((w, i) => ({ ...w, type: "window", index: i }))];
}

// [u0, u1] in metres along the wall (from its start), as Opening.span.
export function span(op, length) {
  const c = op.position * length, h = op.width / 2;
  return [c - h, c + h];
}

// -- the roof (blender/model/house.py Roof: gable over the footprint of the rooms) ---------------

export function roof(house) {
  const [x0, y0, x1, y1] = footprint(house);
  const r = house.roof, w = x1 - x0, d = y1 - y0;
  const axis = r.ridge_axis !== "auto" ? r.ridge_axis : (w >= d ? "x" : "y");
  const span = axis === "x" ? d : w;
  const tan = Math.tan((r.pitch * Math.PI) / 180);
  const eave = totalHeight(house);
  return { axis, x0, y0, x1, y1, span, eave, rise: (span / 2) * tan, drop: r.overhang * tan,
           overhang: r.overhang, thickness: r.thickness, pitch: r.pitch, tan };
}

// -- snapping -----------------------------------------------------------------------------------

// The x and y of the room edges on a floor (and the floor below it, to stack rooms), and 0.
export function edgeLines(house, level) {
  const xs = new Set([0]), ys = new Set([0]);
  for (const f of house.floors) {
    if (f.level !== level && f.level !== level - 1) continue;
    for (const r of f.rooms) {
      const [x0, y0, x1, y1] = bounds(r);
      xs.add(r5(x0)); xs.add(r5(x1)); ys.add(r5(y0)); ys.add(r5(y1));
    }
  }
  return { xs: [...xs].sort((a, b) => a - b), ys: [...ys].sort((a, b) => a - b) };
}

// A value snapped to the nearest line within reach, else to the grid: [value, line or null].
export function snap(value, lines = [], step = STEP, reach = REACH) {
  let best = null;
  for (const l of lines) if (Math.abs(l - value) <= reach && (best === null || Math.abs(l - value) < Math.abs(best - value))) best = l;
  if (best !== null) return [best, best];
  return [r5(Math.round(value / step) * step), null];
}

// The rectangle drawn from point a to point b (model x/y), its corners snapped; at least MIN_SIDE.
export function snapRect(a, b, house, level = 0) {
  const { xs, ys } = edgeLines(house, level);
  let [x0, sx0] = snap(Math.min(a[0], b[0]), xs);
  let [x1, sx1] = snap(Math.max(a[0], b[0]), xs);
  let [y0, sy0] = snap(Math.min(a[1], b[1]), ys);
  let [y1, sy1] = snap(Math.max(a[1], b[1]), ys);
  // grow from the corner where the drag started
  if (x1 - x0 < MIN_SIDE) { if (b[0] >= a[0]) x1 = x0 + MIN_SIDE; else x0 = x1 - MIN_SIDE; }
  if (y1 - y0 < MIN_SIDE) { if (b[1] >= a[1]) y1 = y0 + MIN_SIDE; else y0 = y1 - MIN_SIDE; }
  return { x0: r5(x0), y0: r5(y0), x1: r5(x1), y1: r5(y1), snapped: [sx0, sy0, sx1, sy1].filter((v) => v !== null).length };
}

export function overlaps(rect, room) {
  const [x0, y0, x1, y1] = bounds(room);
  return Math.min(rect.x1, x1) - Math.max(rect.x0, x0) > EPS && Math.min(rect.y1, y1) - Math.max(rect.y0, y0) > EPS;
}

// Why a drawn rectangle cannot be a room (the same rules the server checks), or null.
export function rectProblem(rect, house, level = 0) {
  const f = floorAt(house, level);
  if (!f) return `there is no floor ${level}`;
  const hit = f.rooms.find((r) => overlaps(rect, r));
  if (hit) return `it would overlap room ${hit.name}`;
  const [fx0, fy0, fx1, fy1] = footprint(house);
  const w = Math.max(fx1, rect.x1) - Math.min(fx0, rect.x0, 0), d = Math.max(fy1, rect.y1) - Math.min(fy0, rect.y0, 0);
  if (w > MAX_SIDE + EPS || d > MAX_SIDE + EPS) return `the house would be ${g(w)} x ${g(d)} m; a side is at most ${MAX_SIDE} m`;
  if (rect.x1 - rect.x0 > MAX_SIDE + EPS || rect.y1 - rect.y0 > MAX_SIDE + EPS) return `a room side is at most ${MAX_SIDE} m`;
  return null;
}

export function g(v) {
  return String(Math.round(v * 100) / 100);
}

export function nextRoomName(floor) {
  let n = floor.rooms.length + 1;
  while (floor.rooms.some((r) => r.name === `room_${n}`)) n++;
  return `room_${n}`;
}

// -- the commands of the gestures, and their previews ---------------------------------------------

// Draw a room. x or y < 0 (west or south of the house) is allowed: the server moves the whole
// house east / north so that it starts at (0, 0) again (edits.shift_to_origin); ``shift`` is how
// much, so that the view keeps the camera on the same spot.
export function drawRoom(house, rect, level = 0, name = null) {
  const f = floorAt(house, level);
  name = name || nextRoomName(f);
  const command = { action: "create_room", name, level, x: rect.x0, y: rect.y0,
                    width: r5(rect.x1 - rect.x0), depth: r5(rect.y1 - rect.y0) };
  const preview = clone(house);
  floorAt(preview, level).rooms.push({ name, x: rect.x0, y: rect.y0, width: command.width, depth: command.depth });
  const shift = shiftOf(preview);
  return { command, preview, shift };
}

// How far edits.shift_to_origin will move the house (east, north) so that it starts at (0, 0).
// The preview is not moved (the view does not jump while the mouse moves); after the commit the
// camera moves by as much as the house.
export function shiftOf(house) {
  const rooms = house.floors.flatMap((f) => f.rooms);
  const x0 = Math.min(...rooms.map((r) => r.x)), y0 = Math.min(...rooms.map((r) => r.y));
  return { dx: x0 < -EPS ? r5(-x0) : 0, dy: y0 < -EPS ? r5(-y0) : 0 };
}

// Drag a wall: modify_wall offset (+ east for a wall from south to north, + north for one from
// west to east). The preview moves the room edges on the straight line of the wall that touch it,
// as edits.modify_wall does; the server re-attaches the doors and windows.
export function moveWall(house, wall, offset) {
  offset = r5(offset);
  const preview = clone(house);
  const f = floorAt(preview, wall.level);
  const orient = wall.orient, fixed = wall.fixed;
  let lo = wall.lo, hi = wall.hi;
  const onLine = [];
  for (const r of f.rooms) {
    const [x0, y0, x1, y1] = bounds(r);
    const [a, b] = orient === "H" ? [x0, x1] : [y0, y1];
    const [low, high] = orient === "H" ? [y0, y1] : [x0, x1];
    if (Math.abs(low - fixed) < 1e-4) onLine.push([r, "low", a, b]);
    else if (Math.abs(high - fixed) < 1e-4) onLine.push([r, "high", a, b]);
  }
  const moved = [];
  for (let grown = true; grown;) {
    grown = false;
    for (const item of onLine) {
      const [, , a, b] = item;
      if (!moved.includes(item) && Math.min(b, hi) - Math.max(a, lo) >= -EPS) {
        moved.push(item); lo = Math.min(lo, a); hi = Math.max(hi, b); grown = true;
      }
    }
  }
  let problem = null;
  for (const [r, side] of moved) {
    if (orient === "H") {
      if (side === "low") { r.y = r5(r.y + offset); r.depth = r5(r.depth - offset); } else r.depth = r5(r.depth + offset);
    } else {
      if (side === "low") { r.x = r5(r.x + offset); r.width = r5(r.width - offset); } else r.width = r5(r.width + offset);
    }
    if (Math.min(r.width, r.depth) < MIN_SIDE - EPS) problem = `room ${r.name} would be ${g(r.width)} x ${g(r.depth)} m (at least ${MIN_SIDE} m a side)`;
  }
  if (!problem) {
    for (const [r] of moved) {
      const other = f.rooms.find((o) => o !== r && overlaps({ x0: r.x, y0: r.y, x1: r.x + r.width, y1: r.y + r.depth }, o));
      if (other) { problem = `room ${r.name} would overlap room ${other.name}`; break; }
    }
  }
  const shift = shiftOf(preview);
  return { command: { action: "modify_wall", wall: wall.id, offset }, preview, problem, shift,
           rooms: moved.map(([r]) => r.name) };
}

// Where an opening of ``kind`` (its width) can go on a wall around ``u`` metres from its start:
// {position (0-1), u} or {problem}. ``skip``: the opening being moved (not in the way of itself).
export function placeOpening(floor, wall, u, kind, width = null, skip = null) {
  if (kind === "window" && !wall.exterior) return { problem: "a window goes on an outside wall" };
  width = width || (kind === "door" ? DOOR.width : WINDOW.width);
  const half = width / 2;
  if (wall.length < width + 2 * END_GAP) return { problem: `the wall is too short (${g(wall.length)} m) for a ${g(width)} m ${kind}` };
  u = Math.min(wall.length - END_GAP - half, Math.max(END_GAP + half, u));
  u = r5(Math.round(u / 0.05) * 0.05);
  for (const op of openings(floor)) {
    if (op.wall !== wall.id || (skip && op.type === skip.type && op.index === skip.index)) continue;
    const [a, b] = span(op, wall.length);
    if (u + half > a - 0.05 && u - half < b + 0.05) return { problem: `there is a ${op.type} there`, u };
  }
  return { position: Math.round((u / wall.length) * 1e4) / 1e4, u };
}

export function addOpening(house, wall, u, kind) {
  const f = floorAt(house, wall.level);
  const place = placeOpening(f, wall, u, kind);
  if (place.problem) return { problem: place.problem };
  const preview = clone(house);
  const spec = kind === "door" ? DOOR : WINDOW;
  floorAt(preview, wall.level)[kind + "s"].push({ type: kind, wall: wall.id, position: place.position, ...spec });
  return { command: { action: "add_" + kind, wall: wall.id, position: place.position }, preview, u: place.u };
}

// Slide an opening along its wall: one batch (one undo step) that takes it away and puts the
// same opening at the new place; the executor runs it all or nothing.
export function slideOpening(house, wall, op, u) {
  const f = floorAt(house, wall.level);
  const place = placeOpening(f, wall, u, op.type, op.width, op);
  if (place.problem) return { problem: place.problem };
  const preview = clone(house);
  floorAt(preview, wall.level)[op.type + "s"][op.index].position = place.position;
  const add = { action: "add_" + op.type, wall: wall.id, position: place.position, width: op.width, height: op.height };
  if (op.type === "window") add.sill = op.sill;
  return { commands: [{ action: "remove_" + op.type, wall: wall.id, position: op.position }, add], preview, u: place.u,
           same: Math.abs(place.position - op.position) < 1e-4 };
}

export function setPitch(house, pitch) {
  pitch = Math.round(Math.min(PITCH[1], Math.max(PITCH[0], pitch)));
  const preview = clone(house);
  preview.roof.pitch = pitch;
  return { command: { action: "modify_roof", pitch }, preview, pitch };
}

export function deleteCommand(house, selection) {
  if (!selection) return null;
  if (selection.kind === "room") {
    const f = floorAt(house, selection.level);
    if (f.rooms.length === 1) return { problem: `room ${selection.name} is the only room of floor ${selection.level}` };
    return { command: { action: "delete_room", name: selection.name, level: selection.level } };
  }
  if (selection.kind === "door" || selection.kind === "window") {
    return { command: { action: "remove_" + selection.kind, wall: selection.wall, position: selection.position } };
  }
  return null;
}

// -- trees (terrain.trees: placed by hand; the server's layout says where every tree is) ----------

//: A click this close (metres) to a tree takes it away (the tree tool).
export const TREE_REACH = 1.2;

// The index of the tree nearest to (x, y) within reach, or null.
export function nearestTree(trees, x, y, reach = TREE_REACH) {
  let best = null, bestD = reach;
  trees.forEach((t, i) => {
    const d = Math.hypot(t.x - x, t.y - y);
    if (d <= bestD) { best = i; bestD = d; }
  });
  return best;
}

// The tree a ray hits first (a vertical cylinder of radius 1.2 m around each tree, its height),
// or null; ``ground`` z of each tree is t.z (0 when missing).
export function rayTrees(trees, o, d) {
  let best = null, bestT = Infinity;
  trees.forEach((tr, i) => {
    const r = 1.2 * (tr.scale || 1), z0 = tr.z || 0, z1 = z0 + 5.5 * (tr.scale || 1);
    const fx = o[0] - tr.x, fy = o[1] - tr.y;
    const a = d[0] * d[0] + d[1] * d[1], b = 2 * (fx * d[0] + fy * d[1]), c = fx * fx + fy * fy - r * r;
    if (a < 1e-12) return;
    const disc = b * b - 4 * a * c;
    if (disc < 0) return;
    const t = (-b - Math.sqrt(disc)) / (2 * a);
    const z = o[2] + d[2] * t;
    if (t > 0 && z >= z0 && z <= z1 && t < bestT) { best = i; bestT = t; }
  });
  return best;
}

// -- hit tests (a ray in model coordinates: origin o, direction d) -----------------------------------

// Ray against an axis-aligned box [min, max]: the distance t of the entry point, or null.
export function rayBox(o, d, min, max) {
  let t0 = -Infinity, t1 = Infinity;
  for (let i = 0; i < 3; i++) {
    if (Math.abs(d[i]) < 1e-12) {
      if (o[i] < min[i] || o[i] > max[i]) return null;
    } else {
      let a = (min[i] - o[i]) / d[i], b = (max[i] - o[i]) / d[i];
      if (a > b) [a, b] = [b, a];
      t0 = Math.max(t0, a); t1 = Math.min(t1, b);
      if (t0 > t1) return null;
    }
  }
  if (t1 < 0) return null;
  return Math.max(t0, 0);
}

// The box of a wall (its ends overlap the walls it meets by half a thickness).
export function wallBox(w) {
  const h = w.thickness / 2;
  if (w.orient === "H") return [[w.lo - h, w.fixed - h, w.base], [w.hi + h, w.fixed + h, w.base + w.height]];
  return [[w.fixed - h, w.lo - h, w.base], [w.fixed + h, w.hi + h, w.base + w.height]];
}

// What the ray hits first: {kind: "wall" | "door" | "window" | "roof" | "room" | "ground", t, point, ...}.
// ``level`` (the floor selector): only that floor's walls and rooms, no roof, and "ground" is its
// floor plane (z = the base of the floor): where a new room of that floor is drawn.
export function pick(house, o, d, walls = null, { roofOn = true, level = null } = {}) {
  walls = (walls || allWalls(house)).filter((w) => level === null || w.level === level);
  if (level !== null) roofOn = false;
  let best = null;
  const take = (hit) => { if (hit && (best === null || hit.t < best.t)) best = hit; };
  const at = (t) => [o[0] + d[0] * t, o[1] + d[1] * t, o[2] + d[2] * t];
  for (const w of walls) {
    const [min, max] = wallBox(w);
    const t = rayBox(o, d, min, max);
    if (t === null) continue;
    const p = at(t);
    const u = Math.min(w.length, Math.max(0, (w.orient === "H" ? p[0] : p[1]) - w.lo));
    const f = floorAt(house, w.level);
    const z = p[2] - w.base;
    const op = openings(f).find((op) => op.wall === w.id && (() => { const [a, b] = span(op, w.length); return u >= a - 0.05 && u <= b + 0.05 && z >= op.sill - 0.05 && z <= op.sill + op.height + 0.05; })());
    if (op) take({ kind: op.type, t, point: p, wall: w, u, opening: op });
    else take({ kind: "wall", t, point: p, wall: w, u, z });
  }
  for (const f of house.floors) {
    if (level !== null && f.level !== level) continue;
    const z = baseZ(house, f.level);
    for (const r of f.rooms) {
      const [x0, y0, x1, y1] = bounds(r);
      const t = rayBox(o, d, [x0, y0, z - 0.2], [x1, y1, z + 0.03]);
      if (t !== null) take({ kind: "room", t, point: at(t), room: r, level: f.level });
    }
  }
  if (roofOn && house.floors.length) {
    const rf = roof(house);
    const t = rayRoof(rf, o, d);
    if (t !== null) take({ kind: "roof", t, point: at(t) });
  }
  if (Math.abs(d[2]) > 1e-9) {
    const z0 = level === null ? 0 : baseZ(house, level);
    const t = (z0 - o[2]) / d[2];
    if (t > 0) take({ kind: "ground", t: t + 1e-3, point: at(t), level: level ?? 0 });  // under a floor, the floor wins
  }
  return best;
}

// Ray against the two planes of the gable roof (their underside); the distance or null.
export function rayRoof(rf, o, d) {
  let best = null;
  const [ax, ay] = rf.axis === "x" ? [0, 1] : [1, 0];  // ax: along the ridge; ay: across it
  const lo = [rf.x0, rf.y0][ay], hi = [rf.x1, rf.y1][ay], mid = (lo + hi) / 2;
  const along = rf.axis === "x" ? [rf.x0, rf.x1] : [rf.y0, rf.y1];
  for (const s of [-1, 1]) {
    // z = eave + rise - s * (c - mid) * tan, for c across the ridge, on the side s
    const k = rf.tan * -s;  // dz/dc
    const z0 = rf.eave + rf.rise - k * mid;  // z = z0 + k * c
    const denom = d[2] - k * d[ay];
    if (Math.abs(denom) < 1e-12) continue;
    const t = (z0 + k * o[ay] - o[2]) / denom;
    if (t <= 0) continue;
    const c = o[ay] + d[ay] * t, a = o[ax] + d[ax] * t;
    const inSide = s < 0 ? c >= lo - rf.overhang && c <= mid : c >= mid && c <= hi + rf.overhang;
    if (inSide && a >= along[0] - rf.overhang && a <= along[1] + rf.overhang && (best === null || t < best)) best = t;
  }
  return best;
}
