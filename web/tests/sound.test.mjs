// The sounds of the 3D view (web/builder/sound.js) with a fake AudioContext: every event of the
// view has a known cue, every cue schedules notes and stays short, drag ticks are rate limited,
// mute and volume are kept (localStorage), muted = no AudioContext, no clipping on the master.
//   node --test web/tests/sound.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { ACTION_CUES, CUES, DEFAULT_VOLUME, GAP_MS, KEYS, SHORT, STYLE_CHORDS, Sfx, TICK_MS, cueOf } from "../builder/sound.js";

// -- a fake Web Audio: records the nodes, their connections and when sources start and stop ------
class Param {
  constructor(v = 0) { this.value = v; this.events = []; }
  setValueAtTime(v, t) { this.events.push(["set", v, t]); this.value = v; }
  linearRampToValueAtTime(v, t) { this.events.push(["lin", v, t]); }
  exponentialRampToValueAtTime(v, t) { assert.ok(v > 0, "exponential ramp to > 0"); this.events.push(["exp", v, t]); }
  setTargetAtTime(v, t) { this.events.push(["target", v, t]); this.value = v; }
}
class Node {
  constructor(ctx, kind) { this.ctx = ctx; this.kind = kind; this.out = []; ctx.nodes.push(this); }
  connect(n) { this.out.push(n); return n; }
}
class Source extends Node {
  start(t) { this.started = t; this.ctx.starts.push(this); }
  stop(t) { this.stopped = t; }
}
class FakeAudioContext {
  static made = 0;
  constructor() { FakeAudioContext.made++; this.nodes = []; this.starts = []; this.currentTime = 10; this.sampleRate = 8000; this.state = "running"; this.destination = new Node(this, "destination"); }
  createGain() { const n = new Node(this, "gain"); n.gain = new Param(1); return n; }
  createOscillator() { const n = new Source(this, "osc"); n.frequency = new Param(440); n.detune = new Param(0); return n; }
  createBiquadFilter() { const n = new Node(this, "filter"); n.frequency = new Param(350); n.Q = new Param(1); return n; }
  createBufferSource() { return new Source(this, "noise"); }
  createDynamicsCompressor() { const n = new Node(this, "compressor"); for (const k of ["threshold", "knee", "ratio", "attack", "release"]) n[k] = new Param(); return n; }
  createBuffer(ch, n) { const d = new Float32Array(n); return { getChannelData: () => d, length: n }; }
  suspend() { this.state = "suspended"; return Promise.resolve(); }
  resume() { this.state = "running"; return Promise.resolve(); }
}
class Store { constructor(o = {}) { this.o = { ...o }; } getItem(k) { return k in this.o ? this.o[k] : null; } setItem(k, v) { this.o[k] = String(v); } }

function player(opts = {}) {
  let t = 1000;
  const s = new Sfx({ AudioContext: FakeAudioContext, storage: opts.storage || new Store(), now: () => t });
  s.arm();
  s.clock = (ms) => (t += ms);
  return s;
}
// what one cue schedules: its sources, from start to the last stop (seconds)
function play(name, opts) {
  const s = player();
  s.play("select");  // (makes the context)
  const ctx = s.ctx, n0 = ctx.starts.length;
  s.clock(1000);
  assert.equal(s.play(name, opts), true, name);
  const mine = ctx.starts.slice(n0);
  const t0 = Math.min(...mine.map((x) => x.started)), t1 = Math.max(...mine.map((x) => x.stopped));
  return { sources: mine.length, length: t1 - t0, ctx, s };
}

test("every cue schedules notes, short (< 250 ms) but the style chords", () => {
  for (const name of Object.keys(CUES)) {
    if (name === "style") continue;
    const r = play(name, name === "tick" ? { key: "3.4 m" } : {});
    assert.ok(r.sources >= 1, name);
    assert.ok(r.length <= SHORT + 1e-9, `${name}: ${r.length.toFixed(3)} s`);
  }
});

test("a chord per style, each different, under a second", () => {
  const seen = new Set();
  for (const style of ["cottage", "medieval", "modern", "fantasy", "scandinavian"]) {
    assert.ok(STYLE_CHORDS[style], style);
    const r = play("style", { style });
    assert.ok(r.sources >= 4 && r.length < 1, `${style} ${r.sources} ${r.length}`);
    const freqs = r.ctx.starts.filter((x) => x.kind === "osc").map((x) => Math.round(x.frequency.value)).join(",");
    assert.ok(!seen.has(freqs), style + " has its own notes");
    seen.add(freqs);
  }
  assert.ok(play("style", { style: "no such style" }).sources >= 4);  // -> cottage
});

test("every command of the view and of the command box has a cue", () => {
  // the actions app.js and model.js send (add_/remove_ + window/door)
  const src = ["app.js", "model.js"].map((f) => readFileSync(new URL("../builder/" + f, import.meta.url), "utf8")).join("\n");
  const actions = new Set([...src.matchAll(/action: "([a-z_]+)"/g)].map((m) => m[1]));
  for (const a of [...actions]) if (a === "add_" || a === "remove_") { actions.delete(a); for (const k of ["window", "door"]) actions.add(a + k); }
  assert.ok(actions.size >= 25, [...actions].join(" "));
  for (const a of actions) {
    assert.ok(ACTION_CUES[a], "no cue for " + a);
    assert.ok(CUES[ACTION_CUES[a]], a);
  }
  // the cue table: the events of the issue
  const cue = (c) => cueOf(c)[0];
  assert.equal(cue([{ action: "create_room", name: "x", x: 0, y: 0, width: 3, depth: 3 }]), "commit");
  assert.equal(cue([{ action: "modify_wall", wall: "w1", offset: 0.5 }]), "commit");
  assert.equal(cue([{ action: "add_window", wall: "w1", position: 0.5 }]), "window");
  assert.equal(cue([{ action: "add_door", wall: "w1", position: 0.5 }]), "door");
  assert.equal(cue([{ action: "remove_window", wall: "w1", position: 0.5 }, { action: "add_window", wall: "w1", position: 0.7 }]), "window");  // slid
  assert.equal(cue([{ action: "delete_room", name: "x" }]), "delete");
  assert.equal(cue([{ action: "remove_furniture", item: "f1" }]), "delete");
  assert.equal(cue([{ action: "remove_furniture", item: "f1" }, { action: "add_furniture", type: "bed" }]), "furniture");  // another room
  assert.equal(cue([{ action: "add_furniture", type: "bed", room: "a" }]), "furniture");
  assert.equal(cue([{ action: "move_furniture", item: "f1", rotation: 90 }]), "rotate");
  assert.equal(cue([{ action: "move_furniture", item: "f1", x: 1, y: 1, rotation: 90 }]), "furniture");
  assert.equal(cue([{ action: "add_stair", type: "straight" }]), "stair");
  assert.equal(cue([{ action: "move_stair", item: "s1", rotation: 90 }]), "rotate");
  assert.deepEqual(cueOf([{ action: "modify_house", style: "medieval" }]), ["style", { style: "medieval" }]);
  assert.equal(cue([{ action: "modify_house", floors: 2 }]), "floor");
  assert.equal(cue([{ action: "modify_roof", type: "hip" }]), "roof");
  assert.equal(cue([{ action: "modify_roof", pitch: 40 }]), "commit");
  assert.equal(cue([{ action: "add_tree", x: 1, y: 1 }]), "tree");
  assert.equal(cue([{ action: "add_building", side: "east" }]), "building_add");
  assert.equal(cue([{ action: "add_building", copy: "b1", side: "east" }]), "building_copy");
  assert.equal(cue([{ action: "move_building", building: "b2", dx: 5, dy: 0 }]), "building_move");
  assert.equal(cue([{ action: "set_active_building", building: "b2" }]), "building_select");
  assert.equal(cue([{ action: "rotate_building", by: 90 }]), "rotate");
  assert.equal(cue([{ action: "remove_building" }]), "delete");
  assert.equal(cue({ undo: 1 }), "undo");
  assert.equal(cue({ redo: 1 }), "redo");
  assert.equal(cue({ commands: [{ action: "add_door" }] }), "door");
  assert.equal(cue([{ action: "remove_something_new" }]), "delete");
  assert.equal(cue([{ action: "something_new" }]), "commit");
  assert.equal(cue([]), null);
  assert.equal(cue(null), null);
  for (const [c] of [cueOf([{ action: "x" }])]) assert.ok(CUES[c]);
  assert.throws(() => player().play("no such cue"));
  assert.equal(player().play(null), false);
});

test("drag ticks: one per label change, at most one per TICK_MS; a snap when a line is caught", () => {
  const s = player();
  globalThis.__sfx = [];
  s.play("draw");
  const played = [];
  const tick = (key, snapped = false) => { const ok = s.play("tick", { key, snapped }); played.push(ok ? globalThis.__sfx.at(-1).cue : "-"); };
  tick("1 × 1 m"); s.clock(5);
  tick("1 × 1 m"); s.clock(5);           // same label: nothing
  tick("1.05 × 1 m"); s.clock(5);        // too soon after the last tick
  s.clock(TICK_MS);
  tick("1.1 × 1 m"); s.clock(TICK_MS);
  tick("1.15 × 1 m", true); s.clock(5);  // caught a line: snap, even right away
  tick("1.2 × 1 m", true); s.clock(5);   // still on it, too soon: nothing
  s.clock(TICK_MS);
  tick("1.25 × 1 m", true);              // still snapped: a plain tick
  assert.deepEqual(played, ["tick", "-", "-", "tick", "snap", "-", "tick"]);
  // a burst of 100 label changes in 1 s: <= 1000 / TICK_MS + 1 ticks
  let n = 0;
  for (let i = 0; i < 100; i++) { if (s.play("tick", { key: "k" + i })) n++; s.clock(10); }
  assert.ok(n <= Math.ceil(1000 / TICK_MS) + 1 && n >= 10, String(n));
  // the pitch follows the length
  const f = (key) => { s.clock(1000); s.play("tick", { key }); return s.ctx.starts.filter((x) => x.kind === "osc").at(-1).frequency.value; };
  assert.ok(f("8 m") > f("1 m"));
  // the same cue twice at once (a batch): once
  s.clock(1000);
  assert.equal(s.play("commit"), true);
  s.clock(GAP_MS / 2);
  assert.equal(s.play("commit"), false);
  delete globalThis.__sfx;
});

test("mute and volume: kept in storage; muted = no AudioContext, no notes; the log says muted", () => {
  const storage = new Store();
  const s = player({ storage });
  assert.equal(s.muted, false);
  assert.equal(s.volume, DEFAULT_VOLUME);
  const changes = [];
  s.on((x) => changes.push([x.muted, x.volume]));
  const made = FakeAudioContext.made;
  globalThis.__sfx = [];
  assert.equal(s.toggle(), true);
  assert.equal(storage.getItem(KEYS.muted), "1");
  assert.equal(s.play("commit"), false);
  assert.equal(FakeAudioContext.made, made, "muted before any cue: no AudioContext");
  assert.deepEqual(globalThis.__sfx, [{ cue: "commit", muted: true }]);
  s.setVolume(0.7); s.setVolume(3); s.setVolume(-1); s.setVolume(0.25);
  assert.equal(storage.getItem(KEYS.volume), "0.25");
  assert.deepEqual(changes.at(-1), [true, 0.25]);
  // a new page: the same settings
  const again = player({ storage });
  assert.equal(again.muted, true);
  assert.equal(again.volume, 0.25);
  again.setMuted(false);
  assert.equal(again.play("commit"), true);
  assert.equal(globalThis.__sfx.at(-1).muted, false);
  // muting while playing: the master goes to 0
  again.toggle();
  assert.equal(again.master.gain.value, 0);
  again.toggle();
  assert.ok(Math.abs(again.master.gain.value - 0.25 * 0.6) < 1e-9);
  // bad storage values: the defaults
  const bad = player({ storage: new Store({ [KEYS.volume]: "loud", [KEYS.muted]: "yes" }) });
  assert.equal(bad.volume, DEFAULT_VOLUME);
  assert.equal(bad.muted, false);
  // a storage that throws (private mode): still plays
  const broken = { getItem() { throw new Error("no"); }, setItem() { throw new Error("no"); } };
  const p = player({ storage: broken });
  p.setVolume(0.5);
  assert.equal(p.play("commit"), true);
  delete globalThis.__sfx;
});

test("no AudioContext before a gesture; hidden tab suspends; the master goes through a compressor", () => {
  const made = FakeAudioContext.made;
  let t = 0;
  const s = new Sfx({ AudioContext: FakeAudioContext, storage: new Store(), now: () => (t += 1000) });
  assert.equal(s.play("commit"), false);
  assert.equal(FakeAudioContext.made, made);
  // the page: a gesture arms it, hiding the tab suspends it, showing it resumes
  const on = {}, doc = { hidden: false, addEventListener: (e, f) => (on[e] = f) }, win = { addEventListener: (e, f) => (on[e] = f) };
  s.attach(win, doc);
  on.pointerdown();
  assert.equal(s.play("commit"), true);
  assert.equal(FakeAudioContext.made, made + 1);
  doc.hidden = true; on.visibilitychange();
  assert.equal(s.ctx.state, "suspended");
  doc.hidden = false; on.visibilitychange();
  assert.equal(s.ctx.state, "running");
  // master -> compressor -> speakers; every voice ends on the master
  const comp = s.ctx.nodes.find((n) => n.kind === "compressor");
  assert.deepEqual(s.master.out, [comp]);
  assert.deepEqual(comp.out, [s.ctx.destination]);
  assert.ok(s.gainOf() <= 0.6 && player().gainOf() < 0.3);
  const reach = (n, seen = new Set()) => n === s.master || (!seen.has(n) && (seen.add(n), n.out.some((m) => reach(m, seen))));
  for (const src of s.ctx.starts) assert.ok(reach(src), src.kind + " reaches the master");
  // the loudest cue: its peak voice gains sum under 1 before the master
  for (const name of Object.keys(CUES)) {
    const r = play(name, name === "style" ? { style: "fantasy" } : {});
    const peaks = r.ctx.nodes.filter((n) => n.kind === "gain" && n !== r.s.master).map((g) => Math.max(0, ...g.gain.events.filter((e) => e[0] === "lin").map((e) => e[1])));
    assert.ok(peaks.reduce((a, b) => a + b, 0) < 1, name);
    assert.ok(Math.max(...peaks) <= 0.25, name);
  }
});
