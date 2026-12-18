// Browser-side scoring for the serve strategy models.
// `features()` MUST mirror pipeline/model.py exactly; test/model.test.mjs checks this
// against test vectors written by the Python build.

export const DIRS = ["wide", "body", "T"];
export const SIDES = ["deuce", "ad"];

export function features(kind, { d, sn, side, surf, pressure, sh, rh, server, returner }) {
  const f = [
    `sn=${sn}`,
    `d=${d}|sn=${sn}`,
    `d=${d}|sn=${sn}|side=${side}`,
    `d=${d}|sn=${sn}|side=${side}|sh=${sh}|rh=${rh}`,
    `d=${d}|sn=${sn}|surf=${surf}`,
    `sn=${sn}|p=${pressure}`,
    `d=${d}|sn=${sn}|p=${pressure}`,
  ];
  if (server) {
    f.push(
      `S=${server}|sn=${sn}`,
      `S=${server}|d=${d}|sn=${sn}`,
      `S=${server}|d=${d}|side=${side}`,
      `S=${server}|surf=${surf}`
    );
  }
  if (kind === "win" && returner) {
    f.push(`R=${returner}|sn=${sn}`, `R=${returner}|d=${d}|side=${side}`, `R=${returner}|surf=${surf}`);
  }
  return f;
}

const sigmoid = (z) => 1 / (1 + Math.exp(-z));

export function predict(model, kind, ctx) {
  const { intercept, w } = model[kind];
  let z = intercept;
  for (const name of features(kind, ctx)) z += w[name] ?? 0;
  return sigmoid(z);
}

/**
 * Expected point-win probability for every target on one side of the court.
 *
 * "Style" is how aggressive the serve is: a `first`-style ball (full pace, lower margin)
 * or a `second`-style ball (more spin and margin). We estimate a first-style ball hit on a
 * second serve with the first-serve probabilities, and vice versa.
 *
 *   second serve:  EV2(d, style) = P(in) × P(win | in)                    (fault = double fault)
 *   first serve:   EV1(d, style) = P(in) × P(win | in) + P(fault) × best EV2
 */
export function sideStrategy(model, base) {
  const prob = (d, sn) => {
    const ctx = { ...base, d, sn };
    const pIn = predict(model, "in", ctx);
    const pWin = predict(model, "win", ctx);
    return { pIn, pWin };
  };

  const firstStyle = Object.fromEntries(DIRS.map((d) => [d, prob(d, 1)]));
  const secondStyle = Object.fromEntries(DIRS.map((d) => [d, prob(d, 2)]));

  const option = (d, style, ev) => ({ d, style, ev, ...(style === "first" ? firstStyle : secondStyle)[d] });

  const second = DIRS.flatMap((d) => [
    option(d, "second", secondStyle[d].pIn * secondStyle[d].pWin),
    option(d, "first", firstStyle[d].pIn * firstStyle[d].pWin),
  ]);
  const bestSecond = second.reduce((a, b) => (b.ev > a.ev ? b : a));

  const first = DIRS.flatMap((d) => [
    option(d, "first", firstStyle[d].pIn * firstStyle[d].pWin + (1 - firstStyle[d].pIn) * bestSecond.ev),
    option(d, "second", secondStyle[d].pIn * secondStyle[d].pWin + (1 - secondStyle[d].pIn) * bestSecond.ev),
  ]);
  const bestFirst = first.reduce((a, b) => (b.ev > a.ev ? b : a));

  return { first, second, bestFirst, bestSecond, firstStyle, secondStyle };
}

/** Change in P(server wins | in) caused by this specific returner vs an average returner. */
export function returnerEffect(model, base, d, sn) {
  const ctx = { ...base, d, sn };
  return predict(model, "win", ctx) - predict(model, "win", { ...ctx, returner: null });
}
