// Checks that web/model.js reproduces the Python model's probabilities exactly.
// Run: node test/model.test.mjs
import { readFileSync } from "node:fs";
import { predict, sideStrategy } from "../web/model.js";

let failures = 0;
for (const tour of ["m", "w"]) {
  const model = JSON.parse(readFileSync(new URL(`../web/data/model-${tour}.json`, import.meta.url)));
  let maxErr = 0;
  for (const { ctx, p_in, p_win } of model.test_vectors) {
    maxErr = Math.max(maxErr, Math.abs(predict(model, "in", ctx) - p_in), Math.abs(predict(model, "win", ctx) - p_win));
  }
  const ok = maxErr < 1e-3;
  if (!ok) failures++;
  console.log(`${ok ? "ok  " : "FAIL"} ${tour}: ${model.test_vectors.length} vectors, max |JS − Python| = ${maxErr.toExponential(2)}`);

  // Strategy invariants: probabilities in range, first-serve EV >= best second-serve EV.
  const p = model.players.find((x) => x.server_model);
  const r = model.players.find((x) => x.returner_model && x.name !== p.name);
  for (const side of ["deuce", "ad"]) {
    const s = sideStrategy(model, { side, surf: "Hard", pressure: "normal", sh: p.hand, rh: r.hand, server: p.name, returner: r.name });
    const all = [...s.first, ...s.second];
    const inRange = all.every((o) => o.ev > 0 && o.ev < 1 && o.pIn > 0 && o.pIn < 1);
    const ordered = s.bestFirst.ev >= s.bestSecond.ev;
    if (!inRange || !ordered) failures++;
    console.log(`${inRange && ordered ? "ok  " : "FAIL"} ${tour} ${side}: EVs in (0,1); best 1st ${s.bestFirst.ev.toFixed(3)} ≥ best 2nd ${s.bestSecond.ev.toFixed(3)}`);
  }
}
process.exit(failures ? 1 : 0);
