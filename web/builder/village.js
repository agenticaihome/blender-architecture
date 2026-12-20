// A village in the 3D view (README section 24, Fase 15 - Rendimiento): the house of the view
// repeated on a grid with trees and decorative elements around, to measure and to show how the
// view scales. The model stays one house; this is a view-only harness (bench/village_web.mjs).
//
//   naive      every house its own meshes (a copy of the geometry per house and material), every
//              tree and stone its own mesh: what N houses would cost done the simple way
//   instanced  one InstancedMesh per material of the house (N instances), the trees and the
//              stones InstancedMesh too: one draw call per material, whatever N
//   lod        instanced + the houses farther than `lod` metres from the camera drawn as a proxy
//              (a prism of the footprint and the roof faces, 2 draw calls), re-split when the
//              camera moves; decorative elements farther than `lod` hidden
import * as THREE from "three";
import { buildHouse } from "./mesh.js";

const toThree = ([x, y, z]) => new THREE.Vector3(x, z, -y);

// pure: where things go (the same grid as blender/geometry/site.py)
export function placements(n, spacing = 32, seed = 0) {
  let s = seed >>> 0;
  const rnd = () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296);
  const side = Math.max(1, Math.ceil(Math.sqrt(n)));
  return Array.from({ length: n }, (_, i) => ({
    x: ((i % side) - (side - 1) / 2) * spacing, y: (Math.floor(i / side) - (side - 1) / 2) * spacing,
    rotation: (Math.floor(rnd() * 4) * Math.PI) / 2,
  }));
}

export function scatter(count, places, radius, extent, seed = 1) {
  let s = seed >>> 0;
  const rnd = () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296);
  const out = [];
  for (let tries = 0; out.length < count && tries < count * 30; tries++) {
    const x = (rnd() * 2 - 1) * extent, y = (rnd() * 2 - 1) * extent;
    if (places.some((p) => Math.hypot(x - p.x, y - p.y) < radius)) continue;
    out.push({ x, y, scale: 0.75 + rnd() * 0.5, rotation: rnd() * Math.PI * 2, kind: rnd() });
  }
  return out;
}

function geometry(p) {
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(p.positions, 3));
  g.setAttribute("normal", new THREE.BufferAttribute(p.normals, 3));
  g.setAttribute("uv", new THREE.BufferAttribute(p.uvs, 2));
  return g;
}

// The proxy of a house: a prism over its footprint box as high as its walls, a pyramid roof.
export function proxy(house) {
  const xs = house.floors.flatMap((f) => f.rooms.flatMap((r) => [r.x, r.x + r.width]));
  const ys = house.floors.flatMap((f) => f.rooms.flatMap((r) => [r.y, r.y + r.depth]));
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  const h = house.floors.reduce((a, f) => a + f.height, 0);
  const w = x1 - x0, d = y1 - y0;
  const walls = new THREE.BoxGeometry(w, h, d).translate(x0 + w / 2, h / 2, -(y0 + d / 2));
  const rise = Math.min(w, d) / 2 * Math.tan(((house.roof.pitch || 35) * Math.PI) / 180);
  const roof = new THREE.ConeGeometry(Math.hypot(w, d) / 2, rise, 4, 1).rotateY(Math.PI / 4)
    .scale(w / Math.hypot(w, d) * Math.SQRT2, 1, d / Math.hypot(w, d) * Math.SQRT2).translate(x0 + w / 2, h + rise / 2, -(y0 + d / 2));
  return { walls, roof };
}

export class Village {
  constructor(builder, { houses = 100, trees = 1000, decor = 10000, mode = "lod", spacing = 32, lod = 70 } = {}) {
    const t0 = performance.now();
    this.b = builder;
    this.mode = mode;
    this.lod = lod;
    this.group = new THREE.Group();
    this.places = placements(houses, spacing);
    const extent = Math.max(...this.places.map((p) => Math.max(Math.abs(p.x), Math.abs(p.y)))) + 25;
    this.extent = extent;
    const built = buildHouse(builder.house, null, { ground: false });
    this.parts = Object.entries(built.parts).map(([name, p]) => ({ name, p, mat: builder.mats[name] }));
    const m = new THREE.Matrix4(), q = new THREE.Quaternion(), one = new THREE.Vector3(1, 1, 1), up = new THREE.Vector3(0, 1, 0);
    // each house centred on its place: T(place) R T(-centre of the house)
    const [bx0, by0, , bx1, by1] = [...built.box[0], ...built.box[1]];
    const centre = new THREE.Matrix4().makeTranslation(toThree([-(bx0 + bx1) / 2, -(by0 + by1) / 2, 0]));
    this.matrices = this.places.map((pl) => new THREE.Matrix4().compose(toThree([pl.x, pl.y, 0]), q.clone().setFromAxisAngle(up, pl.rotation), one).multiply(centre));
    if (mode === "naive") {
      for (const mat of this.matrices) {
        for (const { name, p, mat: material } of this.parts) {
          const g = geometry({ positions: p.positions.slice(), normals: p.normals.slice(), uvs: p.uvs.slice() });
          const mesh = new THREE.Mesh(g, material);
          mesh.applyMatrix4(mat);
          mesh.castShadow = !["glass", "ghost"].includes(name);
          this.group.add(mesh);
        }
      }
    } else {
      this.full = this.parts.map(({ name, p, mat: material }) => {
        const im = new THREE.InstancedMesh(geometry(p), material, this.places.length);
        im.castShadow = !["glass", "ghost"].includes(name);
        im.frustumCulled = false;  // (one bounding sphere for the whole village)
        this.group.add(im);
        return im;
      });
      const px = proxy(builder.house);
      this.far = [new THREE.InstancedMesh(px.walls, builder.mats.plaster, this.places.length),
                  new THREE.InstancedMesh(px.roof, builder.mats.roof, this.places.length)];
      // far houses cast no shadow (the shadow map is near the camera anyway): half their cost
      for (const im of this.far) { im.castShadow = mode !== "lod"; im.frustumCulled = false; this.group.add(im); }
      this.split();
    }
    // trees: trunk + crown; decor: rocks
    const radius = 14;
    const tr = scatter(trees, this.places, radius, extent, 7), dc = scatter(decor, this.places, radius, extent, 11);
    const trunkG = new THREE.CylinderGeometry(0.12, 0.2, 1.7, 7).translate(0, 0.85, 0);
    const crownG = new THREE.IcosahedronGeometry(1.35, 1).translate(0, 2.55, 0);
    const rockG = new THREE.IcosahedronGeometry(0.35, 0).scale(1, 0.6, 1);
    const trunkM = new THREE.MeshStandardMaterial({ color: 0x7a5a42, roughness: 1 });
    const crownM = new THREE.MeshStandardMaterial({ color: 0x7fae5b, roughness: 0.95, flatShading: true });
    const rockM = new THREE.MeshStandardMaterial({ color: 0x9a948a, roughness: 1, flatShading: true });
    const put = (list, geo, mat, shadow) => {
      if (!list.length) return null;
      if (mode === "naive") {
        for (const t of list) {
          const mesh = new THREE.Mesh(geo, mat);
          mesh.position.copy(toThree([t.x, t.y, 0]));
          mesh.rotation.y = t.rotation;
          mesh.scale.setScalar(t.scale);
          mesh.castShadow = shadow;
          this.group.add(mesh);
        }
        return null;
      }
      const im = new THREE.InstancedMesh(geo, mat, list.length);
      list.forEach((t, i) => im.setMatrixAt(i, m.compose(toThree([t.x, t.y, 0]), q.setFromAxisAngle(up, t.rotation), new THREE.Vector3(t.scale, t.scale, t.scale))));
      im.castShadow = shadow;
      im.frustumCulled = false;
      this.group.add(im);
      return im;
    };
    put(tr, trunkG, trunkM, true);
    put(tr, crownG, crownM, true);
    if (mode === "lod") {
      // the stones in square cells of lod/2 metres, an InstancedMesh each (culled by three when off
      // screen); a cell farther than lod from the camera is hidden: no matrix is rewritten
      const size = Math.max(8, lod / 2), cells = new Map();
      for (const t of dc) {
        const k = Math.floor(t.x / size) + "," + Math.floor(t.y / size);
        if (!cells.has(k)) cells.set(k, []);
        cells.get(k).push(t);
      }
      this.cells = [...cells.values()].map((list) => {
        const im = new THREE.InstancedMesh(rockG, rockM, list.length);
        list.forEach((t, i) => im.setMatrixAt(i, m.compose(toThree([t.x, t.y, 0]), q.setFromAxisAngle(up, t.rotation), new THREE.Vector3(t.scale, t.scale, t.scale))));
        im.computeBoundingSphere();
        im.userData.centre = toThree([list.reduce((a, t) => a + t.x, 0) / list.length, list.reduce((a, t) => a + t.y, 0) / list.length, 0]);
        this.group.add(im);
        return im;
      });
      this.splitDecor();
    } else put(dc, rockG, rockM, false);
    builder.scene.add(this.group);
    this.onMove = () => { if (this.mode === "lod" && this.moved()) { this.split(); this.splitDecor(); } };
    builder.controls.addEventListener("change", this.onMove);
    this.buildMs = performance.now() - t0;
  }

  moved() {
    const c = this.b.camera.position;
    if (this.last && this.last.distanceTo(c) < 4) return false;
    this.last = c.clone();
    return true;
  }

  // full detail near the camera, the proxy farther
  split() {
    const cam = this.b.camera.position;
    let n = 0, f = 0;
    this.places.forEach((pl, i) => {
      const near = this.mode !== "lod" || cam.distanceTo(toThree([pl.x, pl.y, 0])) <= this.lod;
      if (near) { for (const im of this.full) im.setMatrixAt(n, this.matrices[i]); n++; }
      else { for (const im of this.far) im.setMatrixAt(f, this.matrices[i]); f++; }
    });
    for (const im of this.full) { im.count = n; im.instanceMatrix.needsUpdate = true; }
    for (const im of this.far) { im.count = f; im.instanceMatrix.needsUpdate = true; }
    this.near = n;
    this.b.dirty = true;
  }

  // the cells of stones farther than lod are not drawn (hide far detail)
  splitDecor() {
    const cam = this.b.camera.position;
    for (const im of this.cells || []) im.visible = cam.distanceTo(im.userData.centre) <= this.lod;
  }

  dispose() {
    this.b.controls.removeEventListener("change", this.onMove);
    this.b.scene.remove(this.group);
    this.group.traverse((o) => { if (o.geometry && this.mode === "naive") o.geometry.dispose(); });
  }
}
