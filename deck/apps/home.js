import { h, html, icons } from "../lib/icons.js";
import { orb } from "./zoro.js";

export const TILES = [
  ["music", "Music"], ["clock", "Clock"], ["zoro", "Zoro"], ["dash", "Dashboard"],
  ["weather", "Weather"], ["world", "World Clock"], ["focus", "Focus"], ["apps", "Apps"],
];

export function mount(el) {
  el.append(h("div", { className: "grid" }, ...TILES.map(([name, label]) =>
    h("a", { className: `tile t-${name}`, href: `#/${name}` },
      h("span", { className: "tile-icon" }, name === "zoro" ? orb("sm") : html(icons[name])),
      h("span", { className: "tile-label", textContent: label })))));
}
