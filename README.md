# 🎾 Serve Strategy Optimizer

**Where should a server aim, and how much risk should they take, against a specific opponent?**

An interactive scouting tool built on 2.7 million charted professional serves (ATP and WTA). Pick a server, a returner, a surface and a game situation, and it scores every serve target on both sides of the court by the server's chance of winning the point. It also says whether to go for a big second serve or play it safe.

![Screenshot: Alcaraz serving to Sinner on hard court](docs/screenshot.png)

## What it answers

- **Where to aim:** point-win probability for Wide, Body and T, on the deuce and ad sides, for first and second serves.
- **How aggressive to be:** whether a full-pace serve, with its fault or double-fault risk, beats a safer one.
- **Opponent-specific scouting:** where this returner is weakest and strongest compared with an average returner.
- **Habits vs. the optimum:** how often the server actually goes to each spot, compared with what the model recommends.

## How to use it

The tool is built for **preparing before a match and reviewing afterwards**, not for calling serves point by point.

**Scout a matchup.** Pick the tour, the server, the returner and the surface. Look at both court sides on first and second serves, then switch the situation to *Break pt* and *Tiebreak*. Those are the points where the spread between targets is biggest. Write down one target per side and serve, for example: "Ad side, first serve: wide. Second serve: body, play it safe."

**Check habits against the optimum.** The *Habit* column shows how often the server actually goes to each spot. The scouting report flags sides where their favorite target isn't the best one against this returner. That gap is the most useful output for a player or coach: a pattern that is costing points.

**Decide on second-serve risk.** The verdict under each side table compares a full-pace second serve with a safer one. *Toss-up* means the difference is under half a percentage point. The data says going for it rarely pays, so a *Go for it* verdict is worth noting when it appears.

**Find the returner's weak spots.** The scouting report lists where this returner wins fewer or more points than an average returner, by direction and side. Use **⇄** to swap roles and scout the other player's serve.

**Reading the numbers**
- Every value is the server's chance of winning the point. A gap of 1–2 percentage points between targets is meaningful over a match; under 0.5 points is noise.
- Players with fewer than 1,000 charted serves (or return points) are treated as tour-average, so player-specific notes about them carry less weight.

**Don't serve to the top spot every time.** Returners read patterns. Use the ranking to tilt the mix toward the better targets while still mixing.

## Data

Point-by-point records from [The Tennis Abstract Match Charting Project](https://github.com/JeffSackmann/tennis_MatchChartingProject), 7,979 ATP and 4,406 WTA matches through November 2026. Each serve's notation encodes its direction (`4` wide, `5` body, `6` T), whether it faulted (`n` net, `w` wide, `d` deep, …), and how the point ended. `pipeline/parse.py` turns those codes into one row per serve with:

| Field | How it's derived |
| --- | --- |
| Direction and in/out | first digit of the serve code; fault letter after it (lets `c` and serve-and-volley `+` handled) |
| Court side | parity of points played in the game (tiebreaks included) |
| Pressure | break point, game point, tiebreak or regular, from the server-first score |
| Context | surface, both players' handedness (from match metadata) |
| Outcome | whether the server won the point |

## Model

Two L2-regularized logistic regressions per tour (scikit-learn):

1. **P(serve lands in)** from direction × serve number × side × handedness, surface, pressure, and server-specific tendencies.
2. **P(server wins the point | serve in)**, the same inputs plus returner-specific effects by direction and side.

Each serve target's **point-win probability** combines the two:

```
second serve:  EV₂ = P(in) · P(win | in)                     a fault is a double fault
first serve:   EV₁ = P(in) · P(win | in) + P(fault) · best EV₂
```

**Aggressiveness** compares a "first-serve style" ball (full pace, lower margin) with a "second-serve style" one (more spin and margin) on each serve.

Players with at least 1,000 charted serves (or return points) get their own coefficients. Everyone else falls back to tour-average behavior. Recent matches are weighted more heavily (3-year half-life). Regularization strength (C = 0.01) and the half-life were tuned on held-out data.

## Results

Trained on matches through June 2025, tested on every charted match from July 2025 on (none of which the model saw):

| Log loss (lower is better) | ATP serve in | ATP point won | WTA serve in | WTA point won |
| --- | --- | --- | --- | --- |
| **This model** | **0.5564** | **0.6128** | **0.5841** | **0.6583** |
| Direction × side × serve-number average | 0.5604 | 0.6177 | 0.5870 | 0.6615 |
| Tour average by serve number | 0.5631 | 0.6197 | 0.5922 | 0.6641 |
| Server's own historical average | 0.5663 | 0.6195 | 0.5966 | 0.6654 |
| Test serves | 147,090 | 104,283 | 128,290 | 88,024 |

The model is well calibrated. For example, ATP serves predicted to win 70.5% of points won 70.3%, and ones predicted at 79.6% won 80.5%. Single tennis points are noisy, so the gains are modest in absolute terms, but they're consistent across both tours and both models.

A few findings that fall out of the model:

- The best first-serve target is almost always **Wide or T**, rarely Body, which matches how pros actually serve.
- **Going for a big second serve rarely pays off.** It's the better choice for only ~3% of ATP and ~1% of WTA player-side combinations, despite the "hit two first serves" debate.
- Elite returners cost servers real points. Against Jannik Sinner or Iga Świątek, servers win 5–8 percentage points fewer serves-in-play than against an average returner.

## Limitations

- **The data is observational.** Players choose directions strategically, and returners anticipate. Always hitting the "best" spot would let a returner adjust, so the output describes where value lies, not a pure strategy. Real servers should still mix.
- **No serve speed or spin data.** "Style" is inferred from the difference between how players serve on first and second serves.
- **Uneven coverage.** Charting is crowdsourced, so it favors top players and big matches.

## Project layout

```
pipeline/
  download.py     fetch the Match Charting Project CSVs into data/raw/
  parse.py        serve-code parser → one row per serve
  model.py        feature definitions + logistic regression wrapper
  build.py        evaluate on holdout, train final models, export web/data/*.json
  test_parse.py   unit tests for the serve-code and score parser
web/
  index.html, app.js, styles.css   the app (no build step)
  model.js        scores the exported coefficients in the browser
  data/           exported models (one JSON per tour)
test/
  model.test.mjs  checks the browser scoring matches Python to 1e-3
```

## Run it

```sh
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

python pipeline/download.py              # ~200 MB of raw CSVs (gitignored)
python pipeline/build.py                 # a few minutes; writes web/data/model-{m,w}.json
pytest pipeline                          # parser tests
node test/model.test.mjs                 # JS ↔ Python parity

python3 -m http.server 8000 -d web       # open http://localhost:8000
```

The app is fully static, so it deploys anywhere. On Vercel, set the root directory to `web` with no build command.

## License and attribution

Data: [The Tennis Abstract Match Charting Project](http://www.tennisabstract.com/charting/meta.html) by Jeff Sackmann and contributors, licensed [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/). The exported model files in `web/data/` are derived from that data and are shared under the same license, for non-commercial use only.

Built by [Lokaditya Hariharan](https://github.com/lokadityahariharan).
