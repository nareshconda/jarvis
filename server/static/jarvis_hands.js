/* Between Jarvis and jarvis_phone.js: runs one task on the phone, asking /api/phone/next for every step. Shared by the chat and the voice page.
   JarvisHands.state()                     "" (not the phone app), "off" or "on"
   JarvisHands.apps()                      {apps, all} as the app has them now, or {} from an older app
   JarvisHands.sync()                      hand the list to the server if it changed (the chat page; the voice page has its own connection)
   JarvisHands.page                        names this open page to the server
   JarvisHands.run(task, title, {say, tell})   resolves to {text, stopped, aside}. say: a few words about a step. tell: what is about to be sent, and to whom
   JarvisHands.stop() */
(function () {
  "use strict";
  if (window.JarvisHands) return;
  var root = window.JARVIS_ROOT || "", stopNow = null;
  var rest = function (ms) { return new Promise(function (r) { setTimeout(r, ms); }); };

  async function post(path, body) {
    for (var i = 0; ; i++) {                                              // the phone's connection can drop for a moment; asking twice gives the same step
      try {
        var r = await fetch(root + path, { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
        if (r.status < 500) return { ok: r.ok, data: await r.json().catch(function () { return {}; }) };
      } catch (e) { /* offline */ }
      if (i >= 4) throw new Error("offline");
      await rest(600 * (i + 1));
    }
  }

  var page = Array.from(crypto.getRandomValues(new Uint8Array(12)), function (b) { return b.toString(16).padStart(2, "0"); }).join(""), sent = "", going = null;
  function apps() { var h = window.jdHands; return h && h.key && Array.isArray(h.apps) ? { apps: h.apps, all: h.all === true } : {}; }
  function sync(again) {                                                  // kept in the server's memory only
    var now = apps(), text = JSON.stringify(now);
    if (!window.jdHands || !window.jdHands.key || (text === sent && !again) || (text === "{}" && (!sent || again))) return going || Promise.resolve();
    sent = text;
    return going = fetch(root + "/api/phone/apps", { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify(Object.assign({ page: page }, now)) })
      .then(function (r) { if (!r.ok) sent = ""; }, function () { sent = ""; }).then(function () { going = null; });
  }

  window.JarvisHands = {
    page: page, apps: apps, sync: sync,
    state: function () { var p = window.JarvisPhone; return !p || !p.app() ? "" : p.can() ? "on" : "off"; },
    stop: function () { if (stopNow) stopNow(); return window.JarvisPhone.busy() ? window.JarvisPhone.stop() : Promise.resolve(); },
    run: async function (task, title, on) {
      var seq = 0, last = null, halt = new Promise(function (r) { stopNow = function () { r({ done: true, stopped: true }); }; });
      async function next(result) {
        var r = Object.assign({}, result); delete r.image;
        var got = await Promise.race([post("/api/phone/next", { task: task, seq: seq, result: r, page: page }), halt]);
        if (got.stopped) return got;
        if (!got.ok) return last = { done: true, failed: true, text: got.data.error || "That task has ended." };
        seq++;
        if (got.data.apps) sync(true);                                    // the server was restarted and lost the list
        var step = got.data.step, tell = step.tell;
        delete step.tell;
        if (tell && on.tell) on.tell(tell);
        if (step.done) last = step;
        return step;
      }
      var gone = halt.then(function () { return rest(3000); }).then(function () { return { ok: false, stopped: true, text: "Stopped." }; });     // the app may not answer after a Stop
      var out = await Promise.race([window.JarvisPhone.run(title, next, on.say), gone]);
      stopNow = null;
      if (last && !out.stopped) return { text: last.text, aside: !!last.aside, stopped: false };
      try {
        var end = await post("/api/phone/end", { task: task, result: { stopped: !!out.stopped, text: out.text } });
        return { text: end.data.text || (last && last.text) || out.text, stopped: !!out.stopped, aside: false };
      } catch (e) { return { text: out.text, stopped: !!out.stopped, aside: false }; }
    }
  };
})();
