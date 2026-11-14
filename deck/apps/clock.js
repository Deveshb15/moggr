import { h } from "../lib/icons.js";
import { SKINS, swipeTo } from "../lib/skins.js";
import { subscribe } from "../store.js";

const KEY = "moggr.clockSkin";
const load = () => { try { return Math.max(0, SKINS.findIndex((s) => s.id === localStorage.getItem(KEY))); } catch { return 0; } };

export function mount(el) {
  let index = load();
  let skin = null;
  let info = "", city = null;
  const stage = h("div", { className: "clock-stage" });
  const dots = h("div", { className: "pager" }, ...SKINS.map(() => h("span")));
  const root = h("div", { className: "clockapp" }, stage, dots);
  el.append(root);

  const show = () => {
    skin = SKINS[index].make();
    stage.replaceChildren(skin.el);
    skin.set(new Date());
    skin.info(info);
    skin.weather?.(city);
    [...dots.children].forEach((d, i) => d.classList.toggle("on", i === index));
    try { localStorage.setItem(KEY, SKINS[index].id); } catch {}
  };

  // Swipe left/right to change skins.
  let x0 = null;
  root.addEventListener("pointerdown", (e) => (x0 = e.clientX));
  root.addEventListener("pointerup", (e) => {
    if (x0 == null) return;
    const next = swipeTo(index, e.clientX - x0);
    x0 = null;
    if (next !== index) { index = next; show(); }
  });

  const off = subscribe((s) => {
    const c = s.weather?.cities?.[0];
    info = c ? `${c.city} · ${c.temp}° ${c.label}` : "";
    city = c || null;
    skin?.info(info);
    skin?.weather?.(city);
  });
  show();
  const t = setInterval(() => document.hidden || skin.set(new Date()), 1000); // nothing to draw while hidden (another app, screen off)
  return () => { off(); clearInterval(t); };
}
