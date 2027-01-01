/* Small cards for the lights, switches and buttons Jarvis has just used. Shared by the chat and the voice page.
   JarvisCards.show(messageElement, [{entity, name, kind, state, ask}])   kind: light, switch, button, pc, tv, plug, fan, scene */
(function () {
  "use strict";
  if (window.JarvisCards) return;
  var root = window.JARVIS_ROOT || "";                                  // set this before loading if Jarvis runs under a path
  var draw = {
    light: '<path d="M9 18h6M10 21h4M12 3a6 6 0 0 0-3.8 10.6c.8.7 1.3 1.5 1.3 2.4h5c0-.9.5-1.7 1.3-2.4A6 6 0 0 0 12 3z"/>',
    switch: '<path d="M12 3v8M6.6 6.6a7.5 7.5 0 1 0 10.8 0"/>', button: '<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="3.5"/>',
    pc: '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/>', tv: '<rect x="3" y="5" width="18" height="12" rx="2"/><path d="M8 21h8"/>',
    plug: '<path d="M9 3v5M15 3v5M6.5 8h11v3.5a5.5 5.5 0 0 1-11 0zM12 17v4"/>', scene: '<path d="M12 3l2.2 6.3L21 12l-6.8 2.7L12 21l-2.2-6.3L3 12l6.8-2.7z"/>',
    fan: '<circle cx="12" cy="12" r="2"/><path d="M12 10c-3-7 5-8 4-3-.4 2-2 3-4 3zM14 12c7-3 8 5 3 4-2-.4-3-2-3-4zM12 14c3 7-5 8-4 3 .4-2 2-3 4-3zM10 12c-7 3-8-5-3-4 2 .4 3 2 3 4z"/>'
  };
  var css = ".jd-cards{display:grid;grid-template-columns:minmax(0,1fr);gap:8px;margin:10px 0 2px;max-width:380px}"
    + ".jd-card{display:flex;align-items:center;gap:12px;min-height:60px;box-sizing:border-box;padding:9px 12px;border-radius:16px;background:var(--raised,#12222c);color:var(--text,#e6f1f5);border:1px solid var(--line,#1e3440)}"
    + ".jd-card .jd-pic{flex:none;width:38px;height:38px;border-radius:50%;display:grid;place-items:center;background:rgba(143,166,178,.14);color:#8fa6b2;transition:background .2s,color .2s}"
    + ".jd-card .jd-pic svg{width:21px;height:21px;fill:none;stroke:currentColor;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round}"
    + ".jd-card.on .jd-pic{background:rgba(0,210,255,.18);color:#00d2ff}.jd-card.on[data-kind=light] .jd-pic{background:rgba(255,200,87,.2);color:#ffc857}"
    + ".jd-card .jd-words{flex:1;min-width:0;font-size:15px;line-height:20px}.jd-card b{display:block;font-weight:600;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}.jd-card small{display:block;font-size:13px;line-height:17px;color:#8fa6b2}"
    + ".jd-card .jd-do{flex:none;border:0;padding:0;margin:0;cursor:pointer;font:inherit;-webkit-tap-highlight-color:transparent}.jd-card .jd-do:focus-visible{outline:2px solid #00d2ff;outline-offset:3px}.jd-card .jd-do[disabled]{opacity:.45;cursor:default}"
    + ".jd-card .jd-flip{width:52px;height:44px;background:none;display:grid;place-items:center}.jd-card .jd-flip i{display:block;position:relative;width:50px;height:30px;border-radius:15px;background:#29414e;transition:background .2s}"
    + ".jd-card .jd-flip i:after{content:'';position:absolute;left:3px;top:3px;width:24px;height:24px;border-radius:50%;background:#e6f1f5;transition:transform .2s}.jd-card.on .jd-flip i{background:#00a9d0}.jd-card.on .jd-flip i:after{transform:translateX(20px)}"
    + ".jd-card .jd-press{min-height:44px;padding:0 16px;border-radius:22px;background:rgba(0,210,255,.14);color:#7fe6ff;font-size:14px}"
    + "@media (prefers-reduced-motion:reduce){.jd-card *,.jd-card i:after{transition:none!important}}";
  var live = [];                                                        // {card, paint}

  function make(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
  var good = function (id) { return typeof id === "string" && /^[a-z_]+\.[a-z0-9_]+$/.test(id); };

  function states(ids) {
    return fetch(root + "/api/home/states?ids=" + ids.map(encodeURIComponent).join(","), { credentials: "same-origin" })
      .then(function (r) { return r.ok ? r.json() : {}; }).then(function (d) { return d.states || {}; }).catch(function () { return {}; });
  }
  function refresh() {
    live = live.filter(function (l) { return l.el.isConnected; });
    var ids = live.map(function (l) { return l.c.entity; }).filter(function (v, i, a) { return a.indexOf(v) === i; }).slice(-60);
    if (!ids.length || document.hidden) return;
    states(ids).then(function (s) { live.forEach(function (l) { if (s[l.c.entity] && !l.busy) { l.c.state = s[l.c.entity].state; l.paint(); } }); });
  }
  var soon = [];
  function later() { soon.forEach(clearTimeout); soon = [1200, 4000, 12000].map(function (t) { return setTimeout(refresh, t); }); }   // Home Assistant needs a moment
  document.addEventListener("visibilitychange", function () { if (!document.hidden) refresh(); });

  function one(c) {
    var domain = c.entity.split(".")[0], press = /^(button|input_button|scene|script)$/.test(domain), flips = /^(light|switch|input_boolean|fan|media_player|remote)$/.test(domain);
    var kind = draw[c.kind] ? c.kind : draw[domain] ? domain : "switch", name = String(c.name || c.entity);
    var el = make("div", "jd-card"), pic = make("span", "jd-pic"), words = make("div", "jd-words"), title = make("b", "", name), line = make("small");
    var me = { c: c, el: el, busy: false }, sure = 0, note = "";
    el.dataset.kind = kind;
    pic.setAttribute("aria-hidden", "true");
    pic.innerHTML = '<svg viewBox="0 0 24 24">' + draw[kind] + "</svg>";
    line.setAttribute("aria-live", "polite");
    words.append(title, line);
    el.append(pic, words);
    var b = null;
    if (press || flips) {
      b = make("button", "jd-do " + (press ? "jd-press" : "jd-flip"), press ? (domain === "button" || domain === "input_button" ? "Press again" : "Run again") : null);
      b.type = "button";
      b.setAttribute("aria-label", press ? b.textContent + ": " + name : name);
      if (flips) { b.setAttribute("role", "switch"); b.append(make("i")); }
      b.addEventListener("click", tap);
      el.append(b);
    }
    var off = /^(off|standby|idle)$/, gone = /^(unavailable|unknown)$/;
    me.paint = function () {
      var s = String(c.state || ""), on = !press && s !== "" && !off.test(s) && !gone.test(s), dead = !press && gone.test(s);
      el.classList.toggle("on", on || press && !note);
      line.textContent = note || (press ? (domain === "scene" || domain === "script" ? "Done" : "Pressed") : dead ? "Not answering" : on ? "On" : s ? "Off" : "");
      if (b) { b.disabled = dead || me.busy; if (flips) b.setAttribute("aria-checked", String(on)); }
    };
    function say(t, ms) { note = t; me.paint(); if (ms) setTimeout(function () { if (note === t) { note = ""; me.paint(); } }, ms); }
    function tap() {
      var on = el.classList.contains("on"), act = press ? (/button$/.test(domain) ? "press" : "turn_on") : on ? "turn_off" : "turn_on";
      if (c.ask && act !== "turn_on" && Date.now() - sure > 4000) { sure = Date.now(); say(act === "press" ? "Tap again to press it" : "Tap again to turn it off", 4000); return; }
      sure = 0; note = ""; me.busy = true;
      var was = c.state;
      if (!press) c.state = on ? "off" : "on";
      me.paint();
      fetch(root + "/api/home/act", { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ entity: c.entity, do: act }) })
        .then(function (r) { return r.json(); }).then(function (d) { me.busy = false; if (d.ok) { me.paint(); later(); } else { c.state = was; say(d.error || "That didn't work", 6000); } })
        .catch(function () { me.busy = false; c.state = was; say("Jarvis didn't answer", 6000); });
    }
    me.paint();
    live.push(me);
    return el;
  }

  window.JarvisCards = {
    show: function (into, cards) {
      cards = (Array.isArray(cards) ? cards : []).filter(function (c) { return c && good(c.entity); }).slice(0, 8);
      if (!into || !cards.length) return null;
      if (!document.getElementById("jd-cards-css")) { var s = make("style"); s.id = "jd-cards-css"; s.textContent = css; document.head.append(s); }
      var old = into.querySelector(":scope > .jd-cards"), box = make("div", "jd-cards");
      cards.forEach(function (c) { box.append(one(Object.assign({}, c))); });
      if (old) old.replaceWith(box); else into.append(box);
      later();
      return box;
    }
  };
})();
