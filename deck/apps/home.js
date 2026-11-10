import { h, html, icons } from "../lib/icons.js";

export const TILES = [
  ["music", "Music"], ["clock", "Clock"], ["hermes", "Hermes"], ["dash", "Dashboard"],
  ["weather", "Weather"], ["calendar", "Calendar"], ["mac", "Mac"], ["apps", "Apps"],
];

export function mount(el) {
  el.append(h("div", { className: "grid" }, ...TILES.map(([name, label]) =>
    h("a", { className: `tile t-${name}`, href: `#/${name}` },
      h("span", { className: "tile-icon" }, html(icons[name])),
      h("span", { className: "tile-label", textContent: label })))));
}
