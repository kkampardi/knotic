// Knotic — Author: PyCat
// Website: talks only to our own /api — the future Android app will use the same API.
const $ = (id) => document.getElementById(id);

const STYLE_LABELS = { freeride: "Freeride", slalom: "Slalom (fin)", race: "Race / Foil",
                       freestyle: "Freestyle", wave: "Wave" };
const STYLES = Object.keys(STYLE_LABELS);
const styleLabel = () => STYLE_LABELS[state.style];

const state = {
  spots: [],
  spotId: load("spotId"),
  weight: Number(load("weight")) || 75,
  style: STYLES.includes(load("style")) ? load("style") : "freeride",
  days: Number(load("days")) || 3,
  allHours: load("allHours") === "1",
  showGear: load("showGear") !== "0",   // on by default
  units: ["kn", "kmh", "bft"].includes(load("units")) ? load("units") : "kn",
  model: load("model") || "",          // "" = average of all models
  data: null,
  selectedDate: null,
};

function load(key) { try { return localStorage.getItem("ws." + key); } catch { return null; } }
function save(key, val) { try { localStorage.setItem("ws." + key, val); } catch { /* ignore */ } }

const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const DANGER = new Set(["offshore", "storm"]);
const NOTE_LEVELS = { info: "Good to know:", warning: "Heads up:", danger: "Caution:" };

// --- wind units: the API always sends knots; we convert for display ---
const KN_TO_KMH = 1.852;
const BEAUFORT_LIMITS_KN = [1, 4, 7, 11, 17, 22, 28, 34, 41, 48, 56, 64];
const UNIT_LABEL = { kn: "kn", kmh: "km/h", bft: "Bft" };

function beaufort(kn) {
  const i = BEAUFORT_LIMITS_KN.findIndex((limit) => kn < limit);
  return i === -1 ? 12 : i;
}

function speed(kn) {
  if (kn === null || kn === undefined) return "–";
  if (state.units === "kmh") return Math.round(kn * KN_TO_KMH);
  if (state.units === "bft") return beaufort(kn);
  return Math.round(kn);
}

function speedRange(minKn, maxKn) {
  const lo = speed(minKn), hi = speed(maxKn);
  return lo === hi ? `${lo}` : `${lo}–${hi}`;
}

const unit = () => UNIT_LABEL[state.units];
const UNIT_ORDER = ["kn", "kmh", "bft"];

// Clickable unit in the table header: kn → km/h → Bft → kn.
function unitButton() {
  return `<button type="button" class="unit-btn" data-action="cycle-unit"
    title="Change unit (kn / km/h / Bft)">${unit()} ⇄</button>`;
}

function setUnits(u) {
  state.units = u;
  save("units", u);
  $("units").value = u;
  if (state.data) render();
  renderLive();
}

const AGREEMENT = { high: ["●●●", "good"], medium: ["●●○", "fair"], low: ["●○○", "poor"] };

function agreementBadge(h) {
  const a = AGREEMENT[h.agreement];
  if (!a) return "–";
  return `<span class="agree agree-${h.agreement}"
    title="${h.model_count} models, spread ±${h.model_stdev_kn} kn">${a[0]}</span>`;
}

// Windguru-like colours for wind speed (knots).
function windColor(kn) {
  const stops = [[0, "#ffffff"], [5, "#d6f5ff"], [10, "#8be0ff"], [14, "#5fe08a"],
                 [18, "#ffe14d"], [22, "#ffa23a"], [28, "#ff5a4d"], [35, "#e03ad2"]];
  let c = stops[0][1];
  for (const [limit, color] of stops) if (kn >= limit) c = color;
  return c;
}

function stars(n) {
  return `<span class="stars" aria-label="${n} out of 5">${"★".repeat(n)}<span class="off">${"★".repeat(5 - n)}</span></span>`;
}

function fmtDate(iso) {
  const d = new Date(iso + "T12:00");
  return `${WEEKDAYS[d.getDay()]} ${d.getDate()} ${MONTHS[d.getMonth()]}`;
}

// Rounded number for display; "-0" (e.g. -0.4 rounded) is shown as "0".
const fmt = (v, digits = 0) => (v === null || v === undefined ? "–"
  : Number(v).toFixed(digits).replace(/^-(0(\.0+)?)$/, "$1"));

async function api(path) {
  const res = await fetch(path);
  if (!res.ok) {
    let msg = res.statusText;
    try { msg = (await res.json()).detail || msg; } catch { /* ignore */ }
    throw new Error(msg);
  }
  return res.json();
}

function renderSpots() {
  $("spotSelect").innerHTML = state.spots.map((s) =>
    `<option value="${s.id}" ${s.id === state.spotId ? "selected" : ""}>${s.name}</option>`).join("");
}

async function refresh() {
  $("status").className = "";
  $("status").textContent = "Loading forecast…";
  try {
    const q = `days=${state.days}&weight=${state.weight}&style=${state.style}`;
    state.data = await api(`api/forecast/${encodeURIComponent(state.spotId)}?${q}`);
    const dates = state.data.days.map((d) => d.date);
    if (!dates.includes(state.selectedDate)) state.selectedDate = dates[0] || null;
    $("status").textContent = `Updated: ${state.data.generated_at.replace("T", " ").slice(0, 16)}`;
    render();
  } catch (err) {
    $("status").className = "error";
    $("status").textContent = `Could not load the forecast: ${err.message}`;
  }
}

function render() {
  const { spot, days, sources } = state.data;

  // Spot note colour by level: info (green), warning (orange), danger (red).
  const level = NOTE_LEVELS[spot.note_level] ? spot.note_level : "info";
  $("spotInfo").innerHTML = spot.notes
    ? `<p class="note note-${level}" role="note"><strong>${NOTE_LEVELS[level]}</strong> ${spot.notes}</p>` : "";

  // Day picker: each option shows the date, rating and wind at a glance.
  $("daySelect").innerHTML = days.map((d) => {
    const label = `${fmtDate(d.date)}  ${"★".repeat(d.best_stars)}${"☆".repeat(5 - d.best_stars)}  ` +
      `${speedRange(d.wind_min_kn, d.wind_max_kn)} ${unit()} ${d.main_direction}`;
    return `<option value="${d.date}" ${d.date === state.selectedDate ? "selected" : ""}>${label}</option>`;
  }).join("");

  const day = days.find((d) => d.date === state.selectedDate);
  $("daySummary").innerHTML = !day ? "" : `
    <span>Gusts up to ${speed(day.gust_max_kn)} ${unit()}</span>
    <span>Waves ${fmt(day.wave_max_m, 1)} m</span>
    <span class="${day.best_window ? "best" : "muted"}">${day.best_window ? "Best " + day.best_window : "Not worth it"}</span>`;

  renderGear(day?.gear);

  // The server writes the joke; textContent keeps it safe as plain text.
  $("dayQuip").hidden = !day?.quip;
  $("dayQuipText").textContent = day?.quip || "";

  renderHours();

  const credits = [...new Set(sources.filter((s) => s.ok).map((s) => s.attribution))];
  // Open-Meteo refused us and the hourly GitHub copy was used instead: say how old it is.
  const relayed = sources.filter((s) => s.ok && s.relay_fetched_at).map((s) =>
    `${s.name} data from ${new Date(s.relay_fetched_at).toLocaleTimeString("en-GB",
      { hour: "2-digit", minute: "2-digit", timeZone: spot.timezone })} (hourly copy)`);
  const down = sources.filter((s) => !s.ok).map((s) =>
    `<span style="color:var(--danger)">${s.name} (unavailable)</span>`);
  $("sourcesInfo").innerHTML = "Sources: " + [...credits, ...relayed, ...down].join(" · ");
}

function rangeText([lo, hi], digits, suffix) {
  const a = fmt(lo, digits), b = fmt(hi, digits);
  return (a === b ? a : `${a}–${b}`) + suffix;
}

function renderGear(gear) {
  const box = $("dayGear");
  box.hidden = !gear || !state.showGear;
  if (box.hidden) return;
  const items = [];
  if (gear.sail_m2) items.push(`<div><span class="gear-label">Rig</span> <b>${rangeText(gear.sail_m2, 1, " m²")}</b></div>`);
  if (gear.board_l) items.push(`<div><span class="gear-label">Board</span> <b>${rangeText(gear.board_l, 0, " L")}</b> · ${gear.board_type}</div>`);
  if (gear.fin_cm) items.push(`<div><span class="gear-label">Fin</span> <b>${rangeText(gear.fin_cm, 0, " cm")}</b></div>`);
  box.innerHTML = `
    <div class="gear-title">Gear for ${state.weight} kg · ${styleLabel()}</div>
    ${items.join("")}
    ${gear.note ? `<div class="gear-note">${gear.note}</div>` : ""}`;
}

function renderHours() {
  const hours = state.data.hours.filter((h) =>
    h.time.startsWith(state.selectedDate) && (state.allHours || h.daylight));
  if (!hours.length) { $("hoursView").innerHTML = ""; return; }

  const row = (label, cell, cls = "") =>
    `<tr${cls ? ` class="${cls}"` : ""}><th scope="row">${label}</th>${hours.map((h) =>
      `<td class="${[h.daylight ? "" : "night", h.past ? "past" : ""].join(" ").trim()}">${cell(h)}</td>`).join("")}</tr>`;

  // Models can differ per hour (some don't forecast as far ahead), so collect all.
  const modelNames = [...new Set(hours.flatMap((h) => Object.keys(h.wind_by_model)))];

  // One click shows a single model instead of the average. If the chosen model
  // has no data for this day (e.g. a short-range model), fall back to the average.
  const sel = modelNames.includes(state.model) ? state.model : "";
  const view = (h) => (sel ? h.by_model?.[sel] : h) || null;
  const v = (cell) => (h) => { const x = view(h); return x ? cell(x) : "–"; };
  const chip = (id, label) =>
    `<button type="button" class="model-chip" data-model="${escapeHtml(id)}" aria-pressed="${id === sel}">${escapeHtml(label)}</button>`;
  const warnings = new Map();
  hours.forEach((h) => h.warnings.forEach((w) => {
    if (!warnings.has(w.code)) warnings.set(w.code, { ...w, hours: [] });
    warnings.get(w.code).hours.push(h.time.slice(11, 16));
  }));

  $("hoursView").innerHTML = `
    <h2>Hourly <span class="hourly-sub">${sel ? `${escapeHtml(sel)} only` : `average of ${modelNames.length} models`}</span></h2>
    <div class="model-chips" role="group" aria-label="Show forecast model">
      ${chip("", "All models (avg)")}${modelNames.map((n) => chip(n, n)).join("")}
    </div>
    ${sel ? `<p class="model-note">Showing <b>${escapeHtml(sel)}</b> alone. Day summary, best window and gear still use the average of all models.</p>` : ""}
    <div class="table-wrap"><table>
      <thead>${row("Time", (h) => h.time.slice(11, 16))}</thead>
      <tbody>
        ${row(`Wind ${unitButton()}`, v((x) => `<span class="w" style="background:${windColor(x.wind_kn)};color:#111;padding:2px 5px">${speed(x.wind_kn)}</span>`))}
        ${row(`Gusts ${unitButton()}`, v((x) => `<span class="w" style="background:${windColor(x.gust_kn ?? 0)};color:#111;padding:2px 5px">${speed(x.gust_kn)}</span>`))}
        ${state.units === "bft" ? "" : row("Beaufort", v((x) => x.beaufort))}
        ${row("Direction", v((x) => x.direction_deg === null ? "–" :
          `<span class="arrow" style="transform:rotate(${x.direction_deg}deg)" title="from ${x.direction_deg}°">↓</span> ${x.direction}`))}
        ${row("To shore", v((x) => x.shore === "offshore" ? `<b style="color:var(--danger)">offshore</b>` :
          (x.shore || "–").replace("_", "-")))}
        ${row("Agreement", (h) => agreementBadge(h))}
        ${modelNames.map((n) => row(
          `<button type="button" class="model model-pick" data-model="${escapeHtml(n === sel ? "" : n)}" title="${n === sel ? "Back to the average" : `Show ${escapeHtml(n)} only`}">· ${escapeHtml(n)}</button>`,
          (h) => speed(h.wind_by_model[n]), n === sel ? "model-row selected" : "model-row")).join("")}
        ${row("Waves (m)", (h) => fmt(h.wave_height_m, 1))}
        ${row("Period (s)", (h) => fmt(h.wave_period_s, 1))}
        ${row("Swell (m)", (h) => fmt(h.swell_height_m, 1))}
        ${row("Sea °C", (h) => fmt(h.sea_temperature_c))}
        ${row("Air °C", (h) => fmt(h.temperature_c))}
        ${row("Rain (mm)", (h) => fmt(h.precipitation_mm, 1))}
        ${!state.showGear ? "" : row(`Sail (${styleLabel()}, ${state.weight} kg)`, v((x) => x.sail_m2 ? fmt(x.sail_m2, 1) + " m²" : "–"))}
        ${row("Rating", v((x) => stars(x.stars)))}
      </tbody>
    </table></div>
    ${warnings.size ? `<ul class="warn-list">${[...warnings.values()].map((w) =>
      `<li class="${DANGER.has(w.code) ? "danger" : ""}">${w.text} (${w.hours[0]}–${w.hours[w.hours.length - 1]})</li>`).join("")}</ul>` : ""}`;
}

// --- events ---
$("spotSelect").addEventListener("change", (e) => {
  state.spotId = e.target.value; save("spotId", state.spotId);
  refresh();
});
$("daySelect").addEventListener("change", (e) => {
  state.selectedDate = e.target.value;
  render();
});
$("style").addEventListener("change", (e) => {
  state.style = e.target.value; save("style", state.style); refresh();
});
$("weight").addEventListener("change", (e) => {
  const w = Math.min(150, Math.max(30, Number(e.target.value) || 75));
  e.target.value = w; state.weight = w; save("weight", w); refresh();
});
$("days").addEventListener("change", (e) => {
  state.days = Number(e.target.value); save("days", state.days); refresh();
});
$("units").addEventListener("change", (e) => setUnits(e.target.value));
// Unit buttons (kn ⇄) in the hourly table and on the live cards: kn → km/h → Bft.
for (const id of ["hoursView", "liveCards"]) {
  $(id).addEventListener("click", (e) => {
    if (!e.target.closest("[data-action=cycle-unit]")) return;
    setUnits(UNIT_ORDER[(UNIT_ORDER.indexOf(state.units) + 1) % UNIT_ORDER.length]);
  });
}
// Model chips / model row names: show one model instead of the average.
$("hoursView").addEventListener("click", (e) => {
  const btn = e.target.closest("[data-model]");
  if (!btn) return;
  state.model = btn.dataset.model; save("model", state.model);
  renderHours();
});
$("showGear").addEventListener("change", (e) => {
  state.showGear = e.target.checked; save("showGear", state.showGear ? "1" : "0");
  $("styleField").hidden = !state.showGear;
  if (state.data) render();
});
$("allHours").addEventListener("change", (e) => {
  state.allHours = e.target.checked; save("allHours", state.allHours ? "1" : "0");
  if (state.data) renderHours();
});

// --- Live cards: Rio bridge (model estimate until meteo.gr is on) + Araxos airport ---
const LIVE_STATIONS = ["rio", "araxos"];
const LIVE_REFRESH_MS = 5 * 60 * 1000;
state.live = {};

async function loadLive() {
  await Promise.all(LIVE_STATIONS.map(async (id) => {
    try {
      state.live[id] = await api(`api/live/${id}`);
    } catch {
      state.live[id] = null;   // endpoint missing or server down: skip this card
    }
  }));
  renderLive();
}

function minutesAgo(iso) {
  const mins = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins} min ago`;
  return `${Math.round(mins / 60)} h ago`;
}

const escapeHtml = (text) => String(text ?? "").replace(/[&<>"']/g,
  (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

function liveCardHtml(data) {
  const st = data.station;
  const head = (badge) => `
    <div class="live-head">
      <span class="live-dot" aria-hidden="true"></span>
      <span class="live-title">Live @ ${escapeHtml(st.name)}</span>
      ${badge}
    </div>
    ${st.note ? `<div class="live-note">${escapeHtml(st.note)}</div>` : ""}`;

  if (!data.available) {
    return `<section class="live-card">${head("")}
      <p class="live-soon">${escapeHtml(data.message || "Live data coming soon.")}</p></section>`;
  }

  const o = data.observation;
  const model = o.kind === "model";
  const badge = data.demo ? `<span class="live-badge">Demo</span>`
    : model ? `<span class="live-badge" title="Computed by a weather model for this spot, not measured by a station">Estimate</span>`
    : `<span class="live-badge measured">Measured</span>`;
  const time = new Date(o.observed_at).toLocaleTimeString("en-GB",
    { hour: "2-digit", minute: "2-digit", timeZone: st.timezone });
  const dir = o.direction_deg != null
    ? `<span class="arrow" style="transform:rotate(${o.direction_deg}deg)" title="from ${o.direction_deg}°">↓</span> <b>${o.direction}</b>`
    : o.variable_direction ? `<b>variable</b>` : "";
  const extras = [
    o.gust_kn != null ? `<span>Gusts <b>${speed(o.gust_kn)} ${unit()}</b></span>` : "",
    o.max_gust_today_kn != null ? `<span>Max gust today <b>${speed(o.max_gust_today_kn)} ${unit()}</b>${o.max_gust_today_time ? ` (${escapeHtml(o.max_gust_today_time)})` : ""}</span>` : "",
    o.temperature_c != null ? `<span>Air <b>${fmt(o.temperature_c)}°C</b></span>` : "",
    o.dew_point_c != null ? `<span title="Dew point: the temperature at which the air would become saturated">Dew point <b>${fmt(o.dew_point_c)}°C</b></span>` : "",
  ].join("");
  const source = o.source_url
    ? `<a href="${escapeHtml(o.source_url)}" target="_blank" rel="noopener">${escapeHtml(o.source_name)}</a>`
    : escapeHtml(o.source_name);

  return `<section class="live-card ${model ? "is-model" : "is-live"}">${head(badge)}
    <div class="live-wind">
      <span class="w live-speed" style="background:${windColor(o.wind_kn ?? 0)}">${speed(o.wind_kn)}</span>
      ${unitButton()}${dir}
    </div>
    ${extras ? `<div class="live-extra">${extras}</div>` : ""}
    ${model ? `<div class="live-model">Model estimate — not a measurement</div>` : ""}
    <div class="live-foot">${o.stale ? `<b class="live-stale">Old reading</b> · ` : ""}${model ? "For" : "Measured"} ${time} (${minutesAgo(o.observed_at)}) · ${source}</div>
  </section>`;
}

function renderLive() {
  const box = $("liveCards");
  const cards = LIVE_STATIONS.map((id) => state.live[id]).filter(Boolean);
  box.hidden = !cards.length;
  box.innerHTML = cards.map(liveCardHtml).join("");
}

// © 2026 → "2026–<this year>" automatically from next year on.
const FIRST_YEAR = 2026;
const thisYear = new Date().getFullYear();
$("copyrightYears").textContent = thisYear > FIRST_YEAR ? `${FIRST_YEAR}–${thisYear}` : `${FIRST_YEAR}`;

(async function init() {
  $("weight").value = state.weight;
  $("style").value = state.style;
  $("days").value = String(state.days);
  $("allHours").checked = state.allHours;
  $("showGear").checked = state.showGear;
  $("styleField").hidden = !state.showGear;
  $("units").value = state.units;
  try {
    state.spots = await api("api/spots");
  } catch (err) {
    $("status").className = "error";
    $("status").textContent = `The server is not responding: ${err.message}`;
    return;
  }
  if (!state.spots.some((s) => s.id === state.spotId)) state.spotId = state.spots[0]?.id;
  renderSpots();
  refresh();
  loadLive();
  setInterval(loadLive, LIVE_REFRESH_MS);
})();
