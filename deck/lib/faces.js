// Faces, after Apple HomeView: every screen sits on one flat colour and is inked in that colour's own tones.
// Pure functions only (no DOM), so contrast and the schedule are tested in Node. The shell writes tokens() onto <body>.
import { asleep, partOfDay } from "./time.js";

// face: the background. ink: the giant numerals (≥3:1). text: labels and body copy (≥4.5:1); defaults to ink.
// accent: HomeView's second ink — a luminous tint for highlights (today, ticks, location arrows, big labels). Decorative.
export const FACES = {
  // Paper: pale paper with one strong ink. Early morning.
  cream: { face: "#f3ede2", ink: "#e0542e", text: "#a3351a", accent: "#86b4e6" },
  // HomeView brights. Midday.
  coral: { face: "#c9452a", ink: "#ffe9df", text: "#ffffff", accent: "#ffb196" },
  sky: { face: "#5c9fe6", ink: "#0c2240", accent: "#d8ecff" },
  mint: { face: "#7dd892", ink: "#0d3a1c", accent: "#e4ffa3" },
  lemon: { face: "#f6d64a", ink: "#3a2c00", accent: "#fff5c2" },
  // Duo: a face, a contrasting ink, and a third hue. Afternoon.
  duoCream: { face: "#f1ebdf", ink: "#e24c25", text: "#a3351a", accent: "#7fb2e5" },
  duoLemon: { face: "#f6d64a", ink: "#2149c4", accent: "#ff7a5c" },
  // Evening (5 pm to 3 am, most of Devesh's working day): bright faces and pale papers with one bold ink. He picked
  // these on 2026-11-14; the dark jewel tones they replace felt murky.
  cobalt: { face: "#2a4fe0", ink: "#f6f1e4", text: "#ffffff", accent: "#ffd84a" },
  grape: { face: "#7250ee", ink: "#fff3d6", text: "#ffffff", accent: "#ffd166" },
  bubblegum: { face: "#f37bab", ink: "#5c0f33", accent: "#ffe0ec" },
  butter: { face: "#f5e6a8", ink: "#1f6b45", accent: "#ff8a5c" },
  lilac: { face: "#e9defa", ink: "#6a3df0", text: "#4a22c4", accent: "#ff9a76" },
  peach: { face: "#ffd3b5", ink: "#c8371f", text: "#8f2412", accent: "#7fb2e5" },
  duoCobalt: { face: "#f1ebdf", ink: "#2149c4", accent: "#ff7a5c" },
  raspberry: { face: "#cf2f63", ink: "#ffe6ee", text: "#ffffff", accent: "#ffb3c9" },
  lime: { face: "#c8f43a", ink: "#17300a", accent: "#ff5a36" }, // (white highlights vanish on lime)
  // Bedside: candle. Dim warm cream on warm black, quiet enough for a dark room while he sleeps.
  night: { face: "#0b0906", ink: "#cdbf9c", accent: "#7d7257" },
};

export const FAMILIES = {
  dawn: ["cream"],
  day: ["coral", "sky", "mint", "lemon"],
  afternoon: ["duoCream", "duoLemon"],
  dusk: ["cobalt", "butter", "grape", "peach", "lime", "raspberry", "lilac", "bubblegum", "duoCobalt"], // dark and light alternate
  night: ["night"],
};

// ---- colour maths (sRGB hex) ----
const rgb = (hex) => [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16));
const hex = (c) => "#" + c.map((v) => Math.round(Math.min(255, Math.max(0, v))).toString(16).padStart(2, "0")).join("");
/** a mixed toward b by t (0 = a, 1 = b). */
export const mix = (a, b, t) => hex(rgb(a).map((v, i) => v + (rgb(b)[i] - v) * t));
const lin = (v) => ((v /= 255) <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
export const luminance = (c) => { const [r, g, b] = rgb(c).map(lin); return 0.2126 * r + 0.7152 * g + 0.0722 * b; };
/** WCAG contrast ratio between two hex colours. */
export function contrast(a, b) {
  const [x, y] = [luminance(a), luminance(b)].sort((m, n) => n - m);
  return (x + 0.05) / (y + 0.05);
}
const rgba = (c, a) => `rgb(${rgb(c).join(" ")} / ${a})`;
function hsl2hex(h, s, l) {
  const k = (n) => (n + h / 30) % 12, a = s * Math.min(l, 1 - l);
  return hex([0, 8, 4].map((n) => 255 * (l - a * Math.max(-1, Math.min(k(n) - 3, 9 - k(n), 1)))));
}

/** Custom properties tokens() sets; the stylesheet must not read any other face colour. */
export const FACE_VARS = ["--face", "--ink", "--text", "--soft", "--accent", "--tile", "--press", "--ring", "--shadow", "--line", "--deep", "--on-deep", "--matte"];

/** The CSS custom properties every surface reads. */
export function tokens(f) {
  const text = f.text || f.ink;
  // secondary text: as far toward the face as it can go while still reading at 4.5:1
  let soft = text;
  for (let t = 0.4; t > 0; t -= 0.05) { const c = mix(text, f.face, t); if (contrast(c, f.face) >= 4.5) { soft = c; break; } }
  const l = luminance(f.face), paper = l > 0.6, dark = l < 0.12, night = f === FACES.night;
  // floating surfaces (voice pill, banner, toast): the face pushed dark enough for white text at 7:1
  let deep = mix(f.face, "#000000", dark ? 0.3 : 0.5);
  for (let t = 0.5; contrast(deep, "#ffffff") < 7 && t < 0.95; t += 0.05) deep = mix(f.face, "#000000", t);
  if (night) deep = "#1c1812";
  const accent = f.accent || mix(f.face, "#ffffff", 0.55); // cover faces: a luminous tint of the face
  const edge = night ? f.ink : "#ffffff";
  return {
    "--face": f.face, "--ink": f.ink, "--text": text, "--soft": soft, "--accent": accent,
    // glass: always a little lighter than the face (catching the light), with a lit top edge
    "--tile": night ? rgba(f.ink, 0.08) : rgba("#ffffff", paper ? 0.55 : dark ? 0.09 : 0.2),
    "--press": night ? rgba(f.ink, 0.16) : rgba("#ffffff", paper ? 0.8 : dark ? 0.16 : 0.32),
    "--ring": paper ? `inset 0 0 0 1px ${rgba(text, 0.08)}, inset 0 1px 0 rgb(255 255 255 / 0.9)`
      : `inset 0 0 0 1px ${rgba(edge, dark ? 0.1 : 0.24)}, inset 0 1px 0 ${rgba(edge, dark ? 0.16 : 0.45)}`,
    // light faces get a soft lift under tiles; dark ones don't need it (and shadows vanish on them anyway)
    "--shadow": l > 0.3 ? `0 1px 1px ${rgba(text, 0.06)}, 0 10px 22px -14px ${rgba(text, 0.45)}` : "0 0 0 0 transparent",
    "--line": rgba(text, 0.18),
    "--deep": deep, "--on-deep": night ? f.ink : "#ffffff",
    // the mount around album art: white on light faces, a pale tint of the ink on dark ones, dim at night
    "--matte": night ? rgba(f.ink, 0.35) : luminance(f.ink) > l ? mix(f.ink, "#ffffff", 0.35) : "#ffffff",
    "color-scheme": l > 0.35 ? "light" : "dark",
  };
}

/** Days since the epoch in local time, so the face changes at local midnight. */
const dayIndex = (d) => Math.floor((d.getTime() - d.getTimezoneOffset() * 60000) / 86400000);

/** The scheduled face for a moment: the family follows the part of day, the face within it rotates daily. */
export function scheduledFace(d = new Date()) {
  const slot = partOfDay(d.getHours());
  const fam = FAMILIES[slot];
  return { slot, name: fam[dayIndex(d) % fam.length] };
}

/**
 * A face made from album-art pixels (RGBA bytes): the most saturated hue family wins, then its lightness and ink are
 * set so labels read at 4.5:1. Returns null when there are no pixels.
 */
export function faceFromPixels(data) {
  if (!data?.length) return null;
  const bins = Array.from({ length: 12 }, () => ({ w: 0, r: 0, g: 0, b: 0 }));
  for (let i = 0; i + 2 < data.length; i += 4) {
    const r = data[i] / 255, g = data[i + 1] / 255, b = data[i + 2] / 255;
    const mx = Math.max(r, g, b), mn = Math.min(r, g, b), l = (mx + mn) / 2;
    const s = mx === mn ? 0 : (mx - mn) / (1 - Math.abs(2 * l - 1));
    if (s < 0.25 || l < 0.12 || l > 0.9) continue;
    const h = hue(r, g, b, mx, mn), k = bins[Math.floor(h / 30) % 12], w = s * s;
    k.w += w; k.r += r * w; k.g += g * w; k.b += b * w;
  }
  const best = bins.reduce((a, b) => (b.w > a.w ? b : a));
  if (!best.w) return { face: "#2a2a2e", ink: "#f4f4f5" }; // black, white or grey art: a quiet neutral
  const r = best.r / best.w, g = best.g / best.w, b = best.b / best.w;
  const h = Math.round(hue(r, g, b, Math.max(r, g, b), Math.min(r, g, b)));
  const lightFace = h >= 40 && h <= 180; // yellows and greens read best as light faces with dark ink
  let l = lightFace ? 0.6 : 0.5;
  const ink = lightFace ? hsl2hex(h, 0.7, 0.14) : hsl2hex(h, 0.9, 0.95);
  let face = hsl2hex(h, 0.62, l);
  for (let n = 0; contrast(face, ink) < 4.5 && n < 30; n++) face = hsl2hex(h, 0.62, (l += lightFace ? 0.02 : -0.02));
  return { face, ink };
}

/** A face from one brand colour ("E50914"): Netflix's red, YouTube's, … Same rules as a cover's colour. */
export function faceFromHex(hex) {
  const m = /^#?([0-9a-f]{6})$/i.exec(hex || "");
  if (!m) return null;
  const n = parseInt(m[1], 16);
  return faceFromPixels(new Uint8ClampedArray(Array(16).fill([n >> 16, (n >> 8) & 255, n & 255, 255]).flat()));
}

function hue(r, g, b, mx, mn) {
  if (mx === mn) return 0;
  const d = mx - mn;
  const h = mx === r ? ((g - b) / d) % 6 : mx === g ? (b - r) / d + 2 : (r - g) / d + 4;
  return (h * 60 + 360) % 360;
}

/**
 * The face to show. Home and Music take the cover's colour while music plays, also on the night face in the evening
 * (he works until 3 am). Only while he sleeps does the night face beat everything.
 * coverFace: a face from faceFromPixels, or null when the art couldn't be read.
 */
export function resolveFace({ date = new Date(), route = "home", playing = false, coverFace = null } = {}) {
  const s = scheduledFace(date);
  if (!asleep(date.getHours()) && playing && coverFace && (route === "home" || route === "music")) return { key: `cover:${coverFace.face}`, face: coverFace };
  return { key: s.name, face: FACES[s.name] };
}
