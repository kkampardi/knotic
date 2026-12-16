// Knotic — forecast accuracy page. Author: PyCat
// Measured wind vs the forecast each model made the day before (data: /api/stats).
const $ = (id) => document.getElementById(id);

function load(key) { try { return localStorage.getItem("ws." + key); } catch { return null; } }
function save(key, val) { try { localStorage.setItem("ws." + key, val); } catch { /* ignore */ } }

const AVERAGE = "Knotic average";
const KN_TO_KMH = 1.852;
const state = {
  stations: [],
  stationId: load("statsStation") || "araxos",
  days: load("statsDays") === "7" ? 7 : 30,
  model: load("statsModel") || "",
  // The chart has no Beaufort scale (it is a step scale), so Bft shows knots.
  units: load("units") === "kmh" ? "kmh" : "kn",
  data: null,
};

const unit = () => (state.units === "kmh" ? "km/h" : "kn");
const conv = (kn) => (kn == null ? null : state.units === "kmh" ? kn * KN_TO_KMH : kn);
const num = (kn, digits = 0) => (kn == null ? "–" : conv(kn).toFixed(digits));
const escapeHtml = (text) => String(text ?? "").replace(/[&<>"']/g,
  (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

async function api(path) {
  const res = await fetch(path);
  if (!res.ok) {
    let msg = res.statusText;
    try { msg = (await res.json()).detail || msg; } catch { /* ignore */ }
    throw new Error(msg);
  }
  return res.json();
}

// --- controls ---------------------------------------------------------------------

function renderStationChips() {
  $("stationChips").innerHTML = state.stations.map((s) =>
    `<button type="button" class="model-chip" data-station="${escapeHtml(s.id)}"
      aria-pressed="${s.id === state.stationId}">${escapeHtml(s.name)}${s.available ? "" : " (soon)"}</button>`).join("");
}

function renderRangeChips() {
  for (const b of $("rangeChips").querySelectorAll("[data-days]")) {
    b.setAttribute("aria-pressed", String(Number(b.dataset.days) === state.days));
  }
}

async function loadStation() {
  renderStationChips();
  $("status").className = "";
  $("status").textContent = "Loading…";
  $("leaderboard").hidden = $("chartCard").hidden = true;
  try {
    state.data = await api(`api/stats/${encodeURIComponent(state.stationId)}`);
  } catch (err) {
    $("status").className = "error";
    $("status").textContent = `Could not load the statistics: ${err.message}`;
    return;
  }
  render();
}

// --- leaderboard --------------------------------------------------------------------

function biasText(bias) {
  if (bias == null) return "–";
  if (Math.abs(bias) < 0.5) return "spot on";
  return bias > 0 ? `${num(bias, 1)} ${unit()} too windy` : `${num(-bias, 1)} ${unit()} too light`;
}

function render() {
  const d = state.data;
  if (!d.available) {
    $("status").className = "";
    $("status").innerHTML = `<b>${escapeHtml(d.station.name)}:</b> ${escapeHtml(d.message)}`;
    $("statsSources").textContent = "";
    return;
  }
  const rows = d.stats[String(state.days)].filter((s) => s.n > 0);
  const models = rows.map((s) => s.name).filter((n) => n !== AVERAGE);
  if (!models.includes(state.model)) state.model = models[0] || "";   // default: the best one

  const generated = new Date(d.generated_at).toLocaleString("en-GB",
    { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "Europe/Athens" });
  $("status").textContent = `${d.station.name} · ${d.lead.toLowerCase()} · updated ${generated}`;

  const n = rows[0]?.n ?? 0;
  const windyN = rows[0]?.n_windy ?? 0;
  $("leaderboard").hidden = false;
  $("leaderboard").innerHTML = `
    <h2>Who was right? <span class="hourly-sub">last ${state.days} days · ${n} measured hours (${windyN} with ${num(d.windy_kn)}+ ${unit()})</span></h2>
    <div class="table-wrap"><table class="leader-table">
      <thead><tr>
        <th scope="col">#</th><th scope="col" class="left">Model</th>
        <th scope="col" title="Average size of the error, whatever its sign">Typical error</th>
        <th scope="col" title="Positive: forecast more wind than measured">Tends to be</th>
        <th scope="col" title="Hours where the forecast was within 3 knots of the measurement">Within ±${num(3)} ${unit()}</th>
        <th scope="col" title="Typical error in the hours with at least ${num(d.windy_kn)} ${unit()} measured">Error when windy</th>
        <th scope="col" title="Typical error of the wind direction when there was at least 5 kn">Direction error</th>
      </tr></thead>
      <tbody>${rows.map((s, i) => `
        <tr class="${s.name === AVERAGE ? "avg-row" : "model-row"}${s.name === state.model ? " selected" : ""}">
          <td>${i + 1}</td>
          <th scope="row" class="left">${s.name === AVERAGE ? `<b>${AVERAGE}</b>` :
            `<button type="button" class="model-pick" data-model="${escapeHtml(s.name)}" title="Show on the chart">${escapeHtml(s.name)}</button>`}</th>
          <td><b>±${num(s.mae_kn, 1)}</b> ${unit()}</td>
          <td>${biasText(s.bias_kn)}</td>
          <td>${s.within3_pct}%</td>
          <td>${s.mae_windy_kn == null ? "–" : `±${num(s.mae_windy_kn, 1)} ${unit()}`}</td>
          <td>${s.dir_err_deg == null ? "–" : `${s.dir_err_deg}°`}</td>
        </tr>`).join("")}
      </tbody>
    </table></div>
    <p class="muted">Ranked by typical error. ${AVERAGE} is what the forecast page shows (the mean of the models;
      MET Norway has no archive, so it is not part of this comparison).</p>`;

  renderChart();
  $("statsSources").innerHTML = `Measured: ${escapeHtml(d.station.measured_by)} ·
    Forecasts: <a href="https://open-meteo.com/" target="_blank" rel="noopener">Open-Meteo</a> Previous Runs API (CC BY 4.0)`;
}

// --- chart: measured vs Knotic average vs one model ----------------------------------

const SERIES = [
  { key: "measured", label: "Measured", cls: "s-measured" },
  { key: "average", label: AVERAGE, cls: "s-average" },
  { key: "model", label: "", cls: "s-model" },
];

function chartData() {
  const s = state.data.series;
  const count = state.days * 24 + 1;
  const from = Math.max(0, s.time.length - count);
  return {
    time: s.time.slice(from),
    measured: s.measured.slice(from),
    average: (s.models[AVERAGE] || []).slice(from),
    model: (s.models[state.model] || []).slice(from),
  };
}

const fmtTime = (iso, opts) => new Date(iso + "Z").toLocaleString("en-GB", { timeZone: "Europe/Athens", ...opts });

function niceMax(v) {
  const step = state.units === "kmh" ? 10 : 5;
  const max = Math.max(step * 2, Math.ceil(v / step) * step);
  return max / step > 6 ? Math.ceil(max / (2 * step)) * 2 * step : max;
}

function renderChart() {
  const card = $("chartCard");
  card.hidden = false;
  const models = state.data.stats[String(state.days)].map((r) => r.name).filter((n) => n !== AVERAGE);
  SERIES[2].label = state.model;
  card.innerHTML = `
    <h2>Measured vs forecast <span class="hourly-sub">wind in ${unit()}, hourly</span></h2>
    <div class="model-chips" role="group" aria-label="Model on the chart">
      ${models.map((m) => `<button type="button" class="model-chip" data-model="${escapeHtml(m)}" aria-pressed="${m === state.model}">${escapeHtml(m)}</button>`).join("")}
    </div>
    <ul class="viz-legend">${SERIES.map((s) =>
      `<li><svg width="22" height="8" aria-hidden="true"><line x1="1" y1="4" x2="21" y2="4" class="${s.cls}"/></svg>${escapeHtml(s.label)}</li>`).join("")}
    </ul>
    <div class="viz" id="viz"><svg id="vizSvg" role="img"
      aria-label="Line chart: measured wind compared with the ${escapeHtml(AVERAGE)} and ${escapeHtml(state.model)} forecasts"></svg>
      <div class="viz-tip" id="vizTip" hidden></div></div>
    <details class="viz-table"><summary>Show the hourly data as a table</summary><div id="vizTable" class="table-wrap"></div></details>`;
  drawChart();
}

function drawChart() {
  const svg = $("vizSvg");
  if (!svg) return;
  const d = chartData();
  const W = svg.parentElement.clientWidth || 600;
  const H = W < 560 ? 220 : 280;
  const m = { top: 10, right: 12, bottom: 26, left: 34 };
  const iw = W - m.left - m.right, ih = H - m.top - m.bottom;
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  svg.setAttribute("width", W);
  svg.setAttribute("height", H);

  const all = [...d.measured, ...d.average, ...d.model].filter((v) => v != null).map(conv);
  const yMax = niceMax(Math.max(...all, 1));
  const n = d.time.length;
  const x = (i) => m.left + (n <= 1 ? 0 : (i / (n - 1)) * iw);
  const y = (v) => m.top + ih - (conv(v) / yMax) * ih;

  // Grid + y axis
  // Round ticks: every 5 kn / 10 km/h (or double that for strong winds).
  let step = state.units === "kmh" ? 10 : 5;
  if (yMax / step > 6) step *= 2;
  let g = "";
  for (let val = 0; val <= yMax; val += step) {
    const yy = m.top + ih - (val / yMax) * ih;
    g += `<line class="viz-grid" x1="${m.left}" x2="${W - m.right}" y1="${yy}" y2="${yy}"/>
      <text class="viz-axis" x="${m.left - 6}" y="${yy + 4}" text-anchor="end">${Math.round(val)}</text>`;
  }
  // X ticks at local midnight, thinned so labels never collide.
  const midnights = d.time.map((t, i) => [t, i]).filter(([t]) => fmtTime(t, { hour: "2-digit", hourCycle: "h23" }) === "00");
  const every = Math.max(1, Math.ceil(midnights.length / Math.max(2, Math.floor(iw / 70))));
  midnights.forEach(([t, i], k) => {
    if (k % every) return;
    g += `<line class="viz-tick" x1="${x(i)}" x2="${x(i)}" y1="${m.top + ih}" y2="${m.top + ih + 4}"/>
      <text class="viz-axis" x="${x(i)}" y="${H - 6}" text-anchor="middle">${fmtTime(t, { weekday: "short", day: "numeric" })}</text>`;
  });

  const path = (vals) => {
    let p = "", pen = false;
    vals.forEach((v, i) => {
      if (v == null) { pen = false; return; }
      p += `${pen ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`;
      pen = true;
    });
    return p;
  };
  // Draw order: forecasts first, the measurement on top.
  g += `<path class="viz-line s-model" d="${path(d.model)}"/>
    <path class="viz-line s-average" d="${path(d.average)}"/>
    <path class="viz-line s-measured" d="${path(d.measured)}"/>
    <line class="viz-cross" id="vizCross" y1="${m.top}" y2="${m.top + ih}" hidden/>
    ${SERIES.map((s) => `<circle class="viz-dot ${s.cls}" id="dot-${s.key}" r="4" hidden/>`).join("")}
    <rect class="viz-hit" x="${m.left}" y="${m.top}" width="${iw}" height="${ih}"/>`;
  svg.innerHTML = g;

  // Crosshair + tooltip (built with textContent).
  const tip = $("vizTip");
  const hit = svg.querySelector(".viz-hit");
  const show = (clientX) => {
    const r = svg.getBoundingClientRect();
    const px = (clientX - r.left) * (W / r.width);
    const i = Math.max(0, Math.min(n - 1, Math.round(((px - m.left) / iw) * (n - 1))));
    const cross = $("vizCross");
    cross.setAttribute("x1", x(i)); cross.setAttribute("x2", x(i)); cross.hidden = false;
    tip.replaceChildren();
    const head = document.createElement("div");
    head.className = "viz-tip-time";
    head.textContent = fmtTime(d.time[i], { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
    tip.append(head);
    for (const s of SERIES) {
      const v = d[s.key][i];
      const dot = $(`dot-${s.key}`);
      dot.hidden = v == null;
      if (v != null) { dot.setAttribute("cx", x(i)); dot.setAttribute("cy", y(v)); }
      const row = document.createElement("div");
      row.className = "viz-tip-row";
      const key = document.createElementNS("http://www.w3.org/2000/svg", "svg");
      key.setAttribute("width", "16"); key.setAttribute("height", "6");
      key.innerHTML = `<line x1="1" y1="3" x2="15" y2="3" class="${s.cls}"/>`;
      const val = document.createElement("strong");
      val.textContent = v == null ? "–" : `${num(v, 1)} ${unit()}`;
      const label = document.createElement("span");
      label.textContent = s.label;
      row.append(key, val, label);
      tip.append(row);
    }
    tip.hidden = false;
    const left = (x(i) / W) * r.width;
    tip.style.left = `${Math.min(Math.max(0, left + 12), r.width - tip.offsetWidth)}px`;
    if (left + 12 + tip.offsetWidth > r.width) tip.style.left = `${Math.max(0, left - 12 - tip.offsetWidth)}px`;
  };
  const hide = () => {
    tip.hidden = true;
    $("vizCross").hidden = true;
    svg.querySelectorAll(".viz-dot").forEach((c) => { c.hidden = true; });
  };
  hit.addEventListener("pointermove", (e) => show(e.clientX));
  hit.addEventListener("pointerdown", (e) => show(e.clientX));
  hit.addEventListener("pointerleave", hide);

  // Table view: same numbers, newest first.
  const rows = d.time.map((t, i) => [t, i]).reverse().map(([t, i]) =>
    `<tr><td>${fmtTime(t, { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}</td>
      <td>${num(d.measured[i], 1)}</td><td>${num(d.average[i], 1)}</td><td>${num(d.model[i], 1)}</td></tr>`).join("");
  $("vizTable").innerHTML = `<table><thead><tr><th scope="col">Time</th><th scope="col">Measured</th>
    <th scope="col">${escapeHtml(AVERAGE)}</th><th scope="col">${escapeHtml(state.model)}</th></tr></thead><tbody>${rows}</tbody></table>`;
}

// --- events -------------------------------------------------------------------------

$("stationChips").addEventListener("click", (e) => {
  const b = e.target.closest("[data-station]");
  if (!b) return;
  state.stationId = b.dataset.station; save("statsStation", state.stationId);
  loadStation();
});
$("rangeChips").addEventListener("click", (e) => {
  const b = e.target.closest("[data-days]");
  if (!b) return;
  state.days = Number(b.dataset.days); save("statsDays", String(state.days));
  renderRangeChips();
  if (state.data?.available) render();
});
for (const id of ["leaderboard", "chartCard"]) {
  $(id).addEventListener("click", (e) => {
    const b = e.target.closest("[data-model]");
    if (!b) return;
    state.model = b.dataset.model; save("statsModel", state.model);
    render();
  });
}
let resizeTimer;
window.addEventListener("resize", () => { clearTimeout(resizeTimer); resizeTimer = setTimeout(drawChart, 150); });

const FIRST_YEAR = 2026;
const thisYear = new Date().getFullYear();
$("copyrightYears").textContent = thisYear > FIRST_YEAR ? `${FIRST_YEAR}–${thisYear}` : `${FIRST_YEAR}`;

(async function init() {
  renderRangeChips();
  try {
    state.stations = await api("api/stats");
  } catch (err) {
    $("status").className = "error";
    $("status").textContent = `The server is not responding: ${err.message}`;
    return;
  }
  if (!state.stations.some((s) => s.id === state.stationId)) state.stationId = state.stations[0]?.id;
  loadStation();
})();
