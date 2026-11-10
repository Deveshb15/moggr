import { h, html, icons } from "../lib/icons.js";
import { ask, subscribe } from "../store.js";

/** Zoro's mark: a soft monochrome orb that breathes, and pulses while thinking. */
export const orb = (size = "md") => h("div", { className: `orb orb-${size}` }, h("span"));

const SUGGESTIONS = ["Play some lo-fi on my Mac", "What's the weather in Mumbai?", "Skip this song"];

export function mount(el) {
  const list = h("div", { className: "transcript" });
  const input = h("input", { className: "ask-input", placeholder: "Message Zoro", autocomplete: "off" });
  const send = h("button", { className: "send", ariaLabel: "Send", type: "submit" }, html(icons.send));
  const status = h("div", { className: "z-status" });
  const mark = orb("lg");
  const form = h("form", { className: "ask" }, input, send);
  const submit = async (text) => { if (text && (await ask(text))) input.value = ""; };
  form.onsubmit = (e) => { e.preventDefault(); submit(input.value.trim()); };

  el.append(h("div", { className: "zoro" },
    h("div", { className: "z-side" }, mark, h("div", { className: "z-name", textContent: "Zoro" }), status),
    h("div", { className: "z-chat" }, list, form)));

  return subscribe((s) => {
    mark.classList.toggle("busy", s.busy);
    status.textContent = s.busy ? "Thinking…" : "Say “Zoro” — voice is coming next";
    list.replaceChildren(...(s.transcript.length
      ? s.transcript.map((m) => h("div", { className: `msg ${m.role}`, textContent: m.text }))
      : [h("div", { className: "z-empty" },
          h("p", { textContent: "Ask me anything, or try:" }),
          ...SUGGESTIONS.map((q) => h("button", { className: "chip", textContent: q, onclick: () => submit(q) })))]));
    list.scrollTop = list.scrollHeight;
  });
}
