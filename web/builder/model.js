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

// The corners of a room, counter-clockwise: its ``points`` (a polygon room, docs/FREE_FORM.md) or
// the 4 corners of its rectangle from the south-west one (Room.points).
export function corners(room) {
  if (room.points) return room.points.map(([x, y]) => [x, y]);
  const [x0, y0, x1, y1] = bounds(room);
  return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]];
}

// Room.segments: [side, start, end] per edge; a rectangle's compass sides, a polygon's edges in
// order (an axis-aligned one by the compass side it is, an angled one "e<i>").
export function segments(room) {
  if (!room.points) {
    const [x0, y0, x1, y1] = bounds(room);
    return [["south", [x0, y0], [x1, y0]], ["north", [x0, y1], [x1, y1]],
            ["west", [x0, y0], [x0, y1]], ["east", [x1, y0], [x1, y1]]];
  }
  const p = room.points;
  return p.map((a, i) => {
    const b = p[(i + 1) % p.length], dx = b[0] - a[0], dy = b[1] - a[1];
    const side = Math.abs(dy) <= 1e-9 ? (dx > 0 ? "south" : "north") : Math.abs(dx) <= 1e-9 ? (dy > 0 ? "east" : "west") : `e${i}`;
    return [side, a, b];
  });
}

const PI6 = Math.round(Math.PI * 1e6) / 1e6;
// house._line_key: the line of an edge and the edge's interval on it.
function lineKey(p, q) {
  const [px, py] = p, [qx, qy] = q;
  if (Math.hypot(qx - px, qy - py) <= EPS) return null;
  if (Math.abs(qy - py) <= 1e-9) return { key: ["H", r5(py)], a: Math.min(px, qx), b: Math.max(px, qx) };
  if (Math.abs(qx - px) <= 1e-9) return { key: ["V", r5(px)], a: Math.min(py, qy), b: Math.max(py, qy) };
  let theta = ((Math.atan2(qy - py, qx - px) % Math.PI) + Math.PI) % Math.PI;
  theta = (Math.round(theta * 1e6) / 1e6) % PI6;
  const dx = Math.cos(theta), dy = Math.sin(theta);
  return { key: ["A", theta, r5(-dy * px + dx * py)], a: 0, b: 0 };
}

// house._edge_frame: origin (foot of the normal from (0, 0)) and direction (angle in [0, pi)).
function edgeFrame(p, q) {
  let dx = q[0] - p[0], dy = q[1] - p[1];
  const len = Math.hypot(dx, dy);
  dx /= len; dy /= len;
  if (dy < 0 || (Math.abs(dy) <= 1e-12 && dx < 0)) { dx = -dx; dy = -dy; }
  const along = p[0] * dx + p[1] * dy;
  return { o: [p[0] - along * dx, p[1] - along * dy], d: [dx, dy] };
}

// Floor.walls of blender/model/house.py: the edges of the rooms, grouped by line (any angle),
// split at every end point of the line, identical pieces merged into one wall with two owners;
// the same ids (web/tests/fixtures/houses.json, made by Python, keeps both the same).
export function deriveWalls(floor, base = 0) {
  const groups = new Map();
  for (const room of floor.rooms) {
    for (const [side, p, q] of segments(room)) {
      const lk = lineKey(p, q);
      if (!lk) continue;
      const k = lk.key.join("|");
      if (!groups.has(k)) groups.set(k, { key: lk.key, segments: [], frame: null, corners: [] });
      const g = groups.get(k);
      let a = lk.a, b = lk.b;
      if (lk.key[0] === "A") {
        g.frame ||= edgeFrame(p, q);
        const { o, d } = g.frame;
        const u = [(p[0] - o[0]) * d[0] + (p[1] - o[1]) * d[1], (q[0] - o[0]) * d[0] + (q[1] - o[1]) * d[1]];
        a = Math.min(...u); b = Math.max(...u);
        g.corners.push(p, q);
      }
      g.segments.push([room.name, side, r5(a), r5(b)]);
    }
  }
  const atomic = new Map();
  for (const g of groups.values()) {
    const breaks = [...new Set(g.segments.flatMap(([, , a, b]) => [a, b]))].sort((p, q) => p - q);
    for (const [name, side, a, b] of g.segments) {
      const inner = breaks.filter((v) => a - EPS <= v && v <= b + EPS);
      for (let i = 0; i + 1 < inner.length; i++) {
        const lo = inner[i], hi = inner[i + 1];
        if (hi - lo <= EPS) continue;
        const key = [...g.key, lo, hi];
        const k = key.join("|");
        if (!atomic.has(k)) atomic.set(k, { key, owners: [], group: g });
        atomic.get(k).owners.push([name, side]);
      }
    }
  }
  const near = (pts, p) => {
    let best = null, bd = Infinity;
    for (const c of pts) { const d = Math.hypot(c[0] - p[0], c[1] - p[1]); if (d < bd) { bd = d; best = c; } }
    return best && bd <= 1e-4 ? [best[0], best[1]] : p;
  };
  const walls = [];
  for (const { key, owners, group } of [...atomic.values()].sort((p, q) => cmpTuple(p.key, q.key))) {
    owners.sort(cmpTuple);
    const [room, side] = owners[0];
    const orient = key[0], lo = key[key.length - 2], hi = key[key.length - 1];
    let start, end, o, d;
    if (orient === "H") { start = [lo, key[1]]; end = [hi, key[1]]; o = [0, key[1]]; d = [1, 0]; }
    else if (orient === "V") { start = [key[1], lo]; end = [key[1], hi]; o = [key[1], 0]; d = [0, 1]; }
    else {
      ({ o, d } = group.frame);
      start = near(group.corners, [o[0] + d[0] * lo, o[1] + d[1] * lo]);
      end = near(group.corners, [o[0] + d[0] * hi, o[1] + d[1] * hi]);
    }
    walls.push({
      id: room + ":" + side, orient, fixed: orient === "A" ? key[2] : key[1], lo, hi, o, d,
      start, end,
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
    w.length = Math.hypot(w.end[0] - w.start[0], w.end[1] - w.start[1]);
    w.lo = w.orient === "A" ? 0 : w.lo;  // for an angled wall u is measured from its start
    if (w.orient === "A") { w.hi = w.length; w.d = [(w.end[0] - w.start[0]) / w.length, (w.end[1] - w.start[1]) / w.length]; }
  }
  return walls;
}

// Point-in-polygon (even-odd), and the room of a floor under (x, y).
export function inside(pts, x, y) {
  let inn = false;
  for (let i = 0, j = pts.length - 1; i < pts.length; j = i++) {
    const [xi, yi] = pts[i], [xj, yj] = pts[j];
    if ((yi > y) !== (yj > y) && x < xj + ((y - yj) * (xi - xj)) / (yi - yj)) inn = !inn;
  }
  return inn;
}

export function allWalls(house) {
  return floors(house).flatMap((f) => deriveWalls(f, baseZ(house, f.level)));
}

// The outward direction of an exterior wall (away from its room), as [nx, ny] (Floor.outward:
// any room shape). ``floor`` is needed for angled walls and polygon rooms.
export function outward(wall, floor = null) {
  const side = wall.sides[0];
  const compass = { south: [0, -1], north: [0, 1], west: [-1, 0], east: [1, 0] }[side];
  const room = floor && floor.rooms.find((r) => r.name === wall.rooms[0]);
  if (compass && (!room || !room.points)) return compass;
  const ux = (wall.end[0] - wall.start[0]) / wall.length, uy = (wall.end[1] - wall.start[1]) / wall.length;
  const cx = (wall.start[0] + wall.end[0]) / 2, cy = (wall.start[1] + wall.end[1]) / 2;
  const probe = Math.min(0.01, wall.thickness / 4 || 0.01);
  if (!room) return compass || [uy, -ux];
  return inside(corners(room), cx - uy * probe, cy + ux * probe) ? [uy, -ux] : [-uy, ux];
}

// A point of a wall at u metres from its start.
export function wallPoint(w, u) {
  return [w.start[0] + (w.end[0] - w.start[0]) * (u / w.length), w.start[1] + (w.end[1] - w.start[1]) * (u / w.length)];
}

// u (metres from the start) of the point of a wall's line nearest to p.
export function wallU(w, p) {
  return ((p[0] - w.start[0]) * (w.end[0] - w.start[0]) + (p[1] - w.start[1]) * (w.end[1] - w.start[1])) / w.length;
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
  const f0 = floorAt(house, wall.level);
  if (wall.orient === "A" || f0.rooms.some((r) => r.points)) return moveLine(house, wall, offset);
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

// edits._move_line: an angled wall, or a floor with polygon rooms: the room corners on the wall's
// line (along the stretch the wall is part of) move ``offset`` along its normal (+ east of a
// south -> north wall, north of a west -> east one, the right of start -> end when angled).
export function moveLine(house, wall, offset) {
  offset = r5(offset);
  const preview = clone(house);
  const f = floorAt(preview, wall.level);
  const [x0, y0] = wall.start, len = wall.length;
  const ux = (wall.end[0] - x0) / len, uy = (wall.end[1] - y0) / len;
  const n = wall.orient === "H" ? [0, 1] : wall.orient === "V" ? [1, 0] : [uy, -ux];
  const onLine = (p) => (Math.abs((p[0] - x0) * -uy + (p[1] - y0) * ux) > 1e-5 ? null : (p[0] - x0) * ux + (p[1] - y0) * uy);
  const edges = [];
  for (const r of f.rooms) {
    const pts = corners(r);
    pts.forEach((p, i) => {
      const q = pts[(i + 1) % pts.length], a = onLine(p), b = onLine(q);
      if (a !== null && b !== null) edges.push({ r, i, j: (i + 1) % pts.length, a: Math.min(a, b), b: Math.max(a, b) });
    });
  }
  let lo = 0, hi = len;
  const moved = [];
  for (let grown = true; grown;) {
    grown = false;
    for (const e of edges) if (!moved.includes(e) && Math.min(e.b, hi) - Math.max(e.a, lo) >= -EPS) { moved.push(e); lo = Math.min(lo, e.a); hi = Math.max(hi, e.b); grown = true; }
  }
  let problem = null;
  for (const r of new Set(moved.map((e) => e.r))) {
    const idx = new Set(moved.filter((e) => e.r === r).flatMap((e) => [e.i, e.j]));
    const pts = corners(r).map((p, k) => (idx.has(k) ? [r5(p[0] + n[0] * offset), r5(p[1] + n[1] * offset)] : p));
    setPolygon(r, pts);
    if (Math.abs(polyArea(pts)) < 2) problem = `room ${r.name} would be too small`;
  }
  const shift = shiftOf(preview);
  return { command: { action: "modify_wall", wall: wall.id, offset }, preview, problem, shift,
           rooms: [...new Set(moved.map((e) => e.r.name))] };
}

export function polyArea(pts) {
  let s = 0;
  for (let i = 0; i < pts.length; i++) { const a = pts[i], b = pts[(i + 1) % pts.length]; s += a[0] * b[1] - b[0] * a[1]; }
  return s / 2;
}

// A room becomes the polygon ``pts`` (its box too) - a preview of Room.set_polygon.
export function setPolygon(room, pts) {
  const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
  room.x = Math.min(...xs); room.y = Math.min(...ys);
  room.width = r5(Math.max(...xs) - room.x); room.depth = r5(Math.max(...ys) - room.y);
  room.points = pts;
}

// -- polygon rooms and angled walls: drawing (docs/FREE_FORM.md) -----------------------------------

//: Angles snap to this step (degrees) unless Shift is held.
export const ANGLE_STEP = 15;

// The corners of the rooms of a floor (and the one below): what a new corner snaps to.
export function cornerPoints(house, level) {
  const out = [];
  for (const f of house.floors) if (f.level === level || f.level === level - 1) for (const r of f.rooms) out.push(...corners(r));
  return out;
}

// The next corner of a polygon being drawn: to a room corner within reach, else from the last
// corner at a multiple of 15 degrees and a length on the 0.25 m grid; ``free`` (Shift): as is
// (on the grid). Returns {p, snapped: "corner" | "angle" | "grid" | null, angle, length}.
export function snapCorner(prev, p, house, level, free = false) {
  for (const c of cornerPoints(house, level)) if (Math.hypot(c[0] - p[0], c[1] - p[1]) <= REACH) return { p: [r5(c[0]), r5(c[1])], snapped: "corner" };
  if (!prev || free) return { p: [r5(Math.round(p[0] / STEP) * STEP), r5(Math.round(p[1] / STEP) * STEP)], snapped: free ? null : "grid" };
  const dx = p[0] - prev[0], dy = p[1] - prev[1];
  const step = (ANGLE_STEP * Math.PI) / 180;
  const angle = Math.round(Math.atan2(dy, dx) / step) * step;
  const length = Math.max(STEP, Math.round(Math.hypot(dx, dy) / STEP) * STEP);
  return { p: [r5(prev[0] + Math.cos(angle) * length), r5(prev[1] + Math.sin(angle) * length)], snapped: "angle",
           angle: Math.round((angle * 180) / Math.PI), length };
}

function segCross(a, b, c, d) {
  const cr = (o, p, q) => (p[0] - o[0]) * (q[1] - o[1]) - (p[1] - o[1]) * (q[0] - o[0]);
  const d1 = cr(c, d, a), d2 = cr(c, d, b), d3 = cr(a, b, c), d4 = cr(a, b, d);
  return ((d1 > 1e-9 && d2 < -1e-9) || (d1 < -1e-9 && d2 > 1e-9)) && ((d3 > 1e-9 && d4 < -1e-9) || (d3 < -1e-9 && d4 > 1e-9));
}

// Why a polygon cannot be a room (the server checks it all again), or null.
export function polygonProblem(pts, house, level = 0) {
  if (pts.length < 3) return "a room needs 3 corners";
  const area = Math.abs(polyArea(pts));
  if (area < 2) return `${g(area)} m² is too small (at least 2 m²)`;
  for (let i = 0; i < pts.length; i++) for (let j = i + 2; j < pts.length; j++) {
    if (i === 0 && j === pts.length - 1) continue;
    if (segCross(pts[i], pts[(i + 1) % pts.length], pts[j], pts[(j + 1) % pts.length])) return "its walls cross";
  }
  const f = floorAt(house, level);
  if (!f) return `there is no floor ${level}`;
  for (const r of f.rooms) {
    const rc = corners(r);
    const into = pts.some((p) => inside(rc, p[0], p[1]) && !rc.some((c) => Math.hypot(c[0] - p[0], c[1] - p[1]) < 1e-6))
      || rc.some((c) => inside(pts, c[0], c[1]) && !pts.some((p) => Math.hypot(c[0] - p[0], c[1] - p[1]) < 1e-6))
      || pts.some((p, i) => rc.some((c, k) => segCross(p, pts[(i + 1) % pts.length], c, rc[(k + 1) % rc.length])));
    if (into) return `it would overlap room ${r.name}`;
  }
  return null;
}

// Draw a polygon room: create_room {points} and its preview.
export function drawPolygon(house, pts, level = 0, name = null) {
  const f = floorAt(house, level);
  name = name || nextRoomName(f);
  const ccw = polyArea(pts) < 0 ? [...pts].reverse() : pts;
  const command = { action: "create_room", name, level, points: ccw.map(([x, y]) => [r5(x), r5(y)]) };
  const preview = clone(house);
  const room = { name };
  setPolygon(room, command.points);
  floorAt(preview, level).rooms.push(room);
  return { command, preview, shift: shiftOf(preview), problem: polygonProblem(command.points, house, level) };
}

// A wall across a room along a line (any angle): create_wall {room, start, end}. The room is the
// one under the middle of the line.
export function cutRoom(house, a, b, level = 0) {
  const f = floorAt(house, level);
  const mid = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
  const room = f && f.rooms.find((r) => inside(corners(r), mid[0], mid[1]));
  if (!room) return { problem: "draw the wall across a room" };
  if (Math.hypot(b[0] - a[0], b[1] - a[1]) < 0.3) return { problem: "a longer line" };
  let name = room.name + "_2", n = 2;
  while (f.rooms.some((r) => r.name === name)) name = `${room.name}_${++n}`;
  return { command: { action: "create_wall", room: room.name, level, name, start: [r5(a[0]), r5(a[1])], end: [r5(b[0]), r5(b[1])] }, room: room.name };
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

// The box of a wall (its ends overlap the walls it meets by half a thickness), axis-aligned
// (for an angled wall: the box around it).
export function wallBox(w) {
  const h = w.thickness / 2;
  const ux = (w.end[0] - w.start[0]) / w.length, uy = (w.end[1] - w.start[1]) / w.length;
  const pts = [];
  for (const u of [-h, w.length + h]) for (const v of [-h, h]) pts.push([w.start[0] + ux * u - uy * v, w.start[1] + uy * u + ux * v]);
  return [[Math.min(...pts.map((p) => p[0])), Math.min(...pts.map((p) => p[1])), w.base],
          [Math.max(...pts.map((p) => p[0])), Math.max(...pts.map((p) => p[1])), w.base + w.height]];
}

// A ray (o, d) in the frame of a wall: u along it from its start, v to its left, z.
function wallRay(w, o, d) {
  const ux = (w.end[0] - w.start[0]) / w.length, uy = (w.end[1] - w.start[1]) / w.length;
  const lo = [(o[0] - w.start[0]) * ux + (o[1] - w.start[1]) * uy, -(o[0] - w.start[0]) * uy + (o[1] - w.start[1]) * ux, o[2]];
  const ld = [d[0] * ux + d[1] * uy, -d[0] * uy + d[1] * ux, d[2]];
  return [lo, ld];
}

// What the ray hits first: {kind: "wall" | "door" | "window" | "roof" | "room" | "ground", t, point, ...}.
// ``level`` (the floor selector): only that floor's walls and rooms, no roof, and "ground" is its
// floor plane (z = the base of the floor): where a new room of that floor is drawn.
export function pick(house, o, d, walls = null, { roofOn = true, level = null, roofFaces = null } = {}) {
  walls = (walls || allWalls(house)).filter((w) => level === null || w.level === level);
  if (level !== null) roofOn = false;
  let best = null;
  const take = (hit) => { if (hit && (best === null || hit.t < best.t)) best = hit; };
  const at = (t) => [o[0] + d[0] * t, o[1] + d[1] * t, o[2] + d[2] * t];
  for (const w of walls) {
    const h = w.thickness / 2;
    const [lo, ld] = wallRay(w, o, d);
    const t = rayBox(lo, ld, [-h, -h, w.base], [w.length + h, h, w.base + w.height]);
    if (t === null) continue;
    const p = at(t);
    const u = Math.min(w.length, Math.max(0, lo[0] + ld[0] * t));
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
      if (t === null) continue;
      if (r.points) {  // a polygon room: where the ray meets its floor must be inside it
        if (Math.abs(d[2]) < 1e-9) continue;
        const tf = (z + 0.02 - o[2]) / d[2];
        const q = at(tf);
        if (tf > 0 && inside(r.points, q[0], q[1])) take({ kind: "room", t: tf, point: q, room: r, level: f.level });
        continue;
      }
      take({ kind: "room", t, point: at(t), room: r, level: f.level });
    }
  }
  if (roofOn && house.floors.length) {
    const t = roofFaces && !roofFaces.legacy ? rayFaces(roofFaces.faces, o, d) : rayRoof(roof(house), o, d);
    if (t !== null) take({ kind: "roof", t, point: at(t) });
  }
  if (Math.abs(d[2]) > 1e-9) {
    const z0 = level === null ? 0 : baseZ(house, level);
    const t = (z0 - o[2]) / d[2];
    if (t > 0) take({ kind: "ground", t: t + 1e-3, point: at(t), level: level ?? 0 });  // under a floor, the floor wins
  }
  return best;
}

// Ray against the faces of any roof (the server's, blender/model/roofs.py): the nearest t or null.
export function rayFaces(faces, o, d) {
  let best = null;
  for (const f of faces) {
    const p = f.points;
    const n = [0, 0, 0];
    for (let i = 0; i < p.length; i++) {
      const a = p[i], b = p[(i + 1) % p.length];
      n[0] += (a[1] - b[1]) * (a[2] + b[2]); n[1] += (a[2] - b[2]) * (a[0] + b[0]); n[2] += (a[0] - b[0]) * (a[1] + b[1]);
    }
    const den = n[0] * d[0] + n[1] * d[1] + n[2] * d[2];
    if (Math.abs(den) < 1e-12) continue;
    const t = (n[0] * (p[0][0] - o[0]) + n[1] * (p[0][1] - o[1]) + n[2] * (p[0][2] - o[2])) / den;
    if (t <= 0 || (best !== null && t >= best)) continue;
    const q = [o[0] + d[0] * t, o[1] + d[1] * t, o[2] + d[2] * t];
    const ax = Math.abs(n[0]), ay = Math.abs(n[1]), az = Math.abs(n[2]);
    const [i, j] = az >= ax && az >= ay ? [0, 1] : ax >= ay ? [1, 2] : [0, 2];
    if (inside(p.map((v) => [v[i], v[j]]), q[i], q[j])) best = t;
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
