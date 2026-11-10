import { h, html, icons } from "../lib/icons.js";
import { orb } from "./zoro.js";

export const TILES = [
  ["music", "Music"], ["clock", "Clock"], ["zoro", "Zoro"], ["dash", "Dashboard"],
  ["weather", "Weather"], ["world", "World"], ["focus", "Focus"], ["apps", "Android"],
];

// The app grid, opened from the dock. Home itself is just the clock.
export function mount(el) {
  el.append(h("div", { className: "launcher" }, ...TILES.map(([name, label]) =>
    h("a", { className: "tile", href: `#/${name}` },
      h("span", { className: "tile-icon" }, name === "zoro" ? orb("sm") : html(icons[name])),
      h("span", { className: "tile-label", textContent: label })))));
}
