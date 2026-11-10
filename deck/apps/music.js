import { artBackdrop, h, html, icons } from "../lib/icons.js";
import { progressMs, refreshPlaylists, spotifyDo, state, subscribe, voice } from "../store.js";

export const mmss = (ms) => `${Math.floor(ms / 60000)}:${String(Math.floor(ms / 1000) % 60).padStart(2, "0")}`;

/** Transport row shared with the Dashboard. Returns { el, update(now) }. */
export function transport({ big = false, extras = true } = {}) {
  const btn = (act, label, icon, cls = "") =>
    h("button", { className: `tbtn ${cls}`, ariaLabel: label, onclick: () => spotifyDo(act) }, html(icon));
  const toggle = btn("toggle", "Play or pause", icons.play, "main");
  const shuffle = h("button", { className: "tbtn sm", ariaLabel: "Shuffle" }, html(icons.shuffle));
  shuffle.onclick = () => spotifyDo("shuffle", { value: !state.spotify?.now?.shuffle });
  const vol = h("input", { type: "range", min: 0, max: 100, className: "vol", ariaLabel: "Volume" });
  vol.onchange = () => spotifyDo("volume", { value: +vol.value });
  const el = h("div", { className: `transport${big ? " big" : ""}` },
    extras ? shuffle : null, btn("previous", "Previous", icons.prev), toggle, btn("next", "Next", icons.next),
    extras ? h("div", { className: "volwrap" }, html(icons.volume), vol) : null);
  return {
    el,
    update(now) {
      toggle.replaceChildren(html(now?.is_playing ? icons.pause : icons.play));
      shuffle.classList.toggle("on", !!now?.shuffle);
      if (now?.device?.volume != null && document.activeElement !== vol) vol.value = now.device.volume;
    },
  };
}

export function connectPrompt() {
  return h("div", { className: "connect" },
    html(icons.headphones),
    h("p", { className: "connect-title", textContent: "Connect Spotify" }),
    h("p", { textContent: "Log in with your email and password to control music on your Mac." }),
    h("a", { className: "btn-primary", href: "/spotify/login", textContent: "Connect" }));
}

/** Playlist covers you can tap to start; used by the player shelf and the empty state. */
export function playlistCards(list, cls) {
  return list.map((p) =>
    h("button", { className: cls, onclick: () => spotifyDo("play", { uri: p.uri }) },
      p.image ? h("img", { src: p.image, alt: "" }) : h("span", { className: "pl-blank" }, html(icons.music)),
      h("span", { className: "pl-name", textContent: p.name })));
}

export function mount(el) {
  const bg = artBackdrop();
  const art = h("img", { className: "art-lg", alt: "" });
  const title = h("div", { className: "m-title" });
  const artist = h("div", { className: "m-artist" });
  const device = h("div", { className: "m-device" });
  const fill = h("span");
  const pos = h("span"), dur = h("span");
  const tr = transport({ big: true });
  const shelf = h("div", { className: "shelf" });
  const player = h("div", { className: "music" },
    art,
    h("div", { className: "m-meta" },
      device, title, artist,
      h("div", { className: "bar" }, fill), h("div", { className: "times" }, pos, dur),
      tr.el,
      h("div", { className: "shelf-head", textContent: "Your playlists" }), shelf));
  // Nothing playing: no empty art box or dead controls, just a way to start something.
  const idleShelf = h("div", { className: "idle-shelf" });
  const idle = h("div", { className: "music-idle", hidden: true },
    h("div", { className: "idle-head" },
      h("div", {},
        h("div", { className: "mono dim", textContent: "Music" }),
        h("div", { className: "idle-title", textContent: "Nothing playing" }),
        h("div", { className: "idle-sub", textContent: "Pick a playlist — it plays on your Mac." })),
      h("button", { className: "btn-ghost", onclick: () => voice.talk() }, html(icons.mic), "Ask Zoro")),
    idleShelf);
  el.append(bg.el, player, idle);

  let shelfKey = "", idleKey = "";
  const render = (s) => {
    if (s.spotify && !s.spotify.connected) { bg.set(null); idle.hidden = true; return player.replaceChildren(connectPrompt()); }
    const np = s.spotify?.now;
    const playing = !!np?.title;
    player.hidden = !playing;
    idle.hidden = playing;
    const key = s.playlists.map((p) => p.uri).join();
    if (!playing) {
      bg.set(null);
      if (key !== idleKey) {
        idleKey = key;
        idleShelf.replaceChildren(...(s.playlists.length ? playlistCards(s.playlists, "pl-lg")
          : [h("div", { className: "empty", textContent: "Your playlists will show up here." })]));
      }
      return;
    }
    bg.set(np?.art);
    title.textContent = np?.title || "Nothing playing";
    artist.textContent = np?.artist || s.spotify?.error || "Open Spotify on your Mac";
    device.textContent = np?.device?.name ? `Playing on ${np.device.name}` : "";
    if (np?.art) { if (art.src !== np.art) art.src = np.art; } else art.removeAttribute("src");
    tr.update(np);
    if (key !== shelfKey) {
      shelfKey = key;
      shelf.replaceChildren(...playlistCards(s.playlists, "pl"));
    }
  };
  const tick = () => {
    const np = state.spotify?.now;
    const ms = progressMs();
    fill.style.width = np?.duration_ms ? `${(ms / np.duration_ms) * 100}%` : "0";
    pos.textContent = np ? mmss(ms) : "";
    dur.textContent = np ? mmss(np.duration_ms) : "";
  };
  const off = subscribe(render);
  if (!state.playlists.length) refreshPlaylists();
  tick();
  const t = setInterval(tick, 1000);
  return () => { off(); clearInterval(t); };
}
