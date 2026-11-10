import { h } from "../lib/icons.js";
import { subscribe } from "../store.js";

export function mount(el) {
  const root = h("div", { className: "weather" });
  el.append(root);
  return subscribe((s) => {
    const cities = s.weather?.cities || [];
    root.classList.toggle("stale", !!s.weather?.stale);
    root.replaceChildren(...(cities.length ? cities.map((c) =>
      h("div", { className: "w-city" },
        h("div", { className: "w-name", textContent: c.city }),
        h("div", { className: "w-temp", textContent: `${c.temp}°` }),
        h("div", { className: "w-label", textContent: `${c.label} · H ${c.hi}° L ${c.lo}°` }),
        h("div", { className: "w-hours" }, ...(c.hourly || []).map((hr) =>
          h("div", { className: "w-hour" }, h("span", { textContent: hr.time.slice(0, 2) }),
            h("b", { textContent: `${hr.temp}°` })))))) : [h("div", { className: "empty", textContent: "Loading weather…" })]));
  });
}
