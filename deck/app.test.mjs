import assert from "node:assert/strict";
import test from "node:test";
import { togglePin } from "./apps/apps.js";
import { backTarget, routeFromHash } from "./lib/route.js";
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
  // 1 Dec 01:00 IST is still 30 Nov in New York: must read "Yesterday", not "Tomorrow".
  const d = new Date("2026-11-30T19:30:00Z");
  assert.ok(dayKey(zoneParts("America/New_York", d)) < dayKey(zoneParts("Asia/Kolkata", d)));
});

test("routing: unknown hashes go home, back never leaves home", () => {
  assert.equal(routeFromHash("#/music"), "music");
  assert.equal(routeFromHash("#/music?x=1"), "music");
  assert.equal(routeFromHash(""), "home");
  assert.equal(routeFromHash("#/nope"), "home");
  assert.equal(routeFromHash("#/constructor"), "home");
  assert.equal(backTarget("clock"), "home");
  assert.equal(backTarget("home"), null);
});

test("dock pins: toggle, newest first, max 3", () => {
  const a = (pkg) => ({ pkg });
  let pins = [];
  for (const p of ["a", "b", "c", "d"]) pins = togglePin(pins, a(p));
  assert.deepEqual(pins.map((p) => p.pkg), ["d", "c", "b"]);
  assert.deepEqual(togglePin(pins, a("c")).map((p) => p.pkg), ["d", "b"]);
});
