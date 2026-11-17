import assert from "node:assert/strict";
import test from "node:test";
import { readFileSync } from "node:fs";
const CSS = readFileSync(new URL("./style.css", import.meta.url), "utf8");
import { FACES, FACE_VARS, FAMILIES, contrast, faceFromPixels, luminance, resolveFace, scheduledFace, tokens } from "./lib/faces.js";
import { togglePin } from "./apps/apps.js";
import { eyesState, openness } from "./apps/zoro.js";
import { PRESETS, control, remaining } from "./apps/focus.js";
import { backTarget, routeFromHash } from "./lib/route.js";
import { SKINS, handAngles, monthCells, swipeTo } from "./lib/skins.js";
import { dayKey, offsetMinutes, partOfDay, relLabel, zoneParts } from "./lib/time.js";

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
  assert.equal(rel("Asia/Kolkata"), "Local time");
  assert.equal(rel("America/New_York"), "10½ hrs behind");
  assert.equal(rel("Europe/London"), "5½ hrs behind");
  assert.equal(rel("Asia/Dubai"), "1½ hrs behind");
  assert.equal(rel("Asia/Kathmandu"), "15 min ahead");
  assert.equal(rel("Asia/Tokyo"), "3½ hrs ahead");
  assert.equal(relLabel(60), "1 hr ahead");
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

test("calendar face: Monday-first grid with padding before the 1st", () => {
  const nov = monthCells(2026, 11); // 1 Nov 2026 is a Sunday
  assert.equal(nov.filter((c) => c === 0).length, 6);
  assert.equal(nov.at(-1), 30);
  assert.equal(monthCells(2027, 2).at(-1), 28);
  assert.equal(monthCells(2028, 2).at(-1), 29);
  assert.equal(monthCells(2026, 6)[0], 1); // 1 Jun 2026 is a Monday: no padding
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
  assert.equal(vadStep({ elapsed: 2500 + 650, heardSpeechAt: 800, lastLoudAt: 2500 }), "stop"); // you stopped talking
  assert.equal(vadStep({ elapsed: 2500 + 450, heardSpeechAt: 800, lastLoudAt: 2500 }), "wait"); // a pause mid-sentence
  assert.equal(vadStep({ elapsed: VAD.maxLength, heardSpeechAt: 800, lastLoudAt: VAD.maxLength - 10 }), "stop");
  assert.ok(isLoud(0.1, 0.01) && !isLoud(0.003, 0.001) && !isLoud(0.045, 0.02));
});

test("quiet speech across the desk counts, and so does a word said the moment the mic opens", async () => {
  const { levelTracker } = await import("./lib/voice.js");
  // a turn you started, in a quiet room (floor 0.001 from the last turn): speech at 0.006 is speech
  const wake = levelTracker({ seed: 0.001 });
  assert.equal(wake.step(0.006, 50).speech, true); // the first frame, no deaf calibration window
  // no previous turn: the first frame is the floor, the next loud one counts
  const fresh = levelTracker();
  assert.equal(fresh.step(0.001, 0).speech, false);
  assert.equal(fresh.step(0.01, 50).speech, true);
  // the floor follows the room: a fan at 0.01 counts as sound at first, but not after 2 s
  const fan = levelTracker({ seed: 0.0005 });
  assert.equal(fan.step(0.01, 0).loud, true);
  let t = 50, last;
  for (; t <= 2500; t += 50) last = fan.step(0.01 + (t % 100 ? 0.0002 : 0), t);
  assert.equal(last.loud, false);
  assert.ok(fan.step(0.05, t).speech); // and your voice over it still does
});

test("follow-ups still learn the room first and ignore a single click", async () => {
  const { levelTracker, VAD } = await import("./lib/voice.js");
  const f = levelTracker({ strict: true });
  for (let t = 0; t < 300; t += 50) assert.equal(f.step(0.004, t).speech, false); // music: learned as the room
  assert.equal(f.step(0.05, 300).speech, false); // a click
  assert.equal(f.step(0.002, 350).loud, false);
  let s;
  for (let i = 0; i < VAD.strictFrames; i++) s = f.step(0.05, 400 + i * 50);
  assert.equal(s.speech, true); // sustained voice opens it
});

test("a follow-up learns the room from live audio, not the mic's start-up zeros", async () => {
  // Measured on the Moto: the follow-up mic gives exact zeros for ~400 ms, then the room at ~0.012-0.037.
  // The floor came out 0, every frame counted as speech, and each follow-up recorded the full 15 s.
  const { levelTracker } = await import("./lib/voice.js");
  const f = levelTracker({ strict: true });
  const room = [0.0253, 0.0266, 0.0252, 0.0385, 0.0346, 0.0339, 0.0368, 0.0309, 0.0192, 0.0121, 0.0137, 0.0246, 0.0175, 0.0292, 0.0084];
  let t = 0;
  for (let i = 0; i < 8; i++, t += 50) f.step(0, t);
  for (const r of room) { assert.equal(f.step(r, t).speech, false); t += 50; }
  assert.ok(f.floor > 0.02);
  let s;
  for (let i = 0; i < 3; i++, t += 50) s = f.step(0.12, t);
  assert.equal(s.speech, true); // and you talking still opens it
});

test("calibration overrides only change known settings of the right type", async () => {
  const { tuned, VAD } = await import("./lib/voice.js");
  assert.deepEqual(tuned(VAD, undefined), VAD);
  assert.deepEqual(tuned(VAD, { endSilence: 550 }), { ...VAD, endSilence: 550 });
  assert.deepEqual(tuned(VAD, { endSilence: "fast", bogus: 1 }), VAD);
  assert.deepEqual(tuned(VAD, "nonsense"), VAD);
});

test("each turn logs how long every stage took", async () => {
  const { turnSummary } = await import("./lib/voice.js");
  const m = { start: 0, mic: 380, speech: 900, eos: 2600, sent: 2610, heard: 3500, say1: 3900, tts1: 4400, play1: 4500, end: 7000 };
  assert.equal(turnSummary(m), "mic=380 speech=520 eos=1700 stt=890 say=400 tts=500 play=100 answer=1900 total=7000");
  assert.equal(turnSummary({ start: 0, mic: 400, eos: 6400, end: 6500 }),
    "mic=400 speech=- eos=- stt=- say=- tts=- play=- answer=- total=6500"); // nobody spoke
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
  assert.ok(isQuiet(3) && isQuiet(5) && isQuiet(8));
  assert.ok(!isQuiet(9) && !isQuiet(14) && !isQuiet(23) && !isQuiet(2));
  const now = 1_000_000;
  assert.ok(shouldShow({ id: "a", at: now - 3600 }, [], now)); // live: always
  assert.ok(shouldShow({ id: "a", at: now - 60, replay: true }, [], now));
  assert.ok(!shouldShow({ id: "a", at: now - 3600, replay: true }, [], now)); // stale replay
  assert.ok(!shouldShow({ id: "a", at: now - 60, replay: true }, ["a"], now)); // you dismissed it
});

test("Spotify polls every 2 s, slowly only with no account linked", async () => {
  const { spotifyDelay } = await import("./store.js");
  assert.equal(spotifyDelay({ connected: true, now: { is_playing: true } }), 2_000);
  assert.equal(spotifyDelay({ connected: true, now: null }), 2_000);
  assert.equal(spotifyDelay({ connected: true, now: null }, 0, true), 30_000); // the server pushes changes: safety net only
  assert.equal(spotifyDelay({ connected: true, now: null }, 2, true), 4_000);  // no answer: back off as before
  assert.equal(spotifyDelay({ connected: false }), 60_000);
  assert.equal(spotifyDelay(null), 2_000); // first answer not in yet
});

test("Spotify polling waits out rate limits and backs off when offline", async () => {
  const { spotifyDelay } = await import("./store.js");
  assert.equal(spotifyDelay({ connected: true, kind: "rate_limited", retry_after: 30 }), 30_000);
  assert.equal(spotifyDelay({ connected: true, kind: "rate_limited", retry_after: 9999 }), 300_000); // capped at 5 min
  assert.equal(spotifyDelay({ connected: true, kind: "rate_limited" }), 30_000); // no Retry-After: a sane default
  assert.deepEqual([1, 2, 3, 6].map((f) => spotifyDelay({ connected: true }, f)), [2_000, 4_000, 8_000, 30_000]);
  assert.equal(spotifyDelay({ connected: true }, 0), 2_000); // an answer resets it
});

test("Music and Home say what's actually wrong instead of \"Nothing playing\"", async () => {
  const { spotifyView } = await import("./store.js");
  const now = 1_000_000;
  const v = (s, okAt = now, fails = 0) => spotifyView(s, okAt, fails, now);
  assert.equal(v({ connected: false }).state, "connect");
  assert.deepEqual(v({ connected: true, kind: "expired", error: "Spotify login expired" }),
    { state: "reconnect", message: "Spotify login expired", action: "reconnect" });
  assert.equal(v({ connected: true, kind: "scope" }).action, "reconnect");
  assert.equal(v({ connected: true, kind: "no_device", now: null }).state, "no_device");
  assert.equal(v({ connected: true, kind: "forbidden", error: "needs Premium" }).message, "needs Premium");
  assert.equal(v({ connected: true, now: { title: "Song" } }).state, "playing");
  assert.equal(v({ connected: true, now: null }).state, "idle");
  // Waiting out a long rate limit isn't "offline": no poll failed, the deck just didn't ask.
  assert.equal(v({ connected: true, kind: "rate_limited" }, now - 60_000, 0).state, "busy");
  // A poll that failed, and no answer for over 10 s: offline, with when it last heard back.
  const off = v({ connected: true, now: { title: "Song" } }, now - 11_000, 1);
  assert.equal(off.state, "offline");
  assert.match(off.message, /^No connection since \d\d:\d\d\.$/);
  assert.equal(v({ connected: true, now: { title: "Song" } }, now - 5_000, 1).state, "playing"); // one blip isn't offline
});

test("new controls update the screen before Spotify answers", async () => {
  const { optimistic } = await import("./store.js");
  const np = { is_playing: true, progress_ms: 1000, duration_ms: 200_000, device: { name: "Mac", volume: 40 } };
  optimistic(np, "seek", { value: 90_000 });
  assert.equal(np.progress_ms, 90_000);
  optimistic(np, "seek", { value: 999_999 });
  assert.equal(np.progress_ms, 200_000); // clamped to the song
  optimistic(np, "repeat", { value: "track" });
  assert.equal(np.repeat, "track");
  optimistic(np, "transfer", { value: "sp1", name: "Living Room" });
  assert.equal(np.device.name, "Living Room");
  assert.equal(np.device.volume, 40);
  optimistic(np, "play", { uri: "spotify:album:a", offset: "spotify:track:t", title: "New", artist: "A", art: "https://i" });
  assert.deepEqual([np.title, np.artist, np.art, np.progress_ms, np.is_playing], ["New", "A", "https://i", 0, true]);
});


test("search shows the best few of each kind (songs first) or one kind, and a song plays inside its album", async () => {
  const { shown, kindLine, playBody } = await import("./apps/music.js");
  const songs = Array.from({ length: 8 }, (_, i) => ({ kind: "track", name: `S${i}` }));
  const rows = [{ kind: "playlist", name: "P" }, ...songs, { kind: "artist", name: "A", sub: "Artist" }];
  assert.deepEqual(shown(rows).map((x) => x.name), ["S0", "S1", "S2", "S3", "S4", "S5", "A", "P"]);
  assert.equal(shown(rows, "track").length, 8);
  assert.deepEqual(shown([]), []);
  assert.equal(kindLine({ kind: "track", sub: "Arijit Singh" }), "Song · Arijit Singh");
  assert.equal(kindLine({ kind: "artist", sub: "Artist" }), "Artist");
  assert.equal(kindLine({ kind: "playlist" }), "Playlist");
  const { shortTitle } = await import("./apps/music.js");
  assert.equal(shortTitle('Hone Do Jo Hota Hai - From "Kho Gaye Hum Kahan"'), "Hone Do Jo Hota Hai");
  assert.equal(shortTitle('Kesariya (From "Brahmastra")'), "Kesariya");
  assert.equal(shortTitle("Far From Home"), "Far From Home");
  assert.equal(shortTitle('From "X"'), 'From "X"'); // never empty
  const song = { kind: "track", name: "S", sub: "A", image: "i", uri: "spotify:track:s", context_uri: "spotify:album:al" };
  assert.deepEqual(playBody(song), { uri: "spotify:album:al", offset: "spotify:track:s", title: "S", artist: "A", art: "i" });
  assert.equal(playBody({ ...song, context_uri: undefined }).uri, "spotify:track:s");
  assert.deepEqual(playBody({ kind: "playlist", uri: "spotify:playlist:p" }), { uri: "spotify:playlist:p" });
});

test("Android back asks the open app first (Music closes a panel before leaving)", async () => {
  const { backAction } = await import("./lib/route.js");
  assert.equal(backAction("music", true), null); // the app handled it: stay
  assert.equal(backAction("music", false), "home");
  assert.equal(backAction("music", undefined), "home"); // apps without back()
  assert.equal(backAction("home", false), null);
});

test("a wake turn the phone recorded is sent as WAV; stale turns, taps and unreadable clips are handled", async () => {
  const { createVoice } = await import("./lib/voice.js");
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const realFetch = globalThis.fetch;
  const sent = [];
  globalThis.fetch = async (url, o) => {
    sent.push({ url, type: o.headers["Content-Type"], size: o.body.size });
    return new Response('{"type":"done","reply":"It is five.","end":true}\n');
  };
  const make = (clips) => {
    const calls = { cancel: 0, read: [] }, logs = [];
    const native = { readTurn: (at) => (calls.read.push(at), clips[at] || ""), cancelTurn: () => calls.cancel++ };
    return { v: createVoice({ post: async () => {}, onState: () => {}, log: (m) => logs.push(m), native }), calls, logs };
  };
  try {
    const wav = btoa("RIFF" + "x".repeat(2000));
    let { v, calls } = make({ 42: wav });
    let talking = v.talk({ wakeAt: 42, nativeCapture: true });
    await sleep(300); // the chime
    v.turnAudio(41, "done"); // an old turn's recording: ignored
    v.turnAudio(42, "done");
    await talking;
    assert.deepEqual(sent, [{ url: "/api/voice?follow_up=false", type: "audio/wav", size: 2004 }]);
    assert.deepEqual(calls.read, ["42"]);

    sent.length = 0;
    ({ v, calls } = make({}));
    talking = v.talk({ wakeAt: 7, nativeCapture: true });
    await sleep(300);
    v.talk(); // a tap while the phone is recording
    await talking;
    assert.equal(calls.cancel, 1);
    assert.deepEqual(sent, []);

    let logs;
    ({ v, calls, logs } = make({}));
    talking = v.talk({ wakeAt: 9, nativeCapture: true });
    await sleep(300);
    v.turnAudio(9, "done"); // ...but the file can't be read: falls back to the web mic (none in Node)
    await talking;
    assert.ok(logs.some((m) => m.includes("unreadable: web mic")));
    assert.deepEqual(sent, []);
  } finally {
    globalThis.fetch = realFetch;
  }
});

test("battery label, hours left and one warning per discharge at 20% then 10%", async () => {
  const { batteryLabel, batteryWarning, hoursLeft } = await import("./store.js");
  assert.equal(batteryLabel(null), "");
  assert.equal(batteryLabel({ level: 0.64, charging: false }), "64% · ~14 h");
  assert.equal(batteryLabel({ level: 0.64, charging: true }), "64% · charging");
  assert.equal(hoursLeft(1), 21);
  assert.equal(hoursLeft(0), 0);
  const warned = new Set();
  assert.equal(batteryWarning({ level: 0.5, charging: false }, warned), null);
  assert.equal(batteryWarning({ level: 0.2, charging: false }, warned), 20);
  assert.equal(batteryWarning({ level: 0.19, charging: false }, warned), null); // once
  assert.equal(batteryWarning({ level: 0.1, charging: false }, warned), 10);
  assert.equal(batteryWarning({ level: 0.05, charging: false }, warned), null);
  assert.equal(batteryWarning({ level: 0.05, charging: true }, warned), null); // plugged in: re-armed
  assert.equal(batteryWarning({ level: 0.08, charging: false }, warned), 10); // already under 10%: never also 20%
  assert.equal(batteryWarning({ level: 0.08, charging: false }, warned), null);
});

test("face family follows the day and goes red-on-black for the bedside at night", () => {
  assert.deepEqual([0, 2, 3, 8, 9, 10, 11, 12, 13, 16, 17, 20, 21, 23].map(partOfDay), // his day is 9 am to 9 pm
    ["night", "night", "night", "night", "dawn", "dawn", "day", "day", "afternoon", "afternoon", "dusk", "dusk", "night", "night"]);
});

test("every face reads: numerals at 3:1, labels and secondary text at 4.5:1", () => {
  for (const [name, f] of Object.entries(FACES)) {
    const t = tokens(f);
    assert.ok(contrast(f.ink, f.face) >= 3, `${name} ink ${contrast(f.ink, f.face).toFixed(2)}`);
    assert.ok(contrast(t["--text"], f.face) >= 4.5, `${name} text ${contrast(t["--text"], f.face).toFixed(2)}`);
    assert.ok(contrast(t["--soft"], f.face) >= 4.5, `${name} soft ${contrast(t["--soft"], f.face).toFixed(2)}`);
    assert.ok(contrast(t["--on-deep"], t["--deep"]) >= 4.5, `${name} pill text`);
    assert.ok(contrast(t["--accent"], f.face) >= 1.3, `${name} accent is visible (${contrast(t["--accent"], f.face).toFixed(2)})`);
  }
});

test("every face is used by the schedule, and the stylesheet reads only colours tokens() sets", () => {
  const used = new Set(Object.values(FAMILIES).flat());
  assert.deepEqual([...used].sort(), Object.keys(FACES).sort());
  const set = Object.keys(tokens(FACES.coral));
  assert.deepEqual(set.filter((k) => k.startsWith("--")).sort(), [...FACE_VARS].sort());
  const local = ["--dock", "--num", "--s", "--eye", "--dx", "--dy", "--spring", "--lvl", "--art", "--logo"]; // layout, not colours
  for (const [, v] of CSS.matchAll(/var\((--[a-z-]+)/g)) assert.ok(FACE_VARS.includes(v) || local.includes(v), `style.css reads unknown ${v}`);
});

test("Zoro's eyes never loop while idle outside the Zoro app: only active states and one-shot reactions move", () => {
  for (const [, sel, body] of CSS.matchAll(/([^{}]+)\{([^}]*)\}/g)) {
    if (!/animation\s*:/.test(body) || !sel.includes(".eyes")) continue;
    // allowed: active states, one-shot reactions, and the Zoro app's own big eyes (a screen you open on purpose)
    assert.match(sel, /\.(listening|thinking|speaking|blink|wake)|\.z-side/, `idle eyes rule animates: ${sel.trim()}`);
  }
  assert.ok(!/\.orb\b/.test(CSS), "the old orb is gone");
  assert.equal(eyesState("idle"), "idle");
  assert.equal(eyesState("idle", true), "thinking");
  assert.equal(eyesState("listening"), "listening");
  assert.equal(eyesState("thinking"), "thinking");
  assert.equal(eyesState("speaking", true), "speaking");
  assert.equal(eyesState("bogus"), "idle");
  assert.equal(openness(0.01, 0.01), 0, "room noise keeps the eyes at rest");
  assert.equal(openness(1, 0.01), 1, "shouting caps at fully open");
  assert.ok(openness(0.08, 0.01) > 0 && openness(0.08, 0.01) < 1);
});

test("schedule: same day and hour give the same face, the next day another face of the same family", () => {
  const a = scheduledFace(new Date(2026, 10, 14, 11)), b = scheduledFace(new Date(2026, 10, 14, 12, 59));
  const c = scheduledFace(new Date(2026, 10, 15, 11));
  assert.equal(a.slot, "day");
  assert.equal(a.name, b.name);
  assert.notEqual(a.name, c.name);
  assert.ok(FAMILIES.day.includes(c.name));
  assert.equal(scheduledFace(new Date(2026, 10, 14, 3)).name, "night");
  assert.equal(scheduledFace(new Date(2026, 10, 14, 8, 59)).name, "night");
  assert.equal(scheduledFace(new Date(2026, 10, 14, 23)).name, "night");
  assert.equal(scheduledFace(new Date(2026, 10, 14, 20, 59)).slot, "dusk");
});

const pixels = (...rgbs) => new Uint8ClampedArray(rgbs.flatMap(([r, g, b]) => Array(50).fill([r, g, b, 255]).flat()));

test("cover colours: the dominant vivid hue becomes a face whose labels read at 4.5:1", () => {
  const yellow = faceFromPixels(pixels([240, 200, 30], [20, 20, 20]));
  const blue = faceFromPixels(pixels([30, 80, 220], [250, 250, 250]));
  const neon = faceFromPixels(pixels([255, 240, 120]));
  const grey = faceFromPixels(pixels([0, 0, 0], [128, 128, 128], [255, 255, 255]));
  for (const f of [yellow, blue, neon, grey]) assert.ok(contrast(f.face, f.ink) >= 4.5, JSON.stringify(f));
  assert.ok(luminance(yellow.face) > luminance(yellow.ink), "yellow art: light face, dark ink");
  assert.ok(luminance(blue.face) < luminance(blue.ink), "blue art: dark face, light ink");
  assert.equal(faceFromPixels(new Uint8ClampedArray()), null);
  assert.equal(faceFromPixels(null), null);
});

test("Home and Music take the cover's colour while playing, but never at night or on other screens", () => {
  const cover = { face: "#3355aa", ink: "#ffffff" }, noon = new Date(2026, 10, 14, 12), late = new Date(2026, 10, 14, 4);
  assert.equal(resolveFace({ date: noon, route: "home", playing: true, coverFace: cover }).face, cover);
  assert.equal(resolveFace({ date: noon, route: "music", playing: true, coverFace: cover }).face, cover);
  assert.notEqual(resolveFace({ date: noon, route: "clock", playing: true, coverFace: cover }).face, cover);
  assert.notEqual(resolveFace({ date: noon, route: "home", playing: false, coverFace: cover }).face, cover);
  assert.notEqual(resolveFace({ date: noon, route: "home", playing: true, coverFace: null }).face, cover);
  assert.equal(resolveFace({ date: late, route: "home", playing: true, coverFace: cover }).face, FACES.night); // asleep
  const working = new Date(2026, 10, 14, 23); // the night face is on, but he's working: covers still colour the screen
  assert.equal(resolveFace({ date: working, route: "music", playing: true, coverFace: cover }).face, cover);
  assert.equal(resolveFace({ date: working, route: "home", playing: false, coverFace: cover }).face, FACES.night);
});

test("Home keeps one layout whether or not a song plays (only the colours follow the cover)", () => {
  assert.ok(!/\.home\.playing/.test(CSS), "no separate Home layout while a song plays");
});

test("a long sentence is captioned in even parts, in step with the audio", async () => {
  const { captionParts, partAt } = await import("./lib/voice.js");
  assert.deepEqual(captionParts("It's 29 degrees in Mumbai."), ["It's 29 degrees in Mumbai."]);
  assert.deepEqual(captionParts("There's a new test for the splitting and timing, and all 42 deck tests pass."),
    ["There's a new test for the splitting", "and timing, and all 42 deck tests pass."]);
  const long = "Tomorrow in Bangalore it'll be partly cloudy with a high of 29 and a low of 18, and there's a small chance of rain in the evening, so carry an umbrella if you're heading out late.";
  const parts = captionParts(long);
  assert.equal(parts.length, 5);
  assert.equal(parts.join(" "), long); // nothing dropped or cut
  assert.ok(parts.every((p) => p.length <= 48 && p.length > 20)); // even, one line each, no stub at the end
  assert.equal(partAt(parts, 0, 10), 0);
  assert.equal(partAt(parts, 5, 10), 2); // halfway through the audio: the middle part
  assert.equal(partAt(parts, 9.9, 10), 4);
  assert.equal(partAt(parts, 1, NaN), 0); // duration unknown until the audio's metadata loads
});

test("what's-this photos are at most 1024 px wide and never upscaled", async () => {
  const { photoSize } = await import("./lib/voice.js");
  assert.deepEqual(photoSize(1280, 720), [1024, 576]);
  assert.deepEqual(photoSize(640, 480), [640, 480]);
});

test("Home's next-meeting line counts down, then shows the time when it's over an hour off", async () => {
  const { meetingLabel } = await import("./store.js");
  const now = Date.parse("2026-11-14T09:00:00Z");
  assert.equal(meetingLabel(null, now), "");
  assert.equal(meetingLabel({ title: "Standup", start: "2026-11-14T09:25:00Z" }, now), "In 25 min · Standup");
  assert.equal(meetingLabel({ title: "Busy", start: "2026-11-14T08:59:00Z" }, now), "Now · Busy");
  assert.equal(meetingLabel({ title: "1:1", start: "2026-11-14T10:30:00Z" }, now, "Asia/Kolkata"), "4:00 PM · 1:1");
});

test("sitting-down detection: motion score, away after 5 min of stillness, one stretch nudge after 90 min", async () => {
  const { motionScore, presenceStep, PRESENCE } = await import("./lib/presence.js");
  const a = new Uint8Array([10, 10, 10, 10]), b = new Uint8Array([10, 30, 10, 30]);
  assert.equal(motionScore(a, a), 0);
  assert.equal(motionScore(a, b), 10);
  assert.equal(motionScore(null, a), 0);
  const min = 60_000;
  let p = { lastMotion: 0, since: 0, nudged: false }, r;
  r = presenceStep(p, false, 4 * min); assert.equal(r.away, false);
  r = presenceStep(r.p, false, 5 * min); assert.equal(r.away, true);
  r = presenceStep(r.p, true, 6 * min); assert.equal(r.away, false); // back: a new sitting starts
  let nudges = 0;
  for (let t = 6 * min; t <= 6 * min + PRESENCE.nudgeMs + 10 * min; t += min) { r = presenceStep(r.p, true, t); nudges += r.nudge; }
  assert.equal(nudges, 1);
  r = presenceStep(r.p, false, 200 * min); assert.equal(r.away, true);
  assert.equal(r.p.nudged, false); // a break resets it
});

test("Mac players other than Spotify are labelled with their app", async () => {
  const { playerLine, isSpotify } = await import("./store.js");
  assert.equal(playerLine({ artist: "Niyam", app: "com.spotify.client" }), "Niyam");
  assert.equal(playerLine({ artist: "Crossfader", app: "com.brave.Browser" }), "Crossfader · Brave");
  assert.equal(playerLine({ artist: "", app: "com.example.Unknown" }), "Mac");
  assert.equal(playerLine({ artist: "Arijit" }), "Arijit"); // Web API rows have no app
  assert.equal(isSpotify({ app: "com.netflix.Netflix" }), false);
});

test("the music shelf offers playlists, else what played on the Mac, else nothing", async () => {
  const { shelfItems, playerApp } = await import("./store.js");
  const pl = [{ name: "Chill", uri: "spotify:playlist:1" }], rec = [{ name: "Iraada", uri: "spotify:track:1" }];
  assert.deepEqual(shelfItems({ playlists: pl, recent: rec }), { label: "Playlists", items: pl });
  assert.deepEqual(shelfItems({ playlists: [], recent: rec }), { label: "Recent", items: rec });
  assert.deepEqual(shelfItems({ playlists: [], recent: [] }), { label: "", items: [] });
  assert.equal(playerApp({ app: "com.brave.Browser" }), "Brave");
  assert.equal(playerApp({ app: "com.spotify.client" }), "Spotify");
});

test("what's playing shows its art, a brand card when a site has none of its own, else a letter", async () => {
  const { artMode } = await import("./store.js");
  const brand = { name: "Netflix", hex: "E50914", logo: "/api/mac/logo/netflix.svg" };
  assert.equal(artMode({ title: "Netflix", app: "com.brave.Browser", art: "/a/brave-icon", brand }), "brand");
  assert.equal(artMode({ title: "Lofi", artist: "Lofi Girl", app: "com.brave.Browser", art: "/a/thumb", brand }), "art");
  assert.equal(artMode({ title: "Iraada", artist: "Niyam", app: "com.spotify.client", art: "/a/cover" }), "art");
  assert.equal(artMode({ title: "Some page", app: "com.brave.Browser" }), "letter");
  assert.equal(artMode(null), "letter");
  const { faceFromHex } = await import("./lib/faces.js");
  assert.ok(faceFromHex("E50914") && faceFromHex("#E50914").face === faceFromHex("E50914").face);
  assert.equal(faceFromHex("nope"), null);
});

test("barge-in: Hey Zoro mid-answer starts the new question, a tap listens, stop Zoro ends, Zoro's own name is ignored", async () => {
  const { createVoice } = await import("./lib/voice.js");
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const realFetch = globalThis.fetch, realAudio = globalThis.Audio;
  const sent = [];
  let reply = "One thing first. Then another thing. And a third.";
  globalThis.fetch = async (url, o) => {
    if (url === "/api/speak") return new Response(new Blob(["RIFF"]));
    sent.push(url);
    const says = reply.split(". ").map((t) => JSON.stringify({ type: "say", text: t }) + "\n").join("");
    return new Response(`{"type":"heard","text":"q"}\n${says}{"type":"done","reply":"r","end":false}\n`);
  };
  globalThis.Audio = class { // each piece "plays" for 150 ms
    play() { this.t = setTimeout(() => this.onended?.(), 150); return Promise.resolve(); }
    pause() { clearTimeout(this.t); }
  };
  const wav = btoa("RIFF" + "x".repeat(2000));
  const make = () => {
    const logs = [], states = [], read = [];
    const native = { readTurn: (at) => (read.push(at), wav), cancelTurn: () => {} };
    const v = createVoice({ post: async () => {}, onState: (s) => states.push(s.state), log: (m) => logs.push(m), native });
    return { v, logs, states, read };
  };
  const speaking = async (v) => { for (let i = 0; i < 100 && v.state !== "speaking"; i++) await sleep(10); };
  try {
    // "Hey Zoro, ..." while Zoro answers: the answer stops and the phone's new recording is sent
    let { v, logs, read } = make();
    let talking = v.talk({ wakeAt: 42, nativeCapture: true });
    await sleep(300);
    v.turnAudio(42, "done");
    await speaking(v);
    v.talk({ wakeAt: 50, nativeCapture: true });
    v.turnAudio(50, "done"); // the phone finished recording the new question at once
    await talking;
    await sleep(600);
    assert.ok(logs.some((m) => m.includes("turn end turn=w42.0 reason=wake")));
    assert.ok(read.includes("50") && logs.some((m) => m.includes("turn start turn=w50.0")));
    await sleep(1500);

    // a tap while Zoro answers: it stops and listens for a follow-up (no web mic in Node, so that turn fails)
    ({ v, logs } = make());
    talking = v.talk({ wakeAt: 60, nativeCapture: true });
    await sleep(300);
    v.turnAudio(60, "done");
    await speaking(v);
    v.talk();
    await talking;
    assert.ok(logs.some((m) => m.includes("turn end turn=w60.0 reason=tap")));
    assert.ok(!logs.some((m) => m.includes("turn end turn=w60.0 reason=answered")));

    // "stop Zoro": ends the conversation, no follow-up
    ({ v, logs } = make());
    talking = v.talk({ wakeAt: 70, nativeCapture: true });
    await sleep(300);
    v.turnAudio(70, "done");
    await speaking(v);
    v.stop();
    await talking;
    assert.ok(logs.some((m) => m.includes("turn end turn=w70.0 reason=stop")));
    assert.equal(sent.filter((u) => u.includes("follow_up=true")).length, 0);

    // Zoro saying its own name doesn't stop it
    reply = "I am Zoro, your desk assistant. Nice to meet you.";
    ({ v, logs } = make());
    talking = v.talk({ wakeAt: 80, nativeCapture: true });
    await sleep(300);
    v.turnAudio(80, "done");
    await speaking(v);
    v.stop();
    v.talk({ wakeAt: 81, nativeCapture: true });
    assert.ok(logs.some((m) => m.includes("stop ignored")) && logs.some((m) => m.includes("wake ignored turn=w81")));
    v.talk(); // a tap still works
    await talking;
  } finally {
    globalThis.fetch = realFetch;
    globalThis.Audio = realAudio;
  }
});


test("a question cut by a thinking pause: Zoro waits without a chime and sends both halves", async () => {
  const { createVoice } = await import("./lib/voice.js");
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const realFetch = globalThis.fetch;
  const sent = [];
  globalThis.fetch = async (url, o) => {
    sent.push({ url, prefix: o.headers["X-Moggr-Prefix"], size: o.body.size });
    return new Response(sent.length === 1 ? '{"type":"more","text":"can you tell me"}\n'
      : '{"type":"done","reply":"Sure.","end":true}\n');
  };
  const wav = btoa("RIFF" + "x".repeat(2000));
  const logs = [];
  const v = createVoice({ post: async () => {}, onState: () => {}, log: (m) => logs.push(m),
    native: { readTurn: () => wav, cancelTurn: () => {} } });
  // a silent web mic: the follow-up hears nothing
  const saved = { nav: globalThis.navigator, ctx: globalThis.AudioContext, rec: globalThis.MediaRecorder };
  const track = { stop() {}, getSettings: () => ({}) };
  Object.defineProperty(globalThis, "navigator", { configurable: true, value: { mediaDevices: { getUserMedia: async () =>
    ({ getTracks: () => [track], getAudioTracks: () => [track] }) } } });
  globalThis.AudioContext = class { createAnalyser() { return { fftSize: 1024, getFloatTimeDomainData() {} }; }
    createMediaStreamSource() { return { connect() {} }; } close() {} };
  globalThis.MediaRecorder = class { start() {} stop() { setTimeout(() => this.onstop?.(), 0); } };
  try {
    const talking = v.talk({ wakeAt: 5, nativeCapture: true });
    await sleep(300);
    v.turnAudio(5, "done");
    await talking; // nothing more is said in the 4 s: the first half is answered on its own
    assert.ok(logs.some((m) => m.includes("turn end turn=w5.0 reason=more")));
    assert.equal(sent.length, 2);
    assert.equal(decodeURIComponent(sent[1].prefix), "can you tell me");
    assert.equal(sent[1].size, 0);
    assert.ok(sent[1].url.includes("follow_up=true"));
  } finally {
    globalThis.fetch = realFetch;
    Object.defineProperty(globalThis, "navigator", { configurable: true, value: saved.nav });
    globalThis.AudioContext = saved.ctx;
    globalThis.MediaRecorder = saved.rec;
  }
});

test("the phone's fix goes to the server only when it is new or really moved", async () => {
  const { km, shouldSendHere } = await import("./store.js");
  const delhi = { lat: 28.61, lon: 77.21, name: "Delhi" };
  assert.ok(Math.abs(km(delhi, { lat: 19.08, lon: 72.88 }) - 1150) < 20);
  assert.ok(shouldSendHere(null, delhi)); // the first fix
  assert.ok(!shouldSendHere(delhi, { ...delhi })); // the same fix on the next refresh
  assert.ok(!shouldSendHere(delhi, { ...delhi, lat: 28.6145 })); // ~500 m
  assert.ok(shouldSendHere(delhi, { ...delhi, lat: 28.64 })); // ~3 km
  assert.ok(shouldSendHere(delhi, { ...delhi, name: "New Delhi" }));
  assert.ok(!shouldSendHere(delhi, null)); // no fix ("" from the bridge)
});

test("code-build notices speak only while you're at the desk", async () => {
  const { shouldSpeak } = await import("./store.js");
  const code = { speak: true, present_only: true };
  assert.ok(shouldSpeak(code, 14, false));
  assert.ok(!shouldSpeak(code, 14, true)); // away: shown, not spoken
  assert.ok(!shouldSpeak(code, 4, false)); // quiet hours
  assert.ok(shouldSpeak({ speak: true }, 14, true)); // reminders and meetings speak as before
  assert.ok(!shouldSpeak({ speak: true, replay: true }, 14, false));
});
