// Benchmark of a village in the 3D view (README section 24): web/builder/village.js against the
// compose stack, in headless Chromium: SwiftShader (WebGL on the CPU) or, with GPU=1, the GPU. For each mode: build time, draw calls and triangles of one
// frame, frames per second while the camera turns (Builder.bench, full resolution).
//   node bench/village_web.mjs [base] [houses] [trees] [decor] [modes] [ms] [shot.png] [lod metres]
// Prints one line "BENCH {...}" per mode.
import { chromium } from "/root/ergo-frontier-site/pw/node_modules/playwright/index.mjs";
const [base = "http://127.0.0.1:8080", houses = "100", trees = "1000", decor = "10000", modes = "naive,instanced,lod", ms = "6000", shot = "", lod = "120"] = process.argv.slice(2);
// GPU=1: the real GPU (WSL2: ANGLE on GL-EGL = Mesa D3D12 = the RTX 3090 of the Alienware), else SwiftShader
const GPU = !!process.env.GPU;
const browser = await chromium.launch({ args: GPU ? ["--use-gl=angle", "--use-angle=gl-egl", "--enable-gpu", "--ignore-gpu-blocklist"]
  : ["--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"] });
const page = await browser.newPage({ viewport: { width: 1280, height: 720 } });
const errors = [];
page.on("pageerror", (e) => errors.push(String(e)));
await page.goto(base + "/", { waitUntil: "domcontentloaded", timeout: 120000 });
await page.waitForFunction(() => window.builder && window.builder.house && window.builder.frames > 2, null, { timeout: 120000 });
await page.evaluate(() => window.builder.commit([{ action: "create_house", example: "cottage" }]));
await page.waitForFunction(() => !window.builder.busy, null, { timeout: 60000 });
for (const mode of modes.split(",")) {
  const r = await page.evaluate(async ([mode, n, t, d, ms, lod]) => {
    const { Village } = await import("/builder/village.js");
    const b = window.builder;
    if (window.village) window.village.dispose();
    b.group.visible = false; b.trees.visible = false;  // only the village
    const v = (window.village = new Village(b, { houses: n, trees: t, decor: d, mode, lod }));
    b.controls.maxDistance = 2000;
    const e = v.extent;
    b.controls.target.set(0, 0, 0);
    b.camera.position.set(-e * 0.9, e * 0.6, e * 0.9);
    b.camera.far = e * 6; b.camera.updateProjectionMatrix();
    b.scene.fog = null;
    b.controls.update(); v.onMove(); b.dirty = true;
    await new Promise((ok) => setTimeout(ok, 300));
    b.renderer.info.autoReset = true;
    b.renderer.render(b.scene, b.camera);
    const info = { calls: b.renderer.info.render.calls, triangles: b.renderer.info.render.triangles };
    const fps = await b.bench(ms, false);
    const gl = b.renderer.getContext(), ext = gl.getExtension("WEBGL_debug_renderer_info");
    const gpu = ext ? gl.getParameter(ext.UNMASKED_RENDERER_WEBGL) : "";
    return { gpu: gpu.slice(0, 60), mode, lod, houses: n, trees: t, decor: d, build_ms: Math.round(v.buildMs), near: v.near ?? n, ...info, fps: fps.fps,
             width: b.renderer.domElement.width, height: b.renderer.domElement.height };
  }, [mode, +houses, +trees, +decor, +ms, +lod]);
  console.log("BENCH " + JSON.stringify(r));
  if (shot) await page.screenshot({ path: shot.replace(/\.png$/, `-${mode}.png`) });
}
console.log("errors " + JSON.stringify(errors));
await browser.close();
