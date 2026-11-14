// Landscape clock skins for the Clock app. Each skin returns { el, set(date), info(text) }.
import { wxIcon } from "../apps/weather.js";
import { html } from "./icons.js";
import { LOCAL_TZ, zoneParts } from "./time.js";

const NS = "http://www.w3.org/2000/svg";
const svg = (tag, attrs, parent) => {
  const e = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  parent?.appendChild(e);
  return e;
};
const div = (cls, text) => Object.assign(document.createElement("div"), { className: cls, textContent: text ?? "" });
const span = (text) => Object.assign(document.createElement("span"), { textContent: text });
const p2 = (n) => String(n).padStart(2, "0");

/** Hand angles in degrees for a local time (smooth minute/hour sweep). */
export function handAngles(p) {
  return {
    h: (p.hour % 12) * 30 + p.minute / 2 + p.second / 120,
    m: p.minute * 6 + p.second / 10,
    s: p.second * 6,
  };
}

/** Writes text only when it changed: rewriting the same text still relayouts and repaints it. */
export const put = (el, text) => { if (el.textContent !== text) el.textContent = text; };
const dayLine = (d, long) => d.toLocaleDateString("en-GB", long
  ? { weekday: "long", day: "numeric", month: "long" } : { weekday: "short", day: "numeric", month: "short" });

// Dial: HomeView's analog face — giant 12, 3, 6 and 9 in the ink, bold hands in the mount colour, no bezel.
function dial() {
  const face = svg("svg", { viewBox: "-100 -100 200 200", class: "dial" });
  for (const [t, x, y] of [["12", 0, -64], ["3", 70, 0], ["6", 0, 64], ["9", -70, 0]]) {
    svg("text", { x, y, class: "dn", "dominant-baseline": "central", "text-anchor": "middle" }, face).textContent = t;
  }
  const hh = svg("line", { x1: 0, y1: 0, x2: 0, y2: -46, class: "hh" }, face);
  const mh = svg("line", { x1: 0, y1: 0, x2: 0, y2: -78, class: "mh" }, face);
  const sh = svg("line", { x1: 0, y1: 16, x2: 0, y2: -84, class: "sh" }, face);
  svg("circle", { r: 5, class: "cap" }, face);
  const time = div("dial-time eyebrow"), date = div("dial-date"), info = div("dial-info eyebrow");
  const el = div("skin-dial");
  const side = div("dial-side");
  side.append(date, time, info);
  el.append(face, side);
  return {
    el,
    set(d) {
      const p = zoneParts(LOCAL_TZ, d);
      const a = handAngles(p);
      hh.setAttribute("transform", `rotate(${a.h})`);
      mh.setAttribute("transform", `rotate(${a.m})`);
      sh.setAttribute("transform", `rotate(${a.s})`);
      put(time, `${p2(p.hour)}:${p2(p.minute)}:${p2(p.second)}`);
      put(date, dayLine(d, true));
    },
    info: (t) => put(info, t),
  };
}

// Tiles: hours and minutes in giant compressed numerals filling the screen.
export function tiles() {
  const time = div("num tiles-time"), line = div("tiles-date eyebrow"), info = div("tiles-info eyebrow");
  const el = div("skin-tiles");
  const side = div("tiles-side");
  side.append(line, info);
  el.append(side, time);
  return {
    el,
    set(d) {
      const p = zoneParts(LOCAL_TZ, d);
      put(time, `${p2(p.hour)}:${p2(p.minute)}`);
      put(line, dayLine(d));
    },
    info: (t) => put(info, t),
  };
}

// Stack: HomeView's coral face — the hour above ":minutes" flush right; a small complication in each left corner.
function stack() {
  const hr = div("num stack-h"), min = div("num stack-m");
  const date = div("eyebrow stack-date"), wx = div("stack-wx"), day = div("stack-day"), place = div("eyebrow stack-place");
  const el = div("skin-stack");
  const top = div("stack-corner"), bottom = div("stack-corner");
  const side = div("stack-side"), nums = div("stack-nums");
  top.append(date, wx);
  bottom.append(place, day);
  side.append(top, bottom);
  nums.append(hr, min);
  el.append(side, nums);
  return {
    el,
    set(d) {
      const p = zoneParts(LOCAL_TZ, d);
      put(hr, p2(p.hour));
      put(min, `:${p2(p.minute)}`);
      put(date, d.toLocaleDateString("en-GB", { weekday: "short", day: "numeric" }));
      put(day, d.toLocaleDateString("en-GB", { weekday: "long" }));
    },
    info: () => {},
    weather(c) {
      wx.replaceChildren(...(c ? [html(wxIcon(c.label, c.is_day)), span(`${c.temp}°`)] : []));
      put(place, c ? c.city : "");
    },
  };
}

// Calendar: HomeView's mint face, a 2×2 of complications — the month, the time inside a ring of seconds ticks, the
// date, and the weather.
const TICKS = 60;
function calendar() {
  const el = div("skin-cal");
  // month
  const month = div("cal-month eyebrow"), head = div("cal-head"), grid = div("cal-grid");
  for (const w of ["M", "T", "W", "T", "F", "S", "S"]) head.append(div("", w));
  const qMonth = div("cal-q cal-q-month");
  qMonth.append(month, head, grid);
  // time in a ring of 60 ticks that fill up with the seconds
  const ring = svg("svg", { viewBox: "-100 -100 200 200", class: "cal-ring", preserveAspectRatio: "none" });
  const ticks = [];
  for (let i = 0; i < TICKS; i++) {
    const a = (i / TICKS) * 2 * Math.PI - Math.PI / 2;
    const sx = Math.sign(Math.cos(a)) * Math.abs(Math.cos(a)) ** 0.5, sy = Math.sign(Math.sin(a)) * Math.abs(Math.sin(a)) ** 0.5;
    ticks.push(svg("line", { x1: sx * 96, y1: sy * 96, x2: sx * 88, y2: sy * 90, class: "tk" }, ring));
  }
  const time = div("num cal-time");
  const qTime = div("cal-q cal-q-time");
  qTime.append(ring, time);
  // date
  const dow = span(""), mon = span(""), big = div("cal-day");
  const dline = div("cal-dline");
  dline.append(dow, mon);
  const qDate = div("cal-q cal-q-date");
  qDate.append(dline, big);
  // weather
  const city = div("cal-city eyebrow"), temp = div("cal-temp"), cond = div("cal-cond"), hilo = div("cal-hilo");
  const qWx = div("cal-q cal-q-wx");
  qWx.append(city, temp, cond, hilo);
  el.append(qMonth, qTime, qDate, qWx);
  let shownDay = "", lit = -1;
  return {
    el,
    set(d) {
      const p = zoneParts(LOCAL_TZ, d);
      put(time, `${p2(p.hour)}:${p2(p.minute)}`);
      // light the ticks up to this second (one class change a second; all reset on the minute)
      if (p.second < lit) { ticks.forEach((t) => t.classList.remove("on")); lit = -1; }
      for (let i = lit + 1; i <= p.second; i++) ticks[i].classList.add("on");
      lit = p.second;
      const key = `${p.year}-${p.month}-${p.day}`;
      if (key === shownDay) return; // the rest only changes at midnight
      shownDay = key;
      put(month, d.toLocaleDateString("en-GB", { month: "long" }));
      put(dow, d.toLocaleDateString("en-GB", { weekday: "short" }));
      put(mon, ` ${d.toLocaleDateString("en-GB", { month: "short" })}`);
      put(big, String(p.day));
      grid.replaceChildren(...monthCells(p.year, p.month).map((c, i) =>
        div([c === p.day ? "today" : "", i % 7 >= 5 ? "wkend" : ""].join(" ").trim(), c ? String(c) : "")));
    },
    info: () => {},
    weather(c) {
      put(city, c ? c.city : "");
      put(temp, c ? `${c.temp}°` : "");
      cond.replaceChildren(...(c ? [html(wxIcon(c.label, c.is_day)), span(c.label)] : []));
      put(hilo, c ? `H ${c.hi}°  L ${c.lo}°` : "");
    },
  };
}

/** Day numbers for a month grid starting on Monday; 0 marks the padding before the 1st. */
export function monthCells(year, month) {
  const lead = (new Date(year, month - 1, 1).getDay() + 6) % 7;
  const days = new Date(year, month, 0).getDate();
  return [...Array(lead).fill(0), ...Array.from({ length: days }, (_, i) => i + 1)];
}

export const SKINS = [
  { id: "tiles", name: "Big", make: tiles },
  { id: "stack", name: "Stack", make: stack },
  { id: "dial", name: "Dial", make: dial },
  { id: "cal", name: "Calendar", make: calendar },
];

/** Next skin index for a horizontal swipe (dx < 0 means swipe left → next). Wraps around. */
export function swipeTo(index, dx, count = SKINS.length, threshold = 50) {
  if (Math.abs(dx) < threshold) return index;
  return (index + (dx < 0 ? 1 : -1) + count) % count;
}
