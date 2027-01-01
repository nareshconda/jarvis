/* Shared by every Jarvis page: the list of apps, the top bar, and a few helpers. */
window.Jarvis = (() => {
"use strict";
const base = location.pathname.replace(/\/(notes|kiosk(\/ha)?|voice(-duplex|-hud)?|cloud|ha)?\/?$/, "");     // works on the LAN, Cloudflare and Home Assistant ingress
const host = location.hostname, lan = host === "localhost" || host.endsWith(".local") || /^(192\.168|10|172\.(1[6-9]|2\d|3[01]))\./.test(host);
const site = window.JARVIS || { assistant: "Jarvis", links: {}, devices: [] };                  // from .env, written into every page by the server
const link = (name) => { const l = site.links[name] || {}; return lan ? l.lan || l.public : l.public || l.lan; };
const tab = (url) => window.open(url, "_blank");
const page = (path) => { location.href = base + path; };

const apps = [
  { id: "chat",   icon: "chat",     name: "Chat",           about: "Ask, run tasks, make images", go: () => page("/") },
  { id: "notes",  icon: "note",     name: "Notes",          about: "Reminders and calendar too",  go: () => page("/notes") },
  { id: "voice",  icon: "mic",      name: "Voice",          about: "Talk hands-free",             go: () => page("/voice-duplex") },
  { id: "brain",  icon: "brain",    name: "Brain",          about: "Your knowledge in 3D",        go: () => page("/voice-hud"), when: site.brain },
  { id: "kiosk",  icon: "tv",       name: "Kiosk",          about: "For the big screen",          go: () => page("/kiosk") },
  { id: "cloud",  icon: "cloud",    name: "Cloud",          about: "Your files",                  go: () => tab(link("files")), when: link("files") },
  { id: "ha",     icon: "ha",       name: "Home Assistant", about: "Lights and devices",          go: () => page("/ha"), when: site.home },
].filter((a) => !("when" in a) || a.when);
const fullHA = () => tab(location.pathname.includes("/api/hassio_ingress") ? "/" : link("home_assistant") || "/");
const calendar = () => tab(link("calendar") || (link("files") || "").replace(/\/apps\/files.*$/, "") + "/apps/calendar");

function el(tag, props, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k === "class") n.className = v;
    else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else if (k in n && typeof v !== "string") n[k] = v;
    else n.setAttribute(k, v === true ? "" : v);
  }
  n.append(...kids.flat(Infinity).filter((x) => x != null && x !== false));
  return n;
}
function ico(name, small) {
  const ns = "http://www.w3.org/2000/svg", s = document.createElementNS(ns, "svg"), u = document.createElementNS(ns, "use");
  s.setAttribute("class", small ? "ico s" : "ico"); s.setAttribute("aria-hidden", "true");
  u.setAttribute("href", "#i-" + name); s.append(u);
  return s;
}
const mark = (kind) => el("span", { class: "mark" + (kind ? " " + kind : ""), "aria-hidden": "true" }, el("i"), el("i"));
const tiles = (own = {}) => el("div", { class: "tiles" }, apps.map((a) => el("button", { type: "button", onclick: own[a.id] || a.go }, ico(a.icon), el("b", {}, a.name), el("small", {}, a.about))));

/* All the apps, in a panel that drops down from the button that was pressed. */
function openApps(from, own) {
  const d = el("dialog", { class: "applist", "aria-label": "Apps" }, tiles(own)), a = from.getBoundingClientRect();
  d.addEventListener("click", () => d.close());
  d.addEventListener("close", () => { d.remove(); from.setAttribute("aria-expanded", "false"); });
  document.body.append(d);
  d.showModal();
  d.style.top = `${a.bottom + 6}px`;
  d.style.left = `${Math.max(10, Math.min(a.left, innerWidth - d.offsetWidth - 10))}px`;
  from.setAttribute("aria-expanded", "true");
}
/* Top bar for the pages outside the chat: logo (all apps), title, the page's own buttons, all apps again on the right. */
function bar(title, ...own) {
  const grid = el("button", { type: "button", class: "iconbtn", title: "Apps", "aria-label": "Apps", "aria-haspopup": "dialog", onclick: (e) => openApps(e.currentTarget) }, ico("grid"));
  return el("header", { class: "bar" }, el("button", { type: "button", class: "logo", title: "Apps", "aria-label": "Jarvis apps", "aria-haspopup": "dialog", onclick: (e) => openApps(e.currentTarget) }, mark()),
    el("h1", {}, title), el("span", { class: "gap" }), own, grid);
}

let timer;
function toast(text, action, run) {
  let t = document.getElementById("toast");
  if (!t) document.body.append(t = el("div", { id: "toast", role: "status" }));
  t.replaceChildren(text, ...(action ? [el("button", { type: "button", onclick: () => { t.hidden = true; run(); } }, action)] : []));
  t.hidden = false;
  clearTimeout(timer);
  timer = setTimeout(() => { t.hidden = true; }, action ? 8000 : 4000);
}
function ask(title, text, ok) {
  return new Promise((done) => {
    const d = el("dialog", { class: "box" }, el("h2", {}, title), text ? el("p", {}, text) : null, el("div", { class: "row" },
      el("button", { type: "button", class: "btn", onclick: () => d.close("") }, "Cancel"), el("button", { type: "button", class: "btn danger", onclick: () => d.close("yes") }, ok)));
    d.addEventListener("close", () => { d.remove(); done(d.returnValue === "yes"); });
    document.body.append(d);
    d.showModal();
  });
}
async function api(path, body) {
  const r = await fetch(base + path, body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : undefined);
  if (r.status === 401) { toast("You've been logged out.", "Log in", () => page("/login")); throw new Error("Logged out"); }
  if (!r.ok) throw new Error("HTTP " + r.status);
  const j = await r.json();
  if (j && j.ok === false) throw new Error(j.error || "The server said no");
  return j;
}
return { base, site, link, apps, calendar, fullHA, openApps, el, ico, mark, tiles, bar, toast, ask, api };
})();
