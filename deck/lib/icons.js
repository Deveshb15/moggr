import { icons as doo } from "./dooicons.js";

// dooicons has no previous/next-track icons; these match its 24px, 2px round-stroke style.
const skip = (d) =>
  `<svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24"><path fill="currentColor" stroke="currentColor" stroke-width="2" stroke-linejoin="round" d="${d}"/></svg>`;

export const icons = {
  ...doo,
  prev: skip("M18 6.5v11a1 1 0 0 1-1.55.83L8.5 13.1a1.3 1.3 0 0 1 0-2.2l7.95-5.23A1 1 0 0 1 18 6.5ZM6 6v12"),
  next: skip("M6 6.5v11a1 1 0 0 0 1.55.83l7.95-5.23a1.3 1.3 0 0 0 0-2.2L7.55 5.67A1 1 0 0 0 6 6.5ZM18 6v12"),
};

/** Element from trusted static markup (icons only; never pass user data here). */
export function html(markup) {
  const t = document.createElement("template");
  t.innerHTML = markup.trim();
  return t.content.firstElementChild;
}

export function h(tag, props = {}, ...children) {
  const e = Object.assign(document.createElement(tag), props);
  e.append(...children.filter((c) => c != null));
  return e;
}

/** Background image layer that blurs the current album art behind a screen. */
export function artBackdrop() {
  const img = h("img", { className: "backdrop-img", alt: "" });
  const el = h("div", { className: "backdrop" }, img);
  return {
    el,
    set(url) {
      if (url) { if (img.src !== url) img.src = url; el.classList.add("on"); }
      else el.classList.remove("on");
    },
  };
}
