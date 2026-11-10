import { h } from "../lib/icons.js";
import { LOCAL_TZ, analogClock, hhmm, longDate, worldClocks } from "../lib/time.js";

let face = 0; // remembered while the launcher runs

export function mount(el) {
  const big = analogClock({ numbers: true });
  const digital = h("div", { className: "c-digital" });
  const date = h("div", { className: "c-date" });
  const world = worldClocks("lg");
  const faces = [
    h("div", { className: "c-face" }, big.el, h("div", {}, digital, date)),
    h("div", { className: "c-face" }, world.el),
  ];
  const dots = h("div", { className: "dots" }, h("span"), h("span"));
  const root = h("div", { className: "clockapp" }, faces[0], faces[1], dots);
  el.append(root);

  const show = () => {
    faces.forEach((f, i) => (f.hidden = i !== face));
    [...dots.children].forEach((d, i) => d.classList.toggle("on", i === face));
  };
  root.onclick = () => { face = (face + 1) % faces.length; show(); };

  const tick = () => {
    const d = new Date();
    big.set(LOCAL_TZ, d);
    digital.textContent = hhmm(d);
    date.textContent = longDate(d);
    world.update(d);
  };
  show();
  tick();
  const t = setInterval(tick, 1000);
  return () => clearInterval(t);
}
