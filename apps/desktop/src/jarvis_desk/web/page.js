/* Runs in Jarvis's own voice page. MINI is filled in by the app. */
(function (mini, css) {
  var h = document.documentElement, s = document.getElementById("jd-desk-css");
  if (!s) { s = document.createElement("style"); s.id = "jd-desk-css"; s.textContent = css; document.head.append(s); }
  h.classList.toggle("jd-mini", mini);
  window.jdDesk = { v: 1, mini: mini };
  window.dispatchEvent(new Event("jddesk"));
  var f = document.getElementById("feed");
  if (f && !window.__jdFit) {
    var was = "";
    window.__jdFit = function () {
      var small = h.classList.contains("jd-mini"), work = small && h.classList.contains("jd-work") && document.querySelector(".jd-work-card"), l = f.lastElementChild;
      var c = l && (l.matches(".jd-cards") ? l : l.querySelector(".jd-cards"));
      var say = work ? "jd:work " + Math.min(400, Math.ceil(work.getBoundingClientRect().height) + 16)
        : "jd:size " + (small && c ? Math.max(0, Math.min(240, Math.ceil(l.getBoundingClientRect().height) - 84)) : 0);
      if (say !== was) { was = say; console.log(say); }
    };
    new MutationObserver(window.__jdFit).observe(f, { childList: true, subtree: true, characterData: true });
    new MutationObserver(window.__jdFit).observe(h, { attributes: true, attributeFilter: ["class"] });
    window.addEventListener("resize", window.__jdFit);
  }
  if (window.__jdFit) window.__jdFit();
})
