import { DIRS, SIDES, sideStrategy, returnerEffect } from "./model.js";

const $ = (s) => document.querySelector(s);
const pct = (x, digits = 1) => `${(x * 100).toFixed(digits)}%`;
const pts = (x) => `${x >= 0 ? "+" : "−"}${Math.abs(x * 100).toFixed(1)} pts`;
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const DIR_LABEL = { wide: "Wide", body: "Body", T: "T" };
const SIDE_LABEL = { deuce: "Deuce side", ad: "Ad side" };
const STYLE_LABEL = { first: "Full pace", second: "Safe" };
const TOSS_UP = 0.005; // differences under half a point are noise

const DEFAULTS = {
  m: ["Carlos Alcaraz", "Jannik Sinner"],
  w: ["Aryna Sabalenka", "Iga Swiatek"],
};

const state = { tour: "m", server: null, returner: null, surface: "Hard", pressure: "normal", sn: 1 };
const cache = {};
let model = null;
let byName = new Map();

// ── Loading ─────────────────────────────────────────────────────────
async function loadTour(tour) {
  if (!cache[tour]) {
    const res = await fetch(`data/model-${tour}.json`);
    if (!res.ok) throw new Error(`Could not load data/model-${tour}.json (${res.status})`);
    cache[tour] = await res.json();
  }
  model = cache[tour];
  byName = new Map(model.players.map((p) => [p.name, p]));

  const opts = (filter) =>
    model.players.filter(filter).map((p) => `<option value="${esc(p.name)}"></option>`).join("");
  $("#serverList").innerHTML = opts((p) => p.server_model);
  $("#returnerList").innerHTML = opts((p) => p.returner_model);

  const pick = (name, filter, skip) =>
    byName.get(name) && filter(byName.get(name)) ? name : model.players.find((p) => filter(p) && p.name !== skip)?.name;
  const [ds, dr] = DEFAULTS[tour];
  state.server = pick(ds, (p) => p.server_model);
  state.returner = pick(dr, (p) => p.returner_model, state.server);
  $("#server").value = state.server;
  $("#returner").value = state.returner;
  $("#nServes").textContent = `${(model.n_serves / 1e6).toFixed(1)} million`;
  renderEval();
}

// ── Controls ────────────────────────────────────────────────────────
function bindSeg(id, key, cast = (v) => v) {
  const el = $(id);
  const sync = () =>
    el.querySelectorAll("button").forEach((b) => b.setAttribute("aria-checked", String(cast(b.dataset.v) === state[key])));
  el.addEventListener("click", async (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    state[key] = cast(b.dataset.v);
    sync();
    if (key === "tour") await loadTour(state.tour);
    render();
  });
  sync();
}

function bindPlayer(id, key, filter) {
  const input = $(id);
  const commit = () => {
    const p = byName.get(input.value.trim());
    if (p && filter(p)) {
      state[key] = p.name;
      input.setCustomValidity("");
      render();
    } else {
      input.setCustomValidity("Pick a player from the list");
      input.reportValidity();
    }
  };
  input.addEventListener("change", commit);
  input.addEventListener("focus", () => input.select());
}

// ── Rendering ───────────────────────────────────────────────────────
function context(side) {
  const s = byName.get(state.server);
  const r = byName.get(state.returner);
  return {
    side,
    surf: state.surface,
    pressure: state.pressure,
    sh: s.hand,
    rh: r.hand,
    server: s.server_model ? s.name : null,
    returner: r.returner_model ? r.name : null,
  };
}

function habitShares(side, sn) {
  const h = model.habits[state.server]?.[side]?.[String(sn)];
  if (!h) return null;
  const total = h.reduce((a, b) => a + b, 0);
  return total ? { shares: Object.fromEntries(DIRS.map((d, i) => [d, h[i] / total])), total } : null;
}

/** Best option per direction for the selected serve number. */
function perDirection(strat) {
  const opts = state.sn === 1 ? strat.first : strat.second;
  return Object.fromEntries(
    DIRS.map((d) => {
      const mine = opts.filter((o) => o.d === d);
      return [d, mine.reduce((a, b) => (b.ev > a.ev ? b : a))];
    })
  );
}

function color(t) {
  // t in [0,1] → teal ramp. Uses CSS variables so it works in light and dark themes.
  return `color-mix(in oklab, var(--heat-hi) ${Math.round(t * 100)}%, var(--heat-lo))`;
}

function renderCourt(results) {
  const W = 640, H = 300, top = 40, boxH = 200, gap = 0;
  const boxW = (W - 40) / 2;
  const x0 = 20;
  const all = SIDES.flatMap((side) => DIRS.map((d) => results[side].dirs[d].ev));
  const lo = Math.min(...all), hi = Math.max(...all);
  const norm = (v) => (hi - lo < 1e-9 ? 0.5 : (v - lo) / (hi - lo));

  let svg = `<title id="courtTitle">Service boxes seen from behind the server, colored by point-win probability</title>`;
  svg += `<text x="${x0 + boxW / 2}" y="24" class="c-side">Deuce side</text>`;
  svg += `<text x="${x0 + boxW * 1.5}" y="24" class="c-side">Ad side</text>`;

  SIDES.forEach((side, si) => {
    const bx = x0 + si * (boxW + gap);
    // Deuce box (left): wide is the outer sideline. Ad box (right): T is next to the center line.
    const order = side === "deuce" ? ["wide", "body", "T"] : ["T", "body", "wide"];
    const zw = boxW / 3;
    const best = results[side].best;
    order.forEach((d, i) => {
      const r = results[side].dirs[d];
      const x = bx + i * zw;
      const isBest = d === best.d;
      svg += `<g class="zone${isBest ? " best" : ""}">
        <rect x="${x}" y="${top}" width="${zw}" height="${boxH}" fill="${color(norm(r.ev))}" />
        <text x="${x + zw / 2}" y="${top + boxH / 2 - 6}" class="z-val">${pct(r.ev)}</text>
        <text x="${x + zw / 2}" y="${top + boxH / 2 + 16}" class="z-dir">${DIR_LABEL[d]}</text>
        ${state.sn === 2 || r.style !== "first" ? `<text x="${x + zw / 2}" y="${top + boxH / 2 + 34}" class="z-style">${STYLE_LABEL[r.style]}</text>` : ""}
      </g>`;
    });
    const bi = order.indexOf(best.d);
    svg += `<rect x="${bx + bi * zw + 2}" y="${top + 2}" width="${zw - 4}" height="${boxH - 4}" class="best-ring" />`;
    svg += `<text x="${bx + bi * zw + zw / 2}" y="${top + 22}" class="best-tag">BEST</text>`;
  });
  // court lines
  svg += `<rect x="${x0}" y="${top}" width="${boxW * 2}" height="${boxH}" class="line" fill="none" />`;
  svg += `<line x1="${x0 + boxW}" y1="${top}" x2="${x0 + boxW}" y2="${top + boxH}" class="line" />`;
  svg += `<line x1="${x0 - 10}" y1="${top + boxH}" x2="${x0 + boxW * 2 + 10}" y2="${top + boxH}" class="net" />`;
  svg += `<text x="${W / 2}" y="${top + boxH + 28}" class="c-net">NET · server's view</text>`;
  $("#court").innerHTML = svg;
  $("#court").setAttribute("viewBox", `0 0 ${W} ${H}`);

  $("#legend").innerHTML = `<span>${pct(lo)}</span><span class="ramp"></span><span>${pct(hi)}</span><span class="muted">chance the server wins the point</span>`;
}

function renderSides(results) {
  $("#sides").innerHTML = SIDES.map((side) => {
    const R = results[side];
    const habit = habitShares(side, state.sn);
    const rows = DIRS.map((d) => {
      const r = R.dirs[d];
      return `<tr class="${d === R.best.d ? "is-best" : ""}">
        <th scope="row">${DIR_LABEL[d]}</th>
        <td>${STYLE_LABEL[r.style]}</td>
        <td>${pct(r.pIn, 0)}</td>
        <td>${pct(r.pWin, 0)}</td>
        <td class="strong">${pct(r.ev)}</td>
        <td>${habit ? pct(habit.shares[d], 0) : "—"}</td>
      </tr>`;
    }).join("");

    const s2 = R.strat.second;
    const agg = s2.filter((o) => o.style === "first").reduce((a, b) => (b.ev > a.ev ? b : a));
    const safe = s2.filter((o) => o.style === "second").reduce((a, b) => (b.ev > a.ev ? b : a));
    const diff = agg.ev - safe.ev;
    const verdict =
      Math.abs(diff) < TOSS_UP ? ["even", "Toss-up"] : diff > 0 ? ["go", "Go for it"] : ["safe", "Play it safe"];

    return `<article class="side-card">
      <h3>${SIDE_LABEL[side]}</h3>
      <table class="dir-table">
        <thead><tr><th></th><th>Style</th><th>In</th><th>Won if in</th><th>Point win</th><th title="How often ${esc(state.server)} actually serves here (recent matches)">Habit</th></tr></thead>
        <tbody>${rows}</tbody>
      </table>
      <div class="agg agg-${verdict[0]}">
        <span class="agg-label">2nd-serve aggression</span>
        <strong>${verdict[1]}</strong>
        <span class="muted">Full pace ${DIR_LABEL[agg.d]} ${pct(agg.ev)} (in ${pct(agg.pIn, 0)}) vs safe ${DIR_LABEL[safe.d]} ${pct(safe.ev)} (in ${pct(safe.pIn, 0)})</span>
      </div>
      ${habit ? `<p class="muted small">Habit = share of ${esc(state.server)}'s ${state.sn === 1 ? "first" : "second"} serves here, last ${model.config.habit_years} years of charted matches (${habit.total.toLocaleString()} serves).</p>` : ""}
    </article>`;
  }).join("");
}

function renderNotes(results) {
  const S = state.server, Rn = state.returner;
  const notes = [];
  const serveWord = state.sn === 1 ? "first serve" : "second serve";

  for (const side of SIDES) {
    const R = results[side];
    const sorted = DIRS.map((d) => R.dirs[d]).sort((a, b) => b.ev - a.ev);
    const margin = sorted[0].ev - sorted[1].ev;
    notes.push(
      margin < TOSS_UP
        ? `<strong>${SIDE_LABEL[side]}, ${serveWord}:</strong> ${DIR_LABEL[sorted[0].d]} and ${DIR_LABEL[sorted[1].d]} are a toss-up (${pct(sorted[0].ev)} vs ${pct(sorted[1].ev)}). Mix them.`
        : `<strong>${SIDE_LABEL[side]}, ${serveWord}:</strong> aim <strong>${DIR_LABEL[sorted[0].d]}</strong> (${pct(sorted[0].ev)} point win), ${pts(margin)} over ${DIR_LABEL[sorted[1].d]}.`
    );
    const habit = habitShares(side, state.sn);
    if (habit) {
      const fav = DIRS.reduce((a, b) => (habit.shares[b] > habit.shares[a] ? b : a));
      const gap = sorted[0].ev - R.dirs[fav].ev;
      if (fav !== sorted[0].d && gap >= TOSS_UP) {
        notes.push(
          `${esc(S)} goes <strong>${DIR_LABEL[fav]}</strong> on ${pct(habit.shares[fav], 0)} of ${side}-side ${serveWord}s, but ${DIR_LABEL[sorted[0].d]} rates ${pts(gap)} better against ${esc(Rn)}.`
        );
      }
    }
  }

  // Returner-specific weaknesses and strengths (vs. an average returner).
  const r = byName.get(Rn);
  if (r.returner_model) {
    const effects = [];
    for (const side of SIDES)
      for (const d of DIRS) effects.push({ side, d, e: returnerEffect(model, context(side), d, state.sn) });
    effects.sort((a, b) => b.e - a.e);
    const weak = effects[0], strong = effects[effects.length - 1];
    if (weak.e >= TOSS_UP)
      notes.push(`${esc(Rn)}'s return is most vulnerable to <strong>${DIR_LABEL[weak.d]}</strong> ${serveWord}s on the ${weak.side} side: servers win ${pts(weak.e)} more there than against an average returner.`);
    if (strong.e <= -TOSS_UP)
      notes.push(`${esc(Rn)} is most dangerous returning <strong>${DIR_LABEL[strong.d]}</strong> on the ${strong.side} side (${pts(strong.e)} for the server vs. an average returner).`);
  } else {
    notes.push(`${esc(Rn)} has fewer than ${model.config.min_serves.toLocaleString()} charted return points, so they're modeled as a tour-average returner.`);
  }

  // Aggressiveness summary
  for (const side of SIDES) {
    const b = results[side].strat.bestSecond;
    if (b.style === "first")
      notes.push(`<strong>Second serves, ${side} side:</strong> the numbers favor going for it. A full-pace ${DIR_LABEL[b.d]} serve wins ${pct(b.ev)} of points even after double faults.`);
  }

  const s = byName.get(S);
  if (!s.server_model)
    notes.push(`${esc(S)} has fewer than ${model.config.min_serves.toLocaleString()} charted serves, so they're modeled as a tour-average server.`);

  $("#notes").innerHTML = notes.map((n) => `<li>${n}</li>`).join("");
}

function renderEval() {
  const e = model.evaluation;
  $("#evalCaption").textContent = `${model.tour} model trained on matches through ${e.train_until}, tested on ${(e.in.n_test).toLocaleString()} serves from ${e.test_from} on.`;
  const row = (label, key) =>
    `<tr${key === "model" ? ' class="is-best"' : ""}><th scope="row">${label}</th><td>${e.in[key].log_loss.toFixed(4)}</td><td>${e.win[key].log_loss.toFixed(4)}</td></tr>`;
  $("#evalTable").innerHTML = `
    <thead><tr><th></th><th>Serve in</th><th>Point won</th></tr></thead>
    <tbody>
      ${row("This model", "model")}
      ${row("Server's own average", "baseline_server_average")}
      ${row("Direction × side average", "baseline_direction_side")}
      ${row("Tour average", "baseline_serve_number")}
    </tbody>`;
}

function render() {
  if (!model || !state.server || !state.returner) return;
  const results = {};
  for (const side of SIDES) {
    const strat = sideStrategy(model, context(side));
    const dirs = perDirection(strat);
    const best = DIRS.map((d) => dirs[d]).reduce((a, b) => (b.ev > a.ev ? b : a));
    results[side] = { strat, dirs, best };
  }
  const notice = [];
  if (state.server === state.returner) notice.push("Server and returner are the same player.");
  $("#notice").hidden = !notice.length;
  $("#notice").textContent = notice.join(" ");

  $("#headline").innerHTML = `${esc(state.server)} serving to ${esc(state.returner)} <span class="muted">· ${state.surface}${
    state.pressure === "normal" ? "" : " · " + $(`#pressure [data-v="${state.pressure}"]`).textContent
  }</span>`;
  renderCourt(results);
  renderSides(results);
  renderNotes(results);
}

// ── Boot ────────────────────────────────────────────────────────────
(async () => {
  try {
    await loadTour(state.tour);
  } catch (err) {
    $("#headline").textContent = err.message;
    return;
  }
  bindSeg("#tour", "tour");
  bindSeg("#surface", "surface");
  bindSeg("#pressure", "pressure");
  bindSeg("#serveNo", "sn", Number);
  bindPlayer("#server", "server", (p) => p.server_model);
  bindPlayer("#returner", "returner", (p) => p.returner_model);
  $("#swap").addEventListener("click", () => {
    const s = byName.get(state.returner), r = byName.get(state.server);
    if (!s?.server_model || !r?.returner_model) return;
    [state.server, state.returner] = [state.returner, state.server];
    $("#server").value = state.server;
    $("#returner").value = state.returner;
    render();
  });
  render();
})();
