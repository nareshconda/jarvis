/* A gauge that looks like Grafana's own, for numbers that have no Grafana panel.
   Used by Home Assistant (custom:grafana-gauge, copied to /config/www) and by Jarvis's /ha page. */
(() => {
if (customElements.get("grafana-gauge")) return;
const NS = "http://www.w3.org/2000/svg", COLOUR = { green: "#73BF69", yellow: "#EAB839", red: "#F2495C" };
const at = (r, f) => { const a = (220 * f - 110) * Math.PI / 180; return `${(60 + r * Math.sin(a)).toFixed(2)} ${(60 - r * Math.cos(a)).toFixed(2)}`; };      // 220 degrees, open at the bottom
const arc = (r, from, to, width, colour) => { const p = document.createElementNS(NS, "path"); p.setAttribute("d", `M${at(r, from)}A${r} ${r} 0 ${(to - from) * 220 > 180 ? 1 : 0} 1 ${at(r, to)}`); p.setAttribute("fill", "none"); p.setAttribute("stroke", colour); p.setAttribute("stroke-width", width); return p; };
customElements.define("grafana-gauge", class extends HTMLElement {
  setConfig(c) { if (!c.entity) throw new Error("Choose an entity"); this.c = c; this.was = null; }
  set hass(h) { const s = h.states[this.c.entity]; this.show(s?.state, s?.attributes.unit_of_measurement); }
  getCardSize() { return 3; }
  getGridOptions() { return { columns: 6, rows: 2 }; }
  show(state, unit = "") {
    const key = `${state}|${unit}`; if (key === this.was) return; this.was = key;
    const root = this.shadowRoot || this.attachShadow({ mode: "open" }), c = this.c, min = +c.min || 0, max = +c.max || 100, v = parseFloat(state), ok = Number.isFinite(v);
    const part = (x) => Math.max(0, Math.min(1, (x - min) / (max - min || 1))), steps = Object.entries(c.severity || { green: min }).filter(([k]) => COLOUR[k]).sort((a, b) => a[1] - b[1]);
    root.innerHTML = `<style>:host{display:block;height:100%}section{box-sizing:border-box;position:relative;height:100%;min-height:115px;overflow:hidden;border:1px solid var(--gauge-line,#ccccdc1f);border-radius:var(--gauge-radius,var(--ha-card-border-radius,12px));background:var(--gauge-back,#181b1f);color:#ccccdc;font-family:Inter,Roboto,Helvetica,Arial,sans-serif}
      p{margin:0;position:absolute;left:12px;right:8px;top:10px;font-size:14px;line-height:20px;font-weight:500;letter-spacing:.01em;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}svg{position:absolute;left:8px;right:8px;top:38px;bottom:6px;width:calc(100% - 16px);height:calc(100% - 44px)}text{fill:#ccccdc;text-anchor:middle;font-size:18px}tspan+tspan{font-size:12px}</style><section><p></p><svg viewBox="0 6 120 74" role="img"></svg></section>`;
    const title = c.name || "", svg = root.querySelector("svg"); root.querySelector("p").textContent = title;
    svg.setAttribute("aria-label", `${title}: ${ok ? v + unit : "no data"}`);
    svg.append(arc(42.5, 0, 1, 9, "#2b2a2d"));
    steps.forEach(([k, from], i) => { const a = part(from), b = i + 1 < steps.length ? part(steps[i + 1][1]) : 1; if (b > a) svg.append(arc(50.5, a, b, 4, COLOUR[k])); });
    const now = COLOUR[steps.filter(([, from]) => v >= from).pop()?.[0]] || COLOUR.green;
    if (ok && part(v) > .004) svg.append(arc(42.5, 0, part(v), 9, now));
    const t = document.createElementNS(NS, "text"); t.setAttribute("x", 60); t.setAttribute("y", 56);
    for (const x of ok ? [String(Math.round(v * 10) / 10), ` ${unit}`] : ["No data"]) { const s = document.createElementNS(NS, "tspan"); s.textContent = x; t.append(s); }
    svg.append(t);
  }
});
(window.customCards ||= []).push({ type: "grafana-gauge", name: "Grafana-style gauge" });
})();
