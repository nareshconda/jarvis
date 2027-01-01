/* Talks to the Jarvis phone app (3.0 or later), which opens, types and taps in other apps. Does nothing in a normal browser.
   JarvisPhone.can()                      is this the app, and is phone control turned on?
   JarvisPhone.run(task, next, onSay)     next(result) must return a promise of {act, ...} or {done:true, text, show} */
(function () {
  "use strict";
  if (window.JarvisPhone) return;
  var log = console.log.bind(console), count = 0, waiting = {}, running = false, halted = null;

  window.jdDid = function (r) {
    if (r && r.id === 0) { halted = r; Object.keys(waiting).forEach(function (k) { waiting[k](r); }); return; }        // Stop was pressed, or it took too long
    var w = r && waiting[r.id];
    if (w) w(r);
  };

  function ask(o, ms) {
    return new Promise(function (yes) {
      var id = ++count, h = window.jdHands;
      if (!h || !h.key) { yes({ ok: false, error: "This only works in the Jarvis phone app." }); return; }
      var t = setTimeout(function () { finish({ ok: false, error: "The phone didn't answer." }); }, ms || 90000);       // the app itself waits up to a minute for my Yes
      function finish(r) { clearTimeout(t); delete waiting[id]; yes(r); }
      waiting[id] = finish;
      log("jd:do " + JSON.stringify(Object.assign({}, o, { key: h.key, id: id })));
    });
  }

  window.JarvisPhone = {
    app: function () { return !!(window.jdHands && window.jdHands.key); },
    can: function () { return !!(window.jdHands && window.jdHands.key && window.jdHands.on); },
    busy: function () { return running; },
    contacts: function (name) { return ask({ act: "contacts", name: name }, 10000); },
    stop: function () { halted = { ok: false, stopped: true, error: "Stopped." }; return ask({ act: "done", say: "Stopped" }, 5000); },
    run: async function (task, next, onSay) {
      if (running) return { ok: false, text: "I'm already doing something on your phone." };
      running = true; halted = null;
      try {
        var r = await ask({ act: "start", task: task });
        if (!r.ok) return { ok: false, text: r.error };
        for (var i = 0; i < 70; i++) {
          var step = await next(r);
          if (halted) return { ok: false, stopped: true, text: halted.error };
          if (!step || step.done) { await ask({ act: "done", say: step && step.text || "", show: !!(step && step.show) }, 5000); return { ok: !(step && step.failed), text: step && step.text || "Done." }; }
          if (step.say && onSay) onSay(step.say);
          var send = Object.assign({}, step); delete send.key; delete send.id;
          r = await ask(send);
          if (halted || r.stopped) return { ok: false, stopped: true, text: (halted || r).error };
        }
        await ask({ act: "done", say: "" }, 5000);
        return { ok: false, text: "That took too many steps, so I stopped." };
      } catch (e) { ask({ act: "done", say: "" }, 5000); return { ok: false, text: "Something went wrong, so I stopped." }; }
      finally { running = false; }
    }
  };
})();
