import { h } from "../lib/icons.js";
import { worldClocks } from "../lib/time.js";

// The macOS-style four-city world clock, full screen.
export function mount(el) {
  const world = worldClocks("lg");
  el.append(h("div", { className: "worldapp" }, world.el));
  world.update();
  const t = setInterval(() => document.hidden || world.update(), 1000); // nothing to draw while hidden (another app, screen off)
  return () => clearInterval(t);
}
