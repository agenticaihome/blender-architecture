// Benchmark of a village in the 3D view (README section 24): web/builder/village.js against the
// compose stack, in headless Chromium (SwiftShader: WebGL on the CPU, so the numbers compare the
// modes, they are not GPU numbers). For each mode: build time, draw calls and triangles of one
// frame, frames per second while the camera turns (Builder.bench, full resolution).
//   node bench/village_web.mjs [base] [houses] [trees] [decor] [modes] [ms] [shot.png]
// Prints one line "BENCH {...}" per mode.
import { chromium } from "/root/ergo-frontier-site/pw/node_modules/playwright/index.mjs";
const [base = "http://127.0.0.1:8080", houses = "100", trees = "1000", decor = "10000", modes = "naive,instanced,lod", ms = "6000", shot = ""] = process.argv.slice(2);
const browser = await chromium.launch({ args: ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"] });
const page = await browser.newPage({ viewport: { width: 1280, height: 720 } });
const errors = [];
page.on("pageerror", (e) => errors.push(String(e)));
await page.goto(base + "/", { waitUntil: "domcontentloaded", timeout: 120000 });
await page.waitForFunction(() => window.builder && window.builder.house && window.builder.frames > 2, null, { timeout: 120000 });
await page.evaluate(() => window.builder.commit([{ action: "create_house", example: "cottage" }]));
await page.waitForFunction(() => !window.builder.busy, null, { timeout: 60000 });
for (const mode of modes.split(",")) {
  const r = await page.evaluate(async ([mode, n, t, d, ms]) => {
    const { Village } = await import("/builder/village.js");
    const b = window.builder;
    if (window.village) window.village.dispose();
    b.group.visible = false; b.trees.visible = false;  // only the village
    const v = (window.village = new Village(b, { houses: n, trees: t, decor: d, mode }));
    b.controls.maxDistance = 2000;
    const e = v.extent;
    b.controls.target.set(0, 0, 0);
    b.camera.position.set(-e * 0.55, e * 0.32, e * 0.55);
    b.camera.far = e * 6; b.camera.updateProjectionMatrix();
    b.scene.fog = null;
    b.controls.update(); v.onMove(); b.dirty = true;
    await new Promise((ok) => setTimeout(ok, 300));
    b.renderer.info.autoReset = true;
    b.renderer.render(b.scene, b.camera);
    const info = { calls: b.renderer.info.render.calls, triangles: b.renderer.info.render.triangles };
    const fps = await b.bench(ms, false);
    return { mode, houses: n, trees: t, decor: d, build_ms: Math.round(v.buildMs), near: v.near ?? n, ...info, fps: fps.fps,
             width: b.renderer.domElement.width, height: b.renderer.domElement.height };
  }, [mode, +houses, +trees, +decor, +ms]);
  console.log("BENCH " + JSON.stringify(r));
  if (shot && mode === modes.split(",").at(-1)) await page.screenshot({ path: shot });
}
console.log("errors " + JSON.stringify(errors));
await browser.close();
