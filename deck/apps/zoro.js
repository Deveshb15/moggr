import { h, html, icons } from "../lib/icons.js";
import { ask, subscribe, voice } from "../store.js";

/** Zoro's face: two pill eyes in the face's ink. Still while idle; they only move while Zoro listens, thinks or talks. */
export const eyes = (size = "md") => h("div", { className: `eyes eyes-${size}` }, h("i"), h("i"));

/** Expression for a voice state. Busy (a typed question in flight) thinks too. */
export const eyesState = (v, busy = false) =>
  v === "listening" || v === "speaking" || v === "thinking" ? v : busy ? "thinking" : "idle";

const EXPRESSIONS = ["listening", "thinking", "speaking"];
/** Show an expression on eyes built by eyes(). */
export function setEyes(el, state) {
  for (const x of EXPRESSIONS) el.classList.toggle(x, x === state);
}
/**
 * A one-shot reaction on an event, never on a timer, so an idle deck draws nothing:
 * "wake" (eyes spring open), "happy" (a ^ ^ squint after an answer) or "blink".
 */
export function react(el, kind = "blink", ms = kind === "happy" ? 1400 : 700) {
  el.classList.remove("wake", "happy", "blink");
  void el.offsetWidth; // restart the animation
  el.classList.add(kind);
  clearTimeout(el._react);
  el._react = setTimeout(() => el.classList.remove(kind), ms);
}

/** How wide the eyes open while listening (0..1), from a mic level relative to the room's floor. */
export const openness = (rms, floor) => Math.min(1, Math.max(0, (rms - floor * 1.5) / (floor * 6 + 0.02)));

const SUGGESTIONS = ["Play some lo-fi on my Mac", "What's the weather in Mumbai?", "Skip this song"];

export function mount(el) {
  const list = h("div", { className: "transcript" });
  const input = h("input", { className: "ask-input", placeholder: "Message Zoro", autocomplete: "off" });
  const send = h("button", { className: "send", ariaLabel: "Send", type: "submit" }, html(icons.send));
  const status = h("div", { className: "z-status" });
  const mark = eyes("lg");
  mark.onclick = () => voice.talk();
  mark.setAttribute("role", "button");
  mark.setAttribute("aria-label", "Talk to Zoro");
  const form = h("form", { className: "ask" }, input, send);
  const submit = async (text) => { if (text && (await ask(text))) input.value = ""; };
  form.onsubmit = (e) => { e.preventDefault(); submit(input.value.trim()); };

  el.append(h("div", { className: "zoro" },
    h("div", { className: "z-side" }, mark, h("div", { className: "z-name", textContent: "Zoro" }), status),
    h("div", { className: "z-chat" }, list, form)));

  let shownKey;
  return subscribe((s) => {
    const v = s.voice.state;
    setEyes(mark, eyesState(v, s.busy));
    status.textContent = { listening: "Listening…", thinking: "Thinking…", speaking: "Speaking — tap to stop" }[v]
      || (s.busy ? "Thinking…" : "Say “Hey Zoro” or tap me");
    // Rebuild the transcript only when it changed, not on every Spotify poll.
    const t = s.transcript, key = `${t.length}|${t[0]?.text}|${t.at(-1)?.role}|${t.at(-1)?.text}`;
    if (key === shownKey) return;
    shownKey = key;
    list.replaceChildren(...(s.transcript.length
      ? s.transcript.map((m) => h("div", { className: `msg ${m.role}`, textContent: m.text }))
      : [h("div", { className: "z-empty" },
          h("p", { textContent: "Ask me anything, or try:" }),
          ...SUGGESTIONS.map((q) => h("button", { className: "chip", textContent: q, onclick: () => submit(q) })))]));
    list.scrollTop = list.scrollHeight;
  });
}
