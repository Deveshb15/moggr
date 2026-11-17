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

const isDayHour = (hhmm) => { const hr = +hhmm.slice(0, 2); return hr >= 6 && hr < 18; };

// Two cities side by side, split by a hairline: where the phone is (when known), then home. Black and white only.
export function mount(el) {
  const root = h("div", { className: "weather" });
  el.append(root);
  let shown;
  return subscribe((s) => {
    if (s.weather === shown && shown) return; // a new object arrives only when the weather refreshes
    shown = s.weather;
    const cities = (s.weather?.cities || []).slice(0, 2); // the server also sends Mumbai for Zoro; two fit
    root.classList.toggle("stale", !!s.weather?.stale);
    root.replaceChildren(...(cities.length ? cities.map((c) =>
      h("div", { className: "w-city" },
        h("div", { className: "w-top" },
          h("div", {},
            h("div", { className: "mono dim", textContent: c.here && c.city !== "Here" ? `${c.city} · Here` : c.city }),
            h("div", { className: "w-temp", textContent: `${c.temp}°` }),
            h("div", { className: "w-label", textContent: c.label }),
            h("div", { className: "w-hilo mono dim", textContent: `H ${c.hi}°  ·  L ${c.lo}°` + (c.aqi != null ? `  ·  AQI ${c.aqi} ${c.aqi_label}` : "") })),
          h("span", { className: "w-icon" }, html(wxIcon(c.label, c.is_day)))),
        h("div", { className: "w-hours" }, ...(c.hourly || []).slice(0, 6).map((hr, i) =>
          h("div", { className: "w-hour" },
            h("span", { className: "mono", textContent: i ? hr.time : "Now" }),
            html(wxIcon(hr.label, isDayHour(hr.time))),
            h("b", { textContent: `${hr.temp}°` })))))) : [h("div", { className: "empty", textContent: "Loading weather…" })]));
  });
}
