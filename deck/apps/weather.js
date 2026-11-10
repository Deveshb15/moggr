import { h, html, icons } from "../lib/icons.js";
import { subscribe } from "../store.js";

/** dooicons glyph for a weather label from the server. */
export function wxIcon(label, isDay = true) {
  return {
    Clear: isDay ? icons.sun : icons.moon,
    "Partly cloudy": isDay ? icons.cloudsun : icons.cloudmoon,
    Cloudy: icons.cloud, Fog: icons.fog, Drizzle: icons.rain, Rain: icons.rain, Snow: icons.snow, Storm: icons.storm,
  }[label] || icons.cloud;
}

/** Card tint by condition and time of day. */
export const wxTone = (c) => (!c.is_day ? "night" : ["Rain", "Drizzle", "Storm"].includes(c.label) ? "rain"
  : ["Cloudy", "Fog"].includes(c.label) ? "cloud" : "day");

export function mount(el) {
  const root = h("div", { className: "weather" });
  el.append(root);
  return subscribe((s) => {
    const cities = s.weather?.cities || [];
    root.classList.toggle("stale", !!s.weather?.stale);
    root.replaceChildren(...(cities.length ? cities.map((c) =>
      h("div", { className: `w-city tone-${wxTone(c)}` },
        h("div", { className: "w-top" },
          h("div", {}, h("div", { className: "w-name", textContent: c.city }), h("div", { className: "w-temp", textContent: `${c.temp}°` })),
          h("span", { className: "w-icon" }, html(wxIcon(c.label, c.is_day)))),
        h("div", { className: "w-label", textContent: `${c.label}  ·  H ${c.hi}°  L ${c.lo}°` }),
        h("div", { className: "w-hours" }, ...(c.hourly || []).slice(0, 6).map((hr, i) =>
          h("div", { className: "w-hour" },
            h("span", { textContent: i ? hr.time.slice(0, 2) : "Now" }),
            html(wxIcon(hr.label, +hr.time.slice(0, 2) >= 6 && +hr.time.slice(0, 2) < 18)),
            h("b", { textContent: `${hr.temp}°` })))))) : [h("div", { className: "empty", textContent: "Loading weather…" })]));
  });
}
