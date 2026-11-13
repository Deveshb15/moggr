// Landscape clock skins for the Clock app. Each skin returns { el, set(date), info(text) }.
import { LOCAL_TZ, zoneParts } from "./time.js";

const NS = "http://www.w3.org/2000/svg";
const svg = (tag, attrs, parent) => {
  const e = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  parent?.appendChild(e);
  return e;
};
const div = (cls, text) => Object.assign(document.createElement("div"), { className: cls, textContent: text ?? "" });
const p2 = (n) => String(n).padStart(2, "0");

/** Hand angles in degrees for a local time (smooth minute/hour sweep). */
export function handAngles(p) {
  return {
    h: (p.hour % 12) * 30 + p.minute / 2 + p.second / 120,
    m: p.minute * 6 + p.second / 10,
    s: p.second * 6,
  };
}

// C3 · Dial + date: a dark analog dial with the digital time and date beside it.
function dial() {
  const face = svg("svg", { viewBox: "-100 -100 200 200", class: "dial" });
  svg("circle", { r: 96, class: "f" }, face);
  for (let i = 0; i < 12; i++) svg("circle", { cx: 0, cy: -82, r: i % 3 ? 2.6 : 4.2, class: "i", transform: `rotate(${i * 30})` }, face);
  const hh = svg("line", { x1: 0, y1: 12, x2: 0, y2: -48, class: "hh" }, face);
  const mh = svg("line", { x1: 0, y1: 16, x2: 0, y2: -74, class: "mh" }, face);
  const sh = svg("line", { x1: 0, y1: 22, x2: 0, y2: -80, class: "sh" }, face);
  svg("circle", { r: 4, class: "cap" }, face);
  const time = div("dial-time"), date = div("dial-date"), info = div("dial-info mono");
  const el = div("skin-dial");
  const side = div("dial-side");
  side.append(time, date, info);
  el.append(face, side);
  return {
    el,
    set(d) {
      const p = zoneParts(LOCAL_TZ, d);
      const a = handAngles(p);
      hh.setAttribute("transform", `rotate(${a.h})`);
      mh.setAttribute("transform", `rotate(${a.m})`);
      sh.setAttribute("transform", `rotate(${a.s})`);
      time.textContent = `${p2(p.hour)}:${p2(p.minute)}`;
      date.textContent = d.toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" });
    },
    info: (t) => (info.textContent = t),
  };
}

// C4 · Tiles: hours and minutes on two solid tiles, like a bedside flip clock.
/** Writes text only when it changed: rewriting the same text still relayouts and repaints it. */
export const put = (el, text) => { if (el.textContent !== text) el.textContent = text; };

export function tiles() {
  const h = div("tile-num"), m = div("tile-num"), line = div("tiles-date mono");
  const el = div("skin-tiles");
  const row = div("tiles-row");
  for (const n of [h, m]) { const t = div("tile4"); t.append(n); row.append(t); }
  el.append(row, line);
  return {
    el,
    set(d) {
      const p = zoneParts(LOCAL_TZ, d);
      put(h, p2(p.hour));
      put(m, p2(p.minute));
      if (line.isConnected) line.textContent = `${d.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" })} · ${p2(p.hour)}:${p2(p.minute)}:${p2(p.second)}`;
    },
    info: () => {},
  };
}

export const SKINS = [
  { id: "dial", name: "Dial", make: dial },
  { id: "tiles", name: "Tiles", make: tiles },
];

/** Next skin index for a horizontal swipe (dx < 0 means swipe left → next). Wraps around. */
export function swipeTo(index, dx, count = SKINS.length, threshold = 50) {
  if (Math.abs(dx) < threshold) return index;
  return (index + (dx < 0 ? 1 : -1) + count) % count;
}
