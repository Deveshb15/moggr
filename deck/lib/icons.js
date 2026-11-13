import { icons as doo } from "./dooicons.js";

// dooicons has no previous/next-track icons; these match its 24px, 2px round-stroke style.
const skip = (d) =>
  `<svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24"><path fill="currentColor" stroke="currentColor" stroke-width="2" stroke-linejoin="round" d="${d}"/></svg>`;

// Stroke glyphs dooicons lacks (search, queue, repeat, like, speaker), in the same 24px, 2px round style.
const line = (d, fill = "none") =>
  `<svg xmlns="http://www.w3.org/2000/svg" fill="none" viewBox="0 0 24 24"><path stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" stroke-width="2" fill="${fill}" d="${d}"/></svg>`;
const HEART = "M12 20s-7.5-4.6-9.2-9.3C1.7 7.6 3.6 4.5 6.8 4.5c2 0 3.6 1.2 5.2 3 1.6-1.8 3.2-3 5.2-3 3.2 0 5.1 3.1 4 6.2C19.5 15.4 12 20 12 20Z";

export const icons = {
  ...doo,
  search: line("m20 20-4.35-4.35M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 0 1 15 0Z"),
  list: line("M4 6h11M4 12h11M4 18h7m8-6v6m0 0a2 2 0 1 1-2-2 2 2 0 0 1 2 2Zm0-6V6l2 1"),
  repeat: line("M17 3l3 3-3 3M4 11V9a3 3 0 0 1 3-3h13M7 21l-3-3 3-3m13-2v2a3 3 0 0 1-3 3H4"),
  repeatOne: line("M17 3l3 3-3 3M4 11V9a3 3 0 0 1 3-3h13M7 21l-3-3 3-3m13-2v2a3 3 0 0 1-3 3H4M11.5 10.5 13 9.5v5"),
  heart: line(HEART),
  heartFill: line(HEART, "currentColor"),
  speaker: line("M7 3h10a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2Zm8 11a3 3 0 1 1-6 0 3 3 0 0 1 6 0ZM12 7h.01"),
  back: line("m15 18-6-6 6-6"),
  plus: line("M12 5v14M5 12h14"),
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
