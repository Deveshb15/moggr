import { h } from "../lib/icons.js";
import { native, toast } from "../store.js";

const PINS = "moggr.pins";
export const getPins = () => { try { return JSON.parse(localStorage.getItem(PINS)) || []; } catch { return []; } };

/** Pin or unpin an app in the dock (max 3, newest first). */
export function togglePin(pins, app) {
  return pins.some((p) => p.pkg === app.pkg) ? pins.filter((p) => p.pkg !== app.pkg) : [app, ...pins].slice(0, 3);
}

export function launch(pkg) {
  native?.haptic();
  if (!native?.launch(pkg)) toast("Couldn't open that app");
}

export function mount(el) {
  if (!native) {
    el.append(h("div", { className: "placeholder" }, h("p", { textContent: "Android apps open from the moggr launcher" })));
    return;
  }
  let list = [];
  try { list = JSON.parse(native.apps()); } catch {}
  el.append(h("div", { className: "applist" }, ...list.map((a) => {
    const b = h("button", { className: "app" }, h("img", { src: a.icon, alt: "" }), h("span", { textContent: a.label }));
    let held;
    b.onpointerdown = () => (held = setTimeout(() => {
      held = null;
      const pins = togglePin(getPins(), { pkg: a.pkg, label: a.label, icon: a.icon });
      try { localStorage.setItem(PINS, JSON.stringify(pins)); } catch {}
      window.dispatchEvent(new Event("moggr:pins"));
      toast(pins.some((p) => p.pkg === a.pkg) ? `${a.label} pinned to dock` : `${a.label} unpinned`);
    }, 600));
    b.onpointerup = () => { if (held) { clearTimeout(held); launch(a.pkg); } };
    b.onpointerleave = () => clearTimeout(held);
    return b;
  })), h("p", { className: "hint", textContent: "Long-press an app to pin it to the dock." }));
}
