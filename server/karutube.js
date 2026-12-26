// Karu-tube, the web app (karutube.html): YouTube with Karu choosing what comes up. The server (tube.py, /tube/v1/*)
// keeps each profile's channels, sentences, marks and time watched; this page shows them, and plays videos in YouTube's
// own player (youtube-nocookie embed, driven over postMessage). YouTube's text only ever goes in as text (h() below).
"use strict";
const $ = s => document.querySelector(s);
const store = {
  get(k, d) { try { const v = localStorage.getItem("kt_" + k); return v === null ? d : JSON.parse(v); } catch (e) { return d; } },
  set(k, v) { try { localStorage.setItem("kt_" + k, JSON.stringify(v)); } catch (e) {} },
};

// ---------------------------------------------------------------- building blocks
function h(tag, props, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k === "class") e.className = v;
    else if (k.startsWith("on")) e.addEventListener(k.slice(2), v);
    else if (k === "style") e.style.cssText = v;
    else e.setAttribute(k, v === true ? "" : v);
  }
  for (const c of kids.flat()) if (c != null && c !== false) e.append(c instanceof Node ? c : document.createTextNode(String(c)));
  return e;
}
const P = 'fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"';
const F = 'fill="currentColor"';
const ICONS = {   // our own constants: the only markup that goes in as HTML
  play: `<path ${F} d="M8 5l11 7-11 7z"/>`, back: `<path ${P} d="M15 5l-7 7 7 7"/>`, down: `<path ${P} d="M6 9l6 6 6-6"/>`,
  search: `<circle ${P} cx="10.5" cy="10.5" r="6.5"/><path ${P} d="M15.5 15.5L20 20"/>`,
  home: `<path ${P} d="M4 11l8-7 8 7M6 9.5V20h12V9.5M10 20v-6h4v6"/>`, user: `<circle ${P} cx="12" cy="8" r="4"/><path ${P} d="M4 20.5c1-5.5 15-5.5 16 0"/>`,
  people: `<circle ${P} cx="9" cy="8.5" r="3.2"/><circle ${P} cx="16.5" cy="9.5" r="2.6"/><path ${P} d="M3 19.5c.8-4.3 11.2-4.3 12 0M14.5 15.2c3-.6 6 .7 6.5 4.3"/>`,
  plus: `<path ${P} d="M12 5v14M5 12h14"/>`, close: `<path ${P} d="M6 6l12 12M18 6L6 18"/>`, check: `<path ${P} d="M5 12.5l5 5 9-10.5"/>`,
  more: `<circle ${F} cx="12" cy="5" r="1.8"/><circle ${F} cx="12" cy="12" r="1.8"/><circle ${F} cx="12" cy="19" r="1.8"/>`,
  up: `<path ${P} d="M7 10v10H4V10zM7 10l4-7c1.5 0 2.5 1 2.2 2.6L12.6 9H19a2 2 0 012 2.3l-1.2 7A2 2 0 0117.8 20H7"/>`,
  dn: `<path ${P} d="M17 14V4h3v10zM17 14l-4 7c-1.5 0-2.5-1-2.2-2.6l.6-3.4H5a2 2 0 01-2-2.3l1.2-7A2 2 0 016.2 4H17"/>`,
  less: `<circle ${P} cx="12" cy="12" r="8.5"/><path ${P} d="M8 12h8"/>`, later: `<circle ${P} cx="12" cy="12" r="8.5"/><path ${P} d="M12 7.5V12l3 2"/>`,
  spark: `<path ${P} d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8zM18.5 15.5l.8 2.2 2.2.8-2.2.8-.8 2.2-.8-2.2-2.2-.8 2.2-.8z"/>`,
  upload: `<path ${P} d="M12 16V5M7.5 9.5L12 5l4.5 4.5M5 19.5h14"/>`, refresh: `<path ${P} d="M20 11a8 8 0 10-2.3 5.7M20 5v6h-6"/>`,
  block: `<circle ${P} cx="12" cy="12" r="8.5"/><path ${P} d="M6 6l12 12"/>`, hide: `<path ${P} d="M3 12s3.5-6 9-6 9 6 9 6-3.5 6-9 6-9-6-9-6zM4 4l16 16"/>`,
  ext: `<path ${P} d="M14 4h6v6M20 4l-9 9M18 14v5a1 1 0 01-1 1H5a1 1 0 01-1-1V7a1 1 0 011-1h5"/>`, send: `<path ${P} d="M4 12l16-8-6 16-2.5-6.5z"/>`,
  moon: `<path ${P} d="M19.5 14.5A8 8 0 019.5 4.5a8 8 0 1010 10z"/>`,
  note: `<path ${P} d="M9 18V5l11-2v13"/><circle ${P} cx="6" cy="18" r="3"/><circle ${P} cx="17" cy="16" r="3"/>`,
};
function icon(name) { const s = document.createElementNS("http://www.w3.org/2000/svg", "svg"); s.setAttribute("viewBox", "0 0 24 24"); s.innerHTML = ICONS[name] || ""; return s; }
function img(src, cls) {
  const i = h("img", { alt: "", loading: "lazy", decoding: "async", class: cls, referrerpolicy: "no-referrer" });
  if (src) { i.addEventListener("load", () => i.classList.add("in")); i.addEventListener("error", () => i.remove()); i.src = src; }
  return i;
}
const thumb = (id, q) => `https://i.ytimg.com/vi/${id}/${q || "mqdefault"}.jpg`;
const dur = s => { if (!s) return ""; s = Math.round(s); const hh = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), ss = String(s % 60).padStart(2, "0"); return hh ? `${hh}:${String(m).padStart(2, "0")}:${ss}` : `${m}:${ss}`; };
const views = n => n == null ? "" : n >= 1e9 ? (n / 1e9).toFixed(1).replace(/\.0$/, "") + "B views" : n >= 1e6 ? (n / 1e6).toFixed(1).replace(/\.0$/, "") + "M views" : n >= 1e3 ? Math.round(n / 1e3) + "K views" : n + " views";
function ago(t) {
  if (!t) return ""; const s = Date.now() / 1000 - t;
  if (s < 3600) return Math.max(1, Math.round(s / 60)) + " min ago"; if (s < 86400) return Math.round(s / 3600) + " h ago";
  const d = Math.round(s / 86400); if (d < 14) return d === 1 ? "yesterday" : d + " days ago"; if (d < 60) return Math.round(d / 7) + " weeks ago";
  if (d < 365) return Math.round(d / 30) + " months ago"; return Math.round(d / 365) + (d < 730 ? " year ago" : " years ago");
}
const subs = n => n ? (n >= 1e6 ? (n / 1e6).toFixed(1).replace(/\.0$/, "") + "M" : n >= 1e3 ? Math.round(n / 1e3) + "K" : n) + " subscribers" : "";
const initial = s => (s || "?").trim().charAt(0).toUpperCase() || "?";
const mins = m => m >= 60 ? Math.floor(m / 60) + " h " + (Math.round(m % 60) ? Math.round(m % 60) + " min" : "") : Math.round(m) + " min";
function snack(s) { const n = $("#snack"); n.textContent = s; n.classList.add("on"); clearTimeout(snack.t); snack.t = setTimeout(() => n.classList.remove("on"), 2600); }
const hourNow = () => new Date().getHours();

// ---------------------------------------------------------------- the Android app (android/tube), when inside it
const APP = window.KaruTubeApp || null;   // version(), versionName(), playing(on), open(url); 1.2+: background(), setBackground(on), track(title, channel)
const IOS = /iPhone|iPad|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
const STANDALONE = matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;   // opened from the Home Screen
const appCall = (f, ...a) => { try { return APP && APP[f] ? APP[f](...a) : null; } catch (e) { return null; } };

// ---------------------------------------------------------------- the server
let TOKEN = ""; try { TOKEN = localStorage.tok || ""; } catch (e) {}   // the same key as Karu's own pages on this browser
async function api(path, opt = {}) {
  const r = await fetch(path, { ...opt, headers: { "X-Token": TOKEN, ...(opt.json ? { "Content-Type": "application/json" } : {}), ...(opt.headers || {}) }, cache: "no-store" });
  let d = {}; try { d = await r.json(); } catch (e) {}
  if (r.status === 401) { setup(); throw new Error("This device needs a Karu key."); }
  if (!r.ok) throw new Error(typeof d.detail === "string" ? d.detail : "The server said " + r.status);
  return d;
}
const post = (path, body, method = "POST") => api(path, { method, json: true, body: JSON.stringify(body || {}) });

// ---------------------------------------------------------------- sheets
function sheet(title, ...kids) {
  $("#sheet h3").textContent = title || "";
  $("#sheet .body").replaceChildren(...kids);
  $("#sheet").classList.add("on"); $("#dim").classList.add("on");
}
function closeSheet() { $("#sheet").classList.remove("on"); $("#dim").classList.remove("on"); }
$("#dim").addEventListener("click", closeSheet);
const sopt = (ic, t, s, on) => h("button", { class: "sopt", onclick: () => { closeSheet(); on(); } }, icon(ic), h("div", { class: "tt" }, h("div", {}, t), s ? h("div", { class: "s" }, s) : null));

// ---------------------------------------------------------------- pages and tabs
const TABS = [{ id: "home", name: "Home", icon: "home" }, { id: "search", name: "Search", icon: "search" },
              { id: "channels", name: "Channels", icon: "people" }, { id: "you", name: "You", icon: "user" }];
const PAGES = { home: pHome, search: pSearch, channels: pChannels, you: pYou };
let TAB = "home", stack = [];
function buildNav() {
  const nav = $("#nav");
  for (const t of TABS) nav.append(h("button", { "data-t": t.id, onclick: () => go(t.id) }, icon(t.icon), t.name));
  $("#bottom").classList.remove("hidden");
}
function markNav() {
  document.querySelectorAll("#nav button").forEach((b, i) => {
    b.classList.toggle("on", b.dataset.t === TAB);
    if (b.dataset.t === TAB) $("#pillbg").style.transform = `translateX(${b.offsetLeft + (b.offsetWidth - 64) / 2}px)`;
  });
}
function newPage(cls) {
  const old = $("#pages").firstElementChild;
  const pg = h("div", { class: "page " + (cls || "") }); const w = h("div", { class: "wrap" }); pg.append(w);
  $("#pages").replaceChildren(pg);
  return w;
}
function go(tab, keep, cls) {
  TAB = tab; stack = []; markNav();
  const w = newPage(cls);
  const done = PAGES[tab](w).catch(e => w.append(h("div", { class: "tile" }, e.message)));
  if (!keep) store.set("tab", tab);
  return done;
}
function push(fn) {   // a page on top of the tab (a channel)
  stack.push(fn); const w = newPage();
  w.append(h("div", { class: "bar" }, h("button", { class: "ib", "aria-label": "Back", onclick: back }, icon("back"))));
  fn(w).catch(e => w.append(h("div", { class: "tile" }, e.message)));
}
function back() {
  stack.pop();
  if (!stack.length) return go(TAB, true);
  const fn = stack.pop(); push(fn);
}
const refreshPage = () => { if (!stack.length) go(TAB, true); };

// pull Home down until the round arrow turns orange, let go: Karu picks others (and checks your channels)
let FRESH = false;
(() => {
  const P = $("#pull"), PULL = 80;
  P.append(icon("refresh"));
  let y0 = null, dy = 0, busy = false;
  const scroller = () => $("#pages .page");
  const can = () => TAB === "home" && !stack.length && !busy && !$("#player").classList.contains("open") && !$("#sheet").classList.contains("on");
  const place = d => {
    const t = Math.min(d, PULL * 1.6);
    P.style.opacity = Math.min(1, t / PULL);
    P.style.transform = `translateY(${t * 0.9 - 50}px) rotate(${t * 3}deg)`;
    P.classList.toggle("ready", t >= PULL);
  };
  const hide = () => { P.classList.add("back"); P.style.opacity = 0; P.style.transform = "translateY(-60px)"; P.classList.remove("ready", "busy");
                       setTimeout(() => P.classList.remove("back"), 320); };
  $("#pages").addEventListener("touchstart", e => {
    const sc = scroller();
    y0 = can() && sc && sc.scrollTop <= 0 && e.touches.length === 1 ? e.touches[0].clientY : null; dy = 0;
  }, { passive: true });
  $("#pages").addEventListener("touchmove", e => {
    if (y0 === null) return;
    const sc = scroller();
    if (sc && sc.scrollTop > 0) { y0 = null; place(0); return; }
    dy = Math.max(0, e.touches[0].clientY - y0) * 0.55;   // a little resistance
    if (dy > 4 && e.cancelable) e.preventDefault();       // (the page doesn't bounce under it)
    P.classList.remove("back"); place(dy);
  }, { passive: false });
  const end = async () => {
    if (y0 === null) return;
    y0 = null;
    if (dy < PULL) return hide();
    busy = true; P.classList.add("back", "busy", "ready"); P.style.opacity = 1; P.style.transform = "translateY(22px)";
    FRESH = true;
    const t0 = Date.now();
    try { await go("home", true, "re"); } finally {
      FRESH = false;
      setTimeout(() => { hide(); busy = false; }, Math.max(0, 450 - (Date.now() - t0)));   // the spin shows, even when it's quick
    }
  };
  $("#pages").addEventListener("touchend", end); $("#pages").addEventListener("touchcancel", () => { y0 = null; hide(); });
})();

// ---------------------------------------------------------------- a video
function vthumb(v, q) {
  const t = h("div", { class: "th" }, img(thumb(v.id, q)));
  if (v.dur) t.append(h("span", { class: "d" }, dur(v.dur)));
  if (v.pos > 30 && v.len) t.append(h("div", { class: "pg" }, h("i", { style: `width:${Math.min(100, v.pos / v.len * 100)}%` })));
  if (v.published && Date.now() / 1000 - v.published < 86400 * 2 && v.kind === "mine") t.append(h("span", { class: "new" }, "NEW"));
  return t;
}
function vcard(v, list) {
  const sub = [v.channel, views(v.views), ago(v.published)].filter(Boolean).join(" · ");
  const c = h("div", { class: "vc press", role: "button", tabindex: "0" },
    vthumb(v),
    h("div", { class: "meta" }, h("div", { class: "tt" }, h("div", { class: "t" }, v.title), h("div", { class: "s" }, sub), v.why ? h("div", { class: "w" }, v.why) : null),
      h("button", { class: "more", "aria-label": "More", onclick: e => { e.stopPropagation(); videoMenu(v, c); } }, icon("more"))));
  c.addEventListener("click", () => play(v, list));
  c.addEventListener("keydown", e => { if (e.key === "Enter") play(v, list); });
  return c;
}
function gone(el) { if (!el) return; el.style.transition = "opacity .25s, transform .25s"; el.style.opacity = "0"; el.style.transform = "scale(.9)"; setTimeout(() => el.remove(), 260); }
async function markV(v, body, msg, el) {
  try { await post("/tube/v1/mark", { id: v.id, ...body }); if (msg) snack(msg); if (el) gone(el); } catch (e) { snack(e.message); }
}
function videoMenu(v, el) {
  sheet(v.title,
    sopt("later", v.later ? "Remove from Watch later" : "Watch later", "", () => { v.later = !v.later; markV(v, { later: v.later }, v.later ? "Saved to Watch later" : "Removed from Watch later"); }),
    sopt("hide", "Not interested", "Karu won't show this one again", () => markV(v, { hidden: true }, "Hidden", el)),
    sopt("less", "Less like this", "Karu shows fewer videos like it", () => markV(v, { less: true }, "Got it: fewer like this", el)),
    sopt("people", "Go to " + (v.channel || "the channel"), "", () => openChannel(v.cid)),
    sopt("block", "Never show " + (v.channel || "this channel"), "Its videos stop coming up anywhere", () => blockChannel(v.cid, v.channel, el)));
}
async function blockChannel(cid, name, el) {
  try { await post("/tube/v1/channels", { cid, name, block: true }); snack((name || "That channel") + " won't come up again"); if (el) gone(el); } catch (e) { snack(e.message); }
}
function shelf(title, videos, sub, kind) {
  return [h("div", { class: "sec" }, h("div", { class: "tt" }, h("h2", {}, title), sub ? h("p", {}, sub) : null)),
          h("div", { class: "shelf" }, kind === "shorts" ? videos.map((v, i) => scard(v, videos, i)) : videos.map(v => vcard(v, videos)))];
}
function scard(v, list, i) {   // a Short: tall, and it opens the swipe feed there
  const c = h("div", { class: "vc sv press", role: "button", tabindex: "0" },
    h("div", { class: "th" }, img(thumb(v.id, "hqdefault"))),
    h("div", { class: "meta" }, h("div", { class: "tt" }, h("div", { class: "t" }, v.title), h("div", { class: "s" }, [v.channel, views(v.views)].filter(Boolean).join(" · ")))));
  c.addEventListener("click", () => openShorts(list, i));
  c.addEventListener("keydown", e => { if (e.key === "Enter") openShorts(list, i); });
  return c;
}
const shim = big => h("div", { class: "shim" + (big ? " big" : "") });

// ---------------------------------------------------------------- Home
let HOME = null;
function askBox(placeholder, after, path) {
  const inp = h("input", { type: "text", placeholder, enterkeyhint: "send", maxlength: "300" });
  const send = async () => {
    const text = inp.value.trim(); if (!text) return inp.focus();
    inp.disabled = true; btn.replaceChildren(h("div", { class: "spin", style: "width:22px;height:22px;margin:0" }));
    try { const s = await post(path || "/tube/v1/steer", { text }); inp.value = ""; snack("Got it: " + s.short); after && after(s); }
    catch (e) { snack(e.message); }
    inp.disabled = false; btn.replaceChildren(icon("send"));
  };
  const btn = h("button", { class: "ib", "aria-label": "Tell Karu", onclick: send }, icon("send"));
  inp.addEventListener("keydown", e => { if (e.key === "Enter") send(); });
  return h("div", { class: "ask" }, icon("spark"), inp, btn);
}
async function pHome(w) {
  w.append(shim(true), shim(), shim());
  const d = HOME = await api("/tube/v1/home" + (FRESH ? "?fresh=1" : "")); FRESH = false;
  w.replaceChildren();
  const hr = hourNow(), part = hr < 5 ? "Good night" : hr < 12 ? "Good morning" : hr < 18 ? "Good afternoon" : "Good evening";
  const L = d.limits, lim = L.daily_min ? `${mins(L.used_min)} of ${mins(L.daily_min)} today` : L.used_min >= 1 ? `${mins(L.used_min)} watched today` : "Karu picked these for you";
  w.append(h("div", { class: "greet rise" }, h("h1", {}, `${part}, ${d.me}`), h("p", {}, lim)));
  w.append(askBox("Tell Karu what you want: \"more space, less news\"", () => setTimeout(refreshPage, 2500)));
  if (!d.following && !d.steer) {
    w.append(h("div", { class: "sec" }, h("div", { class: "tt" }, h("h2", {}, "Let's set up your Karu-tube"), h("p", {}, "Start from your YouTube subscriptions, or just tell Karu what you like."))),
      h("div", { class: "start" },
        h("button", { class: "press", onclick: openImport }, icon("upload"), h("b", {}, "Import from YouTube"), h("span", {}, "Your subscriptions and history, from Google Takeout")),
        h("button", { class: "press", onclick: () => go("channels") }, icon("people"), h("b", {}, "Add channels"), h("span", {}, "Paste a link or type a name")),
        h("button", { class: "press", onclick: () => w.querySelector(".ask input").focus() }, icon("spark"), h("b", {}, "Tell Karu what you like"), h("span", {}, "\"Woodworking and space, nothing over 30 minutes\""))));
  }
  if (d.hero) {
    const v = d.hero;
    const hero = h("button", { class: "hero rise press", onclick: () => play(v, [v, ...(d.shelves.find(s => s.id === "foryou") || { videos: [] }).videos]) },
      img(thumb(v.id, "maxresdefault")), h("div", { class: "sh" }),
      h("div", { class: "in2" }, h("div", { class: "k" }, "KARU PICKED"), h("div", { class: "big" }, v.title), h("div", { class: "s" }, [v.channel, dur(v.dur), v.why].filter(Boolean).join(" · "))),
      h("span", { class: "go" }, icon("play")));
    const hi = hero.querySelector("img"); hi.addEventListener("error", () => { const f = img(thumb(v.id, "hqdefault")); hero.prepend(f); }, { once: true });
    w.append(hero);
  }
  if (APP) appUpdate(w);
  for (const s of d.shelves) {
    if (s.kind === "music-setup") w.append(h("div", { class: "sec" }, h("div", { class: "tt" }, h("h2", {}, s.title), h("p", {}, s.sub))),
      askBox("Your music: \"90s French rap, jazz piano, no remixes\"", () => snack("Karu is looking for your music: it comes up here in a minute or two"), "/tube/v1/music/steer"));
    else w.append(...shelf(s.title, s.videos, s.sub, s.kind));
  }
  if (!d.shelves.length && d.following) {
    w.append(h("div", { class: "tile" }, h("b", {}, "Karu is fetching your channels' videos. "), "After an import this takes a few minutes; this page checks again by itself."));
    setTimeout(() => { if (TAB === "home" && !stack.length && !$("#player").classList.contains("open")) refreshPage(); }, 30000);
  }
}

async function appUpdate(w) {   // in the app: the server has a newer one
  try {
    const r = await fetch("/tube/app/version", { cache: "no-store" }); if (!r.ok) return;
    const v = await r.json(), mine = +appCall("version") || 0;
    if (!(v.versionCode > mine)) return;
    const tile = h("div", { class: "tile" }, h("b", {}, `Karu-tube ${v.versionName} is ready. `), v.notes ? v.notes.split("\n")[0] + " " : "",
      h("div", { class: "pills", style: "padding:10px 0 0" }, h("button", { class: "pill p", onclick: () => appCall("open", location.origin + v.url) }, icon("upload"), "Download")));
    const ask = w.querySelector(".ask"); ask ? ask.after(tile) : w.prepend(tile);
  } catch (e) {}
}

// ---------------------------------------------------------------- Search
let lastSearch = { q: "", videos: null };
async function pSearch(w) {
  w.append(h("h1", {}, "Search"));
  const inp = h("input", { type: "search", placeholder: "Search YouTube", enterkeyhint: "search", value: lastSearch.q });
  const res = h("div", {});
  const run = async () => {
    const qy = inp.value.trim(); if (!qy) return;
    res.replaceChildren(shim(), shim(), shim());
    try { const d = await api("/tube/v1/search?q=" + encodeURIComponent(qy)); lastSearch = { q: qy, videos: d.videos }; show(); }
    catch (e) { res.replaceChildren(h("div", { class: "tile" }, e.message)); }
  };
  const show = () => res.replaceChildren(lastSearch.videos.length ? h("div", { class: "grid" }, lastSearch.videos.map(v => vcard(v, lastSearch.videos))) : h("div", { class: "note" }, "Nothing found (or only what your rules leave out)."));
  inp.addEventListener("keydown", e => { if (e.key === "Enter") run(); });
  w.append(h("div", { class: "search" }, icon("search"), inp), res);
  if (lastSearch.videos) show(); else { res.append(h("div", { class: "note" }, "Your rules still apply here: blocked channels and words, Shorts, length.")); setTimeout(() => inp.focus(), 50); }
}

// ---------------------------------------------------------------- Channels
function avatar(c) { return c.thumb ? img(c.thumb) : h("div", { class: "ph" }, initial(c.name)); }
function followBtn(c, after) {
  const b = h("button", { class: "pill" + (c.following ? "" : " p") });
  const draw = () => b.replaceChildren(icon(c.following ? "check" : "plus"), c.following ? "Following" : "Follow");
  b.addEventListener("click", async e => {
    e.stopPropagation();
    try { await post("/tube/v1/channels", { cid: c.cid, name: c.name, thumb: c.thumb, follow: !c.following }); c.following = !c.following; draw(); snack(c.following ? "Following " + c.name : "Stopped following " + c.name); after && after(); }
    catch (er) { snack(er.message); }
  });
  draw(); return b;
}
async function pChannels(w) {
  w.append(h("h1", {}, "Channels"));
  const inp = h("input", { type: "search", placeholder: "Add a channel: paste a link or type a name", enterkeyhint: "search" });
  const found = h("div", { class: "rows" });
  const find = async () => {
    const qy = inp.value.trim(); if (!qy) return;
    found.replaceChildren(h("div", { class: "spin" }));
    try {
      const d = await api("/tube/v1/channels/find?q=" + encodeURIComponent(qy));
      found.replaceChildren(...(d.channels.length ? d.channels.map(c => h("div", { class: "row", role: "button", onclick: () => openChannel(c.cid) }, avatar(c),
        h("div", { class: "tt" }, h("div", { class: "t" }, c.name), h("div", { class: "s" }, subs(c.subs))), h("div", { class: "act" }, followBtn(c, () => loadList())))) : [h("div", { class: "note" }, "No channel found.")]));
    } catch (e) { found.replaceChildren(h("div", { class: "note" }, e.message)); }
  };
  inp.addEventListener("keydown", e => { if (e.key === "Enter") find(); });
  const list = h("div", {});
  w.append(h("div", { class: "search" }, icon("search"), inp), found,
    h("div", { class: "pills" },
      h("button", { class: "pill p", onclick: openImport }, icon("upload"), "Import from Google"),
      h("button", { class: "pill", onclick: async () => { try { await post("/tube/v1/refresh"); snack("Checking your channels for new videos"); } catch (e) { snack(e.message); } } }, icon("refresh"), "Check for new videos")),
    list);
  async function loadList() {
    const d = await api("/tube/v1/channels");
    list.replaceChildren(h("div", { class: "sec" }, h("div", { class: "tt" }, h("h2", {}, `Following (${d.channels.length})`),
      h("p", {}, d.channels.length ? "Newest uploads first. Their new videos come up on Home" : "Nothing yet: add a channel above, or import your subscriptions"))));
    list.append(h("div", { class: "rows" }, d.channels.map(c => h("button", { class: "row", onclick: () => openChannel(c.cid) }, avatar(c),
      h("div", { class: "tt" }, h("div", { class: "t" }, c.name || "…"), h("div", { class: "s" }, c.error ? "Couldn't be read: " + c.error : c.last ? "Last video " + ago(c.last) : c.checked ? "No recent videos" : "Being fetched…"))))));
    if (d.often && d.often.length) {
      list.append(h("div", { class: "sec" }, h("div", { class: "tt" }, h("h2", {}, "You often watch"), h("p", {}, "From your history: channels you don't follow"))),
        h("div", { class: "rows" }, d.often.map(c => { const cc = { cid: c.cid, name: c.name, thumb: c.thumb, following: false };
          return h("div", { class: "row", role: "button", onclick: () => openChannel(c.cid) }, avatar(cc),
            h("div", { class: "tt" }, h("div", { class: "t" }, c.name || c.cid), h("div", { class: "s" }, `${c.videos} videos · last ${ago(c.last)}`)),
            h("div", { class: "act" }, followBtn(cc, loadList))); })));
    }
    if (d.blocked.length) {
      list.append(h("div", { class: "sec" }, h("div", { class: "tt" }, h("h2", {}, "Never shown"), h("p", {}, "Their videos don't come up anywhere"))),
        h("div", { class: "rows" }, d.blocked.map(c => h("div", { class: "row" }, avatar(c), h("div", { class: "tt" }, h("div", { class: "t" }, c.name || c.cid)),
          h("button", { class: "pill", onclick: async () => { await post("/tube/v1/channels", { cid: c.cid, block: false }); snack("Unblocked"); loadList(); } }, "Unblock")))));
    }
  }
  await loadList();
}
function openChannel(cid) {
  if (!cid) return;
  if ($("#player").classList.contains("open")) closePlayer();
  push(async w => {
    w.append(shim(), shim(true));
    const d = await api("/tube/v1/channel/" + encodeURIComponent(cid));
    w.querySelectorAll(".shim").forEach(s => s.remove());
    const c = { cid, name: d.name, thumb: d.thumb, following: d.following };
    w.append(h("div", { class: "rows" }, h("div", { class: "row" }, avatar(c), h("div", { class: "tt" }, h("div", { class: "t", style: "font-size:24px;font-weight:800" }, d.name), h("div", { class: "s" }, subs(d.subs))),
      h("div", { class: "act" }, followBtn(c)))));
    w.append(h("div", { class: "pills" }, h("button", { class: "pill", onclick: () => blockChannel(cid, d.name) }, icon("block"), "Never show this channel")));
    const all = [...d.videos, ...(d.earlier || [])];
    w.append(h("div", { class: "sec" }, h("h2", {}, "Latest")), d.videos.length ? h("div", { class: "grid" }, d.videos.map(v => vcard(v, all))) : h("div", { class: "note" }, "No videos found."));
    if (d.earlier && d.earlier.length)
      w.append(h("div", { class: "sec" }, h("div", { class: "tt" }, h("h2", {}, "From earlier"), h("p", {}, "Some of its most watched older videos"))),
        h("div", { class: "grid" }, d.earlier.map(v => vcard(v, all))));
  });
}
function importText(r) {
  const base = `Following ${r.found} channels (${r.added} new).`, hi = r.history;
  if (!hi || !hi.videos) return base + " Their videos arrive over the next minutes.";
  const yr = hi.since ? new Date(hi.since * 1000).toLocaleString("en-US", { year: "numeric" }) : "";
  const lm = r.learning && r.learning.minutes_left;
  return `${base} Found ${(+hi.videos).toLocaleString("en-US")} videos you watched${yr ? " since " + yr : ""}. Karu is learning from them${lm ? ": about " + Math.max(1, Math.round(lm)) + " minutes" : ""}.`;
}
function openImport() {
  const file = h("input", { type: "file", accept: ".zip,.csv,.json,.html,application/zip,text/csv,application/json,text/html", class: "hidden" });
  const status = h("div", { class: "info" });
  file.addEventListener("change", async () => {
    const f = file.files && file.files[0]; if (!f) return;
    status.replaceChildren(h("div", { class: "spin" }), "Reading " + f.name + "…");
    try {
      const r = await api("/tube/v1/channels/import", { method: "POST", body: await f.arrayBuffer(), headers: { "Content-Type": "application/octet-stream" } });
      closeSheet(); snack(importText(r));
      refreshPage();
    } catch (e) { status.replaceChildren(e.message); }
  });
  sheet("Import from Google",
    h("div", { class: "info" }, "Karu follows the channels you're subscribed to and learns from what you watched on YouTube. Google gives them to you as a file (Google Takeout). Easiest on a computer or a phone."),
    h("ol", {},
      h("li", {}, "Open ", h("b", {}, "takeout.google.com"), " (signed in to your Google account)."),
      h("li", {}, "Press ", h("b", {}, "Deselect all"), ", then tick only ", h("b", {}, "YouTube and YouTube Music"), "."),
      h("li", {}, "Under ", h("b", {}, "All YouTube data included"), ", keep only ", h("b", {}, "history"), " and ", h("b", {}, "subscriptions"), "."),
      h("li", {}, h("b", {}, "Next step → Create export"), ". The download link comes by email after a few minutes."),
      h("li", {}, "Choose the downloaded ", h("b", {}, ".zip"), " here (or the subscriptions.csv inside it).")),
    h("div", { class: "pills", style: "padding:0" },
      h("a", { class: "pill", href: "https://takeout.google.com/", target: "_blank", rel: "noopener noreferrer", style: "text-decoration:none;color:inherit" }, icon("ext"), "Open Takeout"),
      h("button", { class: "pill p", onclick: () => file.click() }, icon("upload"), "Choose the file")),
    file, status);
}

// ---------------------------------------------------------------- You
const ADV = ["Only your channels", "Almost only yours", "Mostly yours", "Mostly yours, a little new", "A bit of new", "Half and half", "A bit more new", "Plenty of new", "Mostly new", "Almost all new", "Surprise me"];
function steerLine(s) {
  const bits = [];
  if (s.more && s.more.length) bits.push("More: " + s.more.join(", "));
  if (s.less && s.less.length) bits.push("Less: " + s.less.join(", "));
  if (s.block_words && s.block_words.length) bits.push("Never in titles: " + s.block_words.join(", "));
  if (s.max_min) bits.push("Up to " + s.max_min + " min");
  if (s.min_min) bits.push("At least " + s.min_min + " min");
  return bits.join(" · ");
}
function toggle(t, s, on, change) {
  const c = h("input", { type: "checkbox" }); c.checked = !!on;
  c.addEventListener("change", () => change(c.checked));
  return h("label", { class: "opt" }, h("div", { class: "tt" }, h("div", { class: "t" }, t), s ? h("div", { class: "s" }, s) : null), c);
}
function chipsPick(values, cur, label, change) {   // change(x) may answer false (or a promise of it): the choice didn't stick
  const box = h("div", { class: "flow" });
  let now = cur;
  const draw = v => { now = v; box.replaceChildren(...values.map(x => h("button", { class: "chip" + (x === v ? " on" : ""), onclick: () => {
    const was = now; draw(x); Promise.resolve(change(x)).then(ok => { if (ok === false && now === x) draw(was); }, () => { if (now === x) draw(was); });
  } }, label(x)))); };
  draw(cur); return box;
}
async function setPref(body, msg) {
  try { const p = await post("/tube/v1/prefs", body); if (msg) snack(msg); return p; } catch (e) { snack(e.message); }
}
async function pYou(w) {
  w.append(shim(), shim(true));
  const [p, me] = await Promise.all([api("/tube/v1/prefs"), api("/tube/v1/you?days=" + (store.get("days", 7)))]);
  w.replaceChildren();
  w.append(h("h1", {}, HOME ? HOME.me : "You"));
  // how adventurous
  const lab = h("div", { class: "v" }, ADV[p.adventurous]);
  const rng = h("input", { type: "range", min: "0", max: "10", step: "1", value: String(p.adventurous), "aria-label": "How adventurous" });
  const paint = () => { rng.style.setProperty("--p", rng.value * 10 + "%"); lab.textContent = ADV[+rng.value]; };
  rng.addEventListener("input", paint);
  rng.addEventListener("change", () => setPref({ adventurous: +rng.value }, +rng.value ? "Karu will look for " + ADV[+rng.value].toLowerCase().replace("surprise me", "lots of new things") : "Only your channels from now on"));
  paint();
  w.append(h("div", { class: "sec" }, h("div", { class: "tt" }, h("h2", {}, "How adventurous"), h("p", {}, "How much of Home comes from channels you don't follow yet"))),
    h("div", { class: "slider" }, lab, rng, h("div", { class: "lab" }, h("span", {}, "Your channels"), h("span", {}, "Surprise me"))));
  // your interests (from the imported history); the page is complete without them if the server lacks the route
  const ibox = h("div", {});
  w.append(ibox);
  loadInterests(ibox).catch(() => {});
  // what you want
  const list = h("div", {});
  const drawSteer = items => list.replaceChildren(...(items.length ? items.slice().reverse().map(s => h("div", { class: "steer" },
    h("div", { class: "tt" }, h("div", { class: "t" }, "“" + s.text + "”"), h("div", { class: "s" }, steerLine(s) || s.short)),
    h("button", { class: "ib", "aria-label": "Remove", onclick: async () => { await api("/tube/v1/steer/" + encodeURIComponent(s.id), { method: "DELETE" }); p.steer = p.steer.filter(x => x.id !== s.id); drawSteer(p.steer); snack("Removed"); } }, icon("close"))))
    : [h("div", { class: "note" }, "Nothing yet. Say what you want more of, less of, or never: Karu turns it into topics and rules.")]));
  drawSteer(p.steer);
  w.append(h("div", { class: "sec" }, h("div", { class: "tt" }, h("h2", {}, "What you want"), h("p", {}, "Each sentence leans what Karu picks. Remove one to undo it."))),
    askBox("\"More history documentaries, no politics\"", s => { p.steer.push(s); drawSteer(p.steer); }), list);
  // your music: its own sentences, apart from the videos'
  const mlist = h("div", {});
  const drawMusic = items => mlist.replaceChildren(...(items.length ? items.slice().reverse().map(s => h("div", { class: "steer" },
    h("div", { class: "tt" }, h("div", { class: "t" }, "“" + s.text + "”"), h("div", { class: "s" }, steerLine(s) || s.short)),
    h("button", { class: "ib", "aria-label": "Remove", onclick: async () => { await api("/tube/v1/music/steer/" + encodeURIComponent(s.id), { method: "DELETE" }); p.music_steer = p.music_steer.filter(x => x.id !== s.id); drawMusic(p.music_steer); snack("Removed"); } }, icon("close"))))
    : [h("div", { class: "note" }, "Nothing yet. Say what music you like: artists, styles, moods. Home gets a Music section, and it doesn't change your other videos.")]));
  p.music_steer = p.music_steer || [];
  drawMusic(p.music_steer);
  w.append(h("div", { class: "sec" }, h("div", { class: "tt" }, h("h2", {}, "Your music"), h("p", {}, "Music videos for the Music section on Home, kept apart from your videos"))),
    askBox("\"90s French rap, jazz piano, no remixes\"", s => { p.music_steer.push(s); drawMusic(p.music_steer); }, "/tube/v1/music/steer"), mlist);
  // your watching
  const days = me.days;
  const most = Math.max(1, ...me.each.map(e => e.min));
  w.append(h("div", { class: "sec" }, h("div", { class: "tt" }, h("h2", {}, "Your watching"))),
    h("div", { class: "chips" }, [7, 30].map(n => h("button", { class: "chip" + (n === days ? " on" : ""), onclick: () => { store.set("days", n); go("you", true); } }, n === 7 ? "This week" : "This month"))),
    h("div", { class: "stats" }, h("div", { class: "stat" }, h("b", {}, mins(me.total_min)), h("span", {}, "watched")),
      h("div", { class: "stat" }, h("b", {}, mins(me.total_min / days)), h("span", {}, "a day on average")),
      h("div", { class: "stat" }, h("b", {}, me.limits.daily_min ? mins(Math.max(0, me.limits.daily_min - me.limits.used_min)) : "—"), h("span", {}, me.limits.daily_min ? "left today" : "no daily limit"))),
    h("div", { class: "sec" }, h("p", {}, "Each day (home time)")),
    h("div", { class: "days" + (days > 7 ? " month" : "") }, me.each.map(e => h("div", { title: `${e.day}: ${mins(e.min)}` },
      h("div", { class: "col" }, h("i", { style: `height:${e.min / most * 100}%` })), h("span", {}, days > 7 ? (+e.label % 5 === 0 ? e.label : "") : e.label)))));
  if (me.channels.length) w.append(h("div", { class: "sec" }, h("div", { class: "tt" }, h("h2", {}, "Most watched channels"))),
    h("div", { class: "rows" }, me.channels.map(c => h("button", { class: "row", onclick: () => openChannel(c.cid) }, h("div", { class: "ph" }, initial(c.name)),
      h("div", { class: "tt" }, h("div", { class: "t" }, c.name), h("div", { class: "s" }, `${mins(c.min)} · ${c.videos} video${c.videos > 1 ? "s" : ""}`))))));
  if (me.history.length) w.append(...shelf("History", me.history));
  // your phone
  const phones = h("div", { class: "rows" });
  const phoneRow = ph => h("div", { class: "row" }, h("div", { class: "ph" }, "📱"),
    h("div", { class: "tt" }, h("div", { class: "t" }, ph.name), h("div", { class: "s" }, `Connected ${ago(ph.made)} · last used ${ago(ph.last)}`)),
    h("button", { class: "pill", onclick: async () => { await api("/tube/v1/phones/" + encodeURIComponent(ph.id), { method: "DELETE" }); snack("Disconnected"); loadPhones(); } }, "Disconnect"));
  const loadPhones = async () => {
    const d = await api("/tube/v1/phones");
    phones.replaceChildren(...d.phones.map(phoneRow));
    for (const o of d.others || []) {   // (the owner: the others' profiles, e.g. a phone that isn't on Tailscale)
      phones.append(h("div", { class: "sec" }, h("div", { class: "tt" }, h("h2", {}, o.name + "'s devices"), h("p", {}, "Karu-tube on " + o.name + "'s phone, even without Tailscale"))),
        h("div", { class: "pills" }, h("button", { class: "pill p", onclick: () => connectPhone(o.id) }, icon("plus"), "Connect a device for " + o.name)),
        h("div", { class: "rows" }, o.phones.map(phoneRow)));
    }
  };
  w.append(h("div", { class: "sec" }, h("div", { class: "tt" }, h("h2", {}, "Your phone"),
      h("p", {}, APP ? `This is Karu-tube ${appCall("versionName") || ""} for Android` : "Karu-tube for Android: the same profile and picks (Tailscale on)"))),
    h("div", { class: "pills" },
      APP ? null : h("a", { class: "pill", href: "/tube/app/karu-tube.apk", download: "karu-tube.apk", style: "text-decoration:none;color:inherit" }, icon("upload"), "Get the Android app"),
      h("button", { class: "pill p", onclick: connectPhone }, icon("plus"), "Connect a phone")),
    phones);
  loadPhones().catch(() => {});
  // settings
  w.append(h("div", { class: "sec" }, h("div", { class: "tt" }, h("h2", {}, "Settings"), h("p", {}, "For this profile only"))));
  w.append(h("div", { class: "opt" }, h("div", { class: "tt" }, h("div", { class: "t" }, "Daily limit"), h("div", { class: "s" }, "Karu-tube stops when it's reached (you can still take 15 more minutes)"))),
    chipsPick([0, 30, 60, 90, 120, 180], p.daily_min, x => x ? mins(x) : "Off", x => setPref({ daily_min: x }, x ? "Daily limit: " + mins(x) : "No daily limit")));
  const bed = h("input", { type: "time", value: p.bedtime || "23:00" }), wake = h("input", { type: "time", value: p.wake || "07:00" });
  const times = h("div", { class: "opt" + (p.bedtime ? "" : " hidden") }, h("div", { class: "tt" }, h("div", { class: "s" }, "From (home time)")), bed, h("div", { class: "s" }, "until"), wake);
  const saveBed = () => setPref({ bedtime: bed.value, wake: wake.value }, "Bedtime " + bed.value + "–" + wake.value);
  bed.addEventListener("change", saveBed); wake.addEventListener("change", saveBed);
  w.append(toggle("Bedtime", "No videos at night", !!p.bedtime, on => { times.classList.toggle("hidden", !on); on ? saveBed() : setPref({ bedtime: "" }, "No bedtime"); }), times);
  w.append(toggle("Play the next video", "When one ends, the next starts after a few seconds", p.autoplay, on => setPref({ autoplay: on })),
    toggle("Skip sponsor segments", "With SponsorBlock: \"this video is sponsored by…\" parts are skipped", p.sponsor, on => setPref({ sponsor: on })),
    toggle("Music section on Home", "Music videos from \"Your music\", one after the other", p.music_shelf !== false, on => setPref({ music_shelf: on }, on ? "Music is back on Home" : "No Music on Home")),
    toggle("Shorts section on Home", "A small row of interesting Shorts, when you want to switch off a little. They never mix into the rest", p.shorts_shelf, on => setPref({ shorts_shelf: on }, on ? "Shorts are back on Home" : "No Shorts on Home")));
  if (APP) {   // this phone only (kept in the app): play on when the app is left or the screen is off
    const bg = appCall("background");
    if (bg === null) w.append(h("div", { class: "opt" }, h("div", { class: "tt" }, h("div", { class: "t" }, "Play in the background"), h("div", { class: "s" }, "Needs the newer Karu-tube app: Download it on Home"))));
    else w.append(toggle("Play in the background", "On this phone: the sound goes on when you leave the app or lock the screen (pause it from the notification)", bg === true || bg === "true",
      on => { appCall("setBackground", on); snack(on ? "Videos keep playing when you leave the app" : "Videos pause when you leave the app"); }));
  }
  w.append(h("div", { class: "opt" }, h("div", { class: "tt" }, h("div", { class: "t" }, "Shorts a day"), h("div", { class: "s" }, "The Shorts stop when it's reached (they count in the daily limit too)"))),
    chipsPick([0, 10, 20, 30, 60], p.shorts_min, x => x ? mins(x) : "No limit", x => setPref({ shorts_min: x }, x ? "Shorts: " + mins(x) + " a day" : "No limit on Shorts")));
  w.append(h("div", { class: "opt" }, h("div", { class: "tt" }, h("div", { class: "t" }, "Longest video"), h("div", { class: "s" }, "Longer ones don't come up"))),
    chipsPick([0, 10, 20, 30, 60, 90], p.max_min, x => x ? x + " min" : "Any", x => setPref({ max_min: x })));
  // never in titles
  const wbox = h("div", { class: "flow" });
  const drawWords = () => wbox.replaceChildren(...p.block_words.map(wd => h("button", { class: "chip", onclick: async () => { p.block_words = p.block_words.filter(x => x !== wd); drawWords(); await setPref({ block_words: p.block_words }); } }, wd, icon("close"))));
  const winp = h("input", { type: "text", placeholder: "Add a word", maxlength: "40" });
  winp.addEventListener("keydown", async e => { if (e.key !== "Enter" || !winp.value.trim()) return; p.block_words.push(winp.value.trim().toLowerCase()); winp.value = ""; drawWords(); await setPref({ block_words: p.block_words }, "Saved"); });
  drawWords();
  w.append(h("div", { class: "opt" }, h("div", { class: "tt" }, h("div", { class: "t" }, "Never in titles"), h("div", { class: "s" }, "A video whose title has one of these words never comes up"))),
    wbox, h("div", { class: "search", style: "margin-top:10px" }, icon("plus"), winp));
  w.append(h("div", { class: "note", style: "padding-top:30px" }, `Profile: ${HOME ? HOME.me : ""}. Watch history and choices stay on Karu's server at home.`));
}

const LEVELS = ["off", "less", "normal", "more"], LEVELNAME = { off: "Off", less: "Less", normal: "Normal", more: "More" };
const levelSnack = (n, l) => l === "off" ? "No more " + n : l === "less" ? "Less " + n : l === "more" ? "More " + n : n + " as usual";
const mark = n => n.toLocaleString("en-US");
function learningLine(L) {
  if (!L || L.stage === "ready") return "";
  if (L.stage === "paused") return "Paused: Karu will continue by itself";
  let t = "Learning from your history";
  if (L.total) t += `: ${mark(L.done || 0)} of ${mark(L.total)} videos`;
  if (L.minutes_left) t += ` · about ${Math.max(1, Math.round(L.minutes_left))} minutes left`;
  return t;
}
let interestTimer = null;
async function loadInterests(box) {
  clearTimeout(interestTimer);
  const d = await api("/tube/v1/interests");
  const L = d.learning, line = h("div", { class: "tile" });
  const paint = L => { const t = learningLine(L); line.textContent = t; line.classList.toggle("hidden", !t); };
  paint(L);
  const rows = h("div", {}, (d.interests || []).flatMap(it => [h("div", { class: "opt" },
    h("div", { class: "tt" }, h("div", { class: "t" }, it.name), h("div", { class: "s" }, `${it.videos} videos · last watched ${ago(it.last)}`))),
    chipsPick(LEVELS, it.level || "normal", x => LEVELNAME[x], async x => {
      try { await post("/tube/v1/interests", { id: it.id, level: x }); it.level = x; snack(levelSnack(it.name, x)); } catch (e) { snack(e.message); return false; }
    })]));
  const kids = [h("div", { class: "sec" }, h("div", { class: "tt" }, h("h2", {}, "Your interests"), h("p", {}, "What Karu learned from your history. Turn each one up, down or off"))), line];
  if (d.interests && d.interests.length) kids.push(rows);
  else if (!L || L.stage === "ready") kids.push(h("div", { class: "tile" }, !(d.history > 0) ? "Import your YouTube history (Channels → Import from Google) and Karu sorts it into interests you can steer."
    : d.history >= 30 ? "Karu hasn't found separate interests in your history yet. It looks again every week." : "Not enough history yet to find interests — watch a bit more and Karu will sort it."));
  if (d.history > 0) kids.push(h("div", { class: "pills", style: "padding-top:16px" }, h("button", { class: "pill", onclick: () => sheet("Forget my YouTube history",
    h("div", { class: "info" }, "Karu forgets the history you imported and the interests made from it. Your channels and your watching in Karu-tube stay."),
    h("div", { class: "pills", style: "padding:0" },
      h("button", { class: "pill p", onclick: async () => { closeSheet(); try { await post("/tube/v1/history", {}, "DELETE"); snack("Forgotten"); loadInterests(box).catch(() => {}); } catch (e) { snack(e.message); } } }, "Forget it"),
      h("button", { class: "pill", onclick: closeSheet }, "Keep it"))) }, "Forget my YouTube history")));
  box.replaceChildren(...kids);
  if (L && L.stage !== "ready") {   // poll while You is the page on show
    const poll = async () => {
      if (!box.isConnected || TAB !== "you" || stack.length) return;
      try {
        const l = await api("/tube/v1/learning");
        if (!l || l.stage === "ready") return loadInterests(box);
        paint(l);
      } catch (e) {}
      interestTimer = setTimeout(poll, 20000);
    };
    interestTimer = setTimeout(poll, 20000);
  }
}

async function connectPhone(forUid) {
  try {
    const c = await post("/tube/v1/pair", forUid ? { for: forUid } : {});
    const whose = forUid ? c.name + "'s profile" : "your profile";
    sheet(forUid ? "Connect a device for " + c.name : "Connect a phone",
      h("div", { class: "info" }, `Type this code in Karu-tube on the phone. It works once, for 10 minutes, and connects it to ${whose}.`),
      h("div", { style: "font-size:46px;font-weight:900;letter-spacing:.18em;text-align:center;margin:10px 0 16px;color:var(--accent);user-select:text" }, c.code),
      h("ol", {},
        h("li", {}, h("b", {}, "iPhone"), " (no Tailscale needed): open ", h("b", { style: "user-select:text" }, c.web), " in Safari, tap Share → ", h("b", {}, "Add to Home Screen"), ", open Karu-tube from the Home Screen and type the code there."),
        h("li", {}, h("b", {}, "Android"), ": the Karu-tube app (Tailscale on), or the same address in Chrome.")),
      h("div", { class: "info" }, "The phone gets its own key, for Karu-tube only. Disconnect it here any time."));
  } catch (e) { snack(e.message); }
}

// ---------------------------------------------------------------- the player
const YT = "https://www.youtube-nocookie.com";
const Pl = { v: null, list: [], mnext: [], frame: null, t: 0, len: 0, state: -1, acc: 0, tickAt: 0, sentAt: 0, segs: [], skipped: new Set(), info: null, timer: null, autoT: null, extra: 0 };
const ytPost = o => { try { Pl.frame && Pl.frame.contentWindow.postMessage(JSON.stringify(o), YT); } catch (e) {} };
const ytCmd = (func, args) => ytPost({ event: "command", func, args: args || [], id: 1, channel: "widget" });

function allowed(L) {   // the daily limit and bedtime, unless "15 more minutes" was taken
  if (Date.now() < Pl.extra) return true;
  return !(L && (L.over || L.bed_now));
}
function limitSheet(L, then) {
  const bed = L.bed_now;
  sheet(bed ? "It's bedtime" : "That's today's watching",
    h("div", { class: "info" }, bed ? `Karu-tube is off from ${L.bedtime} to ${L.wake} (home time).` : `You've watched ${mins(L.used_min)} today: the limit is ${mins(L.daily_min)}.`),
    h("div", { class: "pills", style: "padding:0" },
      h("button", { class: "pill p", onclick: () => { closeSheet(); if ($("#player").classList.contains("open")) closePlayer(); } }, icon("moon"), "OK"),
      h("button", { class: "pill", onclick: () => { Pl.extra = Date.now() + 15 * 60000; closeSheet(); then && then(); } }, "15 more minutes")));
}
async function play(v, list) {
  if (typeof v === "string") v = { id: v };
  if (HOME && !allowed(HOME.limits)) return limitSheet(HOME.limits, () => play(v, list));
  if (Pl.v) report();
  clearTimeout(Pl.autoT); $("#auto") && $("#auto").remove();
  Pl.v = v; Pl.list = list || [];
  const at = Pl.list.indexOf(v); Pl.mnext = v.kind === "music" && at >= 0 ? Pl.list.slice(at + 1) : [];   // Music: the rest of the list is next
  appCall("track", v.title || "", v.channel || ""); Pl.t = v.pos > 30 && v.len && v.pos / v.len < 0.9 ? v.pos : 0; Pl.len = v.dur || 0; Pl.state = -1; Pl.acc = 0; Pl.segs = []; Pl.skipped = new Set(); Pl.info = null;
  Pl.tickAt = Date.now(); Pl.sentAt = Date.now();
  const box = $("#vbox"); box.replaceChildren();
  const f = Pl.frame = h("iframe", { title: v.title || "Video", allow: "autoplay; encrypted-media; fullscreen; picture-in-picture", allowfullscreen: true, referrerpolicy: "strict-origin-when-cross-origin" });
  f.addEventListener("load", () => { ytPost({ event: "listening", id: 1, channel: "widget" }); ytCmd("addEventListener", ["onStateChange"]); ytCmd("addEventListener", ["onError"]); });
  f.src = `${YT}/embed/${v.id}?enablejsapi=1&autoplay=1&rel=0&playsinline=1&iv_load_policy=3&start=${Math.floor(Pl.t)}&origin=${encodeURIComponent(location.origin)}`;
  box.append(f);
  $("#pmid").textContent = v.channel || "";
  $("#ptitle").textContent = v.title || ""; $("#pwhy").textContent = v.why || "";
  $("#pchan").replaceChildren(); $("#pacts").replaceChildren(); $("#psum").classList.add("hidden"); $("#pdesc").classList.add("hidden"); $("#pnext").replaceChildren();
  const pl = $("#player"); pl.classList.add("open"); pl.scrollTop = 0;
  clearInterval(Pl.timer); Pl.timer = setInterval(tick, 1000);
  api("/tube/v1/sponsor/" + v.id).then(d => { if (Pl.v === v) Pl.segs = d.segments || []; }).catch(() => {});
  try { const d = await api("/tube/v1/video/" + v.id); if (Pl.v !== v) return; Pl.info = d; Object.assign(v, { title: d.title, channel: d.channel, cid: d.cid, dur: d.dur }); fill(d); }
  catch (e) { snack(e.message); }
}
function fill(d) {
  const v = Pl.v;
  $("#ptitle").textContent = d.title; $("#pmid").textContent = d.channel;
  $("#pwhy").textContent = d.why || v.why || "";
  const c = { cid: d.cid, name: d.channel, thumb: d.channel_thumb, following: d.following };
  $("#pchan").replaceChildren(h("button", { style: "display:contents", onclick: () => openChannel(d.cid) }, avatar(c), h("div", { class: "tt" }, h("b", {}, d.channel), h("span", {}, [views(d.views), ago(d.published)].filter(Boolean).join(" · ")))), followBtn(c));
  const acts = $("#pacts");
  const btn = (ic, t, on, fn) => { const b = h("button", { class: on ? "on" : "" }, icon(ic), t); b.addEventListener("click", () => fn(b)); return b; };
  let rating = d.rating;
  const up = btn("up", "Like", rating === 1, () => rate(rating === 1 ? 0 : 1)), dn = btn("dn", "Not for me", rating === -1, () => rate(rating === -1 ? 0 : -1));
  async function rate(r) { rating = r; up.classList.toggle("on", r === 1); dn.classList.toggle("on", r === -1); await markV(v, { rating: r }, r === 1 ? "Karu will show more like this" : r === -1 ? "Karu will show fewer like this" : ""); }
  let later = d.later;
  acts.replaceChildren(up, dn,
    btn("later", "Later", later, b => { later = !later; b.classList.toggle("on", later); markV(v, { later }, later ? "Saved to Watch later" : "Removed from Watch later"); }),
    btn("spark", "Summary", false, () => summary(v)),
    btn("less", "Less like this", false, () => markV(v, { less: true }, "Got it: fewer videos like this")),
    h("a", { href: "https://www.youtube.com/watch?v=" + v.id, target: "_blank", rel: "noopener noreferrer", style: "text-decoration:none;color:inherit;display:inline-flex;align-items:center;gap:7px;padding:9px 15px;border-radius:20px;background:var(--surf2);font-size:14px;font-weight:600" }, icon("ext"), "YouTube"));
  if (d.has_summary) summary(v);
  const desc = $("#pdesc");
  if (d.descr) { desc.textContent = d.descr; desc.classList.remove("hidden", "open"); desc.onclick = () => desc.classList.toggle("open"); }
  appCall("track", d.title || "", d.channel || "");
  const nx = $("#pnext"), nlist = Pl.mnext.length ? Pl.mnext : d.next, from = Pl.mnext.length ? Pl.list : d.next;
  if (nlist && nlist.length) nx.replaceChildren(h("h3", {}, Pl.mnext.length ? "Up next in Music" : "Up next"), ...nlist.map(n => {
    const b = h("button", { class: "nx" }, vthumb(n), h("div", { class: "tt" }, h("div", { class: "t" }, n.title), h("div", { class: "s" }, [n.channel, views(n.views)].filter(Boolean).join(" · ")), n.why ? h("div", { class: "w" }, n.why) : null));
    b.addEventListener("click", () => play(n, from)); return b;
  }));
}
async function summary(v) {
  const box = $("#psum"); box.classList.remove("hidden");
  box.replaceChildren(h("div", { class: "spin" }), h("div", { class: "src", style: "text-align:center" }, "Karu is reading the video's subtitles… (up to a minute)"));
  try {
    const s = await post("/tube/v1/video/" + v.id + "/summary");
    if (Pl.v !== v) return;
    if (!s.text) { box.replaceChildren(h("div", { class: "src" }, "This video has no subtitles or description to summarise.")); return; }
    box.replaceChildren(...s.text.split("\n").filter(l => l.trim()).map(l => h("p", {}, l.replace(/^\s*[-*•]\s*/, "• ").replace(/\*\*/g, ""))),
      h("div", { class: "src" }, s.source === "subtitles" ? "Summary by Karu, from the video's subtitles" : "Summary by Karu, from the description only (no subtitles)"));
  } catch (e) { if (Pl.v === v) box.replaceChildren(h("div", { class: "src" }, e.message)); }
}
function tick() {
  const now = Date.now(), dt = (now - Pl.tickAt) / 1000; Pl.tickAt = now;
  if (Pl.state === 1) {
    Pl.acc += Math.min(dt, 5); Pl.t += Math.min(dt, 5);
    for (const s of Pl.segs) {
      const k = s.start + ":" + s.end;
      if (Pl.t >= s.start && Pl.t < s.end - 0.6 && !Pl.skipped.has(k)) { Pl.skipped.add(k); ytCmd("seekTo", [s.end, true]); Pl.t = s.end; snack(s.kind === "sponsor" ? "Skipped a sponsor segment" : "Skipped a self-promotion"); }
    }
    if (now - Pl.sentAt > 20000) report();
  }
}
async function report(ended) {
  const v = Pl.v; if (!v) return;
  const add = Pl.acc; Pl.acc = 0; Pl.sentAt = Date.now();
  if (!add && !ended && Pl.t < 1) return;
  try {
    const r = await post("/tube/v1/watch", { id: v.id, pos: Pl.t, len: Pl.len, add, ended: !!ended });
    if (HOME) HOME.limits = r.limits;
    if (!allowed(r.limits) && Pl.v === v && Pl.state === 1) { ytCmd("pauseVideo"); limitSheet(r.limits, () => ytCmd("playVideo")); }
  } catch (e) {}
}
function ended() {
  report(true);
  const d = Pl.info, music = Pl.mnext.length > 0, nxt = music ? Pl.mnext[0] : d && d.next && d.next[0], from = music ? Pl.list : d && d.next;
  if (!nxt || !(HOME ? HOME.settings.autoplay : true)) return;
  let n = 6;
  const lab = h("b", {}, n);
  const box = h("div", { id: "auto" }, h("div", {}, "Next in ", lab, ": ", nxt.title.slice(0, 40)),
    h("button", { class: "pill p", onclick: () => { clearTimeout(Pl.autoT); box.remove(); play(nxt, from); } }, "Play now"),
    h("button", { class: "pill", onclick: () => { clearTimeout(Pl.autoT); box.remove(); } }, "Cancel"));
  $("#vbox").append(box);
  if (music) n = 3;   // songs: a short pause between them
  lab.textContent = n;
  const step = () => { n -= 1; lab.textContent = n; if (n <= 0) { box.remove(); play(nxt, from); } else Pl.autoT = setTimeout(step, 1000); };
  Pl.autoT = setTimeout(step, 1000);
}
addEventListener("message", e => {
  if (!Pl.frame || e.source !== Pl.frame.contentWindow || !/^https:\/\/www\.youtube(-nocookie)?\.com$/.test(e.origin)) return;
  let d; try { d = typeof e.data === "string" ? JSON.parse(e.data) : e.data; } catch (x) { return; }
  if (!d || typeof d !== "object") return;
  const info = d.info;
  if ((d.event === "infoDelivery" || d.event === "initialDelivery") && info && typeof info === "object") {
    if (typeof info.currentTime === "number") Pl.t = info.currentTime;
    if (typeof info.duration === "number" && info.duration > 0) Pl.len = info.duration;
    if (typeof info.playerState === "number") setState(info.playerState);
  }
  if (d.event === "onStateChange" && typeof info === "number") setState(info);
  if (d.event === "onError") videoError(+info);
});
function setState(s) {
  const was = Pl.state; Pl.state = s;
  if (s === was) return;
  appCall("playing", s === 1);
  if (s === 0) ended();
  else if (s === 2 && was === 1) report();
}
function videoError(code) {
  const why = code === 101 || code === 150 ? "This video can't be played outside YouTube." : code === 100 ? "This video is no longer available." :
    code === 153 ? "YouTube refused to play it here (error 153)." : "This video can't be played here.";
  const nxt = Pl.info && Pl.info.next && Pl.info.next[0];
  $("#vbox").append(h("div", { class: "over" }, h("div", {}, h("b", {}, why), h("p", {}, "You can still open it on YouTube."),
    h("div", { class: "pills", style: "justify-content:center" },
      h("a", { class: "pill", href: "https://www.youtube.com/watch?v=" + Pl.v.id, target: "_blank", rel: "noopener noreferrer", style: "text-decoration:none;color:inherit" }, icon("ext"), "YouTube"),
      nxt ? h("button", { class: "pill p", onclick: () => play(nxt, Pl.info.next) }, "Next video") : null))));
}
function closePlayer() {
  report(); clearInterval(Pl.timer); clearTimeout(Pl.autoT); appCall("playing", false);
  $("#player").classList.remove("open");
  setTimeout(() => { if (!$("#player").classList.contains("open")) { $("#vbox").replaceChildren(); Pl.frame = null; } }, 450);
  Pl.v = null;
  if (TAB === "home" && !stack.length) refreshPage();
}
$("#pdown").append(icon("down"));
$("#pdown").addEventListener("click", closePlayer);
addEventListener("keydown", e => { if (e.key === "Escape") { if ($("#sheet").classList.contains("on")) closeSheet(); else if (shortsOpen()) closeShorts(); else if ($("#player").classList.contains("open")) closePlayer(); } });
addEventListener("pagehide", () => { report(); shReport(); });

// ---------------------------------------------------------------- Shorts: the swipe feed
// One slide per Short; only the one on screen has YouTube's player (the others show their picture). A clear layer over
// the player takes the taps (pause) and lets swipes scroll the feed (a player would swallow them). When one ends, the
// next comes up. Time counts in the day and in the day's Shorts (Settings: Shorts a day).
const SH = { list: [], i: -1, frame: null, state: -1, t: 0, len: 0, acc: 0, tickAt: 0, sentAt: 0, loading: false, done: false, timer: null, obs: null, extra: 0 };
const shPost = o => { try { SH.frame && SH.frame.contentWindow.postMessage(JSON.stringify(o), YT); } catch (e) {} };
const shCmd = (func, args) => shPost({ event: "command", func, args: args || [], id: 2, channel: "widget" });
const shortsOpen = () => $("#shorts").classList.contains("open");
function shortsAllowed(L) {
  if (Date.now() < SH.extra) return true;
  return allowed(L) && !(L && L.shorts_over);
}
function shortsLimitSheet(L, then) {
  if (!L.shorts_over || L.over || L.bed_now) return limitSheet(L, then);
  sheet("That's today's Shorts",
    h("div", { class: "info" }, `You've watched ${mins(L.shorts_used)} of Shorts today: the limit is ${mins(L.shorts_min)}.`),
    h("div", { class: "pills", style: "padding:0" },
      h("button", { class: "pill p", onclick: () => { closeSheet(); if (shortsOpen()) closeShorts(); } }, icon("moon"), "OK"),
      h("button", { class: "pill", onclick: () => { SH.extra = Date.now() + 5 * 60000; closeSheet(); then && then(); } }, "5 more minutes")));
}
function sslide(v, i) {
  const box = h("div", { class: "sbox" }, img(thumb(v.id, "hqdefault")), h("div", { class: "tap" }), h("div", { class: "pz" }, icon("play")),
    h("div", { class: "sinfo" }, h("b", {}, v.channel || ""), h("div", { class: "t" }, v.title || ""), v.why ? h("div", { class: "w" }, v.why) : null),
    h("div", { class: "sprog" }, h("i")));
  box.querySelector(".tap").addEventListener("click", () => { if (SH.i !== i) return; SH.state === 1 ? shCmd("pauseVideo") : shCmd("playVideo"); });
  let rating = v.rating || 0;
  const up = h("button", { "aria-label": "Like", class: rating === 1 ? "on" : "" }, icon("up"));
  up.addEventListener("click", () => { rating = rating === 1 ? 0 : 1; up.classList.toggle("on", rating === 1); markV(v, { rating }, rating ? "Karu will show more like this" : ""); });
  const side = h("div", { class: "sside" }, up,
    h("button", { "aria-label": "Not for me", onclick: () => { markV(v, { rating: -1 }, "Fewer like this"); shGo(1); } }, icon("dn")),
    h("button", { "aria-label": "Less like this", onclick: () => { markV(v, { less: true }, "Got it: less like this"); shGo(1); } }, icon("less")),
    h("button", { "aria-label": "Channel", onclick: () => { closeShorts(); openChannel(v.cid); } }, icon("people")));
  box.append(side);
  const s = h("div", { class: "slide", "data-i": String(i) }, box);
  return s;
}
function openShorts(list, start) {
  const L = HOME && HOME.limits;
  if (L && !shortsAllowed(L)) return shortsLimitSheet(L, () => openShorts(list, start));
  if ($("#player").classList.contains("open")) closePlayer();
  SH.list = list.slice(); SH.i = -1; SH.done = false; SH.loading = false;
  const feed = $("#sfeed"); feed.replaceChildren(...SH.list.map(sslide));
  $("#shorts").classList.add("open");
  if (SH.obs) SH.obs.disconnect();
  SH.obs = new IntersectionObserver(es => { for (const e of es) if (e.isIntersecting) activate(+e.target.dataset.i); }, { root: feed, threshold: 0.6 });
  feed.querySelectorAll(".slide").forEach(s => SH.obs.observe(s));
  feed.scrollTop = feed.clientHeight * (start || 0);
  activate(start || 0);
  clearInterval(SH.timer); SH.tickAt = Date.now(); SH.timer = setInterval(shTick, 1000);
}
function activate(i) {
  if (i === SH.i || !SH.list[i]) return;
  if (SH.i >= 0) { shReport(); const old = $("#sfeed").children[SH.i]; if (old) { old.querySelector("iframe")?.remove(); old.querySelector(".sbox").classList.remove("paused"); } }
  SH.i = i; const v = SH.list[i];
  Object.assign(SH, { state: -1, t: 0, len: v.dur || 0, acc: 0, sentAt: Date.now() });
  const box = $("#sfeed").children[i].querySelector(".sbox");
  const f = SH.frame = h("iframe", { title: v.title || "Short", allow: "autoplay; encrypted-media", referrerpolicy: "strict-origin-when-cross-origin" });
  f.addEventListener("load", () => { shPost({ event: "listening", id: 2, channel: "widget" }); shCmd("addEventListener", ["onStateChange"]); });
  f.src = `${YT}/embed/${v.id}?enablejsapi=1&autoplay=1&controls=0&rel=0&playsinline=1&iv_load_policy=3&fs=0&origin=${encodeURIComponent(location.origin)}`;
  box.querySelector(".tap").before(f);
  if (i >= SH.list.length - 4) moreShorts();
}
async function moreShorts() {
  if (SH.loading || SH.done) return; SH.loading = true;
  try {
    const d = await api("/tube/v1/shorts?skip=" + SH.list.map(v => v.id).join(","));
    if (!d.videos.length) { SH.done = true; $("#sfeed").append(h("div", { class: "slide" }, h("div", { class: "send" }, "That's all the Shorts for now. Karu looks for more in the background: come back later."))); }
    for (const v of d.videos) { const s = sslide(v, SH.list.length); SH.list.push(v); $("#sfeed").append(s); SH.obs.observe(s); }
  } catch (e) {}
  SH.loading = false;
}
function shGo(d) { const f = $("#sfeed"); f.scrollTo({ top: f.clientHeight * Math.max(0, SH.i + d), behavior: "smooth" }); }
function shState(s) {
  const was = SH.state; SH.state = s; if (s === was) return;
  appCall("playing", s === 1);
  const box = $("#sfeed").children[SH.i]?.querySelector(".sbox");
  if (box) box.classList.toggle("paused", s === 2);
  if (s === 0) { shReport(true); shGo(1); }
  else if (s === 2 && was === 1) shReport();
}
function shTick() {
  const now = Date.now(), dt = Math.min((now - SH.tickAt) / 1000, 5); SH.tickAt = now;
  if (SH.state !== 1) return;
  SH.acc += dt; SH.t += dt;
  const bar = $("#sfeed").children[SH.i]?.querySelector(".sprog i");
  if (bar && SH.len) bar.style.width = Math.min(100, SH.t / SH.len * 100) + "%";
  if (now - SH.sentAt > 15000) shReport();
}
async function shReport(ended) {
  const v = SH.list[SH.i]; if (!v) return;
  const add = SH.acc; SH.acc = 0; SH.sentAt = Date.now();
  if (!add && !ended) return;
  try {
    const r = await post("/tube/v1/watch", { id: v.id, pos: SH.t, len: SH.len, add, ended: !!ended, short: true });
    if (HOME) HOME.limits = r.limits;
    if (!shortsAllowed(r.limits) && shortsOpen()) { shCmd("pauseVideo"); shortsLimitSheet(r.limits, () => shCmd("playVideo")); }
  } catch (e) {}
}
function closeShorts() {
  if (!shortsOpen()) return;
  shReport(); clearInterval(SH.timer); if (SH.obs) SH.obs.disconnect();
  $("#shorts").classList.remove("open"); $("#sfeed").replaceChildren(); SH.frame = null; SH.i = -1;
  appCall("playing", false);
  if (TAB === "home" && !stack.length) refreshPage();
}
addEventListener("message", e => {
  if (!SH.frame || e.source !== SH.frame.contentWindow || !/^https:\/\/www\.youtube(-nocookie)?\.com$/.test(e.origin)) return;
  let d; try { d = typeof e.data === "string" ? JSON.parse(e.data) : e.data; } catch (x) { return; }
  if (!d || typeof d !== "object") return;
  const info = d.info;
  if ((d.event === "infoDelivery" || d.event === "initialDelivery") && info && typeof info === "object") {
    if (typeof info.currentTime === "number") SH.t = info.currentTime;
    if (typeof info.duration === "number" && info.duration > 0) SH.len = info.duration;
    if (typeof info.playerState === "number") shState(info.playerState);
  }
  if (d.event === "onStateChange" && typeof info === "number") shState(info);
});
$("#sclose").append(icon("close")); $("#sclose").addEventListener("click", closeShorts);
$("#sup").append(icon("down")); $("#sup").firstChild.style.transform = "rotate(180deg)"; $("#sup").addEventListener("click", () => shGo(-1));
$("#sdown").append(icon("down")); $("#sdown").addEventListener("click", () => shGo(1));
addEventListener("keydown", e => {
  if (!shortsOpen() || $("#sheet").classList.contains("on")) return;
  if (e.key === "ArrowDown" || e.key === "PageDown") { e.preventDefault(); shGo(1); }
  else if (e.key === "ArrowUp" || e.key === "PageUp") { e.preventDefault(); shGo(-1); }
  else if (e.key === " ") { e.preventDefault(); SH.state === 1 ? shCmd("pauseVideo") : shCmd("playVideo"); }
});

// ---------------------------------------------------------------- the app's hooks (MainActivity calls these)
window.KT_BACK = () => {   // the back button: true if the page used it
  if ($("#setup")) return false;
  if ($("#sheet").classList.contains("on")) { closeSheet(); return true; }
  if (shortsOpen()) { closeShorts(); return true; }
  if ($("#player").classList.contains("open")) { closePlayer(); return true; }
  if (stack.length) { back(); return true; }
  if (TAB !== "home") { go("home"); return true; }
  return false;
};
window.KT_PAUSE = () => { if (Pl.frame && Pl.state === 1) ytCmd("pauseVideo"); if (SH.frame && SH.state === 1) shCmd("pauseVideo"); };   // leaving the app (unless Play in the background)
window.KT_TOGGLE = () => {   // the notification's Pause / Play
  if (shortsOpen() && SH.frame) return SH.state === 1 ? shCmd("pauseVideo") : shCmd("playVideo");
  if (Pl.frame) Pl.state === 1 ? ytCmd("pauseVideo") : ytCmd("playVideo");
};
let pendingOpen = "";
window.KT_OPEN = async text => {   // a link shared to the app (Share → Karu-tube)
  text = String(text || "");
  if (!TOKEN) { pendingOpen = text; return; }
  const m = text.match(/(?:youtube\.com\/(?:watch\?(?:[^#\s]*&)?v=|shorts\/|live\/|embed\/)|youtu\.be\/)([\w-]{11})/);
  if (m) return play({ id: m[1] });
  if (/youtube\.com\/(@|channel\/|c\/|user\/)/.test(text)) {
    try { const d = await api("/tube/v1/channels/find?q=" + encodeURIComponent(text.match(/https?:\/\/\S+/)[0])); if (d.channels[0]) return openChannel(d.channels[0].cid); } catch (e) {}
  }
  snack("That isn't a YouTube video or channel link");
};

// ---------------------------------------------------------------- sign in
function setup() {
  if ($("#setup")) return;
  const inp = h("input", { type: "text", placeholder: "Pairing code or Karu key", autocomplete: "off", inputmode: "text" });
  const err = h("div", { class: "err" });
  const go2 = async () => {
    const v = inp.value.trim(); if (!v) return;
    err.textContent = "";
    try {
      let tok = v;
      if (/^\d{6}$/.test(v)) {
        const pairWith = path => fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ code: v, name: APP ? "Android app" : IOS ? (STANDALONE ? "iPhone (Home Screen)" : "iPhone (Safari)") : "A browser" }) });
        let r = await pairWith("/tube/pair");            // a code from Karu-tube's You tab: a Karu-tube-only key
        if (r.status === 404 && !APP && location.port) r = await pairWith("/users/pair");   // a code from the owner's Users page
        const d = await r.json().catch(() => ({}));
        if (!r.ok) throw new Error(d.detail || "That code didn't work");
        tok = d.token;
      }
      const r = await fetch("/tube/v1/prefs", { headers: { "X-Token": tok } });
      if (!r.ok) throw new Error("That key isn't accepted");
      try { localStorage.tok = tok; } catch (e) {}
      location.reload();
    } catch (e) { err.textContent = e.message; }
  };
  inp.addEventListener("keydown", e => { if (e.key === "Enter") go2(); });
  document.body.append(h("div", { id: "setup" }, h("div", { class: "logo" }, "Karu", h("span", {}, "-tube")),
    h("p", {}, "YouTube, with Karu choosing what comes up for you."),
    h("small", {}, APP ? "On a computer or in a browser where Karu-tube is open as you: You → Connect a phone. Type the 6-digit code here."
      : "Type the 6-digit code from Karu-tube's You tab (Connect a phone), or ask whoever runs this Karu for one."), inp, err,
    h("button", { class: "pill p", onclick: go2 }, "Continue"),
    IOS && !STANDALONE ? h("small", { style: "margin-top:18px" }, h("b", {}, "On iPhone: "), "tap Share, then ", h("b", {}, "Add to Home Screen"), " first. Open Karu-tube from there and type the code in it (Safari and the Home Screen keep separate sign-ins).") : null));
}

// ---------------------------------------------------------------- start
if (!TOKEN) setup();
else { buildNav(); go(store.get("tab", "home"), true); requestAnimationFrame(markNav); addEventListener("resize", markNav); }
