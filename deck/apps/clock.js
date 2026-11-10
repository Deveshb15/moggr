import { h } from "../lib/icons.js";
import { SKINS, swipeTo } from "../lib/skins.js";

const KEY = "moggr.clockSkin";
const load = () => { try { return Math.max(0, SKINS.findIndex((s) => s.id === localStorage.getItem(KEY))); } catch { return 0; } };

export function mount(el) {
  let index = load();
  let skin = null;
  const stage = h("div", { className: "clock-stage" });
  const name = h("div", { className: "skin-name" });
  const dots = h("div", { className: "pager" }, ...SKINS.map(() => h("span")));
  const root = h("div", { className: "clockapp" }, stage, h("div", { className: "clock-foot" }, name, dots));
  el.append(root);

  const show = () => {
    skin = SKINS[index].make();
    stage.replaceChildren(skin.el);
    skin.set(new Date());
    root.dataset.skin = SKINS[index].id;
    name.textContent = SKINS[index].name;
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

  show();
  const t = setInterval(() => skin.set(new Date()), 1000);
  return () => clearInterval(t);
}
