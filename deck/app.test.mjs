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
