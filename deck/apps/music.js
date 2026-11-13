import { artBackdrop, h, html, icons } from "../lib/icons.js";
import { api, native, post, progressMs, refreshPlaylists, spotifyDo, spotifyView, state, subscribe, toast, voice } from "../store.js";

export const mmss = (ms) => `${Math.floor(ms / 60000)}:${String(Math.floor(ms / 1000) % 60).padStart(2, "0")}`;

const REPEAT_NEXT = { off: "context", context: "track", track: "off" };
const REPEAT_LABEL = { off: "Off", context: "All", track: "One" };

/** Transport row shared with Home and the panels' mini player. Returns { el, update(now) }. */
export function transport({ big = false, extras = true } = {}) {
  const btn = (act, label, icon, cls = "") =>
    h("button", { className: `tbtn ${cls}`, ariaLabel: label, onclick: () => spotifyDo(act) }, html(icon));
  const toggle = btn("toggle", "Play or pause", icons.play, "main");
  const shuffle = h("button", { className: "tbtn sm", ariaLabel: "Shuffle" }, html(icons.shuffle));
  shuffle.onclick = () => spotifyDo("shuffle", { value: !state.spotify?.now?.shuffle });
  const repeat = h("button", { className: "tbtn sm", ariaLabel: "Repeat: Off" }, html(icons.repeat));
  repeat.onclick = () => spotifyDo("repeat", { value: REPEAT_NEXT[state.spotify?.now?.repeat] || "context" });
  const vol = h("input", { type: "range", min: 0, max: 100, className: "vol", ariaLabel: "Volume" });
  const pct = h("span", { className: "volpct" });
  const showVol = () => { pct.textContent = `${vol.value}%`; vol.ariaValueText = `${vol.value} percent`; };
  vol.oninput = showVol;
  vol.onchange = () => spotifyDo("volume", { value: +vol.value });
  const el = h("div", { className: `transport${big ? " big" : ""}` },
    extras ? shuffle : null, btn("previous", "Previous", icons.prev), toggle, btn("next", "Next", icons.next),
    extras ? repeat : null,
    extras ? h("div", { className: "volwrap" }, html(icons.volume), vol, pct) : null);
  let playing, rep;
  return {
    el,
    update(now) {
      if (playing !== !!now?.is_playing) { playing = !!now?.is_playing; toggle.replaceChildren(html(playing ? icons.pause : icons.play)); }
      shuffle.classList.toggle("on", !!now?.shuffle);
      shuffle.ariaPressed = String(!!now?.shuffle);
      const r = now?.repeat || "off";
      if (r !== rep) {
        rep = r;
        repeat.replaceChildren(html(r === "track" ? icons.repeatOne : icons.repeat));
        repeat.classList.toggle("on", r !== "off");
        repeat.ariaPressed = String(r !== "off");
        repeat.ariaLabel = `Repeat: ${REPEAT_LABEL[r]}`;
      }
      if (now?.device?.volume != null && document.activeElement !== vol) { vol.value = now.device.volume; showVol(); }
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

/** Whether the playlist shelf was swiped away; kept across visits and reloads (storage may be unavailable). */
const SHELF = "moggr.shelfHidden";
export function savedShelf(storage = globalThis.localStorage) {
  try { return storage?.getItem(SHELF) === "1"; } catch { return false; }
}
const saveShelf = (on) => { try { localStorage.setItem(SHELF, on ? "1" : "0"); } catch {} };

/** Search results in the order the panel lists them. */
export const GROUPS = [["track", "Songs"], ["album", "Albums"], ["artist", "Artists"], ["playlist", "Playlists"]];
export const grouped = (results) =>
  GROUPS.map(([kind, label]) => [label, results.filter((r) => r.kind === kind)]).filter(([, rows]) => rows.length);

/** What a tapped search result plays: a song plays inside its album, so the album carries on after it. */
export function playBody(it) {
  if (it.kind !== "track") return { uri: it.uri };
  const show = { title: it.name, artist: it.sub, art: it.image };
  return it.context_uri ? { uri: it.context_uri, offset: it.uri, ...show } : { uri: it.uri, ...show };
}

let closeOpen = null; // closes the open panel, if any
/** Android back: close an open panel first, and only then leave Music. */
export function back() {
  if (!closeOpen) return false;
  closeOpen();
  return true;
}

const thumb = (src) => (src ? h("img", { className: "thumb", src, alt: "" }) : h("span", { className: "thumb pl-blank" }, html(icons.music)));
const msg = (text) => h("div", { className: "panel-msg", textContent: text });
const say = (box, text) => box.replaceChildren(msg(text));
const rowText = (name, sub) => h("span", { className: "row-text" },
  h("span", { className: "row-name", textContent: name }), h("span", { className: "row-sub", textContent: sub || "" }));

export function mount(el) {
  const bg = artBackdrop();
  const art = h("img", { className: "art-lg", alt: "" });

  // ---- player ----
  const deviceName = h("span", { className: "m-device-name" });
  const deviceChip = h("button", { className: "chip m-device", ariaLabel: "Choose speaker" }, html(icons.speaker), deviceName);
  const like = h("button", { className: "tbtn sm like", ariaLabel: "Like" }, html(icons.heart));
  const searchBtn = h("button", { className: "tbtn sm", ariaLabel: "Search Spotify" }, html(icons.search));
  const upBtn = h("button", { className: "chip m-up", ariaLabel: "Up next" }, html(icons.list), "Up next");
  const top = h("div", { className: "m-top" }, deviceChip, h("div", { className: "m-spacer" }), like, searchBtn, upBtn);
  const title = h("div", { className: "m-title" });
  const artist = h("div", { className: "m-artist" });
  const next = h("div", { className: "m-next" });
  const fill = h("span");
  const pos = h("span"), dur = h("span");
  const seek = h("input", { type: "range", className: "seek", min: 0, max: 1, step: 1000, value: 0, ariaLabel: "Seek" });
  const seekWrap = h("div", { className: "seekwrap" }, h("div", { className: "bar" }, fill), h("div", { className: "times" }, pos, dur), seek);
  const tr = transport({ big: true });
  const shelfToggle = h("button", { className: "shelf-toggle", ariaExpanded: "true" });
  const shelf = h("div", { className: "shelf" });
  const shelfWrap = h("div", { className: "shelf-wrap" }, shelf);
  const meta = h("div", { className: "m-meta" }, top, title, artist, next, seekWrap, tr.el, shelfToggle, shelfWrap);
  const banner = h("div", { className: "m-banner", role: "status", hidden: true });
  const right = h("div", { className: "m-right" }, banner, meta);
  const player = h("div", { className: "music" }, art, right);

  // ---- nothing playing: no empty art box or dead controls, just ways to start something ----
  const idleShelf = h("div", { className: "idle-shelf" });
  const idleSub = h("div", { className: "idle-sub", role: "status" });
  const idleReconnect = h("a", { className: "btn-primary", href: "/spotify/login", textContent: "Reconnect Spotify", hidden: true });
  const idleSearch = h("button", { className: "btn-ghost" }, html(icons.search), "Search");
  const idleHead = h("div", { className: "idle-head" },
    h("div", {},
      h("div", { className: "mono dim", textContent: "Music" }),
      h("div", { className: "idle-title", textContent: "Nothing playing" }),
      idleSub, idleReconnect),
    h("div", { className: "idle-actions" }, idleSearch,
      h("button", { className: "btn-ghost", onclick: () => voice.talk() }, html(icons.mic), "Ask Zoro")));
  const idleBody = h("div", { className: "idle-body" }, idleHead, idleShelf);
  const idle = h("div", { className: "music-idle", hidden: true }, idleBody);
  const connect = h("div", { className: "music-connect", hidden: true }, connectPrompt());
  el.append(bg.el, player, idle, connect);

  // ---- shelf: swipe it down (or tap the toggle) to hide it; the song then sits centred beside the art ----
  // Transforms only, so the motion stays on the GPU: the shelf slides out while the whole block shifts down by half its
  // height, which centres what's left. p is 0 (shown) to 1 (hidden); during a drag it follows the finger.
  let shelfHidden = savedShelf();
  const setShelf = (p) => {
    const half = (shelfWrap.offsetHeight * p) / 2;
    meta.style.transform = half ? `translateY(${half}px)` : "";
    shelfWrap.style.transform = half ? `translateY(${half}px)` : "";
    shelfWrap.style.opacity = String(1 - p);
    shelfWrap.style.pointerEvents = p === 1 ? "none" : "";
    player.classList.toggle("shelf-off", p === 1);
    shelfToggle.ariaExpanded = String(p !== 1);
    shelfToggle.textContent = p === 1 ? "Playlists ▴" : "Playlists ▾";
  };
  // Re-placing after a remount or new cards: jump straight there, no animation.
  const place = () => {
    player.classList.add("dragging");
    setShelf(shelfHidden ? 1 : 0);
    requestAnimationFrame(() => requestAnimationFrame(() => player.classList.remove("dragging")));
  };
  shelfToggle.onclick = () => { shelfHidden = !shelfHidden; saveShelf(shelfHidden); setShelf(shelfHidden ? 1 : 0); };
  let drag = null;
  player.addEventListener("touchstart", (e) => {
    if (closeOpen) return (drag = null); // a panel is open: its list scrolls, nothing to swipe
    const t = e.touches[0];
    // Down only from the shelf itself (elsewhere it's the volume slider or the art); up from anywhere.
    drag = shelfHidden || shelfWrap.contains(e.target) ? { x: t.clientX, y: t.clientY, p: null } : null;
  }, { passive: true });
  player.addEventListener("touchmove", (e) => {
    if (!drag) return;
    const dx = e.touches[0].clientX - drag.x, dy = e.touches[0].clientY - drag.y;
    if (drag.p == null && Math.abs(dx) > Math.abs(dy)) { drag = null; return; } // a sideways scroll, seek or volume
    drag.p = Math.min(1, Math.max(0, (shelfHidden ? 1 : 0) + dy / shelfWrap.offsetHeight));
    player.classList.add("dragging");
    setShelf(drag.p);
  }, { passive: true });
  const endDrag = () => {
    if (!drag) return;
    if (drag.p != null) { shelfHidden = shelfHidden ? drag.p > 0.75 : drag.p > 0.25; saveShelf(shelfHidden); }
    drag = null;
    player.classList.remove("dragging");
    setShelf(shelfHidden ? 1 : 0); // eases from where the finger left it
  };
  player.addEventListener("touchend", endDrag);
  player.addEventListener("touchcancel", endDrag);

  // ---- seek: the bar follows your finger, and Spotify is told once you let go ----
  let seeking = false;
  const showPos = (ms, total) => {
    fill.style.transform = `scaleX(${total ? ms / total : 0})`;
    pos.textContent = mmss(ms);
    seek.ariaValueText = `${mmss(ms)} of ${mmss(total)}`;
  };
  seek.addEventListener("pointerdown", () => (seeking = true));
  seek.oninput = () => { seeking = true; showPos(+seek.value, +seek.max); };
  seek.onchange = () => { spotifyDo("seek", { value: +seek.value }); seeking = false; };
  seek.addEventListener("pointercancel", () => (seeking = false));

  // ---- one panel (Search, Up next, Speakers) in place of the song details; art and a mini player stay ----
  let open = null; // { box, body, mini, close, kind }
  function openPanel(kind, titleText, opener) {
    closeOpen?.();
    const inIdle = player.hidden;
    const hide = inIdle ? idleBody : meta;
    const heading = h("h2", { className: "panel-title", textContent: titleText, tabIndex: -1 });
    const body = h("div", { className: "panel-body" });
    const mini = inIdle ? null : transport({ extras: false });
    const box = h("section", { className: "m-panel", ariaLabel: titleText },
      h("div", { className: "panel-head" },
        h("button", { className: "tbtn sm", ariaLabel: "Back", onclick: () => close() }, html(icons.back)), heading),
      body, mini ? h("div", { className: "panel-mini" }, mini.el) : null);
    const close = () => {
      if (open?.box !== box) return;
      box.remove();
      hide.hidden = false;
      open = closeOpen = null;
      if (!player.hidden) place();
      opener?.focus?.();
    };
    hide.hidden = true;
    (inIdle ? idle : right).append(box);
    mini?.update(state.spotify?.now);
    heading.focus();
    open = { box, body, mini, close, kind };
    closeOpen = close;
    return open;
  }

  // ---- search ----
  let lastQuery = "", lastResults = null;
  function openSearch(opener) {
    const p = openPanel("search", "Search", opener);
    const input = h("input", { className: "search-in", type: "search", placeholder: "Songs, albums, artists, playlists",
      value: lastQuery, enterKeyHint: "search", ariaLabel: "Search Spotify" });
    const results = h("div", { className: "results" });
    const form = h("form", { className: "search-form", onsubmit: (e) => { e.preventDefault(); run(); } },
      input, h("button", { className: "btn-primary", textContent: "Search" }));
    p.body.append(form, results);
    const row = (it) => {
      const play = h("button", { className: "row", onclick: async () => {
        if (await spotifyDo("play", playBody(it))) p.close(); // failed: stay here; the toast says why
      } }, thumb(it.image), rowText(it.name, it.sub));
      if (it.kind !== "track") return play;
      const add = h("button", { className: "tbtn sm", ariaLabel: `Add ${it.name} to queue`, onclick: async () => {
        native?.haptic();
        try {
          const r = await post("/api/spotify/queue", { uri: it.uri });
          toast(r.ok ? "Added to queue" : (await r.json()).error || "Couldn't queue that");
        } catch { toast("Can't reach the server"); }
      } }, html(icons.plus));
      return h("div", { className: "row-wrap" }, play, add);
    };
    const show = (list) => {
      if (!list.length) return say(results, `No results for “${lastQuery}”`);
      results.replaceChildren(...grouped(list).flatMap(([label, rows]) =>
        [h("div", { className: "group-head", textContent: label }), ...rows.map(row)]));
    };
    async function run() {
      const q = input.value.trim();
      if (!q) return;
      input.blur(); // closes the keyboard so the results have the screen
      lastQuery = q;
      say(results, "Searching…");
      try {
        const r = await api(`/api/spotify/search?q=${encodeURIComponent(q)}`);
        const j = await r.json();
        if (open !== p) return;
        if (!r.ok) return say(results, j.error || "Search failed");
        lastResults = j.results;
        show(lastResults);
      } catch { say(results, "Can't reach the server"); }
    }
    if (lastResults) show(lastResults);
    else { say(results, "Search Spotify"); input.focus(); }
  }

  // ---- up next: Spotify's own queue first, then the album or your playlist from this song on ----
  let upUri;
  async function loadUpNext(p) {
    upUri = state.spotify?.now?.uri;
    try {
      const r = await api("/api/spotify/upnext");
      const j = await r.json();
      if (open !== p) return;
      if (!r.ok) return say(p.body, j.error || "Couldn't load Up next");
      const ctx = j.context;
      const inCtx = new Set(ctx?.rows.map((x) => x.uri));
      // Unshuffled, the queue repeats the album's own next songs: show only what you added. Shuffled, its order is the truth.
      const queue = ctx && !state.spotify?.now?.shuffle ? j.queue.filter((x) => !inCtx.has(x.uri)) : j.queue;
      const parts = [];
      if (queue.length || !ctx) {
        parts.push(h("div", { className: "group-head", textContent: "Up next" }));
        parts.push(...(queue.length ? queue.slice(0, 30).map((x) => h("div", { className: "row static" }, thumb(x.image), rowText(x.name, x.sub)))
          : [msg("Nothing queued")]));
      }
      if (ctx) {
        parts.push(h("div", { className: "group-head", textContent: `From ${ctx.name}` }));
        parts.push(...ctx.rows.map((x, i) => {
          const b = h("button", { className: `row${i === ctx.current ? " current" : ""}`, disabled: !x.playable, onclick: () => {
            p.body.querySelector(".row.current")?.classList.remove("current");
            b.classList.add("current");
            spotifyDo("play", { uri: ctx.uri, offset: x.uri, title: x.name, artist: x.sub, art: x.image });
          } }, thumb(x.image), rowText(x.name, x.sub));
          if (i === ctx.current) b.ariaCurrent = "true";
          return b;
        }));
      }
      if (j.note) parts.push(msg(j.note));
      p.body.replaceChildren(...parts);
      p.body.querySelector(".row.current")?.scrollIntoView({ block: "nearest" });
    } catch { if (open === p) say(p.body, "Can't reach the server"); }
  }
  function openUpNext(opener) {
    const p = openPanel("upnext", "Up next", opener);
    say(p.body, "Loading…");
    loadUpNext(p);
  }

  // ---- speakers ----
  async function openSpeakers(opener) {
    const p = openPanel("speakers", "Speakers", opener);
    say(p.body, "Looking for speakers…");
    try {
      const r = await api("/api/spotify/devices");
      const j = await r.json();
      if (open !== p) return;
      if (!r.ok) return say(p.body, j.error || "Couldn't list speakers");
      if (!j.devices.length) return say(p.body, "No speakers found — open Spotify on one");
      p.body.replaceChildren(...j.devices.map((d) => {
        const b = h("button", { className: `row${d.is_active ? " current" : ""}`, disabled: d.restricted, onclick: async () => {
          if (await spotifyDo("transfer", { value: d.id, name: d.name })) p.close();
        } }, h("span", { className: "thumb pl-blank" }, html(icons.speaker)),
          rowText(d.name, d.restricted ? "Can't be controlled from here" : d.is_active ? "Playing here" : d.type));
        if (d.is_active) b.ariaCurrent = "true";
        return b;
      }), msg("A sleeping Mac can drop out of this list."));
    } catch { if (open === p) say(p.body, "Can't reach the server"); }
  }

  // ---- like: checked once per song; without the library permission it says how to get it ----
  let likeUri = null, liked = false, likeScope = false, note = null;
  const paintLike = () => {
    like.replaceChildren(html(liked ? icons.heartFill : icons.heart));
    like.classList.toggle("on", liked);
    like.classList.toggle("needs", likeScope);
    like.ariaPressed = String(liked);
    like.ariaLabel = likeScope ? "Like — reconnect Spotify first" : liked ? "Remove from Liked Songs" : "Add to Liked Songs";
  };
  async function checkLike(uri) {
    likeUri = uri; liked = false; paintLike();
    if (!uri || likeScope) return;
    try {
      const r = await api(`/api/spotify/saved?uri=${encodeURIComponent(uri)}`);
      const j = await r.json();
      if (likeUri !== uri) return;
      if (r.ok) liked = j.saved;
      else if (j.kind === "scope") likeScope = true;
      paintLike();
    } catch {}
  }
  async function toggleLike() {
    if (likeScope) { note = "Reconnect Spotify once to enable likes"; return render(state); }
    if (!likeUri) return;
    const uri = likeUri, want = !liked;
    native?.haptic();
    liked = want; paintLike();
    try {
      const r = await post("/api/spotify/saved", { uri, saved: want });
      if (r.ok) return;
      const j = await r.json();
      if (likeUri === uri) { liked = !want; likeScope = j.kind === "scope"; paintLike(); }
      if (j.kind === "scope") { note = "Reconnect Spotify once to enable likes"; render(state); } else toast(j.error || "Spotify error");
    } catch { if (likeUri === uri) { liked = !want; paintLike(); } toast("Can't reach the server"); }
  }

  deviceChip.onclick = () => openSpeakers(deviceChip);
  like.onclick = toggleLike;
  searchBtn.onclick = () => openSearch(searchBtn);
  idleSearch.onclick = () => openSearch(idleSearch);
  upBtn.onclick = () => openUpNext(upBtn);

  // ---- banner: what's wrong (and the fix) above a song that may still be playing ----
  const paintBanner = (view) => {
    const text = note || (view.state === "playing" || view.state === "idle" ? "" : view.message);
    banner.hidden = !text;
    if (!text) return;
    const parts = [h("span", { textContent: text })];
    if (note || view.action === "reconnect") parts.push(h("a", { className: "btn-primary", href: "/spotify/login", textContent: "Reconnect Spotify" }));
    if (note) parts.push(h("button", { className: "tbtn sm", ariaLabel: "Dismiss", onclick: () => { note = null; render(state); } }, "✕"));
    banner.replaceChildren(...parts);
  };

  let shelfKey = null, idleKey = null, wasPlaying = false, viewState = "";
  function render(s) {
    const view = spotifyView(s.spotify, s.spotifyOkAt, s.spotifyFails);
    viewState = view.state;
    if (view.state === "connect") {
      closeOpen?.();
      bg.set(null); player.hidden = idle.hidden = true; connect.hidden = false;
      return;
    }
    connect.hidden = true;
    const np = s.spotify?.now;
    const playing = !!np?.title;
    if (open && playing !== !player.hidden) closeOpen(); // the panel's host is about to swap
    player.hidden = !playing;
    idle.hidden = playing;
    open?.box.classList.toggle("blocked", view.state !== "playing" && view.state !== "idle");
    open?.mini?.update(np);
    const key = s.playlists.map((p) => p.uri).join();
    if (!playing) {
      bg.set(null);
      wasPlaying = false;
      idleSub.textContent = view.message || "Pick a playlist — it plays on your Mac.";
      idleReconnect.hidden = view.action !== "reconnect";
      if (key !== idleKey) {
        idleKey = key;
        idleShelf.replaceChildren(...(s.playlists.length ? playlistCards(s.playlists, "pl-lg")
          : [h("div", { className: "empty", textContent: "Your playlists will show up here." })]));
      }
      return;
    }
    paintBanner(view);
    bg.set(np.art);
    title.textContent = np.title;
    artist.textContent = np.artist || "";
    next.textContent = s.nextSong ? `Next: ${s.nextSong.name}${s.nextSong.sub ? ` — ${s.nextSong.sub}` : ""}` : "";
    deviceName.textContent = np.device?.name || "Choose speaker";
    if (np.art) { if (art.src !== np.art) art.src = np.art; } else art.removeAttribute("src");
    tr.update(np);
    if (np.duration_ms && !seeking) seek.max = np.duration_ms;
    if (np.uri !== likeUri && !np.stale) checkLike(np.uri);
    if (open?.kind === "upnext" && np.uri !== upUri && !np.stale) loadUpNext(open);
    const cardsChanged = key !== shelfKey;
    if (cardsChanged) { shelfKey = key; shelf.replaceChildren(...playlistCards(s.playlists, "pl")); }
    if ((cardsChanged || !wasPlaying) && !open) place(); // measured after the cards are in, so the song centres fully
    wasPlaying = true;
  }
  const tick = () => {
    const np = state.spotify?.now;
    if (!seeking) {
      const ms = progressMs();
      showPos(np ? ms : 0, np?.duration_ms || 0);
      if (np) seek.value = ms;
      if (!np) pos.textContent = "";
    }
    dur.textContent = np ? mmss(np.duration_ms) : "";
    if (spotifyView(state.spotify, state.spotifyOkAt, state.spotifyFails).state !== viewState) render(state); // e.g. went offline
  };
  const off = subscribe(render);
  if (!state.playlists.length) refreshPlaylists();
  tick();
  const t = setInterval(() => document.hidden || tick(), 1000); // nothing to draw while hidden (another app, screen off)
  return () => { off(); clearInterval(t); closeOpen = null; open = null; };
}
