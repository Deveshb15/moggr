import { h, html, icons } from "../lib/icons.js";

// ponytail: buttons stay disabled until the Mac companion exists (plan U8–U10).
const BUTTONS = ["Volume −", "Mute", "Volume +", "Focus", "Lock", "Sleep display"];

export function mount(el) {
  el.append(h("div", { className: "macapp" },
    h("div", { className: "mac-grid" }, ...BUTTONS.map((b) => h("button", { className: "mac-btn", disabled: true, textContent: b }))),
    h("div", { className: "mac-note" }, html(icons.mac), h("span", { textContent: "Install the Mac companion to enable these" }))));
}
