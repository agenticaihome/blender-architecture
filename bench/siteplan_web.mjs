// Benchmark of a real site plan in the 3D view (docs/MULTI_BUILDING.md): the site that
// bench/siteplan.py wrote (--site-json) loaded by an agent (an MCP session: set_house_json; the web
// works on the house of the active session) against the compose stack, in headless Chromium: SwiftShader (WebGL on the CPU) or, with GPU=1, the GPU.
// Measures the load (server + JSON + meshing + instancing), a move of one building (one
// move_building round trip and the redraw), draw calls and triangles of one frame, and frames per
// second while the camera turns (Builder.bench, full resolution).
//   node bench/siteplan_web.mjs [base] site.json [ms] [shot.png] [mcp url]
// Prints one line "BENCH {...}".
import { chromium } from "/root/ergo-frontier-site/pw/node_modules/playwright/index.mjs";
import { readFileSync } from "node:fs";
const [base = "http://127.0.0.1:8080", file = "out/site.json", ms = "6000", shot = "", mcp = "http://127.0.0.1:8765/mcp"] = process.argv.slice(2);
const site = JSON.parse(readFileSync(file, "utf8"));
// the agent: an MCP session that loads the site
const rpc = async (sid, method, params) => {
  const r = await fetch(mcp, { method: "POST", headers: { "Content-Type": "application/json", Accept: "application/json, text/event-stream",
                                                         ...(sid ? { "Mcp-Session-Id": sid } : {}) },
                               body: JSON.stringify({ jsonrpc: "2.0", id: 1, method, params }) });
  return { sid: r.headers.get("mcp-session-id"), body: await r.json() };
};
const init = await rpc(null, "initialize", { protocolVersion: "2025-06-18", capabilities: {}, clientInfo: { name: "bench", version: "1" } });
const sid = init.sid;
let t0 = performance.now();
const loaded = await rpc(sid, "tools/call", { name: "set_house_json", arguments: { house: site } });
const mcp_load_ms = Math.round(performance.now() - t0);
if (loaded.body.result.isError) throw new Error(loaded.body.result.content[0].text);
const GPU = !!process.env.GPU;
const browser = await chromium.launch({ args: GPU ? ["--use-gl=angle", "--use-angle=gl-egl", "--enable-gpu", "--ignore-gpu-blocklist"]
  : ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"] });
const page = await browser.newPage({ viewport: { width: 1280, height: 720 } });
const errors = [];
page.on("pageerror", (e) => errors.push(String(e)));
await page.goto(base + "/", { waitUntil: "domcontentloaded", timeout: 120000 });
t0 = performance.now();
await page.waitForFunction((n) => window.builder && window.builder.site && window.builder.site.buildings.length === n && window.builder.frames > 2,
                           site.buildings.length, { timeout: 180000 });
const page_load_ms = Math.round(performance.now() - t0);
const r = await page.evaluate(async ([site, ms]) => {
  const b = window.builder;
  let t0 = performance.now();
  b.version = null;
  await b.refresh();  // the whole site again: the answer, the meshing, the instancing
  const ok = !!b.site;
  const load_ms = Math.round(performance.now() - t0);
  const mid = site.buildings[Math.floor(site.buildings.length / 2)].id;
  t0 = performance.now();
  await b.commit([{ action: "move_building", building: mid, dx: 1 }]);
  const move_ms = Math.round(performance.now() - t0);
  t0 = performance.now();
  await b.commit([{ action: "add_window", building: mid }]);
  const edit_ms = Math.round(performance.now() - t0);
  t0 = performance.now();
  await b.commit([{ action: "set_active_building", building: mid }]);
  const select_ms = Math.round(performance.now() - t0);
  const xs = b.site.buildings.map((x) => x.centre);
  const S = await import("/builder/site.js");
  const [cx, cy] = S.toLocal(b.frame, [xs.reduce((a, q) => a + q[0], 0) / xs.length, xs.reduce((a, q) => a + q[1], 0) / xs.length]);
  const e = Math.max(...xs.map((q) => Math.hypot(q[0] - cx, q[1] - cy))) + 20;
  b.controls.maxDistance = 2000;
  b.controls.target.set(cx, 0, -cy);
  b.camera.position.set(cx - e * 0.9, e * 0.6, -cy + e * 0.9);
  b.camera.far = e * 6; b.camera.updateProjectionMatrix();
  b.scene.fog = null;
  b.controls.update(); b.siteLod(true); b.dirty = true;
  await new Promise((done) => setTimeout(done, 300));
  b.renderer.info.autoReset = true;
  b.renderer.render(b.scene, b.camera);
  const info = { calls: b.renderer.info.render.calls, triangles: b.renderer.info.render.triangles };
  const fps = await b.bench(ms, false);
  const gl = b.renderer.getContext(), ext = gl.getExtension("WEBGL_debug_renderer_info");
  const gpu = ext ? gl.getParameter(ext.UNMASKED_RENDERER_WEBGL) : "";
  const proxies = b.siteGroups.reduce((a, g) => a + (g.far[0] ? g.far[0].count : 0), 0);
  return { gpu: gpu.slice(0, 60), ok, buildings: b.site.buildings.length, distinct: Object.keys(b.site.houses).length,
           load_ms, move_ms, edit_ms, select_ms, proxies, ...info, fps: fps.fps,
           width: b.renderer.domElement.width, height: b.renderer.domElement.height };
}, [site, +ms]);
console.log("BENCH " + JSON.stringify({ mcp_load_ms, page_load_ms, ...r }));
await fetch(mcp, { method: "DELETE", headers: { "Mcp-Session-Id": sid } });
if (shot) await page.screenshot({ path: shot });
console.log("errors " + JSON.stringify(errors));
await browser.close();
