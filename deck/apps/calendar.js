import { h, html, icons } from "../lib/icons.js";

// ponytail: placeholder until the iCal feed lands (plan U11); then this lists calendar_upcoming events.
export function mount(el) {
  el.append(h("div", { className: "placeholder" }, html(icons.calendar),
    h("p", { textContent: "Calendar arrives with your Google Calendar link" })));
}
