/* Jarvis chat page. Talks to the same server routes as before. */
(() => {
"use strict";

const base = location.pathname.replace(/\/$/, "");          // stays inside the Home Assistant ingress path
const $ = (id) => document.getElementById(id);
const phone = matchMedia("(max-width: 899px)");
const thread = $("thread"), scroller = $("scroll"), box = $("text"), picker = $("picker");

/* ------------------------------------------------------------------ small helpers */
function el(tag, props, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k === "class") n.className = v;
    else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else if (k in n && typeof v !== "string") n[k] = v;
    else n.setAttribute(k, v === true ? "" : v);
  }
  n.append(...kids.flat().filter((x) => x != null && x !== false));
  return n;
}
function ico(name, small) {
  const s = document.createElementNS("http://www.w3.org/2000/svg", "svg"), u = document.createElementNS("http://www.w3.org/2000/svg", "use");
  s.setAttribute("class", small ? "ico s" : "ico"); s.setAttribute("aria-hidden", "true");
  u.setAttribute("href", "#i-" + name); s.append(u);
  return s;
}
function mark(kind) {
  const s = $("markTemplate").content.firstElementChild.cloneNode(true);
  if (kind) s.classList.add(kind);
  return s;
}
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const store = {
  get(k) { try { return localStorage.getItem(k); } catch { return null; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch { /* private window */ } },
};
const isTemp = (id) => !id || String(id).startsWith("temp-");
const enc = encodeURIComponent;

async function api(path, opts) {
  const r = await fetch(base + path, opts);
  if (r.status === 401) signedOut();
  if (!r.ok) throw Object.assign(new Error("HTTP " + r.status), { status: r.status });
  return r.json();
}
const post = (path, body, method = "POST") =>
  api(path, { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });

let toastTimer;
function toast(text, action, run) {
  const t = $("toast");
  t.replaceChildren(text, ...(action ? [el("button", { type: "button", onclick: () => { t.hidden = true; run(); } }, action)] : []));
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { t.hidden = true; }, action ? 9000 : 4000);
}

/* ------------------------------------------------------------------ state */
const SITE = window.JARVIS || { devices: [] }, DEV = Object.fromEntries(SITE.devices.map((d) => [d.id, d]));      // your computers, from .env
const SIR = SITE.address ? `, ${SITE.address}` : "";
const MACHINES = {
  mac:    { name: DEV.mac?.name || "Mac",         spec: DEV.mac?.specs || "",   status: "mac" },
  light:  { name: DEV.light?.name || "Second PC", spec: DEV.light?.specs || "", status: "old" },
  heavy:  { name: DEV.heavy?.name || "Main PC",   spec: DEV.heavy?.specs || "", status: "new" },
  cloud:  { name: DEV.cloud?.name || "Cloud",     spec: "",                     status: "cloud" },
  banana: { name: "Nano Banana",                  spec: "",                     status: "cloud" },
};
const ready = (t) => (t === "banana" ? SITE.gemini : DEV[t]?.enabled), TIERS = ["mac", "light", "heavy", "cloud"].filter(ready);
if (!TIERS.length) TIERS.push("cloud");
const MODES = {
  chat:  { name: "Chat",  icon: "chat",  about: "Ask anything",                hint: "Message Jarvis",       on: ["mac", "light", "heavy", "cloud"] },
  code:  { name: "Coding", icon: "terminal", about: "Uses the coding models",  hint: "Ask a coding question", on: ["mac", "light", "heavy", "cloud"] },
  agent: { name: "Agent", icon: "agent", about: "Does the task on your PC",    hint: "Describe a task",      on: ["mac", "light", "heavy", "cloud"] },
  image: { name: "Image", icon: "image", about: "Make or edit a picture",      hint: "Describe an image",    on: ["heavy", "light", "cloud", "banana"] },
  video: { name: "Video", icon: "video", about: "Make a short clip",           hint: "Describe a video",     on: ["heavy", "light"] },
};
for (const m of Object.values(MODES)) { const all = m.on; m.on = all.filter(ready); if (!m.on.length) m.on = [all[all.length - 1]]; }      // only what is set up
const QUALITY = { light: [8, 3], medium: [12, 4], high: [20, 6], max: [30, 8] };
const SEATS = { better: ["deepseek", "mistral", "nemotron"], fast: ["gemini", "lightning"] };

const cfg = {
  mode: "chat", web: store.get("jarvis_web_mode") === "online", enhance: false, speak: false,
  tier: TIERS.includes(SITE.tier) ? SITE.tier : TIERS[0], agent: MODES.agent.on[0], image: MODES.image.on[0], video: MODES.video.on[0],
  speed: { mac: "fast", light: "fast", heavy: "fast", cloud: "fast" },
  seats: { better: [...SEATS.better], fast: ["gemini"] },
  img: { w: 1024, h: 1024, denoise: 0.75 },
  vid: { w: 512, h: 288, sec: 5, quality: "light", base: 8, refine: 3, two: true, stitch: false, total: 30, seed: 0 },
};
try {                                                       // the machine and settings you last used; always starts in Chat
  const old = JSON.parse(store.get("jarvis_chat_settings") || "{}");
  for (const k of ["tier", "agent", "image", "video"]) if ((k === "tier" ? TIERS : MODES[k].on).includes(old[k])) cfg[k] = old[k];
  for (const k of ["speed", "seats", "img", "vid"]) if (old[k]) Object.assign(cfg[k], old[k]);
} catch { /* start fresh */ }
const save = () => store.set("jarvis_chat_settings", JSON.stringify({ tier: cfg.tier, agent: cfg.agent, image: cfg.image, video: cfg.video, speed: cfg.speed, seats: cfg.seats, img: cfg.img, vid: cfg.vid }));

const here = (id) => { try { id == null ? sessionStorage.removeItem("jarvis_chat") : sessionStorage.setItem("jarvis_chat", String(id)); } catch { /* private window */ } };
const talking = (m = cfg.mode) => m === "chat" || m === "code";      // both are conversations on the same machines, with different models
const slot = () => ({ chat: "tier", code: "tier", agent: "agent", image: "image", video: "video" }[cfg.mode]);
const state = { user: null, chats: [], chatId: null, nav: 0, messages: [], first: 0, sending: false, live: null, files: [], keep: true, space: null, up: {}, models: null, empty: new Set() };

/* ------------------------------------------------------------------ Markdown, for text that is still arriving */
let mdReady = false;
function markdown(text) {
  if (!window.marked) return `<p>${esc(text).replace(/\n/g, "<br>")}</p>`;
  if (!mdReady) {
    marked.use({ gfm: true, breaks: true, renderer: { html(t) { return esc(typeof t === "string" ? t : t.raw ?? t.text); } } });
    mdReady = true;
  }
  return marked.parse(text);
}

/* Old saved replies hold tables as separate "| a | b |" paragraphs. Rebuild those. */
function mendTables(root) {
  const isRow = (n) => n && n.tagName === "P" && /^\|.*\|/.test(n.textContent.trim());
  const isGap = (n) => n && n.tagName === "DIV" && !n.children.length && !n.textContent.trim();
  const rule = (cells) => cells.every((c) => c === "" || /^:?-{2,}:?$/.test(c));
  for (const holder of [root, ...root.querySelectorAll(".md")]) {
    for (const p of holder.querySelectorAll(":scope > p")) if (/^\s*([-*_])\1{2,}\s*$/.test(p.textContent)) p.remove();
    let n = holder.firstElementChild;
    while (n) {
      if (!isRow(n)) { n = n.nextElementSibling; continue; }
      const start = n, used = [];
      while (isRow(n) || (isGap(n) && isRow(n.nextElementSibling))) { used.push(n); n = n.nextElementSibling; }
      const rows = used.filter(isRow).map((p) => p.textContent.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim()));
      const head = rows.length > 1 && rule(rows[1]), data = rows.filter((c) => !rule(c)), table = el("table");
      if (head) table.append(el("thead", {}, el("tr", {}, data.shift().map((c) => el("th", {}, c)))));
      table.append(el("tbody", {}, data.map((r) => el("tr", {}, r.map((c) => el("td", {}, c))))));
      start.before(table);
      used.forEach((p) => p.remove());
    }
  }
}

function copyText(text) {
  const byHand = () => {
    const t = el("textarea", { style: "position:fixed;opacity:0" });
    t.value = text; document.body.append(t); t.select();
    try { document.execCommand("copy"); } finally { t.remove(); }
  };
  return navigator.clipboard?.writeText ? navigator.clipboard.writeText(text).catch(byHand) : Promise.resolve(byHand());
}
function copyButton(get, label) {
  const b = el("button", { type: "button", class: label ? "copybtn" : "iconbtn sm", title: "Copy", "aria-label": "Copy" }, ico("copy", true), label || "");
  let timer;
  b.addEventListener("click", async () => {
    await copyText(get());
    b.replaceChildren(ico("check", true), label ? "Copied" : "");
    clearTimeout(timer);
    timer = setTimeout(() => b.replaceChildren(ico("copy", true), label || ""), 2000);
  });
  return b;
}

/* Web addresses and [name](address) that the server leaves as plain text. */
function linkUp(body) {
  const walk = document.createTreeWalker(body, NodeFilter.SHOW_TEXT, (n) => (/https?:\/\//.test(n.data) && !n.parentElement.closest("a, pre, code, .inline-code") ? 1 : 3)), found = [];
  while (walk.nextNode()) found.push(walk.currentNode);
  for (const n of found) {
    const out = document.createDocumentFragment(), re = /\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)|https?:\/\/[^\s<>"]*[^\s<>"'.,:;!?)\]]/g;
    let at = 0, m;
    while ((m = re.exec(n.data))) { out.append(n.data.slice(at, m.index), el("a", { href: m[2] || m[0] }, m[1] || m[0])); at = re.lastIndex; }
    if (at) { out.append(n.data.slice(at)); n.replaceWith(out); }
  }
}

/* Turn a reply from the server into the page's own parts: code cards, scrolling tables, source links. */
function dress(body) {
  mendTables(body);
  linkUp(body);
  for (const t of body.querySelectorAll("table")) { const w = el("div", { class: "table" }); t.replaceWith(w); w.append(t); }
  for (const a of body.querySelectorAll("a[href]")) {
    if (/^\s*javascript:/i.test(a.getAttribute("href"))) a.removeAttribute("href");
    else if (!a.hasAttribute("download")) { a.target = "_blank"; a.rel = "noopener noreferrer"; }
  }
  for (const pre of body.querySelectorAll("pre")) {
    const code = pre.querySelector("code") || pre, lang = (/language-([\w+#-]+)/.exec(code.className) || [])[1];
    const card = el("div", { class: "code" });
    pre.replaceWith(card);
    card.append(el("div", { class: "code-bar" }, el("span", {}, lang && lang !== "plaintext" ? lang : "text"), copyButton(() => code.textContent, "Copy")), pre);
    if (window.Prism && lang && Prism.languages[lang]) Prism.highlightElement(code);
  }
  for (const d of body.querySelectorAll("div")) {
    if (d.children.length < 2 || d.firstElementChild.textContent.trim() !== "Sources") continue;
    const links = [...d.querySelectorAll("a[href]")];
    if (links.length) d.replaceWith(el("div", { class: "sources", "aria-label": "Sources" }, links.map((a) =>
      el("a", { href: a.href, target: "_blank", rel: "noopener noreferrer", title: a.textContent }, ico("link", true), el("span", {}, a.textContent)))));
  }
  for (const s of body.querySelectorAll("details.agent-thought > summary")) {
    const n = s.parentElement.querySelectorAll(".agent-thought-content > div").length;
    s.textContent = n === 1 ? "1 step taken" : `${n} steps taken`;
  }
  for (const img of body.querySelectorAll("img")) { img.style.cursor = "zoom-in"; img.addEventListener("click", () => viewPicture({ name: img.alt || "Picture", url: img.src })); }
  return body;
}

/* ------------------------------------------------------------------ messages */
const fileSize = (n) => (n < 1024 ? `${n} B` : n < 1048576 ? `${Math.round(n / 1024)} KB` : n < 1073741824 ? `${(n / 1048576).toFixed(1)} MB` : `${(n / 1073741824).toFixed(1)} GB`);
const uploadUrl = (id, down) => `${base}/api/uploads/${enc(id)}${down ? "?download=1" : ""}`;
const fileChip = (f, note) => el("span", { class: note ? "gone" : null }, ico(isAudio(f) ? "audio" : "file", true), el("b", {}, f.name, note ? el("small", {}, note) : null));
/* A picture over the chat, full size: one you sent (by id) or one in a reply (by address). A tap anywhere or the back button closes it. */
function viewPicture(f) {
  const ours = f.id || new URL(f.url, location.href).origin === location.origin;      // a browser won't download from another site
  const d = el("dialog", { class: "viewer", "aria-label": f.name }, el("img", { src: f.url || uploadUrl(f.id), alt: f.name }),
    el("div", {}, ours ? el("a", { href: f.url || uploadUrl(f.id, true), download: "", class: "btn" }, "Download") : null, el("button", { type: "button", class: "btn" }, "Close")));
  const back = () => d.close();
  d.addEventListener("click", (e) => { if (!e.target.closest("a")) d.close(); });
  d.addEventListener("close", () => { removeEventListener("popstate", back); if (history.state?.picture) history.back(); d.remove(); });
  history.pushState({ picture: true }, "");
  addEventListener("popstate", back);
  document.body.append(d);
  d.showModal();
}
function sentFile(f) {
  if (f instanceof File) {                                  // just sent: shown from this device until the reply is in
    if (!f.type.startsWith("image/")) return fileChip(f);
    const i = el("img", { alt: f.name });
    i.src = URL.createObjectURL(f);
    i.onload = () => URL.revokeObjectURL(i.src);
    i.onerror = () => i.replaceWith(fileChip(f));           // a HEIC photo outside Safari
    return i;
  }
  if (!f.id) return fileChip(f, f.note || "Not saved");
  let show;
  if (f.kind === "image") {
    const i = el("img", { src: uploadUrl(f.id), alt: f.name, loading: "lazy" });
    show = el("button", { type: "button", class: "pic", title: f.name, "aria-label": `Open ${f.name}`, onclick: () => viewPicture(f) }, i);
    i.onerror = () => show.replaceWith(fileChip(f, "Can't be opened right now"));
  } else show = el("a", { class: "doc", href: uploadUrl(f.id, true), download: "", title: `Download ${f.name}` }, ico(isAudio(f) ? "audio" : "file"), el("b", {}, f.name, el("small", {}, `${fileSize(f.size)}, download`)));
  return el("div", { class: "kept" }, show, el("button", { type: "button", class: "askagain", onclick: () => askAgain(f) }, ico("refresh", true), "Ask about this again"));
}
function askAgain(f) {
  if (!state.files.some((x) => x.saved && x.id === f.id)) addFiles([{ saved: true, id: f.id, name: f.name, type: f.type, size: f.size, kind: f.kind }]);
  box.focus();
}
function mine(text, files) {
  const list = (files || []).map(sentFile);
  return el("div", { class: "msg mine" }, list.length ? el("div", { class: "sent-files" }, list) : null, text ? el("div", { class: "bubble" }, text) : null);
}
const readable = (body) => {                                // what you would read, without buttons, steps, sources or web pictures
  const skip = [...body.querySelectorAll(".code-bar, .sources, .webpics, details")];
  skip.forEach((n) => { n.hidden = true; });
  const t = body.innerText.trim();
  skip.forEach((n) => { n.hidden = false; });
  return t;
};
/* Cards for lights and switches. They are saved in the message as a hidden marker, and must sit right inside the message element. */
function cardsIn(body, msg, old) {
  for (const m of body.querySelectorAll(".jd-saved[data-cards]")) {
    let cards = [];
    try { cards = JSON.parse(m.dataset.cards); } catch { /* not ours */ }
    m.remove();
    if (old) cards.forEach((c) => { delete c.state; });      // how it is now comes from Home Assistant
    const shown = window.JarvisCards?.show(msg, cards);
    if (shown) msg.insertBefore(shown, msg.querySelector(":scope > .acts"));
  }
}
function reply(html, old) {
  const body = el("div", { class: "body" });
  body.innerHTML = html;
  dress(body);
  for (const m of body.querySelectorAll(".meeting[data-meeting]")) meetingCard(m);
  const say = el("button", { type: "button", class: "iconbtn sm", title: "Read aloud", "aria-label": "Read aloud" }, ico("volume", true));
  say.addEventListener("click", () => speak(readable(body), say));
  const msg = el("div", { class: "msg jarvis" }, body, el("div", { class: "acts" }, copyButton(() => readable(body)), say));
  cardsIn(body, msg, old);
  return msg;
}
const message = (m) => (m.role === "user" ? mine(m.content, m.files) : reply(m.html?.trim() ? m.html : `<p>${esc(m.content).replace(/\n/g, "<br>")}</p>`, true));

/* Stay at the newest message unless you have scrolled up to read. */
let pinned = true;
const toBottom = () => { pinned = true; scroller.scrollTop = scroller.scrollHeight; };
scroller.addEventListener("scroll", () => {
  const left = scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight;
  pinned = left < 60;
  $("toEnd").classList.toggle("show", left > 300);
  document.body.classList.toggle("scrolled", scroller.scrollTop > 4);
}, { passive: true });
new ResizeObserver(() => { if (pinned) scroller.scrollTop = scroller.scrollHeight; }).observe(thread);
new ResizeObserver(() => { if (pinned) scroller.scrollTop = scroller.scrollHeight; }).observe(scroller);
$("toEnd").addEventListener("click", toBottom);

const PAGE = 40;
function showMessages() {
  state.first = Math.max(0, state.messages.length - PAGE);
  thread.replaceChildren(...state.messages.slice(state.first).map(message));
  olderButton();
  toBottom();
}
function olderButton() {
  if (!state.first) return;
  const b = el("button", { type: "button", class: "older" }, "Show earlier messages");
  b.addEventListener("click", () => {
    const from = Math.max(0, state.first - PAGE), part = state.messages.slice(from, state.first), height = scroller.scrollHeight, top = scroller.scrollTop;
    b.replaceWith(...part.map(message));
    state.first = from;
    olderButton();
    scroller.scrollTop = top + scroller.scrollHeight - height;
  });
  thread.prepend(b);
}

function greeting(home) {
  const h = new Date().getHours(), part = h < 5 ? "Good evening" : h < 12 ? "Good morning" : h < 18 ? "Good afternoon" : "Good evening";
  thread.replaceChildren();
  $("hello")?.remove();
  thread.hidden = true;
  scroller.append(el("div", { class: "hello" + (home ? " home" : ""), id: "hello" },
    el("button", { type: "button", class: "markbtn", title: home ? "New chat" : "Jarvis home", "aria-label": home ? "New chat" : "Jarvis home", onclick: home ? newChat : goHome }, mark("big")),
    el("h1", {}, `${part}${SIR}`), home ? Jarvis.tiles({ chat: newChat }) : [el("p", {}, state.user ? "What can I do for you?" : "You're a guest, so this chat won't be saved."), el("div", { class: "fleet", id: "fleet" })]));
  drawFleet();
}
/* The home page: the same greeting with your apps under it. It has its own address, so Back works and other pages can link to it. */
const goHome = () => { if (location.hash !== "#home") history.pushState(null, "", "#home"); showHome(); };
function showHome() {
  blank();
  greeting(true);
  $("title").firstElementChild.textContent = document.title = "Jarvis";
}
function leaveHome() { if (location.hash === "#home") history.replaceState(null, "", location.pathname + location.search); }
addEventListener("hashchange", () => { if (location.hash === "#home") showHome(); else if ($("hello")?.classList.contains("home")) newChat(); });
function drawFleet() {
  const f = $("fleet");
  if (!f) return;
  f.replaceChildren(...TIERS.map((t) =>
    el("button", { type: "button", "aria-pressed": String(talking() && cfg.tier === t), onclick: () => { if (!talking()) cfg.mode = "chat"; choose(t); box.focus(); } },
      dot(t), MACHINES[t].name, el("small", {}, upText(t)))));
}
function leaveGreeting() { $("hello")?.remove(); thread.hidden = false; }

/* ------------------------------------------------------------------ one reply in the making */
class Turn {
  constructor(chatId, title, sub) {
    this.chatId = chatId; this.done = false; this.key = ""; this.began = Date.now();
    this.now = el("div", { class: "now", role: "status" }); this.more = el("div");
    this.el = el("div", { class: "msg jarvis" }, this.now, this.more);
    this.status(title, sub);
    this.clock = setInterval(() => {
      const s = Math.round((Date.now() - this.began) / 1000), t = this.now.querySelector("time");
      if (t && s > 4) t.textContent = s < 60 ? `${s} s` : `${Math.floor(s / 60)} min ${s % 60} s`;
    }, 1000);
  }
  status(title, sub, stop) {
    const key = title + "|" + (sub || "") + "|" + !!stop;
    if (this.done || key === this.shown) return;
    this.shown = key;
    const line = this.now.querySelector(".grow");
    if (line && !!stop === !!this.now.querySelector(".stop")) { line.replaceChildren(el("b", {}, title), sub ? el("small", {}, sub) : ""); return; }
    this.now.replaceChildren(mark("busy"), el("div", { class: "grow" }, el("b", {}, title), sub ? el("small", {}, sub) : null),
      el("small", {}, el("time", {})), stop ? el("button", { type: "button", class: "stop", onclick: stop }, ico("stop"), "Stop") : "");
  }
  bar(p) {                                                  // images and videos
    const video = p.kind === "video", loading = video && (!p.total || !p.step), pct = Math.max(0, Math.min(100, +p.progress || 0));
    this.status(p.note || (video ? "Making your video" : "Making your image"), p.note ? "" : loading ? "Loading the model. The first steps take a few minutes."
      : [`${pct.toFixed(0)}%`, p.total && p.step ? `step ${p.step} of ${p.total}` : "", p.eta > 0.1 ? `about ${left(p.eta)} left` : ""].filter(Boolean).join(", "));
    let t = this.more.querySelector(".track");
    if (!t) { t = el("div", { class: "track" }, el("i")); this.more.replaceChildren(t); }
    t.classList.toggle("wait", loading || !!p.note);
    t.firstChild.style.width = loading || p.note ? "" : pct + "%";
  }
  agent(p) {
    const key = JSON.stringify([p.steps, p.current, p.confirm, p.status]);
    if (this.done || key === this.key) return;              // redraw only on change, so a button never moves under your finger
    this.key = key;
    const steps = p.steps || [], shown = steps.slice(-6), hidden = steps.length - shown.length;
    this.status(p.status === "done" ? "Wrapping up" : (p.current || "Working").replace(/(…|\.+)$/, ""),
      steps.length ? `${steps.length} ${steps.length === 1 ? "step" : "steps"} so far` : MACHINES[cfg.agent]?.name, p.status === "done" ? null : (e) => {
        e.currentTarget.disabled = true;
        this.status("Stopping after this step");
        post(`/api/agent_stop/${enc(this.chatId)}`).catch(() => toast("Couldn't reach Jarvis to stop it. Try again."));
      });
    const ask = p.status !== "done" && p.confirm;
    this.more.replaceChildren(ask ? this.ask(ask) : "", steps.length ? el("ul", { class: "steps" },
      hidden ? el("li", {}, el("i", { class: "dot" }), `${hidden} earlier`) : null,
      shown.map((s) => el("li", { class: s.ok === true ? "ok" : s.ok === false ? "bad" : "" }, s.ok == null ? el("i", { class: "dot" }) : ico(s.ok ? "check" : "close"),
        el("span", {}, s.action && s.plan ? `${s.action} (${s.plan})` : s.action || s.plan || "")))) : "");
  }
  ask(c) {
    const card = el("div", { class: "ask", role: "alertdialog", "aria-label": "Allow this step on your PC?" });
    const send = (approved, rest) => async () => {
      card.querySelectorAll("button").forEach((b) => { b.disabled = true; });
      try { await post(`/api/agent_confirm/${enc(this.chatId)}`, { id: c.id, approved, rest }); }
      catch (e) { this.key = ""; toast(e.status === 409 ? "That question has already closed." : "Couldn't send your answer. Try again."); }
    };
    card.append(el("b", {}, "Allow this step on your PC?"), el("p", {}, c.summary), el("div", {},
      el("button", { type: "button", class: "btn no", onclick: send(false, false) }, "Refuse"),
      el("button", { type: "button", class: "btn go yes", onclick: send(true, false) }, "Allow"),
      c.rest ? el("button", { type: "button", class: "btn wide rest", onclick: send(true, true) }, "Allow, and don't ask again in this task") : null));
    return card;
  }
  hands(now, told, steps, stop) {                           // something being done on the phone
    this.status(now, "On your phone", stop);
    this.more.replaceChildren(told ? el("p", { class: "note" }, told) : "", steps.length ? el("ul", { class: "steps" }, steps.slice(-5).map((s, i, all) =>
      el("li", { class: i < all.length - 1 ? "ok" : "" }, i < all.length - 1 ? ico("check") : el("i", { class: "dot" }), el("span", {}, s)))) : "");
  }
  stream(text) {                                            // redraw at most as often as the phone can keep up with
    this.text = text;
    if (this.drawing || this.done) return;
    this.drawing = setTimeout(() => {
      this.drawing = null;
      if (this.done) return;
      const t0 = performance.now();
      if (!this.body) { this.body = el("div", { class: "body live" }); this.el.replaceChildren(this.body); }
      this.body.innerHTML = markdown(this.text);
      this.cost = performance.now() - t0;
    }, Math.max(60, (this.cost || 0) * 8));
  }
  end() { this.done = true; clearInterval(this.clock); clearTimeout(this.drawing); this.poll?.stop(); if (state.live === this) state.live = null; }
  finish(html) {
    if (this.done) return;
    this.end();
    const r = reply(html);
    this.el.replaceWith(r);
    if (this.chatId !== state.chatId) toast("Your reply is ready in another chat.", "Open", () => openChat(this.chatId));
    return r;
  }
  fail(text) { if (this.done) return; this.end(); this.el.replaceChildren(el("div", { class: "notice bad" }, text)); }
  drop() { this.end(); this.el.remove(); }
}
const left = (s) => (s < 90 ? `${Math.round(s)} s` : `${Math.round(s / 60)} min`);

/* ------------------------------------------------------------------ polling */
function poll(every, tick) {
  let on = true;
  (async () => { while (on) { await wait(every); if (!on) return; try { if (await tick() === false) return; } catch { /* a dropped request: try again */ } } })();
  return { stop() { on = false; } };
}
function followAgent(turn, onDone, seen) {
  let running = !!seen;
  turn.poll = poll(1200, async () => {
    const p = await api(`/api/agent_progress/${enc(turn.chatId)}`);
    if (turn.done) return false;
    if (p.status === "running") running = true;
    if (!running || (p.status !== "running" && p.status !== "done")) return;       // "done" may still be the previous task
    turn.agent(p);
    if (p.status === "done") { onDone(p.html || ""); return false; }
  });
}
function followMedia(turn, onDone) {
  let running = false;
  turn.poll = poll(900, async () => {
    const p = await api(`/api/sd_progress/${enc(turn.chatId)}`);
    if (turn.done) return false;
    if (p.status === "running") { running = true; turn.bar(p); }
    if (running && p.status !== "running") { turn.bar({ ...p, progress: 100, step: p.step || 1, total: p.total || 1, eta: 0 }); onDone?.(p.status); return false; }
  });
}
const getMessages = async (id) => (await api(`/api/chats/${enc(id)}/messages`)).messages || [];

/* Pick up work that is still running on the server: after a reload, or started on another device. */
async function resume(id, nav) {
  if (isTemp(id) || state.live?.chatId === id) return;
  const get = (p) => api(`/api/${p}/${enc(id)}`).catch(() => ({}));
  const [llm, media, agent, meet] = await Promise.all([get("llm_progress"), get("sd_progress"), get("agent_progress"), get("meetings/chat")]);
  if (nav !== state.nav) return;
  state.local = !!meet.meetings?.length;
  if (state.live?.chatId === id) return;
  if (showMeetings(id, meet.meetings || [])) return;
  const start = (t, s) => { leaveGreeting(); const turn = new Turn(id, t, s); state.live = turn; thread.append(turn.el); toBottom(); return turn; };
  const reload = (turn) => { turn.end(); if (state.chatId === id) openChat(id); };
  if (llm.status === "running" || llm.status === "searching") {
    const turn = start("Picking up where it left off");
    turn.poll = poll(700, async () => {
      const p = await api(`/api/llm_progress/${enc(id)}`);
      if (turn.done) return false;
      if (p.status === "running" && p.text) turn.stream(p.text);
      else if (p.status === "searching") turn.status("Searching the web");
      else if (p.status === "done") { reload(turn); return false; }
      else if (p.status !== "running") { turn.fail("That reply didn't finish. Send your message again."); return false; }
    });
  } else if (media.status === "running") {
    const turn = start(media.kind === "video" ? "Making your video" : "Making your image"), had = state.messages.length;
    followMedia(turn, async (status) => {
      if (status === "error") return turn.fail("That didn't finish. Try again.");
      for (let i = 0; i < 40 && !turn.done; i++) {          // it is saved a moment after the last step
        const m = await getMessages(id).catch(() => []);
        if (m.length > had && m.at(-1).role !== "user") break;
        await wait(2500);
      }
      if (!turn.done) reload(turn);
    });
  } else if (agent.status === "running" && agent.age < 120) {
    const turn = start("Working");
    turn.agent(agent);
    followAgent(turn, () => setTimeout(() => reload(turn), 1500), true);
  }
}

/* ------------------------------------------------------------------ chats */
async function loadChats() {
  if (!state.user) return;
  state.chats = (await api("/api/chats")).chats || [];
  drawChats();
}
/* chat export v1: each group folds away and stays that way. A search always shows both. */
const folded = new Set((store.get("jarvis_folded") || "").split(",").filter(Boolean));
function group(key, name, chats, find) {
  if (!chats.length) return [];
  const open = Boolean(find) || !folded.has(key), body = el("div", { id: `group-${key}` }, chats);
  body.hidden = !open;
  const head = el("button", { type: "button", class: "group-head", "aria-expanded": String(open), "aria-controls": body.id, onclick: () => {
    body.hidden = !body.hidden;
    head.setAttribute("aria-expanded", String(!body.hidden));
    if (find) return;
    folded[body.hidden ? "add" : "delete"](key);
    store.set("jarvis_folded", [...folded].join(","));
  } }, ico("chev", true), el("span", {}, name), el("small", { "aria-label": `${chats.length} chats` }, String(chats.length)));
  return [el("section", { class: "group" }, el("h2", {}, head), body)];
}
function drawChats() {
  const list = $("chatList"), find = $("find").value.trim().toLowerCase();
  const rows = state.chats.filter((c) => (!state.empty.has(String(c.id)) || String(c.id) === String(state.chatId)) && (!find || (c.title || "").toLowerCase().includes(find)));
  const row = (c) => el("div", { class: "chat" + (String(c.id) === String(state.chatId) ? " current" : "") },
    el("button", { type: "button", class: "chat-open", title: c.title, onclick: () => openChat(c.id) }, c.title || "New chat"),
    el("button", { type: "button", class: "iconbtn sm", "aria-label": `Options for ${c.title || "chat"}`, onclick: (e) => chatMenu(e.currentTarget, c) }, ico("more", true)));
  const top = rows.filter((c) => c.is_pinned === 1 || c.is_pinned === true), rest = rows.filter((c) => !top.includes(c)), at = list.scrollTop;
  list.replaceChildren(...group("pinned", "Pinned", top.map(row), find), ...group("other", top.length ? "Other chats" : "Chats", rest.map(row), find),
    ...(rows.length ? [] : [el("p", {}, !state.user ? "Log in to keep your chats." : find ? "No chat has that in its name." : "No chats yet.")]));
  list.scrollTop = at;
  const c = state.chats.find((x) => String(x.id) === String(state.chatId)), title = c?.title || (location.hash === "#home" ? "Jarvis" : state.user ? "New chat" : "Guest chat");
  $("title").firstElementChild.textContent = title;
  $("title").classList.toggle("plain", !c);
  document.title = c?.title ? `${c.title} | Jarvis` : "Jarvis";
}
async function openChat(id) {
  const nav = ++state.nav;
  state.chatId = id;
  store.set("lastChatId", String(id));
  here(id); leaveHome();
  if (phone.matches) side(false);
  drawChats();
  let messages;
  try { messages = await getMessages(id); }
  catch {
    if (nav !== state.nav) return;
    leaveGreeting();
    thread.replaceChildren(el("div", { class: "notice" }, "Couldn't load this chat. ", el("button", { type: "button", class: "copybtn", onclick: () => openChat(id) }, ico("refresh", true), "Try again")));
    return;
  }
  if (nav !== state.nav) return;                            // you opened another one meanwhile
  state.messages = messages;
  const live = state.live?.chatId === id ? state.live : null;
  if (!messages.length && !live) greeting();
  else {
    leaveGreeting();
    showMessages();
    if (live) {
      const last = messages.at(-1);
      if (live.mine && !(last?.role === "user" && last.content === live.said)) thread.append(live.mine);
      thread.append(live.el);
      toBottom();
    }
  }
  resume(id, nav);
}
/* A new chat exists only on this page until you send something, so empty ones are never saved. */
function blank() {
  if (phone.matches) side(false);
  state.nav++; state.chatId = "temp-" + Date.now(); state.messages = []; state.local = false;
  here(null);
  drawChats();
}
function newChat() { leaveHome(); blank(); greeting(); if (!phone.matches) box.focus(); }

/* Empty chats left over from before: hide them now, and delete them once they have been empty for an hour. */
async function tidyChats() {
  if (!state.user || document.hidden) return;
  let seen = {};
  try { seen = JSON.parse(store.get("jarvis_empty_chats") || "{}"); } catch { /* start again */ }
  const next = {}, gone = [];
  for (const c of state.chats.filter((x) => /^new chat$/i.test((x.title || "").trim()) && !x.is_pinned).slice(0, 20)) {
    if (String(c.id) === String(state.chatId) || state.live?.chatId === c.id) continue;
    try {
      if ((await getMessages(c.id)).length) continue;
      const jobs = await Promise.all(["llm_progress", "sd_progress", "agent_progress"].map((p) => api(`/api/${p}/${enc(c.id)}`)));
      if (jobs.some((j) => ["running", "searching"].includes(j.status))) continue;           // its first reply is still being written
      next[c.id] = seen[c.id] || Date.now();
      if (Date.now() - next[c.id] > 3600000) { await api(`/api/chats/${enc(c.id)}`, { method: "DELETE" }); gone.push(c.id); delete next[c.id]; }
    } catch { /* leave it alone */ }
  }
  store.set("jarvis_empty_chats", JSON.stringify(next));
  state.empty = new Set(Object.keys(next));
  state.chats = state.chats.filter((c) => !gone.includes(c.id));
  drawChats();
}

/* Save a chat to Nextcloud, word for word or as notes. The server does the work, so this box can be closed meanwhile. */
function saveChat(c) {
  let mode = store.get("jarvis_save_as") === "notes" ? "notes" : "full", busy = false;
  const name = el("input", { type: "text", maxlength: "100" }), say = el("p", { class: "state", role: "status" }), go = el("button", { type: "button", class: "btn go" }, "Save"), shut = el("button", { type: "button", class: "btn", onclick: () => d.close() }, "Cancel");
  name.value = c.title || "Jarvis chat";
  const kinds = [["full", "The chat as it is", "Every message, word for word."], ["notes", "Notes written by AI", "The model on your Mac sums it up: key points, decisions, commands and to-dos. A long chat can take a few minutes."]]
    .map(([k, title, about]) => el("button", { type: "button", role: "radio", onclick: () => pick(k) }, el("i", { class: "radio" }), el("span", {}, el("b", {}, title), el("small", {}, about))));
  const pick = (k) => { if (busy) return; mode = k; store.set("jarvis_save_as", k); kinds.forEach((b, n) => { b.setAttribute("aria-checked", String((n ? "notes" : "full") === k)); b.tabIndex = (n ? "notes" : "full") === k ? 0 : -1; }); };
  const choice = el("div", { role: "radiogroup", "aria-label": "What to save" }, kinds);
  choice.addEventListener("keydown", (e) => { if (!/^Arrow/.test(e.key)) return; e.preventDefault(); pick(mode === "full" ? "notes" : "full"); kinds[mode === "full" ? 0 : 1].focus(); });
  const d = el("dialog", { class: "box save-as", "aria-label": "Save to Nextcloud" }, el("div", {}, el("h2", {}, "Save to Nextcloud"), el("label", {}, "Name", name), choice, say, el("div", { class: "row" }, shut, go)));
  const lock = (on) => { busy = on; name.disabled = go.disabled = on; kinds.forEach((b) => { b.disabled = on; }); shut.textContent = on ? "Close, keep saving" : "Cancel"; };
  const failed = (why) => { lock(false); say.className = "state bad"; say.textContent = `${why}.`; go.textContent = "Try again"; if (!d.isConnected) toast(`"${name.value}" wasn't saved. ${why}.`); };
  async function save() {
    if (busy) return;
    lock(true); say.className = "state"; say.textContent = "Starting";
    let r, missed = 0;
    try { r = await post(`/api/chats/${enc(c.id)}/export`, { mode, name: name.value.trim() }); }
    catch (e) { failed(e.status === 404 ? "The server doesn't have this yet. Run the patch and restart Jarvis" : "Couldn't reach Jarvis"); return; }
    if (r.error) { failed(r.error); return; }
    for (;;) {
      await new Promise((ok) => setTimeout(ok, 1000));
      let j;
      try { j = await api(`/api/chat_export/${r.job}`); missed = 0; } catch { if (++missed < 30) continue; failed("Lost touch with Jarvis, so check Nextcloud before trying again"); return; }
      if (j.status === "error") { failed(j.error); return; }
      if (j.status === "done") { if (d.open) d.close(); toast(`Saved in Nextcloud, in ${j.folder}`, "Open", () => open(j.url, "_blank", "noopener")); return; }
      say.textContent = j.now;
    }
  }
  go.addEventListener("click", save);
  name.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); save(); } });
  d.addEventListener("close", () => d.remove());
  document.body.append(d);
  api("/api/chat_export_model").then((r) => { if (r.model) kinds[1].querySelector("small").textContent = kinds[1].querySelector("small").textContent.replace("The model", r.model); }).catch(() => {});
  pick(mode); d.showModal();
  if (phone.matches) go.focus(); else name.select();
}
function chatMenu(anchor, c) {
  if (!c) return;
  menu(anchor, [
    { icon: "refresh", text: "Refresh", run: () => { loadChats(); openChat(c.id); } },
    { icon: "pin", text: c.is_pinned ? "Unpin" : "Pin", run: async () => { await post(`/api/chat/${enc(c.id)}/pin`); loadChats(); } },
    { icon: "edit", text: "Rename", run: async () => {
      const t = await ask({ title: "Rename chat", input: c.title || "", ok: "Rename" });
      if (t?.trim()) { await post(`/api/chats/${enc(c.id)}`, { title: t.trim() }, "PATCH"); loadChats(); }
    } },
    { icon: "cloud", text: "Save to Nextcloud", run: () => saveChat(c) },
    null,
    { icon: "trash", text: "Delete", danger: true, run: async () => {
      if (!await ask({ title: `Delete "${c.title || "New chat"}"?`, text: "This can't be undone.", ok: "Delete", danger: true })) return;
      await api(`/api/chats/${enc(c.id)}`, { method: "DELETE" });
      await loadChats();
      if (String(c.id) === String(state.chatId)) newChat();
    } },
  ]);
}

/* ------------------------------------------------------------------ sending */
const AUDIO = /\.(mp3|wav|m4a|aac|ogg|oga|opus|flac|wma|amr|webm|mp4|m4v|mov|mkv|3gp)$/i;
const isAudio = (f) => /^(audio|video)\//.test(f.type || "") || AUDIO.test(f.name || "");
const WANTS_PICTURE = /\b(?:generate|create|make|draw|show|produce|give)\b[^.]*\b(?:image|picture|pic|illustration|drawing|visual|render|artwork|photo|diagram)\b|\b(?:pictorial|visual|graphic)\s+(?:representation|explanation|depiction)\b/i;

function firstWords(text, files) {
  const m = cfg[slot()], name = MACHINES[m].name, asleep = state.up[m] === false && m !== "cloud" && m !== "banana";
  if (cfg.mode === "agent") return [asleep ? `Waking up ${name}` : "Starting the task", `On ${name}`];
  if (cfg.mode === "video") return ["Making your video", `On ${name}. This can take 15 to 25 minutes.`];
  if (cfg.mode === "image") return ["Making your image", `${modelOf(m)} on ${name}`];
  if (state.local) return ["Looking through the meeting", "With the model on your Mac only. The first question can take a minute."];
  const set = state.models?.[m]?.[cfg.speed[m]] || [];
  let using = name;
  if (m === "cloud") {
    const picked = set.filter((x) => cfg.seats[cfg.speed.cloud].includes(x.k)).map((x) => short(x.m || x.n));
    if (picked.length) using = picked.length > 1 ? `${picked.slice(0, -1).join(", ")} and ${picked.at(-1)}, then merging` : picked[0];
  } else {
    const hit = forMode(set)[0];
    if (hit) using = `${hit.m} on ${name}`;
  }
  return [asleep ? `Waking up ${name}` : cfg.web ? "Searching the web" : "Thinking", using];
}

/* Plain chats arrive word by word. "no" means the server wants the ordinary route instead. */
async function tryStream(turn, text) {
  const f = new FormData();
  f.append("text", text); f.append("mode", cfg.mode); f.append("chat_id", turn.chatId); f.append("llm_mode", `${cfg.tier}_${cfg.speed[cfg.tier]}`);
  f.append("web_mode", cfg.web ? "online" : "offline"); f.append("prompt_enhance", cfg.enhance ? "1" : "0"); f.append("phone", window.JarvisHands?.state() || ""); f.append("desk", window.jdDesk ? "1" : "");
  let started = false, text2 = "", end = null, failed = false;
  try {
    const res = await fetch(base + "/api/chat_stream", { method: "POST", body: f });
    if (!res.ok || !res.body || !(res.headers.get("content-type") || "").includes("x-ndjson")) return "no";
    const reader = res.body.getReader(), dec = new TextDecoder();
    for (let buf = ""; ;) {
      const { value, done } = await reader.read();
      buf += value ? dec.decode(value, { stream: true }) : "";
      const lines = buf.split("\n");
      buf = done ? "" : lines.pop();
      for (const l of lines) {
        let o; try { o = JSON.parse(l); } catch { continue; }
        if (o.status === "searching") { started = true; turn.status("Searching the web"); }
        else if (o.delta) { started = true; text2 += o.delta; turn.stream(text2); }
        else if (o.done) end = o;
        else if (o.error) failed = true;
      }
      if (done) break;
    }
  } catch { return started ? "lost" : "no"; }
  if (!end && !text2) return "no";
  if (failed && !text2) return "no";
  turn.finish(end?.html?.trim() ? end.html : markdown(text2));
  if (cfg.speak && end?.spoken) speak(end.spoken);
  return "ok";
}

/* Where saved files would go if this message leaves your network. The server checks the same thing. */
function leavesFor(text, saved) {
  if (text && !talking()) return cfg.mode === "image" && ["cloud", "banana"].includes(cfg.image) ? MACHINES[cfg.image].name : null;
  if (state.local) return null;                             // a chat with a recording never uses the cloud
  return cfg.tier === "cloud" ? "the cloud models" : null;
}
async function send() {
  const text = box.value.trim(), files = state.files.slice(), saved = files.filter((f) => f.saved);
  if (!text && !files.length) return;
  if (state.sending) { toast(`One moment${SIR}. I'm still on your last message.`); return; }
  if (files.some(isAudio)) { sendRecording(text, files); return; }
  const to = saved.length ? leavesFor(text, saved) : null;
  if (to && !await ask({ title: saved.length > 1 ? "Send these saved files outside your network?" : "Send this saved file outside your network?", text: `${saved.map((f) => f.name).join(", ")} would go to ${to}.`, ok: "Send" })) return;
  if (state.sending) return;
  const keep = state.keep;
  state.sending = true;
  refreshSend();
  try {
    if (isTemp(state.chatId)) {                             // a real chat first, so a dropped connection loses nothing
      try { const c = await post("/api/chats", { title: "New chat" }); if (c.chat_id) { state.chatId = c.chat_id; store.set("lastChatId", String(c.chat_id)); here(c.chat_id); } }
      catch { if (state.user) { toast("Couldn't reach Jarvis, so nothing was sent."); return; } /* guests carry on unsaved */ }
    }
    const id = state.chatId, mode = cfg.mode, turn = new Turn(id, ...firstWords(text, files));
    turn.said = text; turn.mine = mine(text, files);
    state.live = turn;
    leaveHome();
    state.nav++;                                            // a chat still loading must not paint over this
    leaveGreeting();
    thread.append(turn.mine, turn.el);
    box.value = ""; setFiles([]); document.body.classList.remove("writing"); fit(); toBottom();
    const form = query(text, files, id);
    if (!keep) form.append("keep_files", "0");
    if (to) form.append("cloud_ok", "1");
    state.keep = true;                                      // "Don't keep" is for one message

    if (talking(mode) && !files.length && !cfg.enhance) {
      const r = await tryStream(turn, text);
      if (r === "ok") return;
      if (r === "lost") { turn.drop(); if (state.chatId === id) setTimeout(() => resumeOrReload(id), 400); return; }      // the server is still writing it
    }
    if (mode === "agent") followAgent(turn, (html) => { if (html.trim()) turn.finish(html); });
    else if (!isTemp(id) && (!talking(mode) || mode === "chat" && WANTS_PICTURE.test(text))) followMedia(turn);
    const refused = await ask_server(form, turn, mode) === "refused";
    if (refused) {                                          // nothing was sent or saved: put it back
      turn.mine.remove();
      if (!box.value && !state.files.length) { box.value = text; state.keep = keep; setFiles(files); fit(); }
    } else if (files.length) { await showSaved(turn); loadSpace(); }
  } finally {
    state.sending = false;
    refreshSend();
    loadChats().catch(() => {});                            // the first message names the chat
  }
}
/* ------------------------------------------------------------------ meeting recordings
   Sent in parts to the server's drive, then worked on by the Mac. The page can be closed once the upload is done. */
const pct = (n) => `${Math.max(0, Math.min(100, Math.round(n)))}%`;
function track(turn, share) {
  let t = turn.more.querySelector(".track");
  if (!t) { t = el("div", { class: "track" }, el("i")); turn.more.replaceChildren(t); }
  t.firstChild.style.width = pct(share);
}
const answer = async (path, body, method = "POST") => {        // like api(), but keeps the server's own words when it says no
  const r = await fetch(base + path, { method, headers: { "Content-Type": "application/json" }, body: body && JSON.stringify(body) });
  if (r.status === 401) signedOut();
  return { code: r.status, ...(await r.json().catch(() => ({ error: "Jarvis didn't answer properly. Try again." }))) };
};
function sendPart(url, blob, onShare, hold) {
  return new Promise((done) => {
    const x = new XMLHttpRequest();
    hold.x = x;
    x.open("PUT", base + url); x.timeout = 600000;
    x.setRequestHeader("Content-Type", "application/octet-stream");
    x.upload.onprogress = (e) => onShare(e.loaded);
    x.onload = () => { let d = {}; try { d = JSON.parse(x.responseText); } catch { /* an error page */ } done({ code: x.status, ...d }); };
    x.onerror = x.ontimeout = () => done({ code: 0 });
    x.onabort = () => done({ code: -1 });
    x.send(blob);
  });
}
let uploading = 0;
addEventListener("beforeunload", (e) => { if (uploading) e.preventDefault(); });
async function sendRecording(text, files) {
  const f = files.find(isAudio), rest = files.filter((x) => x !== f), want = state.want || "both";
  if (!state.user) { toast("Log in to add a recording."); return; }
  state.sending = true; refreshSend();
  let id = state.chatId, turn;
  try {
    if (isTemp(id)) {
      try { const c = await post("/api/chats", { title: "New chat" }); id = state.chatId = c.chat_id; store.set("lastChatId", String(id)); here(id); }
      catch { toast("Couldn't reach Jarvis, so nothing was sent."); return; }
    }
    const ask_ = { chat_id: id, text, want, ...(f.saved ? { saved: f.id } : { name: f.name, size: f.size, mime: f.type, stamp: String(f.lastModified || "") }) };
    let r = await answer("/api/meetings", ask_).catch(() => ({ error: "Couldn't reach Jarvis, so nothing was sent." }));
    if (r.confirm) {
      const n = r.remove.length;
      if (!await ask({ title: n === 1 ? "Remove an older file to make room?" : `Remove ${n} older files to make room?`, text: `Your uploads folder is nearly full. These saved files would go: ${r.remove.slice(0, 6).join(", ")}${n > 6 ? ` and ${n - 6} more` : ""}.`, ok: "Remove and upload", danger: true })) return;
      r = await answer("/api/meetings", { ...ask_, ok: true }).catch(() => ({ error: "Couldn't reach Jarvis, so nothing was sent." }));
    }
    if (r.error) { await ask({ title: "The recording wasn't sent", text: r.error, ok: "OK" }); return; }
    if (r.chat_id && String(r.chat_id) !== String(id)) { id = r.chat_id; await openChat(id); toast("Carrying on with the upload you started earlier."); }
    leaveHome(); state.nav++; leaveGreeting(); state.local = true;
    box.value = ""; setFiles(rest); fit();
    if (rest.length) toast("The recording goes first. Your other files are still attached.");
    turn = new Turn(id, "Uploading the recording", f.name);
    turn.said = text; turn.mine = mine(text, [f]); state.live = turn;
    thread.append(turn.mine, turn.el); toBottom();
    if (!r.ready && !await upload(f, r, turn)) return;
    followMeeting(turn, r.id);
  } finally { state.sending = false; refreshSend(); loadChats().catch(() => {}); loadSpace(); }
}
async function upload(f, r, turn) {
  const hold = {}, began = Date.now(), first = r.got;
  let got = r.got, tries = 0, off = false;
  const stop = async () => {
    if (!await ask({ title: "Stop this upload?", text: "What was sent so far is deleted.", ok: "Stop", danger: true })) return;
    off = true; hold.x?.abort(); await answer(`/api/meetings/${r.id}/stop`, {}).catch(() => {});
    turn.mine.remove(); turn.drop(); toast("Upload stopped.");
  };
  const show = (now) => {
    const speed = (now - first) / Math.max(1, (Date.now() - began) / 1000), rest = speed > 0 ? (f.size - now) / speed : 0;
    turn.status(tries ? "Connection lost, trying again" : "Uploading the recording", `${pct(now / f.size * 100)}, ${fileSize(now)} of ${fileSize(f.size)}${rest > 3 && now > first ? `, about ${left(rest)} left` : ""}. Keep this page open.`, stop);
    track(turn, now / f.size * 100);
  };
  uploading++;
  try {
    while (got < f.size && !off) {
      show(got);
      const a = await sendPart(`/api/meetings/${r.id}/part?at=${got}`, f.slice(got, got + r.part), (n) => { tries = 0; show(got + n); }, hold);
      if (off || a.code === -1) return false;
      if (a.code === 200) { got = a.got; tries = 0; continue; }
      if (a.code === 409 && a.got != null) { got = a.got; continue; }
      if ([401, 404, 507].includes(a.code) || (a.code === 409 && !a.busy)) { turn.fail(a.error || "The upload was refused."); return false; }
      if (++tries > 12) { turn.fail("The upload stopped. Attach the same file again and it carries on from here."); return false; }
      show(got);
      await wait(Math.min(30000, 1500 * tries));
      const s = await api(`/api/meetings/${r.id}`).catch(() => null);       // what really arrived
      if (s) { got = s.got; if (s.status !== "uploading") break; }
    }
    return !off;
  } catch { turn.fail("That file can't be read any more. Attach it again and the upload carries on."); return false; }
  finally { uploading--; }
}
function followMeeting(turn, mid) {
  const stop = async () => { if (await ask({ title: "Stop working on this recording?", text: "The recording stays saved, so you can start it again.", ok: "Stop", danger: true })) await answer(`/api/meetings/${mid}/stop`, {}).catch(() => toast("Couldn't reach Jarvis to stop it.")); };
  const tick = async () => {
    const p = await api(`/api/meetings/${mid}`);
    if (turn.done) return false;
    if (p.status === "done") { turn.end(); if (String(state.chatId) === String(turn.chatId)) openChat(turn.chatId); else toast("Your meeting is ready.", "Open", () => openChat(turn.chatId)); return false; }
    if (p.status === "error" || p.status === "stopped") { turn.end(); turn.more.replaceChildren(); turn.el.replaceChildren(meetingFailed(p)); return false; }
    turn.status(p.now || "Working on the recording", [p.steps && `step ${p.step} of ${p.steps}`, p.note, pct(p.percent || 0), "you can close this page"].filter(Boolean).join(", "), stop);
    track(turn, p.percent || 0);
  };
  turn.status("Working on the recording", "On your Mac"); track(turn, 0);
  tick().catch(() => {});
  turn.poll = poll(2500, tick);
}
const meetingFailed = (p) => el("div", { class: "notice bad" }, p.error || "That recording didn't finish.", " ", el("button", { type: "button", class: "copybtn", onclick: async () => {
  const r = await answer(`/api/meetings/${p.id}/again`, {}).catch(() => ({ error: "Couldn't reach Jarvis." }));
  if (r.error) toast(r.error); else openChat(p.chat_id);
} }, ico("refresh", true), "Try again"));
/* Opening a chat again: show what its recordings are doing. */
function showMeetings(id, list) {
  const busy = list.find((m) => m.status === "waiting" || m.status === "running");
  for (const m of list) {
    if (m.status === "error" || m.status === "stopped") { leaveGreeting(); thread.append(el("div", { class: "msg jarvis" }, meetingFailed(m))); }
    if (m.status === "uploading" && !uploading) {
      const n = el("div", { class: "msg jarvis" }, el("div", { class: "notice" }, `The upload of ${m.name} stopped at ${pct(m.got / m.size * 100)}. Attach the same file again and it carries on. `,
        el("button", { type: "button", class: "copybtn", onclick: async () => { await answer(`/api/meetings/${m.id}/stop`, {}); n.remove(); } }, ico("trash", true), "Delete it")));
      leaveGreeting(); thread.append(n);
    }
  }
  if (!busy) { toBottom(); return false; }
  leaveGreeting();
  const turn = new Turn(id, "Working on the recording", busy.name);
  state.live = turn; thread.append(turn.el); toBottom(); followMeeting(turn, busy.id);
  return true;
}
/* The result: summary and transcript, with the speakers' names to correct. */
async function meetingCard(root) {
  const id = root.dataset.meeting;
  let d, tab_ = null;
  try { d = await api(`/api/meetings/${enc(id)}`); } catch { return; }                // the short text from the message stays
  if (d.status !== "done") return;
  const change = async (body) => {
    const r = await answer(`/api/meetings/${id}/people`, body).catch(() => ({ error: "Couldn't reach Jarvis. Try again." }));
    if (r.error) toast(r.error); else { d = r; draw(); }
  };
  const rename = async (p) => { const n = await ask({ title: `Who is ${p.name}?`, text: "The transcript and the summary change too.", input: /^Speaker \d+$/.test(p.name) ? "" : p.name, ok: "Save" }); if (n?.trim()) change({ id: p.id, name: n.trim() }); };
  const itsMe = async (p) => { const n = d.me || await ask({ title: "What's your name?", text: "Jarvis remembers it for your next meetings.", input: "", ok: "Save" }); if (n?.trim()) change({ id: p.id, name: n.trim(), me: true }); };
  const saveTo = async (e) => {
    const b = e.currentTarget; b.disabled = true;
    const r = await answer(`/api/meetings/${id}/export`, { want: d.want }).catch(() => ({ error: "Couldn't reach Jarvis. Try again." }));
    b.disabled = false;
    if (r.error) toast(r.error); else toast(`Saved in Nextcloud, in ${r.folder}`, "Open", () => open(r.url, "_blank", "noopener"));
  };
  const redo = async () => { const r = await answer(`/api/meetings/${id}/again`, { summary: true }).catch(() => ({ error: "Couldn't reach Jarvis." })); if (r.error) toast(r.error); else openChat(d.chat_id); };
  function draw() {
    const has = [["summary", "Summary"], ["transcript", "Full transcript"]].filter(([k]) => d[k] && (d.want === "both" || d.want === k)), now = tab_ || has[0]?.[0] || "transcript";
    const text = el("div", { class: "meet-text" });
    text.innerHTML = markdown(d[now] || d.transcript);
    dress(text);
    const me = d.people.find((p) => p.maybe_me);
    root.replaceChildren(el("div", { class: "meet-people" }, el("span", {}, "Speakers"), d.people.map((p) => el("button", { type: "button", class: "copybtn", title: `Rename ${p.name}`, onclick: () => rename(p) }, p.name, ico("edit", true)))),
      me ? el("div", { class: "meet-me" }, el("p", {}, `${me.name} is probably you: no tile lights up when this voice speaks.`), el("button", { type: "button", class: "btn go", onclick: () => itsMe(me) }, "Yes, that's me"), el("button", { type: "button", class: "btn", onclick: () => change({ id: me.id, not_me: true }) }, "No")) : "",
      has.length > 1 ? seg(has, now, (v) => { tab_ = v; draw(); }) : "", text,
      el("div", { class: "meet-acts" }, copyButton(() => d[now] || "", "Copy"), el("button", { type: "button", class: "copybtn", onclick: saveTo }, ico("cloud", true), "Save to Nextcloud"),
        el("button", { type: "button", class: "copybtn", onclick: redo }, ico("refresh", true), d.summary ? "Write the summary again" : "Write a summary too")));
  }
  draw();
}

async function resumeOrReload(id) { const nav = state.nav; await resume(id, nav); if (!state.live && state.chatId === id) openChat(id); }

/* Swap the previews of a message you just sent for what the server saved. */
async function showSaved(turn) {
  if (isTemp(turn.chatId)) return;
  const last = (await getMessages(turn.chatId).catch(() => [])).filter((m) => m.role === "user").at(-1);
  if (last?.files && last.content === turn.said) { const n = mine(last.content, last.files); turn.mine.replaceWith(n); turn.mine = n; }
}
async function loadSpace() { state.space = await api("/api/uploads_usage").catch(() => null); if ($("settings").open && tab === "system") drawSettings(); }
const spaceText = () => { const s = state.space; return !s ? null : !s.ok ? "The HDD isn't connected, so files won't be saved" : `${(s.used / 1073741824).toFixed(1)} of ${+(s.limit / 1073741824).toFixed(2)} GB used by saved files`; };

function query(text, files, id) {
  const f = new FormData(), v = cfg.vid, put = (o) => Object.entries(o).forEach(([k, x]) => f.append(k, x));
  put({ text, mode: cfg.mode, web_mode: cfg.web ? "online" : "offline", prompt_enhance: cfg.enhance ? "1" : "0", chat_id: id, phone: window.JarvisHands?.state() || "", phone_page: window.JarvisHands?.page || "", desk: window.jdDesk ? "1" : "",
    llm_mode: `${cfg.tier}_${cfg.speed[cfg.tier]}`, cloud_seats: cfg.seats.better.join(","), fast_seats: cfg.seats.fast.join(","),
    sd_mode: cfg.image, agent_brain: cfg.agent, denoise: cfg.img.denoise, width: cfg.img.w, height: cfg.img.h });
  if (cfg.mode === "video") put({ video_tier: cfg.video, video_width: v.w, video_height: v.h, video_seconds: v.sec, video_base_steps: v.base, video_refine_steps: v.refine,
    video_two_pass: v.two ? "1" : "0", video_seed: v.seed, video_stitch: v.stitch ? "1" : "0", video_total_seconds: v.total, video_chunk_seconds: v.sec });
  files.filter((x) => !x.saved).forEach((x) => f.append("files", x));
  if (files.some((x) => x.saved)) f.append("saved_files", files.filter((x) => x.saved).map((x) => x.id).join(","));
  return f;
}

/* The phone app's list of apps goes to the server when it changes, so a misheard name can be put right. */
if (window.JarvisHands) {
  addEventListener("jdhands", () => JarvisHands.sync());
  setInterval(() => JarvisHands.sync(), 2000);
  JarvisHands.sync();
}

async function onPhone(turn, p) {
  const steps = [];
  let told = "", stopping = false;
  const stop = () => { stopping = true; draw(); JarvisHands.stop(); }, draw = () => turn.hands(stopping ? "Stopping" : steps.at(-1) || p.title, told, steps, stopping ? null : stop);
  draw();
  const end = await JarvisHands.run(p.task, p.title, { say: (s) => { steps.push(s); draw(); }, tell: (t) => { told = t; draw(); } });
  turn.finish(`<p>${esc(end.text)}</p>`);
  play({ text_for_tts: end.text });
}

/* A task for Freefall on the main PC. The card follows it; the server has already saved the answer when it ends. */
function onDesk(turn, said, task) {
  window.JarvisDesk?.follow(said, task, { onDone: (answer) => {
    if (!answer || !said.isConnected || state.chatId !== turn.chatId) return;
    const r = reply(markdown(answer)), last = thread.lastElementChild;
    if (last !== said && last?.textContent.includes(r.textContent.trim().slice(0, 60))) return;      // "stop" was typed, and its reply says it already
    thread.append(r);
    toBottom();
    play({ text_for_tts: answer });
  } });
}

async function ask_server(form, turn, mode) {
  const id = turn.chatId, before = isTemp(id) ? null : getMessages(id).then((m) => m.length).catch(() => null);
  const abort = new AbortController(), limit = mode === "agent" ? null : setTimeout(() => abort.abort(), 300000);
  let res, data = null;
  if (window.JarvisHands?.state()) await Promise.race([JarvisHands.sync(), new Promise((r) => setTimeout(r, 1500))]);
  const ask = async () => { res = await fetch(base + "/api/query", { method: "POST", body: form, signal: abort.signal }); data = await res.json().catch(() => null); };
  try {
    await ask();
    if (res.ok && data?.desk_aside) {                       // a picture of this very screen: the app's window goes first, then the message is sent again
      window.JarvisDesk?.aside(data.desk_aside);
      await wait(300);
      form.append("desk_away", "1");
      await ask();
    }
  }
  catch { /* the connection dropped */ }
  clearTimeout(limit);
  if (turn.done) return;
  if (res?.status === 401) { signedOut(); turn.fail("You've been logged out. Log in and send it again."); return; }
  if (res?.status === 409 && data?.error) { turn.fail(data.error); return "refused"; }
  if (res?.ok && data?.phone) return onPhone(turn, data.phone);
  if (data && (res.ok || data.html_reply || data.error)) {
    if (!res.ok && !data.html_reply) { turn.fail(`Jarvis hit a problem: ${data.error}`); return; }
    const said = turn.finish(data.html_reply?.trim() ? data.html_reply : markdown(data.reply || ""));
    play(data);
    if (data.desk_task && said) onDesk(turn, said, data.desk_task);
    return;
  }
  if (mode === "agent") return;                             // the task carries on, and the steps above keep updating
  if (isTemp(id)) { turn.fail("The connection dropped, and guest chats aren't saved. Send it again."); return; }
  turn.status("Still working on it", "The connection dropped, but your reply will appear here.");
  const had = await before, until = Date.now() + (mode === "video" ? 45 : mode === "image" ? 20 : 10) * 60000;
  while (!turn.done && Date.now() < until) {
    await wait(3000);
    const m = await getMessages(id).catch(() => null);
    if (m && had != null && m.length > had && m.at(-1).role !== "user") { turn.finish(m.at(-1).html?.trim() ? m.at(-1).html : markdown(m.at(-1).content || "")); return; }
  }
  if (!turn.done) turn.fail("No reply so far. If it finishes, you'll see it when you reopen this chat.");
}

/* ------------------------------------------------------------------ sound */
let voice = null, voiceBtn = null;
function hush() { voice?.pause(); voice = null; voiceBtn?.replaceChildren(ico("volume", true)); voiceBtn = null; }
async function speak(text, btn) {
  const again = btn && btn === voiceBtn;
  hush();
  if (again || !text) return;
  voiceBtn = btn || null;
  btn?.replaceChildren(ico("stop", true));
  try {
    const r = await fetch(base + "/api/tts", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ text }) });
    if (!r.ok) throw 0;
    const url = URL.createObjectURL(await r.blob());
    if (btn && btn !== voiceBtn) return;
    voice = new Audio(url);
    voice.onended = () => { URL.revokeObjectURL(url); hush(); };
    await voice.play();
  } catch { hush(); toast("Couldn't play the voice. Is the speech server running?"); }
}
function play(d) {
  const a = $("music").querySelector("audio"), stop = () => { a.pause(); a.removeAttribute("src"); $("music").hidden = true; };
  if (d.audio_url === "stop_music") stop();
  else if (d.audio_url?.includes("youtube")) { a.src = d.audio_url; $("music").hidden = false; $("musicClose").onclick = stop; a.play().catch(() => {}); }
  else if (cfg.speak && d.text_for_tts) speak(d.text_for_tts);
}
$("mic").addEventListener("click", () => {
  const Rec = window.SpeechRecognition || window.webkitSpeechRecognition;
  if (!Rec) { toast("This browser can't listen. Try Chrome, or the voice page."); return; }
  const rec = new Rec();
  let heard = false, told = false;
  Object.assign(rec, { lang: "en-GB", continuous: false, interimResults: false, maxAlternatives: 1 });
  rec.onresult = (e) => { heard = true; box.value = e.results[0][0].transcript.trim(); fit(); send(); };
  rec.onerror = (e) => { told = true; toast(e.error === "not-allowed" ? "Allow the microphone for this site first." : e.error === "no-speech" ? "I didn't hear anything." : "Couldn't listen: " + e.error); };
  rec.onend = () => { $("mic").classList.remove("on"); $("mic").disabled = false; if (!heard && !told) toast("I didn't hear anything."); };
  try { rec.start(); $("mic").classList.add("on"); $("mic").disabled = true; } catch { /* already listening */ }
});

/* ------------------------------------------------------------------ composer */
function fit() {
  box.style.height = "auto";
  box.style.height = box.scrollHeight + "px";
  $("form").classList.toggle("tall", box.scrollHeight > 100 || document.body.classList.contains("writing"));
  refreshSend();
}
function refreshSend() {
  const ready = !!box.value.trim() || state.files.length > 0;
  $("send").hidden = !ready && !state.sending;
  $("mic").hidden = ready || state.sending;
  $("send").disabled = state.sending || !ready;
}
function setFiles(files) {
  state.files.forEach((f) => { if (f.url && !f.saved && !files.includes(f)) { URL.revokeObjectURL(f.url); f.url = null; } });
  state.files = files;
  $("files").hidden = !files.length;
  $("files").replaceChildren(...files.map((f) => {
    if (f.type.startsWith("image/") && !f.url) f.url = f.saved ? uploadUrl(f.id) : URL.createObjectURL(f);
    return el("div", { class: "att", title: f.name }, f.url ? el("img", { src: f.url, alt: f.name }) : [ico(isAudio(f) ? "audio" : "file"), el("span", {}, f.name)],
      el("button", { type: "button", "aria-label": `Remove ${f.name}`, onclick: () => setFiles(state.files.filter((x) => x !== f)) }, ico("close")));
  }), ...(files.some(isAudio) ? [el("div", { class: "meet-want" }, el("span", {}, "Write me"), seg([["summary", "Summary"], ["transcript", "Full transcript"], ["both", "Both"]], state.want || "both", (v) => { state.want = v; setFiles(state.files); }),
    el("small", {}, "Your Mac does all the work. A recording never goes to the cloud."))] : []), ...(state.keep || files.some(isAudio) || !files.some((f) => !f.saved) ? [] : [el("p", {}, "Jarvis will read these files but not keep them.")]));
  refreshSend();
}
const addFiles = (list) => setFiles([...state.files, ...list]);
picker.addEventListener("change", () => { addFiles(picker.files); picker.value = ""; });
box.addEventListener("input", fit);
box.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); } });
$("form").addEventListener("submit", (e) => { e.preventDefault(); send(); });
$("grow").addEventListener("click", () => {
  const on = document.body.classList.toggle("writing");
  $("grow").replaceChildren(ico(on ? "shrink" : "expand", true));
  $("grow").setAttribute("aria-label", on ? "Shrink the text box" : "Expand the text box");
  fit(); box.focus();
});
document.addEventListener("paste", (e) => {
  const pics = [...(e.clipboardData?.items || [])].filter((i) => i.kind === "file" && i.type.startsWith("image/")).map((i) => i.getAsFile()).filter(Boolean);
  if (!pics.length) return;
  e.preventDefault();
  addFiles(pics.map((f, n) => (f.name && f.name !== "image.png" ? f : new File([f], `pasted-${Date.now()}-${n}.${f.type.split("/")[1] || "png"}`, { type: f.type }))));
});
let drags = 0;
const hasFiles = (e) => [...(e.dataTransfer?.types || [])].includes("Files");
addEventListener("dragenter", (e) => { if (hasFiles(e) && ++drags) document.body.classList.add("dropping"); });
addEventListener("dragleave", (e) => { if (hasFiles(e) && --drags <= 0) { drags = 0; document.body.classList.remove("dropping"); } });
addEventListener("dragover", (e) => { if (hasFiles(e)) e.preventDefault(); });
addEventListener("drop", (e) => { if (!hasFiles(e)) return; e.preventDefault(); drags = 0; document.body.classList.remove("dropping"); addFiles(e.dataTransfer.files); });

/* ------------------------------------------------------------------ machines and modes */
const upText = (t) => (state.up[t] == null ? "checking" : state.up[t] ? "online" : t === "cloud" || t === "banana" ? "offline" : "asleep");
const dot = (t) => el("i", { class: "dot" + (state.up[t] == null ? "" : state.up[t] ? " on" : " off") });
function modelOf(t, mode = cfg.mode) {
  const m = state.models;
  if (t === "banana") return "Nano Banana Pro";
  if (mode === "image") return m?.sd?.[t] || "Stable Diffusion";
  if (mode === "video") return m?.video?.[t] || (t === "light" ? "Wan 2.2" : "FreeVideo");
  if (mode === "agent") return t === "heavy" ? "Freefall works on the screen" : "Built-in agent";
  const set = m?.[t]?.[cfg.speed[t]] || [];
  if (t === "cloud") return set.filter((x) => cfg.seats[cfg.speed.cloud].includes(x.k)).map((x) => short(x.m || x.n));
  return forMode(set, mode).map((x) => x.m);
}
/* The models the server uses in Chat or in Coding. One that does both shows in both. */
function forMode(set, mode = cfg.mode) { const hit = set.filter((x) => (mode === "code" ? /code/i : /text/i).test(x.n)); return hit.length ? hit : set; }
const short = (name) => String(name).split("/").pop();       // "deepseek-ai/deepseek-v4" -> "deepseek-v4"
async function checkMachines() {
  if (document.hidden) return;
  try {
    const d = await api("/api/pc_status"), was = JSON.stringify(state.up);
    for (const [t, m] of Object.entries(MACHINES)) { const i = d[m.status]?.icon || ""; state.up[t] = i.includes("🟢") ? true : i.includes("🔴") ? false : null; }
    if (was !== JSON.stringify(state.up)) { drawTools(); drawFleet(); if ($("settings").open) drawSettings(); }
  } catch { /* next round */ }
}
function choose(t) { cfg[slot()] = t; save(); drawTools(); drawFleet(); if ($("settings").open) drawSettings(); }
function setMode(m) { cfg.mode = m; drawTools(); drawFleet(); }
function setSpeed(t, s) { cfg.speed[t] = s; cfg.tier = t; save(); drawTools(); drawFleet(); if ($("settings").open) drawSettings(); }
function drawTools() {
  const m = MODES[cfg.mode], t = cfg[slot()];
  $("mode").replaceChildren(el("span", { class: "lead" }, ico(m.icon, true)), el("span", {}, m.name), ico("chev", true));
  $("machine").replaceChildren(dot(t), el("span", { class: "label" }, MACHINES[t].name), talking() ? el("em", {}, cfg.speed[t] === "fast" ? "- Fast" : "- Better") : "", ico("chev", true));
  $("machine").setAttribute("aria-label", `Runs on ${MACHINES[t].name}, ${upText(t)}. Change`);
  box.placeholder = cfg.mode === "agent" ? `Describe a task for ${cfg.agent === "heavy" ? "Freefall on " + MACHINES.heavy.name : MACHINES[t].name}` : m.hint;
  $("web").hidden = !talking();
  $("web").setAttribute("aria-pressed", String(cfg.web));
  $("web").title = cfg.web ? "Web search is on" : "Web search is off";
  $("wand").hidden = !cfg.enhance || cfg.mode === "video";
  $("aloud").hidden = !cfg.speak;
}
$("mode").addEventListener("click", (e) => menu(e.currentTarget, Object.entries(MODES).map(([k, m]) => ({ icon: m.icon, text: m.name, sub: m.about, on: cfg.mode === k, run: () => { setMode(k); box.focus(); } }))));
$("machine").addEventListener("click", (e) => {
  const now = cfg[slot()], btn = e.currentTarget;
  const items = MODES[cfg.mode].on.map((t) => ({ lead: dot(t), text: MACHINES[t].name, sub: [modelOf(t)].flat().filter(Boolean).length ? modelOf(t) : upText(t), on: t === now, run: () => choose(t) }));
  const speed = talking() ? seg([["fast", "Fast"], ["better", "Better"]], cfg.speed[now], (s) => { setSpeed(now, s); closeMenu(); }) : null;
  menu(btn, [...items, ...(speed ? [null, { node: speed }] : []), null, { icon: "settings", text: "Models and settings", run: () => openSettings() }]);
});
$("web").addEventListener("click", () => { cfg.web = !cfg.web; store.set("jarvis_web_mode", cfg.web ? "online" : "offline"); drawTools(); toast(cfg.web ? "Web search is on" : "Web search is off, answers stay local"); });
$("wand").addEventListener("click", () => { cfg.enhance = false; drawTools(); toast("Prompt improving is off"); });
$("aloud").addEventListener("click", () => { cfg.speak = false; hush(); drawTools(); toast("Replies are silent"); });
$("add").addEventListener("click", (e) => menu(e.currentTarget, [
  { icon: "clip", text: "Add photos or files", sub: spaceText(), run: () => picker.click() },
  ...(state.space ? [{ icon: "trash", text: "Don't keep the files", sub: "Read for this message only", on: !state.keep, run: () => { state.keep = !state.keep; setFiles(state.files); toast(state.keep ? "Files will be saved in the chat" : "Files in this message won't be saved"); } }] : []),
  null,
  ...(cfg.mode === "video" ? [] : [{ icon: "wand", text: "Improve my prompt", sub: "Rewrites it before sending", on: cfg.enhance, run: () => { cfg.enhance = !cfg.enhance; drawTools(); } }]),
  { icon: "volume", text: "Read replies aloud", on: cfg.speak, run: () => { cfg.speak = !cfg.speak; if (!cfg.speak) hush(); drawTools(); } },
]));

/* ------------------------------------------------------------------ menu and question box */
let menuFrom = null;
function closeMenu(focus) { if ($("menu").hidden) return; $("menu").hidden = true; menuFrom?.setAttribute("aria-expanded", "false"); if (focus) menuFrom?.focus(); menuFrom = null; }
function menu(anchor, items) {
  if (menuFrom === anchor) { closeMenu(); return; }
  closeMenu();
  const m = $("menu");
  m.replaceChildren(...items.map((i) => (!i ? el("hr") : i.node ? i.node : el("button", { type: "button", role: "menuitem", class: "item" + (i.danger ? " danger" : ""),
    onclick: async () => { closeMenu(); try { await i.run(); } catch { toast("That didn't work. Check that Jarvis is online."); } } },
    i.lead || ico(i.icon), el("span", { class: "grow" }, i.text, i.sub ? [i.sub].flat().map((s) => el("small", { title: s }, s)) : null), i.on ? Object.assign(ico("check"), {}) : ""))));
  m.querySelectorAll(".item > .ico:last-child:not(:first-child)").forEach((s) => s.classList.add("tick"));
  m.hidden = false;
  menuFrom = anchor;
  anchor.setAttribute("aria-expanded", "true");
  const a = anchor.getBoundingClientRect(), w = m.offsetWidth, h = m.offsetHeight, up = a.bottom + h + 14 > innerHeight && a.top > innerHeight - a.bottom;
  m.style.left = Math.max(8, Math.min(a.left, innerWidth - w - 8)) + "px";
  m.style.top = (up ? Math.max(8, a.top - h - 6) : a.bottom + 6) + "px";
  m.querySelector(".item")?.focus({ preventScroll: true });
}
document.addEventListener("pointerdown", (e) => { if (menuFrom && !$("menu").contains(e.target) && !menuFrom.contains(e.target)) closeMenu(); });
document.addEventListener("keydown", (e) => {
  if (menuFrom && ["ArrowDown", "ArrowUp"].includes(e.key)) {
    const all = [...$("menu").querySelectorAll("button")], n = all.indexOf(document.activeElement) + (e.key === "ArrowDown" ? 1 : -1);
    e.preventDefault(); all.at(n % all.length)?.focus();
  }
  if (e.key !== "Escape") return;
  if (menuFrom) closeMenu(true);
  else if (document.body.classList.contains("writing")) $("grow").click();
  else if (phone.matches) side(false);
});
addEventListener("resize", () => closeMenu());

function ask({ title, text, input, ok, danger }) {
  return new Promise((done) => {
    const d = $("ask"), field = input == null ? null : el("input", { type: "text", "aria-label": title, value: input }), yes = () => { d.returnValue = "yes"; d.close("yes"); };
    d.replaceChildren(el("h2", {}, title), text ? el("p", {}, text) : "", field || "", el("div", { class: "row" },
      el("button", { type: "button", class: "btn", onclick: () => d.close("") }, "Cancel"), el("button", { type: "button", class: "btn " + (danger ? "danger" : "go"), onclick: yes }, ok)));
    field?.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); yes(); } });
    d.returnValue = "";
    d.addEventListener("close", () => done(d.returnValue === "yes" ? (field ? field.value : true) : null), { once: true });
    d.showModal();
    field?.select();
  });
}
for (const d of [$("ask"), $("settings")]) d.addEventListener("click", (e) => { if (e.target === d) { const r = d.getBoundingClientRect(); if (e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom) d.close(); } });

/* ------------------------------------------------------------------ settings */
let tab = "chat";
const seg = (options, now, pick) => el("div", { class: "seg", role: "group" }, options.map(([v, label]) => el("button", { type: "button", "aria-pressed": String(v === now), onclick: () => pick(v) }, label)));
const field = (title, ...kids) => el("div", { class: "field" }, el("h3", {}, title), kids);
const hint = (t) => el("p", { class: "hint" }, t);
function num(obj, key, opts, after) {
  const i = el("input", { type: "number", class: "num", inputmode: opts.step ? "decimal" : "numeric", min: String(opts.min ?? 0), max: opts.max && String(opts.max), "aria-label": opts.label });
  i.value = obj[key];
  i.addEventListener("change", () => { const v = parseFloat(i.value); obj[key] = Number.isFinite(v) ? Math.min(opts.max ?? Infinity, Math.max(opts.min ?? 0, v)) : obj[key]; i.value = obj[key]; save(); after?.(); });
  return i;
}
function machineRow(t, now, pick, extra, tail) {
  return el("div", { class: "machine" }, el("div", { class: "head" }, el("button", { type: "button", class: "choose", role: "radio", "aria-checked": String(t === now), onclick: () => pick(t) },
    el("i", { class: "radio" }), el("span", {}, el("b", {}, MACHINES[t].name), MACHINES[t].spec ? el("small", {}, MACHINES[t].spec) : null), dot(t)), tail), extra);
}
const models = (rows) => el("dl", {}, rows.flatMap(([n, m]) => [el("dt", {}, n), el("dd", {}, m)]));
function sizeField(o, shapes) {
  const now = shapes.find((s) => s[1] === o.w && s[2] === o.h);
  return field("Size", seg(shapes.map((s) => [s[0], s[0]]), now?.[0], (v) => { const s = shapes.find((x) => x[0] === v); o.w = s[1]; o.h = s[2]; save(); drawSettings(); }),
    el("div", { class: "size" }, num(o, "w", { min: 64, max: 4096, label: "Width" }, drawSettings), "by", num(o, "h", { min: 64, max: 4096, label: "Height" }, drawSettings), "pixels"));
}
const TABS = {
  chat() {
    return el("div", { role: "radiogroup", "aria-label": "Where chats run" }, TIERS.map((t) => {
      const s = cfg.speed[t], set = state.models?.[t]?.[s] || [];
      const extra = t !== "cloud" ? models((talking() ? forMode(set) : set).map((x) => [x.n.replace(/ \+ /g, ", ").toLowerCase().replace(/^./, (c) => c.toUpperCase()), x.m]))
        : el("div", { class: "seats" }, set.map((x) => {
          const c = el("input", { type: "checkbox", checked: cfg.seats[s].includes(x.k) });
          c.addEventListener("change", () => {
            const on = SEATS[s].filter((k) => (k === x.k ? c.checked : cfg.seats[s].includes(k)));
            if (!on.length) { c.checked = true; toast("One model has to stay on."); return; }
            cfg.seats[s] = on; setSpeed("cloud", s);
          });
          return el("label", {}, c, el("span", {}, x.n, el("small", {}, x.m)));
        }), hint(cfg.seats[s].length > 1 ? "They answer together, then their answers are merged." : "One model, so the quickest answer."));
      return machineRow(t, cfg.tier, (x) => { cfg.tier = x; save(); drawTools(); drawFleet(); drawSettings(); }, extra, seg([["fast", "Fast"], ["better", "Better"]], s, (v) => setSpeed(t, v)));
    }));
  },
  image() {
    const out = el("output", {}, String(cfg.img.denoise)), r = el("input", { type: "range", min: "0", max: "1", step: "0.05", "aria-label": "How much an edit may change" });
    r.value = cfg.img.denoise;
    r.addEventListener("input", () => { cfg.img.denoise = +r.value; out.textContent = r.value; save(); });
    return [el("div", { role: "radiogroup", "aria-label": "Where images are made" }, MODES.image.on.map((t) => machineRow(t, cfg.image, (x) => { cfg.image = x; save(); drawTools(); drawSettings(); }, models([["Model", modelOf(t, "image")]])))),
      sizeField(cfg.img, [["Square", 1024, 1024], ["Wide", 1920, 1080], ["Tall", 1080, 1920], ["Ultrawide", 2560, 1080]]),
      el("div", { class: "field" }, el("div", { class: "line" }, el("h3", { style: "margin:0;font-size:14px;font-weight:500" }, "Change when editing (denoise)"), out), r, hint("Low keeps close to your picture. High lets it be redrawn."))];
  },
  video() {
    const v = cfg.vid, custom = () => { v.quality = "custom"; save(); drawSettings(); }, clips = Math.max(1, Math.ceil(Math.max(v.sec, v.total) / v.sec));
    const sw = (key, label, after) => { const c = el("input", { type: "checkbox", class: "switch", role: "switch", checked: v[key], "aria-label": label }); c.addEventListener("change", () => { v[key] = c.checked; save(); after?.(); drawSettings(); }); return c; };
    return [el("div", { role: "radiogroup", "aria-label": "Where videos are made" }, MODES.video.on.map((t) => machineRow(t, cfg.video, (x) => { cfg.video = x; save(); drawTools(); drawSettings(); }, models([["Model", modelOf(t, "video")]])))),
      sizeField(v, [["Wide", 512, 288], ["Tall", 288, 512], ["Square", 512, 512]]),
      field("Length", el("div", { class: "size", style: "margin:0" }, num(v, "sec", { min: 1, max: 30, label: "Seconds" }, drawSettings), "seconds"), hint(`About ${Math.round(v.sec * 16)} frames at 16 a second.`)),
      field("Quality", seg([["light", "Light"], ["medium", "Medium"], ["high", "High"], ["max", "Max"]], v.quality, (q) => { Object.assign(v, { quality: q, base: QUALITY[q][0], refine: QUALITY[q][1], two: true }); save(); drawSettings(); }),
        el("div", { class: "size" }, num(v, "base", { min: 1, max: 200, label: "Base steps" }, custom), "base steps"), el("div", { class: "size" }, num(v, "refine", { min: 0, max: 200, label: "Refine steps" }, custom), "refine steps")),
      el("div", { class: "field line" }, el("span", {}, "Two passes"), sw("two", "Two passes", () => { v.quality = "custom"; })),
      el("div", { class: "field" }, el("div", { class: "line" }, el("span", {}, "Join clips into a long video"), sw("stitch", "Join clips into a long video")),
        v.stitch ? [el("div", { class: "size" }, num(v, "total", { min: 5, max: 600, label: "Total seconds" }, drawSettings), "seconds in total"), hint(`${clips} clips of ${v.sec} s. Each starts from the last frame of the one before.`)] : null),
      field("Seed", num(v, "seed", { min: 0, label: "Seed" }), hint("0 picks a new one each time."))];
  },
  meetings() {
    const m = state.meet;
    if (!m) { api("/api/meetings/settings").then((x) => { state.meet = x; if ($("settings").open && tab === "meetings") drawSettings(); }).catch(() => {}); return [hint("Loading.")]; }
    const me = el("input", { type: "text", class: "wide", maxlength: "60", "aria-label": "Your name" }), terms = el("textarea", { class: "wide", rows: "8", "aria-label": "Work terms" });
    me.value = m.me; terms.value = m.terms.join("\n");
    const keep = async (body) => { const r = await answer("/api/meetings/settings", body).catch(() => ({ error: "Couldn't save that. Try again." })); if (r.error) toast(r.error); else { state.meet = r; toast("Saved"); } };
    me.addEventListener("change", () => keep({ me: me.value }));
    terms.addEventListener("change", () => keep({ terms: terms.value }));
    return [field("Your name", me, hint("Teams doesn't light up your own tile, so Jarvis suggests which voice is yours and you confirm it.")),
      field("Work terms", terms, hint("One on each line. They help the Mac spell the words you use. If one keeps coming out wrong, add what it turns into, like: Kubernetes = cooper netties")),
      m.via_cloudflare ? hint("You're on the address that goes through Cloudflare. Recordings can only be added on your home address.") : hint(`Recordings can be up to ${+(m.max / 1073741824).toFixed(1)} GB. They are only used on your server and your Mac.`)];
  },
  system() {
    return [state.space ? field("Saved files", hint(spaceText()), hint("When it's full, the oldest files are removed first.")) : null, SITE.restart && SITE.owner ? field("Restart Jarvis", hint("If something is stuck. It takes about a minute, and running tasks stop."), el("div", { style: "display:flex;margin-top:12px" }, el("button", { type: "button", class: "btn danger", onclick: restart }, "Restart Jarvis"))) : null,
      field("About", hint("Jarvis " + (SITE.version || "") + ", open source under the MIT licence: github.com/nareshconda/jarvis"))];
  },
};
function drawSettings() {
  const body = $("setBody"), at = body.scrollTop;
  $("setTabs").replaceChildren(...[["chat", "Chat"], ["image", "Image"], ["video", "Video"], ["meetings", "Meetings"], ["system", "System"]].map(([k, n]) =>
    el("button", { type: "button", role: "tab", "aria-selected": String(k === tab), onclick: () => { tab = k; drawSettings(); body.scrollTop = 0; } }, n)));
  body.replaceChildren(...[TABS[tab]()].flat().filter(Boolean));
  body.scrollTop = at;
}
function openSettings() { tab = TABS[cfg.mode] ? cfg.mode : "chat"; drawSettings(); $("setBody").scrollTop = 0; $("settings").showModal(); }
async function restart() {
  if (!await ask({ title: "Restart Jarvis?", text: `I'll be offline for about a minute${SIR}.`, ok: "Restart", danger: true })) return;
  $("settings").close();
  try { await post("/api/system/rebuild"); toast("Restarting. Reload this page in about a minute."); }
  catch { toast("The restart didn't go through. Check the server."); }
}
$("openSettings").addEventListener("click", openSettings);
$("closeSettings").addEventListener("click", () => $("settings").close());

/* ------------------------------------------------------------------ sidebar and apps */
function side(open) {
  if (phone.matches) document.body.classList.toggle("side-open", open);
  else { document.body.classList.toggle("side-closed", !open); store.set("sidebar", open ? "open" : "closed"); }
}
document.querySelectorAll("[data-side]").forEach((b) => b.addEventListener("click", () => side(phone.matches ? !document.body.classList.contains("side-open") : document.body.classList.contains("side-closed"))));
$("shade").addEventListener("click", () => side(false));
document.querySelectorAll("[data-new]").forEach((b) => b.addEventListener("click", newChat));
$("find").addEventListener("input", drawChats);
$("title").addEventListener("click", (e) => chatMenu(e.currentTarget, state.chats.find((c) => String(c.id) === String(state.chatId))));

document.querySelectorAll("[data-app]").forEach((b) => { const a = Jarvis.apps.find((x) => x.id === b.dataset.app); if (a) b.addEventListener("click", a.go); else b.remove(); });      // a service that isn't set up has no button
$("logo").addEventListener("click", (e) => Jarvis.openApps(e.currentTarget, { chat: newChat }));

/* ------------------------------------------------------------------ start */
function signedOut() {
  if (!state.user) return;
  state.user = null;
  drawUser();
  toast("You've been logged out.", "Log in", () => { location.href = base + "/login"; });
}
function drawUser() {
  $("who").replaceChildren(el("span", {}, state.user || "Guest"), state.user
    ? el("button", { type: "button", class: "iconbtn", title: "Log out", "aria-label": "Log out", onclick: async () => { await fetch(base + "/api/logout").catch(() => {}); location.reload(); } }, ico("logout"))
    : el("button", { type: "button", class: "copybtn", onclick: () => { location.href = base + "/login"; } }, "Log in"));
}
async function start() {
  if (store.get("sidebar") === "closed" && !phone.matches) document.body.classList.add("side-closed");
  drawTools(); fit();
  api("/api/models_info").then((m) => { state.models = m; drawTools(); if ($("settings").open) drawSettings(); }).catch(() => {});
  checkMachines();
  setInterval(checkMachines, 10000);
  try { state.user = (await (await fetch(base + "/api/auth/me")).json()).username || null; } catch { /* offline */ }
  drawUser();
  if (!state.user) { newChat(); return; }
  loadSpace();
  try { await loadChats(); } catch { toast("Couldn't load your chats.", "Try again", () => location.reload()); return; }
  let was = null;
  try { was = sessionStorage.getItem("jarvis_chat"); } catch { /* private window */ }
  const again = was && state.chats.find((c) => String(c.id) === was), last = state.chats.find((c) => String(c.id) === store.get("lastChatId"));
  if (location.hash === "#home") showHome();
  else if (again) await openChat(again.id);                 // a reload stays in the chat you were in
  else {                                                    // a fresh visit starts a new chat
    newChat();
    if (last) Promise.all(["llm_progress", "sd_progress", "agent_progress"].map((p) => api(`/api/${p}/${enc(last.id)}`).catch(() => ({})))).then((jobs) => {
      if (jobs.some((x) => x.status === "running" && !(x.age > 120))) toast(`Still working in "${last.title || "your last chat"}".`, "Open", () => openChat(last.id));
    });
  }
  setTimeout(tidyChats, 1500);
  setInterval(tidyChats, 600000);
}
/* Coming back to the page: show what arrived meanwhile, such as a reply to another device. */
let hiddenAt = 0;
document.addEventListener("visibilitychange", async () => {
  if (document.hidden) { hiddenAt = Date.now(); return; }
  checkMachines();
  if (!state.user || Date.now() - hiddenAt < 30000 || state.sending || state.live || isTemp(state.chatId)) return;
  const id = state.chatId, nav = state.nav;
  try {
    await loadChats();
    const m = await getMessages(id);
    if (nav === state.nav && m.length !== state.messages.length) openChat(id); else if (nav === state.nav) resume(id, nav);
  } catch { /* still offline */ }
});
/* Keep the text box above the on-screen keyboard. */
const view = window.visualViewport;
if (view) {
  const size = () => { if (view.scale > 1.01) return; document.documentElement.style.setProperty("--app-h", Math.round(view.height) + "px"); if (phone.matches) scrollTo(0, 0); };
  view.addEventListener("resize", size); size();
}
if ("serviceWorker" in navigator) addEventListener("load", () => navigator.serviceWorker.register("/sw.js").catch(() => {}));
start();
})();
