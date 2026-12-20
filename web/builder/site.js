// A site of many buildings in the 3D view (docs/MULTI_BUILDING.md): pure functions, no three.js
// (web/tests/site.test.mjs checks them against blender/model/siteplan.py).
//
// A building stands at (x, y) of the site, turned `rotation` degrees counter-clockwise about its
// house's origin: site = R(rotation) · local + (x, y). The view draws everything in the active
// building's coordinates (its house is the house of the view, every tool works on it as before);
// the other buildings are placed with `relative(active, b)`.

const RAD = Math.PI / 180;

// A frame {x, y, r} (r in radians) of a building of the site's JSON ({x, y, rotation}); none = the
// origin (a house alone).
export function frame(b) {
  return b ? { x: +b.x || 0, y: +b.y || 0, r: (+b.rotation || 0) * RAD } : { x: 0, y: 0, r: 0 };
}

// local -> site
export function toWorld(f, [x, y, ...rest]) {
  const c = Math.cos(f.r), s = Math.sin(f.r);
  return [f.x + c * x - s * y, f.y + s * x + c * y, ...rest];
}

// site -> local
export function toLocal(f, [x, y, ...rest]) {
  const c = Math.cos(f.r), s = Math.sin(f.r), dx = x - f.x, dy = y - f.y;
  return [c * dx + s * dy, -s * dx + c * dy, ...rest];
}

// Where building b stands in the coordinates of building a: {x, y, r}.
export function relative(a, b) {
  const fa = frame(a), fb = frame(b);
  const [x, y] = toLocal(fa, [fb.x, fb.y]);
  return { x, y, r: fb.r - fa.r };
}

// A direction (a vector, no translation) of the local coordinates of f in the site.
export function turn(f, [dx, dy]) {
  const c = Math.cos(f.r), s = Math.sin(f.r);
  return [c * dx - s * dy, s * dx + c * dy];
}

// The box [x0, y0, x1, y1] of the rooms of a house (its JSON), like House.footprint().
export function footprint(house) {
  let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
  for (const f of house.floors) {
    for (const r of f.rooms) {
      const pts = r.points || [[r.x, r.y], [r.x + r.width, r.y + r.depth]];
      for (const [x, y] of pts) { x0 = Math.min(x0, x); y0 = Math.min(y0, y); x1 = Math.max(x1, x); y1 = Math.max(y1, y); }
    }
  }
  if (x0 === Infinity) return [0, 0, house.house.width, house.house.depth];
  return [x0, y0, x1, y1];
}

// The corners (local) of a footprint box, counter-clockwise.
export function corners([x0, y0, x1, y1]) {
  return [[x0, y0], [x1, y0], [x1, y1], [x0, y1]];
}

// Is the point (local of the frame g) inside building b's footprint box (with margin)?
export function inside(g, b, house, [px, py], margin = 0) {
  const [lx, ly] = toLocal(frame(b), toWorld(g, [px, py]));
  const [x0, y0, x1, y1] = footprint(house);
  return lx >= x0 - margin && lx <= x1 + margin && ly >= y0 - margin && ly <= y1 + margin;
}
