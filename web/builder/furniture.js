// The furniture of the 3D view, in plain JavaScript (no three.js, no DOM): the catalogue, the boxes
// of each piece and the rules of where a piece fits, the same as blender/interior/ (catalogue.py,
// shapes.py, layout.py). web/tests/fixtures/furniture.json, made by Python, keeps both equal.
//
// The server says where every piece is (the "interior" of api/house: the automatic layout of each
// room, or the room's own list); here the view draws them and, while one is dragged, says whether
// it fits (the server checks again on release).

//: type -> [width, depth, height, front, around, wall, English, Spanish] (blender/interior/catalogue.py)
export const TYPES = {
  bed: [1.6, 2.0, 0.55, 0.6, 0, true, "double bed", "cama"],
  bed_single: [0.9, 2.0, 0.55, 0.6, 0, true, "single bed", "cama individual"],
  nightstand: [0.45, 0.4, 0.55, 0, 0, true, "nightstand", "mesita de noche"],
  wardrobe: [1.2, 0.6, 2.0, 0.7, 0, true, "wardrobe", "armario"],
  desk: [1.2, 0.6, 0.75, 0.8, 0, true, "desk", "escritorio"],
  bookshelf: [0.9, 0.35, 1.9, 0.5, 0, true, "bookshelf", "estantería"],
  sofa: [2.0, 0.9, 0.8, 0.5, 0, true, "sofa", "sofá"],
  armchair: [0.85, 0.85, 0.8, 0.4, 0, true, "armchair", "sillón"],
  coffee_table: [1.0, 0.55, 0.42, 0, 0, false, "coffee table", "mesa baja"],
  tv_unit: [1.6, 0.45, 0.55, 0.5, 0, true, "TV unit", "mueble de la tele"],
  dining_table: [1.6, 2.0, 0.75, 0, 0.3, false, "dining table with chairs", "mesa de comedor con sillas"],
  sideboard: [1.4, 0.45, 0.85, 0.5, 0, true, "sideboard", "aparador"],
  counter: [1.2, 0.6, 0.9, 0.9, 0, true, "counter", "encimera"],
  sink: [0.8, 0.6, 0.9, 0.9, 0, true, "sink", "fregadero"],
  stove: [0.6, 0.6, 0.9, 0.9, 0, true, "stove", "cocina de fuegos"],
  fridge: [0.7, 0.7, 1.9, 0.9, 0, true, "fridge", "nevera"],
  island: [1.8, 0.9, 0.9, 0, 0.9, false, "kitchen island", "isla"],
  toilet: [0.4, 0.7, 0.75, 0.6, 0, true, "toilet", "inodoro"],
  washbasin: [0.6, 0.45, 0.85, 0.6, 0, true, "washbasin", "lavabo"],
  shower: [0.9, 0.9, 2.0, 0.6, 0, true, "shower", "ducha"],
  bathtub: [1.7, 0.75, 0.55, 0.6, 0, true, "bathtub", "bañera"],
  bench: [1.2, 0.4, 0.45, 0.4, 0, true, "bench", "banco"],
  coat_rack: [0.6, 0.35, 1.8, 0.4, 0, true, "coat rack", "perchero"],
  plant: [0.5, 0.5, 1.1, 0, 0, false, "plant", "planta"],
  car: [1.9, 4.5, 1.45, 0, 0.5, false, "car", "coche"],
  workbench: [1.6, 0.6, 0.9, 0.8, 0, true, "workbench", "banco de trabajo"],
  shelf: [1.0, 0.4, 2.0, 0.6, 0, true, "shelf", "estante"],
};
export const KIND_TYPES = {
  living: ["sofa", "coffee_table", "armchair", "tv_unit", "bookshelf", "dining_table", "sideboard", "plant"],
  kitchen: ["sink", "stove", "fridge", "counter", "island", "dining_table"],
  dining: ["dining_table", "sideboard", "plant"],
  bedroom: ["bed", "bed_single", "nightstand", "wardrobe", "desk"],
  bathroom: ["toilet", "washbasin", "shower", "bathtub"],
  hall: ["coat_rack", "bench", "plant"],
  garage: ["car", "workbench", "shelf"],
  office: ["desk", "bookshelf", "armchair"],
  storage: ["shelf"],
  porch: ["bench", "plant"],
  other: [],
};
export const KIND_NAMES = { living: "salón", kitchen: "cocina", dining: "comedor", bedroom: "dormitorio", bathroom: "baño",
                            hall: "recibidor", garage: "garaje", office: "despacho", storage: "trastero", porch: "porche", other: "otra" };
//: material key -> flat colour (blender/interior/shapes.py MATERIALS)
export const MATERIALS = {
  wood: "#a87a50", dark_wood: "#5d4532", fabric: "#7d8f9e", cushion: "#c9b48f", linen: "#ece6da", ceramic: "#f1efea",
  metal: "#9aa0a6", top: "#d9d3c7", dark: "#2b2d31", glass: "#a9cde0", paint: "#9c3b30", pot: "#b5653e", leaf: "#4f7a3a",
};
export const RUN = ["counter", "sink", "stove", "fridge"];
export const SIDES = ["south", "east", "north", "west"];
export const ROTATION = { south: 0, east: 90, north: 180, west: 270 };
export const GAP = 0.02, STEP = 0.05, WINDOW_DEPTH = 0.6, DOOR_MARGIN = 0.1;
const EPS = 1e-6;

const r4 = (v) => Math.round(v * 1e4) / 1e4;
const nfloor = (v) => Math.floor(v + 1e-9);

export function spec(type) {
  const t = TYPES[type];
  return t ? { width: t[0], depth: t[1], height: t[2], front: t[3], around: t[4], wall: t[5], en: t[6], es: t[7] }
    : { width: 0.5, depth: 0.5, height: 0.5, front: 0, around: 0, wall: false, en: type, es: type };
}

// -- the boxes of a piece (blender/interior/shapes.py) ----------------------------------------------

export function boxes(type, w, d, h) {
  const out = [];
  const x0 = -w / 2, x1 = w / 2, y0 = -d / 2, y1 = d / 2;
  const box = (mat, a, b, c, p, q, r) => {
    if (p - a > 1e-6 && q - b > 1e-6 && r - c > 1e-6) out.push([mat, [r4(a), r4(b), r4(c)], [r4(p), r4(q), r4(r)]]);
  };
  const legs = (mat, a, b, p, q, top, s = 0.05) => {
    for (const x of [a, p - s]) for (const y of [b, q - s]) box(mat, x, y, 0, x + s, y + s, top);
  };
  const chair = (cx, cy, facing, mat = "wood") => {
    const s = 0.21;
    legs(mat, cx - s, cy - s, cx + s, cy + s, 0.43, 0.04);
    box(mat, cx - s, cy - s, 0.43, cx + s, cy + s, 0.47);
    const back = cy - facing * s;
    box(mat, cx - s, Math.min(back, back + facing * 0.05), 0.47, cx + s, Math.max(back, back + facing * 0.05), 0.9);
  };
  if (type === "bed" || type === "bed_single") {
    const frame = Math.min(0.3, h * 0.55);
    box("wood", x0, y0, 0, x1, y1, frame);
    box("linen", x0 + 0.04, y0 + 0.06, frame, x1 - 0.04, y1 - 0.04, h - 0.04);
    box("fabric", x0 + 0.02, y0 + Math.min(0.62, d * 0.32), h - 0.12, x1 - 0.02, y1 - 0.02, h);
    const n = w >= 1.2 ? 2 : 1, pw = (w - 0.2 - 0.1 * (n - 1)) / n;
    for (let i = 0; i < n; i++) { const px = x0 + 0.1 + i * (pw + 0.1); box("cushion", px, y0 + 0.12, h - 0.04, px + pw, y0 + 0.5, h + 0.1); }
    box("dark_wood", x0, y0, 0, x1, y0 + 0.06, Math.max(h + 0.35, 0.95));
  } else if (type === "nightstand" || type === "sideboard") {
    box("wood", x0 + 0.02, y0, 0.08, x1 - 0.02, y1 - 0.02, h - 0.03);
    legs("dark_wood", x0 + 0.02, y0, x1 - 0.02, y1 - 0.02, 0.08, 0.04);
    box("dark_wood", x0, y0, h - 0.03, x1, y1, h);
    box("metal", -0.06, y1 - 0.02, h - 0.16, 0.06, y1, h - 0.13);
  } else if (type === "wardrobe") {
    box("wood", x0, y0, 0, x1, y1 - 0.02, h);
    box("dark_wood", x0 + 0.03, y1 - 0.02, 0.05, -0.005, y1, h - 0.05);
    box("dark_wood", 0.005, y1 - 0.02, 0.05, x1 - 0.03, y1, h - 0.05);
    box("metal", -0.05, y1, h * 0.45, -0.03, y1 + 0.02, h * 0.6);
    box("metal", 0.03, y1, h * 0.45, 0.05, y1 + 0.02, h * 0.6);
  } else if (type === "desk") {
    box("wood", x0, y0, h - 0.04, x1, y1, h);
    legs("dark_wood", x0 + 0.02, y0 + 0.02, x1 - 0.02, y1 - 0.02, h - 0.04);
    box("wood", x1 - 0.42, y0 + 0.02, h - 0.2, x1 - 0.04, y1 - 0.04, h - 0.04);
    chair(0, y1 + 0.18, -1);
  } else if (type === "bookshelf" || type === "shelf") {
    const side = type === "bookshelf" ? "wood" : "metal";
    box(side, x0, y0, 0, x0 + 0.03, y1, h);
    box(side, x1 - 0.03, y0, 0, x1, y1, h);
    box(type === "bookshelf" ? "dark_wood" : "metal", x0 + 0.03, y0, 0, x1 - 0.03, y0 + 0.02, h);
    const n = 5;
    for (let i = 0; i <= n; i++) {
      const z = 0.05 + (i * (h - 0.08)) / n;
      box("wood", x0 + 0.03, y0, z, x1 - 0.03, y1, z + 0.025);
      if (i < n) {
        const gap = (h - 0.08) / n;
        let fill = x0 + 0.05, k = 0;
        while (fill < x1 - 0.12) {
          const bw = [0.05, 0.09, 0.07, 0.12][(i + k) % 4] * (type === "shelf" ? 3.0 : 1.0);
          const top = z + 0.025 + gap * ((i + k) % 3 ? 0.72 : 0.6);
          box((i + k) % 2 ? "fabric" : "cushion", fill, y0 + 0.04, z + 0.025, Math.min(fill + bw, x1 - 0.05), y1 - 0.03, Math.min(top, z + gap - 0.02));
          fill += bw + (type === "bookshelf" ? 0.01 : 0.08);
          k++;
        }
      }
    }
  } else if (type === "sofa" || type === "armchair") {
    const arm = Math.min(0.18, w * 0.2);
    box("dark_wood", x0 + 0.05, y0 + 0.05, 0, x1 - 0.05, y1 - 0.05, 0.1);
    box("fabric", x0, y0, 0.1, x1, y1, 0.42);
    box("fabric", x0, y0, 0.42, x1, y0 + 0.22, h);
    box("fabric", x0, y0, 0.42, x0 + arm, y1, 0.62);
    box("fabric", x1 - arm, y0, 0.42, x1, y1, 0.62);
    const n = Math.max(1, nfloor((w - 2 * arm) / 0.62)), cw = (w - 2 * arm) / n;
    for (let i = 0; i < n; i++) { const cx = x0 + arm + i * cw; box("cushion", cx + 0.01, y0 + 0.22, 0.42, cx + cw - 0.01, y1 - 0.02, 0.5); }
  } else if (type === "coffee_table") {
    box("wood", x0, y0, h - 0.04, x1, y1, h);
    legs("dark_wood", x0 + 0.03, y0 + 0.03, x1 - 0.03, y1 - 0.03, h - 0.04);
    box("dark_wood", x0 + 0.05, y0 + 0.05, 0.1, x1 - 0.05, y1 - 0.05, 0.12);
  } else if (type === "tv_unit") {
    box("wood", x0, y0, 0, x1, y1, h);
    const sw = Math.min(1.2, w * 0.75);
    box("dark", -0.12, -0.08, h, 0.12, 0.08, h + 0.08);
    box("dark", -sw / 2, -0.04, h + 0.08, sw / 2, 0, h + 0.08 + sw * 0.56);
  } else if (type === "dining_table") {
    const seats = d > 1.4 ? 0.55 : 0, td = d - 2 * seats;
    box("wood", x0, -td / 2, h - 0.04, x1, td / 2, h);
    legs("dark_wood", x0 + 0.05, -td / 2 + 0.05, x1 - 0.05, td / 2 - 0.05, h - 0.04, 0.07);
    if (seats) {
      const n = Math.max(1, nfloor(w / 0.6));
      for (let i = 0; i < n; i++) { const cx = x0 + ((i + 0.5) * w) / n; chair(cx, -td / 2 - 0.27, 1); chair(cx, td / 2 + 0.27, -1); }
    }
  } else if (["counter", "sink", "stove", "island"].includes(type)) {
    const body = type === "stove" ? "metal" : "wood";
    box("dark", x0 + 0.02, y0, 0, x1 - 0.02, y1 - 0.06, 0.1);
    box(body, x0, y0, 0.1, x1, y1 - 0.02, h - 0.04);
    const over = type === "island" ? 0.25 : 0.02;
    box("top", x0, y0, h - 0.04, x1, y1 + over, h);
    if (type !== "stove") {
      const n = Math.max(1, nfloor(w / 0.6 + 0.5));
      for (let i = 1; i < n; i++) { const sx = x0 + (i * w) / n; box("dark_wood", sx - 0.004, y1 - 0.025, 0.14, sx + 0.004, y1 - 0.015, h - 0.08); }
    }
    if (type === "sink") {
      box("metal", -0.3, -0.18, h, 0.3, 0.2, h + 0.006);
      box("metal", -0.02, y0 + 0.04, h, 0.02, y0 + 0.08, h + 0.3);
      box("metal", -0.02, y0 + 0.04, h + 0.26, 0.02, y0 + 0.24, h + 0.3);
    }
    if (type === "stove") {
      for (const bx of [-0.13, 0.13]) for (const by of [-0.12, 0.12]) box("dark", bx - 0.09, by - 0.09, h, bx + 0.09, by + 0.09, h + 0.012);
      box("dark", x0 + 0.06, y1 - 0.02, 0.18, x1 - 0.06, y1, h - 0.14);
    }
  } else if (type === "fridge") {
    box("ceramic", x0, y0, 0, x1, y1 - 0.02, h);
    box("metal", x0 + 0.02, y1 - 0.02, h * 0.62, x1 - 0.02, y1 - 0.01, h * 0.62 + 0.01);
    box("metal", x1 - 0.1, y1 - 0.01, h * 0.66, x1 - 0.07, y1 + 0.03, h * 0.9);
    box("metal", x1 - 0.1, y1 - 0.01, h * 0.35, x1 - 0.07, y1 + 0.03, h * 0.55);
  } else if (type === "toilet") {
    box("ceramic", x0, y0, 0.3, x1, y0 + 0.18, h);
    box("ceramic", x0 + 0.04, y0 + 0.15, 0, x1 - 0.04, y1 - 0.08, 0.38);
    box("ceramic", x0 + 0.02, y0 + 0.16, 0.38, x1 - 0.02, y1, 0.42);
  } else if (type === "washbasin") {
    box("wood", x0 + 0.03, y0, 0, x1 - 0.03, y1 - 0.04, h - 0.08);
    box("ceramic", x0, y0, h - 0.08, x1, y1, h);
    box("metal", -0.02, y0 + 0.03, h, 0.02, y0 + 0.07, h + 0.2);
    box("glass", x0 + 0.05, y0, h + 0.3, x1 - 0.05, y0 + 0.02, Math.min(h + 1.0, 2.0));
  } else if (type === "shower") {
    box("ceramic", x0, y0, 0, x1, y1, 0.06);
    box("glass", x0, y1 - 0.02, 0.06, x1, y1, h);
    box("glass", x1 - 0.02, y0, 0.06, x1, y1, h);
    box("metal", -0.02, y0, h - 0.25, 0.02, y0 + 0.25, h - 0.21);
    box("metal", -0.1, y0 + 0.16, h - 0.27, 0.1, y0 + 0.3, h - 0.25);
  } else if (type === "bathtub") {
    const r = 0.08;
    box("ceramic", x0, y0, 0, x1, y1, 0.12);
    box("ceramic", x0, y0, 0.12, x1, y0 + r, h);
    box("ceramic", x0, y1 - r, 0.12, x1, y1, h);
    box("ceramic", x0, y0 + r, 0.12, x0 + r, y1 - r, h);
    box("ceramic", x1 - r, y0 + r, 0.12, x1, y1 - r, h);
    box("glass", x0 + r, y0 + r, 0.12, x1 - r, y1 - r, h * 0.7);
    box("metal", x0 + r, -0.02, h - 0.02, x0 + r + 0.15, 0.02, h + 0.06);
  } else if (type === "bench") {
    box("wood", x0, y0, h - 0.05, x1, y1, h);
    legs("dark_wood", x0 + 0.04, y0 + 0.03, x1 - 0.04, y1 - 0.03, h - 0.05);
  } else if (type === "coat_rack") {
    box("dark_wood", x0, y0, h - 0.6, x1, y0 + 0.03, h - 0.5);
    box("wood", x0, y0, h - 0.62, x1, y0 + 0.02, h - 0.02);
    const n = Math.max(2, nfloor(w / 0.15));
    for (let i = 0; i < n; i++) { const hx = x0 + ((i + 0.5) * w) / n; box("metal", hx - 0.01, y0 + 0.02, h - 0.48, hx + 0.01, y0 + 0.1, h - 0.46); }
    box("dark_wood", x0 + 0.02, y0, 0, x1 - 0.02, y1, 0.04);
    box("fabric", x0 + 0.08, y0 + 0.04, h - 1.1, x0 + 0.08 + Math.min(0.3, w * 0.4), y0 + 0.2, h - 0.48);
  } else if (type === "plant") {
    const pr = Math.min(w, d) * 0.32;
    box("pot", -pr, -pr, 0, pr, pr, h * 0.32);
    box("leaf", -w / 2, -d / 2, h * 0.32, w / 2, d / 2, h * 0.75);
    box("leaf", -w * 0.32, -d * 0.32, h * 0.75, w * 0.32, d * 0.32, h);
  } else if (type === "car") {
    const wheel = 0.33;
    box("paint", x0, y0 + 0.05, wheel * 0.7, x1, y1 - 0.05, h * 0.55);
    box("paint", x0 + 0.12, -d * 0.24, h * 0.55, x1 - 0.12, d * 0.18, h);
    box("dark", x0 + 0.1, -d * 0.24 + 0.05, h * 0.58, x1 - 0.1, d * 0.18 - 0.05, h * 0.94);
    for (const wy of [y0 + 0.75, y1 - 0.8]) for (const wx of [x0, x1 - 0.22]) box("dark", wx, wy - wheel, 0, wx + 0.22, wy + wheel, wheel * 2);
    box("ceramic", x0 + 0.15, y1 - 0.06, h * 0.4, x0 + 0.45, y1 - 0.02, h * 0.5);
    box("ceramic", x1 - 0.45, y1 - 0.06, h * 0.4, x1 - 0.15, y1 - 0.02, h * 0.5);
  } else if (type === "workbench") {
    box("wood", x0, y0, h - 0.05, x1, y1, h);
    legs("dark_wood", x0 + 0.02, y0 + 0.02, x1 - 0.02, y1 - 0.02, h - 0.05, 0.06);
    box("wood", x0 + 0.05, y0 + 0.05, 0.15, x1 - 0.05, y1 - 0.05, 0.18);
    box("dark_wood", x0, y0, h, x1, y0 + 0.02, h + 0.7);
    [x0 + 0.2, x0 + 0.45, x0 + 0.7].forEach((tx, i) => box("metal", tx, y0 + 0.02, h + 0.3 + 0.08 * i, tx + 0.04, y0 + 0.05, h + 0.55));
  } else {
    box("wood", x0, y0, 0, x1, y1, h);
  }
  return out;
}

// A local vector turned ``rotation`` degrees counter-clockwise (a multiple of 90).
export function turn(x, y, rotation) {
  const r = ((rotation % 360) + 360) % 360;
  if (r === 90) return [-y, x];
  if (r === 180) return [-x, -y];
  if (r === 270) return [y, -x];
  return [x, y];
}

export function localRect(cx, cy, rotation, lx0, ly0, lx1, ly1) {
  const [ax, ay] = turn(lx0, ly0, rotation), [bx, by] = turn(lx1, ly1, rotation);
  return [cx + Math.min(ax, bx), cy + Math.min(ay, by), cx + Math.max(ax, bx), cy + Math.max(ay, by)];
}

// The boxes of a piece in the world (model coordinates): [material, [min], [max]].
export function worldBoxes(p) {
  return boxes(p.type, p.width, p.depth, p.height).map(([m, a, b]) => {
    const r = localRect(p.x, p.y, p.rotation, a[0], a[1], b[0], b[1]);
    return [m, [r[0], r[1], (p.z || 0) + 0.02 + a[2]], [r[2], r[3], (p.z || 0) + 0.02 + b[2]]];
  });
}

export function footprint(p) {
  return localRect(p.x, p.y, p.rotation, -p.width / 2, -p.depth / 2, p.width / 2, p.depth / 2);
}

export function clearance(p) {
  const s = spec(p.type), out = [];
  if (s.front > 0) out.push(localRect(p.x, p.y, p.rotation, -p.width / 2, p.depth / 2, p.width / 2, p.depth / 2 + s.front));
  if (s.around > 0) { const [a, b, c, d] = footprint(p); out.push([a - s.around, b - s.around, c + s.around, d + s.around]); }
  return out;
}

export const overlap = (a, b) => Math.min(a[2], b[2]) - Math.max(a[0], b[0]) > EPS && Math.min(a[3], b[3]) - Math.max(a[1], b[1]) > EPS;
export const inside = (a, b) => a[0] >= b[0] - 1e-4 && a[1] >= b[1] - 1e-4 && a[2] <= b[2] + 1e-4 && a[3] <= b[3] + 1e-4;

// -- a room: its inside, door swings, window fronts (layout.plan_room) ---------------------------------

function sideOf(wall, room) {
  const x0 = room.x, y0 = room.y, x1 = room.x + room.width, y1 = room.y + room.depth;
  if (wall.orient === "H") { if (Math.abs(wall.fixed - y0) < 1e-4) return "south"; if (Math.abs(wall.fixed - y1) < 1e-4) return "north"; }
  else { if (Math.abs(wall.fixed - x0) < 1e-4) return "west"; if (Math.abs(wall.fixed - x1) < 1e-4) return "east"; }
  return null;
}

// ``walls``: the walls of the floor (model.js deriveWalls).
export function planRoom(floor, room, walls) {
  const mine = walls.filter((w) => w.rooms.includes(room.name)).map((w) => [w, sideOf(w, room)]);
  const half = { south: floor.wall_thickness / 2, north: floor.wall_thickness / 2, west: floor.wall_thickness / 2, east: floor.wall_thickness / 2 };
  const seen = new Set();
  for (const [w, side] of mine) {
    if (!side) continue;
    half[side] = seen.has(side) ? Math.max(half[side], w.thickness / 2) : w.thickness / 2;
    seen.add(side);
  }
  const interior = [room.x + half.west, room.y + half.south, room.x + room.width - half.east, room.y + room.depth - half.north];
  const face = { south: interior[1], north: interior[3], west: interior[0], east: interior[2] };
  const plan = { room: room.name, level: floor.level, interior, doors: [], windows: [] };
  const ops = [...floor.doors.map((d) => ({ ...d, kind: "door" })), ...floor.windows.map((w) => ({ ...w, kind: "window" }))];
  for (const [w, side] of mine) {
    if (!side) continue;
    const inward = side === "south" || side === "west" ? 1 : -1;
    for (const op of ops.filter((o) => o.wall === w.id)) {
      const c = op.position * w.length, a = w.lo + c - op.width / 2 - DOOR_MARGIN, b = w.lo + c + op.width / 2 + DOOR_MARGIN;
      const reach = op.kind === "door" ? op.width + DOOR_MARGIN : WINDOW_DEPTH;
      const near = face[side], far = face[side] + inward * reach;
      const rect = side === "south" || side === "north" ? [a, Math.min(near, far), b, Math.max(near, far)] : [Math.min(near, far), a, Math.max(near, far), b];
      if (op.kind === "door") plan.doors.push(rect); else plan.windows.push([rect, op.sill]);
    }
  }
  return plan;
}

// Why the piece ``p`` does not fit in the plan with the ``others`` (null: it fits); the reasons
// of layout.RoomPlan.problem. A piece and the one it goes with (parent), and the pieces of a kitchen
// run, may share free space.
export function problem(plan, p, others = []) {
  const foot = footprint(p);
  if (!inside(foot, plan.interior)) return "it does not fit inside the room";
  for (const c of clearance(p)) if (!inside(c, plan.interior)) return "there is no free space in front of it";
  for (const rect of plan.doors) if (overlap(foot, rect)) return "it would block a door";
  for (const [rect, sill] of plan.windows) if (p.height > sill + 0.01 && overlap(foot, rect)) return "it would stand in front of a window";
  for (const q of others) {
    if (q.id === p.id && q.room === p.room) continue;
    const what = spec(q.type).en;
    if (overlap(foot, footprint(q))) return `it would overlap the ${what}`;
    if ((p.parent && p.parent === q.id) || (q.parent && q.parent === p.id) || (RUN.includes(p.type) && RUN.includes(q.type))) continue;
    if (clearance(q).some((c) => overlap(foot, c))) return `it would stand in the free space of the ${what}`;
    if (clearance(p).some((c) => overlap(c, footprint(q)))) return `the ${what} is in its free space`;
  }
  return null;
}

// Snap a centre to the STEP grid (or, from ``origin``, the move: a piece keeps its place off the grid),
// and the sides of a piece onto the walls they are near (within ``reach`` metres): [x, y].
export function snapPiece(plan, p, x, y, reach = 0.25, origin = null) {
  if (origin) { x = origin[0] + Math.round((x - origin[0]) / STEP) * STEP; y = origin[1] + Math.round((y - origin[1]) / STEP) * STEP; }
  else { x = Math.round(x / STEP) * STEP; y = Math.round(y / STEP) * STEP; }
  const moved = { ...p, x, y };
  const [a, b, c, d] = footprint(moved), [ix0, iy0, ix1, iy1] = plan.interior;
  if (Math.abs(a - ix0) < reach) x += ix0 + GAP - a; else if (Math.abs(ix1 - c) < reach) x -= c - (ix1 - GAP);
  if (Math.abs(b - iy0) < reach) y += iy0 + GAP - b; else if (Math.abs(iy1 - d) < reach) y -= d - (iy1 - GAP);
  return [r4(x), r4(y)];
}

// The rotation a piece against a wall takes near (x, y): its back to the nearest wall.
export function facing(plan, x, y) {
  const [x0, y0, x1, y1] = plan.interior;
  const d = { south: y - y0, north: y1 - y, west: x - x0, east: x1 - x };
  return ROTATION[SIDES.reduce((best, s) => (d[s] < d[best] - 1e-9 ? s : best), "south")];
}

// A ray (origin o, direction d, model coordinates) against the boxes of the pieces: {piece, t} or null.
export function pickPiece(pieces, o, dir, rayBox) {
  let best = null;
  for (const p of pieces) {
    const [a, b, c, d] = footprint(p);
    const t = rayBox(o, dir, [a, b, p.z || 0], [c, d, (p.z || 0) + Math.max(p.height, 0.3)]);
    if (t !== null && (best === null || t < best.t)) best = { piece: p, t };
  }
  return best;
}
