import assert from "node:assert/strict";
import test from "node:test";
import { togglePin } from "./apps/apps.js";
import { PRESETS, control, remaining } from "./apps/focus.js";
import { backTarget, routeFromHash } from "./lib/route.js";
import { SKINS, handAngles, swipeTo } from "./lib/skins.js";
import { dayKey, offsetMinutes, relLabel, zoneParts } from "./lib/time.js";

test("zone offsets, including half-hour and DST", () => {
  const winter = new Date("2026-01-15T12:00:00Z");
  const summer = new Date("2026-07-15T12:00:00Z");
  assert.equal(offsetMinutes("Asia/Kolkata", winter), 330);
  assert.equal(offsetMinutes("Asia/Dubai", winter), 240);
  assert.equal(offsetMinutes("America/New_York", winter), -300);
  assert.equal(offsetMinutes("America/New_York", summer), -240);
  assert.equal(offsetMinutes("Europe/London", summer), 60);
});

test("labels relative to IST match the macOS widget", () => {
  const d = new Date("2026-11-10T10:00:00Z");
  const rel = (tz) => relLabel(offsetMinutes(tz, d) - offsetMinutes("Asia/Kolkata", d));
  assert.equal(rel("Asia/Kolkata"), "+0HRS");
  assert.equal(rel("America/New_York"), "−10:30");
  assert.equal(rel("Europe/London"), "−5:30");
  assert.equal(rel("Asia/Dubai"), "−1:30");
});

test("day comparison survives month boundaries", () => {
  const d = new Date("2026-11-30T19:30:00Z"); // 1 Dec in IST, still 30 Nov in New York
  assert.ok(dayKey(zoneParts("America/New_York", d)) < dayKey(zoneParts("Asia/Kolkata", d)));
});

test("routing: new apps resolve, removed ones fall back home, back never leaves home", () => {
  for (const r of ["zoro", "world", "focus", "music", "launcher"]) assert.equal(routeFromHash(`#/${r}`), r);
  for (const r of ["hermes", "calendar", "mac", "dash", "constructor", ""]) assert.equal(routeFromHash(`#/${r}`), "home");
  assert.equal(backTarget("clock"), "home");
  assert.equal(backTarget("home"), null);
});

test("clock skins: swipe wraps both ways and ignores small drags", () => {
  const n = SKINS.length;
  assert.equal(swipeTo(0, -120), 1);
  assert.equal(swipeTo(0, 120), n - 1);
  assert.equal(swipeTo(n - 1, -120), 0);
  assert.equal(swipeTo(2, 20), 2);
});

test("hand angles", () => {
  assert.deepEqual(handAngles({ hour: 15, minute: 0, second: 0 }), { h: 90, m: 0, s: 0 });
  assert.deepEqual(handAngles({ hour: 0, minute: 30, second: 30 }), { h: 15.25, m: 183, s: 180 });
});

test("focus timer counts down while running and freezes while paused", () => {
  assert.equal(PRESETS[0].min, 25);
  assert.equal(remaining({ endsAt: null, left: 90_000 }, 1_000), 90_000);
  assert.equal(remaining({ endsAt: 61_000, left: 0 }, 1_000), 60_000);
  assert.equal(remaining({ endsAt: 500, left: 0 }, 1_000), 0);
});

test("dock pins: toggle, newest first, max 3", () => {
  let pins = [];
  for (const p of ["a", "b", "c", "d"]) pins = togglePin(pins, { pkg: p });
  assert.deepEqual(pins.map((p) => p.pkg), ["d", "c", "b"]);
  assert.deepEqual(togglePin(pins, { pkg: "c" }).map((p) => p.pkg), ["d", "b"]);
});

test("voice activity: waits, ends after silence, cancels when nobody speaks, caps length", async () => {
  const { vadStep, isLoud, VAD } = await import("./lib/voice.js");
  assert.equal(vadStep({ elapsed: 1000, heardSpeechAt: null, lastLoudAt: 0 }), "wait");
  assert.equal(vadStep({ elapsed: VAD.noSpeechTimeout, heardSpeechAt: null, lastLoudAt: 0 }), "cancel");
  assert.equal(vadStep({ elapsed: VAD.noSpeechTimeout, heardSpeechAt: null, lastLoudAt: 0, maxLevel: 0.1 }), "stop");
  assert.equal(vadStep({ elapsed: 3000, heardSpeechAt: 800, lastLoudAt: 2500 }), "wait");
  assert.equal(vadStep({ elapsed: 3700, heardSpeechAt: 800, lastLoudAt: 2500 }), "stop");
  assert.equal(vadStep({ elapsed: VAD.maxLength, heardSpeechAt: 800, lastLoudAt: VAD.maxLength - 10 }), "stop");
  assert.ok(isLoud(0.1, 0.01) && !isLoud(0.01, 0.001) && !isLoud(0.045, 0.02));
});

test("barge-in: only sustained speech above Zoro's echo interrupts", async () => {
  const { bargeStep, BARGE, vadStep, FOLLOW_UP_MS } = await import("./lib/voice.js");
  const echoFloor = 0.05;
  let s = bargeStep({ rms: 0.08, echoFloor, loudSince: null, now: 1000 }); // echo-level: ignored
  assert.deepEqual(s, { loudSince: null, barge: false });
  s = bargeStep({ rms: 0.2, echoFloor, loudSince: null, now: 1000 });
  assert.equal(s.barge, false);
  s = bargeStep({ rms: 0.2, echoFloor, loudSince: s.loudSince, now: 1000 + BARGE.holdMs - 1 });
  assert.equal(s.barge, false);
  s = bargeStep({ rms: 0.2, echoFloor, loudSince: s.loudSince, now: 1000 + BARGE.holdMs });
  assert.equal(s.barge, true);
  // a dip resets the hold: a cough or clap doesn't stop Zoro
  assert.equal(bargeStep({ rms: 0.01, echoFloor, loudSince: 1000, now: 1100 }).loudSince, null);
  // follow-up window waits longer for you to start talking
  assert.equal(vadStep({ elapsed: 6500, heardSpeechAt: null, lastLoudAt: 0, noSpeechTimeout: FOLLOW_UP_MS }), "wait");
});

test("barge-in survives the quiet gaps between syllables (real speech from the phone's mic)", async () => {
  const { bargeStep, smooth } = await import("./lib/voice.js");
  // mic levels measured on the Moto while the Mac said "Stop, stop…" over Zoro (50 ms apart)
  const speech = [0.009, 0.051, 0.001, 0.009, 0.082, 0.004, 0.001, 0.052, 0.09, 0.0];
  let level = 0, loudSince = null, barged = false;
  speech.forEach((rms, i) => {
    level = smooth(level, rms);
    const s = bargeStep({ rms: level, echoFloor: 0.003, loudSince, now: i * 50 });
    loudSince = s.loudSince; barged ||= s.barge;
  });
  assert.ok(barged);
  // Zoro's own echo (cancelled to ~0 on this phone) never interrupts it
  level = 0; loudSince = null; barged = false;
  [0.002, 0.001, 0.003, 0.0, 0.002, 0.001, 0.003, 0.002].forEach((rms, i) => {
    level = smooth(level, rms);
    const s = bargeStep({ rms: level, echoFloor: 0.003, loudSince, now: i * 50 });
    loudSince = s.loudSince; barged ||= s.barge;
  });
  assert.ok(!barged);
});

test("follow-up windows never send room noise without clear speech", async () => {
  const { vadStep, FOLLOW_UP_MS, VAD } = await import("./lib/voice.js");
  const noisy = { elapsed: FOLLOW_UP_MS, heardSpeechAt: null, lastLoudAt: 0, maxLevel: 0.08, noSpeechTimeout: FOLLOW_UP_MS };
  assert.equal(vadStep({ ...noisy, strict: true }), "cancel");
  assert.equal(vadStep(noisy), "stop"); // a turn you started yourself still sends it
  assert.equal(vadStep({ elapsed: VAD.maxLength, heardSpeechAt: null, lastLoudAt: 0, maxLevel: 0.08, strict: true }), "cancel");
});

test("focus can be driven by voice and Zoro: start with minutes, pause, stop", () => {
  control("start", 50);
  const left = remaining();
  assert.ok(left > 49 * 60_000 && left <= 50 * 60_000);
  control("pause");
  const paused = remaining();
  assert.equal(remaining(undefined, Date.now() + 60_000), paused);
  control("stop");
  assert.equal(remaining(), 50 * 60_000);
  control("start", 40); // not a preset length: still runs for 40
  assert.ok(remaining() > 39 * 60_000);
  control("stop");
});

test("deck commands: open validates the app, focus start also opens Focus", async () => {
  const { runCommand } = await import("./store.js");
  const went = [];
  runCommand({ action: "open", app: "music" }, (a) => went.push(a));
  runCommand({ action: "open", app: "../evil" }, (a) => went.push(a));
  runCommand({ action: "focus", op: "start", minutes: 5 }, (a) => went.push(a));
  runCommand({ action: "focus", op: "stop" }, (a) => went.push(a));
  assert.deepEqual(went, ["music", "focus"]);
});

test("voice stream: NDJSON lines split across network chunks still parse", async () => {
  const { ndjson, queue } = await import("./lib/voice.js");
  const enc = new TextEncoder();
  const body = new ReadableStream({ start(c) {
    for (const part of ['{"type":"heard","te', 'xt":"hi"}\n{"type":"say",', '"text":"Yo."}\n', '{"type":"done"}']) c.enqueue(enc.encode(part));
    c.close();
  } });
  const got = [];
  for await (const ev of ndjson(body)) got.push(ev.type);
  assert.deepEqual(got, ["heard", "say", "done"]);
  const q = queue();
  setTimeout(() => { q.push(1); q.push(2); q.close(); }, 5);
  assert.equal(await q.next(), 1);
  assert.equal(await q.next(), 2);
  assert.equal(await q.next(), undefined);
});

test("barge-in while Zoro is still thinking: a click doesn't cancel your question, talking does", async () => {
  const { bargeWatch } = await import("./lib/voice.js");
  const run = (levels) => { const w = bargeWatch(0.002); return levels.findIndex((rms, i) => w.step(rms, i * 50)); };
  // measured on the Moto ~1.5 s into "thinking": a 150 ms bump
  assert.equal(run([0.0007, 0.0039, 0.0509, 0.0539, 0.0138, 0.0056, 0.0036, 0.0003, 0, 0, 0, 0, 0, 0, 0, 0]), -1);
  assert.equal(run([0, 0.03, 0.05, 0.04, 0.02, 0.035, 0.05, 0.03, 0.01, 0.04, 0.03, 0.02]), 9); // "Stop, wait"
});

// Mic levels (50 ms apart) recorded on the Moto through its echo canceller while Zoro read a long answer
// (playback starts at index 10). The Mac said "Stop. Wait, what about Dubai?" then "Hey, stop talking." over it.
const ECHO_ONLY = [0, 0, 0, 0, 0.0, 0.0, 0, 0, 0, 0, 0, 0.001, 0.005, 0.009, 0.009, 0.009, 0.003, 0.001, 0.0, 0, 0, 0, 0, 0, 0, 0.0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0.001, 0.01, 0.004, 0.002, 0.004, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0.003, 0.012, 0.003, 0.001, 0.004, 0.003, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0];
const DOUBLE_TALK = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0.0, 0.0, 0, 0, 0, 0, 0, 0.003, 0.003, 0.003, 0.002, 0.003, 0.003, 0.003, 0.003, 0.003, 0.004, 0.022, 0.038, 0.013, 0.014, 0.005, 0.009, 0.007, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0.01, 0.019, 0, 0, 0, 0.005, 0.013, 0.007, 0.009, 0.0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0.003, 0.006, 0.0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0.007, 0.006, 0.006, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0];
const DOUBLE_TALK_NO_NS = [0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0.025, 0, 0, 0, 0, 0, 0, 0, 0, 0.002, 0.003, 0.003, 0.001, 0.004, 0.002, 0.006, 0.013, 0.02, 0.014, 0.006, 0.002, 0.003, 0.004, 0.003, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0.002, 0, 0, 0, 0, 0, 0, 0, 0.0, 0.004, 0.0, 0, 0.003, 0.004, 0.003, 0.004, 0.001, 0, 0, 0, 0, 0, 0.003, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0.002, 0.002, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0.004, 0.0, 0, 0, 0, 0, 0, 0.004, 0.001, 0, 0, 0, 0.008, 0.008, 0.001, 0, 0, 0, 0, 0, 0, 0.003, 0.001, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0.0, 0.003, 0.0, 0, 0, 0, 0, 0, 0.006, 0.004, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0];

async function replay(levels, from = 0) {
  const { bargeWatch } = await import("./lib/voice.js");
  const w = bargeWatch(0.002);
  for (let i = from; i < levels.length; i++) {
    if (i === 10 || (from > 10 && i === from)) w.playing(i * 50 - (from > 10 ? 1000 : 0));
    if (w.step(levels[i], i * 50)) return i;
  }
  return null;
}

test("barge-in on real phone traces: Zoro's own echo never interrupts, your voice does", async () => {
  assert.equal(await replay(ECHO_ONLY), null);
  const at = await replay(DOUBLE_TALK);
  assert.ok(at >= 33 && at <= 37, `interrupted at ${at}`); // within ~150 ms of "Stop"
  assert.ok((await replay(DOUBLE_TALK, 80)) >= 91); // the quieter second phrase alone also counts
  const noNs = await replay(DOUBLE_TALK_NO_NS);
  assert.ok(noNs >= 26 && noNs <= 31, `interrupted at ${noNs}`); // the 0.025 spike at playback start is ignored
});

test("Spotify controls update the screen before Spotify answers", async () => {
  const { optimistic } = await import("./store.js");
  const np = { is_playing: true, progress_ms: 1000, duration_ms: 200_000, device: { volume: 40 }, shuffle: false };
  assert.equal(optimistic(np, "toggle"), "pause"); // explicit action, no server-side lookup
  assert.equal(np.is_playing, false);
  assert.equal(optimistic(np, "toggle"), "play");
  assert.equal(np.is_playing, true);
  optimistic(np, "next");
  assert.equal(np.progress_ms, 0);
  optimistic(np, "volume", { value: 70 });
  assert.equal(np.device.volume, 70);
  optimistic(np, "shuffle", { value: true });
  assert.equal(np.shuffle, true);
  assert.equal(optimistic(null, "toggle"), "toggle"); // nothing known: let the server decide
});

test("desk notifications: quiet at night, replays only when recent and not dismissed", async () => {
  const { isQuiet, shouldShow } = await import("./store.js");
  assert.ok(isQuiet(23) && isQuiet(2) && isQuiet(7));
  assert.ok(!isQuiet(8) && !isQuiet(14) && !isQuiet(22));
  const now = 1_000_000;
  assert.ok(shouldShow({ id: "a", at: now - 3600 }, [], now)); // live: always
  assert.ok(shouldShow({ id: "a", at: now - 60, replay: true }, [], now));
  assert.ok(!shouldShow({ id: "a", at: now - 3600, replay: true }, [], now)); // stale replay
  assert.ok(!shouldShow({ id: "a", at: now - 60, replay: true }, ["a"], now)); // you dismissed it
});
