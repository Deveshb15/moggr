// Time-zone math and the analog clock face shared by Clock, Dashboard and the dock.
export const WORLD = [
  ["Mumbai", "Asia/Kolkata"], ["New York", "America/New_York"],
  ["London", "Europe/London"], ["Dubai", "Asia/Dubai"],
];
export const LOCAL_TZ = Intl.DateTimeFormat().resolvedOptions().timeZone;

export function zoneParts(tz, d) {
  return Object.fromEntries(new Intl.DateTimeFormat("en-US", {
    timeZone: tz, hourCycle: "h23", year: "numeric", month: "numeric", day: "numeric",
    hour: "numeric", minute: "numeric", second: "numeric",
  }).formatToParts(d).map((x) => [x.type, +x.value]));
}

export function offsetMinutes(tz, d = new Date()) {
  const p = zoneParts(tz, d);
  const asUtc = Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute, p.second);
  return Math.round((asUtc - (d.getTime() - d.getMilliseconds())) / 60000);
}

/** How far a zone is from here, in words ("10½ hrs behind"), so it never reads as a clock time. */
export function relLabel(mins) {
  if (mins === 0) return "Local time";
  const a = Math.abs(mins), hr = Math.floor(a / 60), mn = a % 60;
  const size = !hr ? `${mn} min` : mn === 30 ? `${hr}½ hrs` : mn ? `${hr} hrs ${mn} min` : `${hr} ${hr === 1 ? "hr" : "hrs"}`;
  return `${size} ${mins < 0 ? "behind" : "ahead"}`;
}

/** Comparable calendar-day number, so month and year boundaries compare correctly. */
export const dayKey = (p) => p.year * 10000 + p.month * 100 + p.day;
export const isNight =(hour) => hour < 6 || hour >= 18;
/** Devesh sleeps from 3 am to 9 am: no cover colours and nothing read aloud then. */
export const asleep = (hour) => hour >= 3 && hour < 9;
/** Which face family an hour gets. His day starts at 9 am; from 9 pm until then the deck shows the night face. */
export const partOfDay = (hour) =>
  hour < 9 ? "night" : hour < 11 ? "dawn" : hour < 13 ? "day" : hour < 17 ? "afternoon" : hour < 21 ? "dusk" : "night";
export const hhmm = (d = new Date()) => d.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" });

const NS = "http://www.w3.org/2000/svg";
function svgEl(tag, attrs, parent) {
  const e = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
  parent?.appendChild(e);
  return e;
}

/** Builds an analog face; returns { el, set(tz, date) }. Night faces go dark like the macOS widget. */
export function analogClock() {
  const svg = svgEl("svg", { viewBox: "-50 -50 100 100", class: "analog" });
  svgEl("circle", { r: 48, class: "face" }, svg);
  for (let i = 0; i < 12; i++) {
    svgEl("rect", { x: -1.5, y: -44, width: 3, height: i % 3 ? 5 : 9, class: "tick", transform: `rotate(${i * 30})` }, svg);
  }
  const h = svgEl("line", { x1: 0, y1: 6, x2: 0, y2: -24, "stroke-width": 5, class: "hand" }, svg);
  const m = svgEl("line", { x1: 0, y1: 8, x2: 0, y2: -36, "stroke-width": 3.5, class: "hand" }, svg);
  const s = svgEl("line", { x1: 0, y1: 10, x2: 0, y2: -40, "stroke-width": 1.5, class: "sec" }, svg);
  svgEl("circle", { r: 2.8, class: "pin" }, svg);
  return {
    el: svg,
    set(tz, d = new Date()) {
      const p = zoneParts(tz, d);
      h.setAttribute("transform", `rotate(${(p.hour % 12) * 30 + p.minute / 2})`);
      m.setAttribute("transform", `rotate(${p.minute * 6 + p.second / 10})`);
      s.setAttribute("transform", `rotate(${p.second * 6})`);
      svg.classList.toggle("night", isNight(p.hour));
    },
  };
}

/** The 4-city strip from the macOS widget. Returns { el, update(date) }. */
export function worldClocks(size = "md") {
  const wrap = document.createElement("div");
  wrap.className = `world ${size}`;
  const items = WORLD.map(([city, tz]) => {
    const c = analogClock();
    const cell = document.createElement("div");
    cell.className = "world-cell";
    const name = Object.assign(document.createElement("div"), { className: "city", textContent: city });
    const time = Object.assign(document.createElement("div"), { className: "w-time num" });
    const day = Object.assign(document.createElement("div"), { className: "day" });
    const off = Object.assign(document.createElement("div"), { className: "off" });
    cell.append(c.el, name, time, day, off);
    wrap.append(cell);
    return { tz, c, time, day, off };
  });
  return {
    el: wrap,
    update(d = new Date()) {
      const local = offsetMinutes(LOCAL_TZ, d);
      const today = dayKey(zoneParts(LOCAL_TZ, d));
      for (const it of items) {
        it.c.set(it.tz, d);
        const p = zoneParts(it.tz, d), t = `${String(p.hour).padStart(2, "0")}:${String(p.minute).padStart(2, "0")}`;
        if (it.time.textContent !== t) it.time.textContent = t;
        const k = dayKey(zoneParts(it.tz, d));
        it.day.textContent = k === today ? "Today" : k > today ? "Tomorrow" : "Yesterday";
        const diff = offsetMinutes(it.tz, d) - local;
        it.off.textContent = relLabel(diff);
      }
    },
  };
}
