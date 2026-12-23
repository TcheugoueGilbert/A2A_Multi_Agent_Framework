"""Generate dashboard/index.html (self-contained, no external requests).

Usage: python examples/build_dashboard.py   (after run_all_tasks.py)
"""
import json
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
metrics = json.load(open(os.path.join(ROOT, "outputs", "metrics.json"), encoding="utf-8"))

TEMPLATE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>A2A Framework Dashboard</title>
<style>
:root{--bg:#F6F7F9;--card:#FFFFFF;--ink:#1F2933;--muted:#5F6B7A;--line:#E1E5EA;--ok:#2E7D6B;--warn:#D98E04;--bad:#C0392B;--blue:#2F5D8C;--grey:#8A94A0;
box-sizing:border-box;padding-top:env(safe-area-inset-top,0px);padding-bottom:env(safe-area-inset-bottom,0px);color-scheme:light}
@media (prefers-color-scheme: dark){:root:not([data-theme="light"]){--bg:#12161B;--card:#1B222A;--ink:#E8ECF0;--muted:#9AA6B2;--line:#2C3640;--ok:#4FB89F;--warn:#E8A93A;--bad:#E26A5C;--blue:#6FA3D8;--grey:#7C8794;color-scheme:dark}}
:root[data-theme="dark"]{--bg:#12161B;--card:#1B222A;--ink:#E8ECF0;--muted:#9AA6B2;--line:#2C3640;--ok:#4FB89F;--warn:#E8A93A;--bad:#E26A5C;--blue:#6FA3D8;--grey:#7C8794;color-scheme:dark}
html{scroll-padding-top:env(safe-area-inset-top,0px)}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font-family:Inter,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;line-height:1.45}
main{max-width:1080px;margin:0 auto;padding:20px 16px 40px}
h1{font-size:1.4rem;margin:0 0 4px}
.sub{color:var(--muted);margin:0 0 18px;font-size:.92rem}
.grid{display:grid;gap:12px}
.kpis{grid-template-columns:repeat(auto-fit,minmax(150px,1fr));margin-bottom:12px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px}
.kpi b{display:block;font-size:1.7rem;line-height:1.1}
.kpi span{color:var(--muted);font-size:.82rem}
h2{font-size:1rem;margin:0 0 10px}
.two{grid-template-columns:repeat(auto-fit,minmax(320px,1fr))}
.scroll{overflow-x:auto}
table{border-collapse:collapse;width:100%;font-size:.86rem;min-width:520px}
th,td{text-align:left;padding:7px 8px;border-bottom:1px solid var(--line);white-space:nowrap}
th{color:var(--muted);font-weight:600}
.pill{display:inline-block;padding:2px 8px;border-radius:999px;font-size:.76rem;color:#fff}
.bar-row{display:flex;align-items:center;gap:8px;margin:6px 0;font-size:.84rem}
.bar-row .lbl{width:130px;flex:none;color:var(--muted);overflow:hidden;text-overflow:ellipsis}
.bar-row .track{flex:1;background:var(--line);border-radius:6px;height:14px;overflow:hidden}
.bar-row .fill{height:100%;border-radius:6px}
.bar-row .val{width:34px;text-align:right}
select{background:var(--card);color:var(--ink);border:1px solid var(--line);border-radius:8px;padding:6px 8px;font:inherit}
.flow{display:flex;flex-wrap:wrap;align-items:center;gap:6px;margin-top:10px}
.node{background:var(--blue);color:#fff;padding:5px 10px;border-radius:8px;font-size:.82rem}
.node.bad{background:var(--bad)}
.arrow{color:var(--grey)}
.note{color:var(--muted);font-size:.8rem;margin-top:8px}
svg{max-width:100%;height:auto}
</style>
</head>
<body>
<main>
<h1>A2A Multi-Agent Framework: run dashboard</h1>
<p class="sub">E-commerce order processing pipeline · 7 workflow runs · data from outputs/metrics.json</p>
<section class="grid kpis" id="kpis"></section>
<section class="grid two">
  <div class="card"><h2>Scenario outcomes</h2><div class="scroll"><table id="tbl"></table></div></div>
  <div class="card"><h2>Hops per scenario</h2><div id="hops"></div></div>
</section>
<section class="grid two" style="margin-top:12px">
  <div class="card"><h2>Context accumulation (keys per hop)</h2><div id="ctx"></div></div>
  <div class="card"><h2>Load by routing strategy (30 messages, 3 agents)</h2><div id="dist"></div></div>
</section>
<section class="card" style="margin-top:12px">
  <h2>Trace explorer</h2>
  <label for="pick" class="note">Scenario </label><select id="pick"></select>
  <div class="flow" id="flow"></div>
  <p class="note" id="err"></p>
</section>
</main>
<script>
const M = __DATA__;
const COLORS = {shipped:"var(--ok)", held_for_review:"var(--warn)", rejected:"var(--bad)", payment_declined:"var(--bad)", failed:"var(--bad)"};
const S = M.scenarios.filter(s => s.scenario !== "happy_path_max3");
const el = id => document.getElementById(id);
const label = s => s.status === "completed" ? s.business_status : s.status;
const color = s => COLORS[label(s)] || "var(--grey)";

el("kpis").innerHTML = [
  [S.length, "scenarios"], [S.filter(s => s.status === "completed").length, "completed"],
  [S.filter(s => s.status === "failed").length, "failed safely"],
  [M.framework.agents, "agents"], [M.framework.strategies, "routing strategies"],
  [M.roundtrip_lossless ? "100%" : "no", "lossless JSON round-trip"]
].map(([v, l]) => `<div class="card kpi"><b>${v}</b><span>${l}</span></div>`).join("");

el("tbl").innerHTML = "<tr><th>Scenario</th><th>Run</th><th>Hops</th><th>Final status</th><th>Context keys</th></tr>" +
  S.map(s => `<tr><td>${s.scenario}</td><td>${s.status}</td><td>${s.hops}</td><td><span class="pill" style="background:${color(s)}">${label(s)}</span></td><td>${s.context_keys}</td></tr>`).join("");

const maxHops = Math.max(...S.map(s => s.hops));
el("hops").innerHTML = S.map(s => `<div class="bar-row"><span class="lbl">${s.scenario}</span><span class="track"><span class="fill" style="display:block;width:${s.hops / maxHops * 100}%;background:${color(s)}"></span></span><span class="val">${s.hops}</span></div>`).join("");

(function ctxChart() {
  const W = 440, H = 220, P = 34, maxY = Math.max(...S.flatMap(s => s.context_growth)), maxX = Math.max(...S.map(s => s.context_growth.length));
  const x = i => P + i / (maxX - 1) * (W - P - 10), y = v => H - P - v / maxY * (H - P - 12);
  let g = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Context keys per hop">`;
  for (let t = 0; t <= maxY; t += 5) g += `<line x1="${P}" x2="${W - 10}" y1="${y(t)}" y2="${y(t)}" stroke="var(--line)"/><text x="${P - 6}" y="${y(t) + 4}" text-anchor="end" font-size="10" fill="var(--muted)">${t}</text>`;
  for (let i = 0; i < maxX; i++) g += `<text x="${x(i)}" y="${H - 14}" text-anchor="middle" font-size="10" fill="var(--muted)">${i + 1}</text>`;
  S.forEach(s => { const pts = s.context_growth.map((v, i) => `${x(i)},${y(v)}`).join(" ");
    g += `<polyline points="${pts}" fill="none" stroke="${color(s)}" stroke-width="2"/>` + s.context_growth.map((v, i) => `<circle cx="${x(i)}" cy="${y(v)}" r="3" fill="${color(s)}"/>`).join(""); });
  el("ctx").innerHTML = g + `<text x="${W / 2}" y="${H - 1}" text-anchor="middle" font-size="10" fill="var(--muted)">hop</text></svg>`;
})();

(function distChart() {
  const strategies = Object.keys(M.distribution), agents = ["pay_a", "pay_b", "pay_c"], cols = ["var(--blue)", "var(--ok)", "var(--warn)"];
  el("dist").innerHTML = strategies.map(st => `<div style="margin:8px 0"><div class="note" style="margin:0 0 3px">${st}</div>` +
    agents.map((a, i) => { const v = M.distribution[st][a] || 0; return `<div class="bar-row" style="margin:2px 0"><span class="lbl" style="width:56px">${a}</span><span class="track"><span class="fill" style="display:block;width:${v / 30 * 100}%;background:${cols[i]}"></span></span><span class="val">${v}</span></div>`; }).join("") + "</div>").join("");
})();

const pick = el("pick");
pick.innerHTML = S.map(s => `<option>${s.scenario}</option>`).join("");
function showFlow() {
  const s = S.find(z => z.scenario === pick.value);
  el("flow").innerHTML = "<span class=\"node\" style=\"background:var(--grey)\">customer</span>" +
    s.path.map((p, i) => `<span class="arrow">→</span><span class="node ${s.status === "failed" && i === s.path.length - 1 ? "bad" : ""}">${p}</span>`).join("");
  el("err").textContent = s.error ? "Stopped: " + s.error : "Terminal agent returned None: workflow completed.";
}
pick.addEventListener("change", showFlow);
showFlow();
</script>
</body>
</html>
"""

html = TEMPLATE.replace("__DATA__", json.dumps(metrics))
out = os.path.join(ROOT, "dashboard", "index.html")
with open(out, "w", encoding="utf-8") as fh:
    fh.write(html)
print("written", out, len(html), "bytes")
