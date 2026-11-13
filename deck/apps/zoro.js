import { h, html, icons } from "../lib/icons.js";
import { ask, subscribe, voice } from "../store.js";

/** Zoro's mark: a soft monochrome orb that breathes, and pulses while thinking. */
export const orb = (size = "md") => h("div", { className: `orb orb-${size}` }, h("span"));

const SUGGESTIONS = ["Play some lo-fi on my Mac", "What's the weather in Mumbai?", "Skip this song"];

export function mount(el) {
  const list = h("div", { className: "transcript" });
  const input = h("input", { className: "ask-input", placeholder: "Message Zoro", autocomplete: "off" });
  const send = h("button", { className: "send", ariaLabel: "Send", type: "submit" }, html(icons.send));
  const status = h("div", { className: "z-status" });
  const mark = orb("lg");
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
    mark.classList.toggle("busy", s.busy || v === "thinking");
    mark.classList.toggle("listening", v === "listening");
    mark.classList.toggle("speaking", v === "speaking");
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
