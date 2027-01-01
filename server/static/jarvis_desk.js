/* Shows what Freefall is doing on the main PC, with Stop and the questions it asks. For the voice page, the chat and the Jarvis desktop app.
   JarvisDesk.follow(messageElement, taskId, {onDone: function (answer, status) {}})   draws a card and follows the task to its end
   JarvisDesk.aside(ms)   takes the desktop app's window off the screen for a moment, for a clean screenshot. Returns true if this is the desktop app */
(function () {
  "use strict";
  if (window.JarvisDesk) return;
  var root = window.JARVIS_ROOT || "", page = document.documentElement, going = {};
  var css = ".jd-work-card{display:grid;grid-template-columns:22px minmax(0,1fr) auto;gap:4px 12px;align-items:center;max-width:420px;margin:10px 0 2px;padding:11px 12px;box-sizing:border-box;border-radius:16px;background:var(--raised,#12222c);border:1px solid var(--line,#1e3440);color:var(--text,#e6f1f5);font-size:15px;line-height:20px;text-align:left}"
    + ".jd-work-card i{width:18px;height:18px;box-sizing:border-box;border-radius:50%;border:2.5px solid rgba(0,210,255,.25);border-top-color:#00d2ff;animation:jd-turn 1s linear infinite}.jd-work-card[data-end] i{animation:none;border-color:#8fa6b2}.jd-work-card[data-end=done] i{border-color:#43d69a}.jd-work-card.asks i{animation:none;border-color:#ffc857}"
    + "@keyframes jd-turn{to{transform:rotate(1turn)}}.jd-work-card b{font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.jd-work-card p{grid-column:1/-1;margin:4px 0 6px;overflow-wrap:anywhere;max-height:120px;overflow:auto}"
    + ".jd-work-card button{min-height:38px;padding:0 16px;border:0;border-radius:19px;font:inherit;font-size:14px;cursor:pointer;background:#29414e;color:#e6f1f5}.jd-work-card button.go{background:#00d2ff;color:#00202a}.jd-work-card button:focus-visible{outline:2px solid #00d2ff;outline-offset:2px}.jd-work-card button[disabled]{opacity:.5;cursor:default}"
    + ".jd-work-card .row{grid-column:1/-1;display:flex;gap:8px;justify-content:flex-end}.jd-work-card [hidden]{display:none!important}@media (prefers-reduced-motion:reduce){.jd-work-card i{animation-duration:4s}}";
  function make(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; }
  function get(path) { return fetch(root + path, { credentials: "same-origin", cache: "no-store" }).then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); }); }
  function post(path, body) { return fetch(root + path, { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) }).then(function (r) { return r.json().catch(function () { return { ok: r.ok }; }); }); }

  function follow(into, id, o) {
    id = String(id); o = o || {};
    if (!into || going[id]) return null;
    if (!document.getElementById("jd-work-css")) { var s = make("style"); s.id = "jd-work-css"; s.textContent = css; document.head.append(s); }
    var card = make("div", "jd-work-card"), dot = make("i"), line = make("b", "", "Handing it to Freefall\u2026"), stop = make("button", "", "Stop"), what = make("p"), row = make("div", "row"), no = make("button", "", "Refuse"), yes = make("button", "go", "Allow");
    [stop, no, yes].forEach(function (b) { b.type = "button"; });
    dot.setAttribute("aria-hidden", "true"); line.setAttribute("role", "status"); what.hidden = row.hidden = true;
    row.append(no, yes); card.append(dot, line, stop, what, row); into.append(card);
    var ask = null, missed = 0, ended = false, unknown = 0;
    going[id] = 1; page.classList.add("jd-work");

    function end(kind, text, answer) {
      if (ended) return;
      ended = true; delete going[id];
      card.dataset.end = kind; card.classList.remove("asks"); line.textContent = text; stop.hidden = what.hidden = row.hidden = true;
      if (!Object.keys(going).length) page.classList.remove("jd-work");
      if (o.onDone) o.onDone(answer || "", kind);
    }
    function answer(b) {
      if (!ask) return;
      yes.disabled = no.disabled = true;
      var q = ask;
      post("/api/agent_confirm/" + encodeURIComponent(id), { id: q.id, approved: b }).then(function (r) { if (!r.ok) line.textContent = r.error || "That didn't go through"; }, function () { line.textContent = "That didn't go through"; })
        .then(function () { if (ask === q) { yes.disabled = no.disabled = false; } });
    }
    yes.onclick = function () { answer(true); };
    no.onclick = function () { answer(false); };
    stop.onclick = function () { stop.disabled = true; line.textContent = "Stopping\u2026"; post("/api/agent_stop/" + encodeURIComponent(id)).then(null, function () { stop.disabled = false; line.textContent = "Stop didn't go through. Try again"; }); };

    (function look() {
      if (ended) return;
      get("/api/agent_progress/" + encodeURIComponent(id)).then(function (p) {
        missed = 0;
        if (p.status === "unknown") { if (++unknown > 15) return end("lost", "Freefall didn't start"); }
        else if (p.status === "running") {
          unknown = 0;
          if (!stop.disabled) line.textContent = p.confirm ? "Freefall asks" : (p.current || "Working") + (p.step ? " (step " + p.step + ")" : "");
          var is = p.confirm && p.confirm.id ? p.confirm : null;
          if ((is && is.id) !== (ask && ask.id)) { ask = is; yes.disabled = no.disabled = false; what.textContent = is ? is.summary || "May I do the next step?" : ""; }
          what.hidden = row.hidden = !ask; card.classList.toggle("asks", !!ask);
        } else return end("done", "Finished", p.answer);
      }, function () { if (++missed > 25) end("lost", "I lost contact. Please check the PC's screen"); }).then(function () { setTimeout(look, 1000); });
    })();
    return card;
  }

  window.JarvisDesk = {
    follow: follow,
    app: function () { return !!window.jdDesk; },
    working: function () { return Object.keys(going).length > 0; },
    aside: function (ms) { if (!window.jdDesk) return false; console.log("jd:aside " + Math.max(200, Math.min(4000, Math.round(ms) || 1500))); return true; }
  };
})();
