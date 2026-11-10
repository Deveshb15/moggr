import { h, html, icons } from "../lib/icons.js";
import { ask, subscribe } from "../store.js";

export function mount(el) {
  const list = h("div", { className: "transcript" });
  const input = h("input", { className: "ask-input", placeholder: "Ask Hermes…", autocomplete: "off" });
  const status = h("div", { className: "h-status" });
  const form = h("form", { className: "ask" }, input);
  form.onsubmit = async (e) => {
    e.preventDefault();
    const text = input.value.trim();
    if (text && (await ask(text))) input.value = "";
  };
  el.append(h("div", { className: "hermes" },
    h("div", { className: "h-head" }, h("span", { className: "h-mark" }, html(icons.hermes)), status), list, form));

  const off = subscribe((s) => {
    status.textContent = s.busy ? "Thinking…" : "Say “hey jarvis” — voice is coming next";
    status.classList.toggle("busy", s.busy);
    list.replaceChildren(...(s.transcript.length
      ? s.transcript.map((m) => h("div", { className: `msg ${m.role}`, textContent: m.text }))
      : [h("div", { className: "empty", textContent: "Ask anything — “play some lo-fi on my Mac”" })]));
    list.scrollTop = list.scrollHeight;
  });
  return off;
}
