// Desk-clock skins for the Clock app. Each skin returns { el, set(date) }.
import { LOCAL_TZ, longDate, zoneParts } from "./time.js";

const NS = "http://www.w3.org/2000/svg";
const svg = (tag, attrs, parent) => {
  const e = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  parent?.appendChild(e);
  return e;
};
const div = (cls, text) => Object.assign(document.createElement("div"), { className: cls, textContent: text ?? "" });

/** Hand angles in degrees for a local time (smooth minute/hour sweep). */
export function handAngles(p) {
  return {
    h: (p.hour % 12) * 30 + p.minute / 2 + p.second / 120,
    m: p.minute * 6 + p.second / 10,
    s: p.second * 6,
  };
}

function analog(cls, drawFace) {
  const root = svg("svg", { viewBox: "-100 -100 200 200", class: `skin-analog ${cls}` });
  drawFace(root);
  const hands = svg("g", {}, root);
  const h = svg("line", { x1: 0, y1: 12, x2: 0, y2: -48, class: "hh" }, hands);
  const m = svg("line", { x1: 0, y1: 16, x2: 0, y2: -74, class: "mh" }, hands);
  const s = svg("g", { class: "sg" }, hands);
  svg("line", { x1: 0, y1: 22, x2: 0, y2: -80, class: "sh" }, s);
  svg("circle", { r: 4.5, class: "cap" }, hands);
  return {
    el: root,
    set(d) {
      const a = handAngles(zoneParts(LOCAL_TZ, d));
      h.setAttribute("transform", `rotate(${a.h})`);
      m.setAttribute("transform", `rotate(${a.m})`);
      s.setAttribute("transform", `rotate(${a.s})`);
    },
  };
}

// Plain white wall clock: bar indices, black hands, orange sweep.
const mono = () => analog("mono", (r) => {
  svg("circle", { r: 96, class: "face" }, r);
  for (let i = 0; i < 60; i++) {
    const major = i % 5 === 0;
    svg("rect", { x: major ? -2.6 : -0.8, y: -90, width: major ? 5.2 : 1.6, height: major ? 15 : 6, class: "idx", transform: `rotate(${i * 6})` }, r);
  }
});

// Black dial, twelve dots, no numerals.
const noir = () => analog("noir", (r) => {
  svg("circle", { r: 96, class: "face" }, r);
  for (let i = 0; i < 12; i++) svg("circle", { cx: 0, cy: -82, r: i % 3 ? 2.6 : 4.2, class: "idx", transform: `rotate(${i * 30})` }, r);
});

// Warm sand desk clock: only 12 / 3 / 6 / 9.
const sand = () => analog("sand", (r) => {
  svg("circle", { r: 96, class: "face" }, r);
  [["12", 0, -64], ["3", 68, 7], ["6", 0, 78], ["9", -68, 7]].forEach(([t, x, y]) => {
    svg("text", { x, y, class: "num" }, r).textContent = t;
  });
});

// Huge thin digits with a seconds line.
function digital() {
  const time = div("dg-time"), date = div("dg-date"), fill = div("dg-fill");
  const el = div("skin-digital");
  el.append(time, div("dg-track"), date);
  el.children[1].append(fill);
  return {
    el,
    set(d) {
      const p = zoneParts(LOCAL_TZ, d);
      time.textContent = `${String(p.hour).padStart(2, "0")}:${String(p.minute).padStart(2, "0")}`;
      fill.style.width = `${(p.second / 59) * 100}%`;
      date.textContent = longDate(d);
    },
  };
}

// Sixty dots that light up through the minute, time in the middle.
function dots() {
  const el = div("skin-dots");
  const ring = svg("svg", { viewBox: "-100 -100 200 200" }, el);
  const ds = Array.from({ length: 60 }, (_, i) =>
    svg("circle", { cx: 0, cy: -90, r: i % 5 ? 2.4 : 3.6, class: "dot", transform: `rotate(${i * 6})` }, ring));
  const time = div("dt-time"), date = div("dt-date");
  el.append(div("dt-center"));
  el.lastChild.append(time, date);
  return {
    el,
    set(d) {
      const p = zoneParts(LOCAL_TZ, d);
      ds.forEach((c, i) => c.setAttribute("class", i < p.second ? "dot on" : i === p.second ? "dot now" : "dot"));
      time.textContent = `${String(p.hour).padStart(2, "0")}:${String(p.minute).padStart(2, "0")}`;
      date.textContent = d.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" });
    },
  };
}

export const SKINS = [
  { id: "mono", name: "Mono", make: mono },
  { id: "noir", name: "Noir", make: noir },
  { id: "sand", name: "Sand", make: sand },
  { id: "digital", name: "Digital", make: digital },
  { id: "dots", name: "Dots", make: dots },
];

/** Next skin index for a horizontal swipe (dx < 0 means swipe left → next). Wraps around. */
export function swipeTo(index, dx, count = SKINS.length, threshold = 50) {
  if (Math.abs(dx) < threshold) return index;
  return (index + (dx < 0 ? 1 : -1) + count) % count;
}
