import assert from "node:assert/strict";
import test from "node:test";
import { togglePin } from "./apps/apps.js";
import { PRESETS, remaining } from "./apps/focus.js";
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
  for (const r of ["hermes", "calendar", "mac", "constructor", ""]) assert.equal(routeFromHash(`#/${r}`), "home");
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
  assert.ok(isLoud(0.1, 0.01) && !isLoud(0.015, 0.001) && !isLoud(0.045, 0.02));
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
