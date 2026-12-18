"""Build the serve-strategy model files consumed by the web app.

    python pipeline/download.py   # once
    python pipeline/build.py      # writes web/data/model-{m,w}.json

Steps per tour:
  1. Parse every charted serve (parse.py).
  2. Evaluate: train on matches before HOLDOUT_START, score the later matches against
     simple baselines (log loss, Brier, calibration).
  3. Train final models on all matches and export coefficients, player lists, serve
     habits, returner scouting splits and test vectors.
"""

from __future__ import annotations

import json
import random
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.metrics import brier_score_loss, log_loss

from model import DIRS, SIDES, ServeModel, features, frequent
from parse import build_serves

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "web" / "data"

C = 0.01                    # L2 strength (tuned on the holdout: 0.003–0.3 tried)
HALF_LIFE_YEARS = 3         # recency weighting (none / 2 / 3 tried)
MIN_SERVES = 1000           # charted serves needed to get player-specific coefficients
HOLDOUT_START = pd.Timestamp("2025-07-01")
HABIT_YEARS = 3             # window (back from a player's last match) for serve habits


def _metrics(y, p):
    return {"log_loss": round(log_loss(y, p), 4), "brier": round(brier_score_loss(y, p), 4)}


def _calibration(y, p, bins=8):
    q = pd.qcut(p, bins, duplicates="drop")
    t = pd.DataFrame({"y": y, "p": p, "q": q}).groupby("q", observed=True)
    return [
        {"predicted": round(r.p, 3), "actual": round(r.y, 3), "n": int(r.n)}
        for r in t.agg(p=("p", "mean"), y=("y", "mean"), n=("y", "size")).itertuples()
    ]


def evaluate(serves: pd.DataFrame) -> dict:
    tr, te = serves[serves.date < HOLDOUT_START], serves[serves.date >= HOLDOUT_START]
    srv, ret = frequent(tr.server, MIN_SERVES), frequent(tr.returner, MIN_SERVES)
    report = {
        "train_until": str((HOLDOUT_START - pd.Timedelta(days=1)).date()),
        "test_from": str(HOLDOUT_START.date()),
    }
    for kind in ("in", "win"):
        m = ServeModel(kind, C).fit(tr, srv, ret, HALF_LIFE_YEARS)
        y, p = m.evaluate_on(te)
        sub_tr = tr if kind == "in" else tr[tr.landed_in]
        sub_te = te if kind == "in" else te[te.landed_in]
        target = "landed_in" if kind == "in" else "server_won"

        def baseline(keys):
            rates = sub_tr.groupby(keys)[target].mean()
            idx = pd.MultiIndex.from_frame(sub_te[keys]) if len(keys) > 1 else sub_te[keys[0]]
            return rates.reindex(idx).fillna(sub_tr[target].mean()).to_numpy()

        report[kind] = {
            "n_test": int(len(y)),
            "model": _metrics(y, p),
            "baseline_serve_number": _metrics(y, baseline(["serve_no"])),
            "baseline_direction_side": _metrics(y, baseline(["serve_no", "direction", "side"])),
            "baseline_server_average": _metrics(y, baseline(["server", "serve_no"])),
            "calibration": _calibration(y, p),
        }
    return report


def player_table(serves: pd.DataFrame, servers: set, returners: set) -> list[dict]:
    as_srv = serves.groupby("server").agg(
        serves=("date", "size"), last=("date", "max"), hand=("server_hand", lambda h: h.mode()[0])
    )
    as_ret = serves.groupby("returner").agg(returns=("date", "size"), last=("date", "max"))
    names = sorted(servers | returners)
    rows = []
    for n in names:
        s = as_srv.loc[n] if n in as_srv.index else None
        r = as_ret.loc[n] if n in as_ret.index else None
        last = max(x["last"] for x in (s, r) if x is not None)
        rows.append(
            {
                "name": n,
                "hand": s["hand"] if s is not None else "R",
                "serves": int(s["serves"]) if s is not None else 0,
                "returns": int(r["returns"]) if r is not None else 0,
                "server_model": n in servers,
                "returner_model": n in returners,
                "last_match": str(last.date()),
            }
        )
    return sorted(rows, key=lambda r: (r["last_match"], r["serves"]), reverse=True)


def habits(serves: pd.DataFrame, servers: set) -> dict:
    """Each server's direction counts by side and serve number, over their recent window."""
    out = {}
    last = serves.groupby("server").date.max()
    for name, g in serves[serves.server.isin(servers)].groupby("server"):
        g = g[g.date >= last[name] - pd.DateOffset(years=HABIT_YEARS)]
        c = g.groupby(["side", "serve_no", "direction"]).size()
        out[name] = {
            side: {str(sn): [int(c.get((side, sn, d), 0)) for d in DIRS] for sn in (1, 2)}
            for side in SIDES
        }
    return out


def returner_splits(serves: pd.DataFrame, returners: set) -> dict:
    """Server win% (serve in) by serve number/side/direction against each returner, plus tour."""
    inn = serves[serves.landed_in]

    def table(g):
        a = g.groupby(["serve_no", "side", "direction"]).server_won.agg(["sum", "size"])
        return {
            str(sn): {
                side: [
                    [int(a.loc[(sn, side, d), "sum"]), int(a.loc[(sn, side, d), "size"])]
                    if (sn, side, d) in a.index
                    else [0, 0]
                    for d in DIRS
                ]
                for side in SIDES
            }
            for sn in (1, 2)
        }

    out = {"_tour": table(inn)}
    for name, g in inn[inn.returner.isin(returners)].groupby("returner"):
        out[name] = table(g)
    return out


def test_vectors(serves, models, servers, returners, k=25, seed=7):
    """Sample serves + model probabilities so the JS implementation can be checked."""
    rng = random.Random(seed)
    sample = serves.iloc[rng.sample(range(len(serves)), k)]
    rows = []
    for r in sample.itertuples(index=False):
        ctx = {
            "d": r.direction, "sn": int(r.serve_no), "side": r.side, "surf": r.surface,
            "pressure": r.pressure, "sh": r.server_hand, "rh": r.returner_hand,
            "server": r.server if r.server in servers else None,
            "returner": r.returner if r.returner in returners else None,
        }
        one = pd.DataFrame([r._asdict()])
        rows.append({
            "ctx": ctx,
            "p_in": round(float(models["in"].predict(one)[0]), 6),
            "p_win": round(float(models["win"].predict(one)[0]), 6),
        })
    return rows


def build(tour: str) -> dict:
    print(f"[{tour}] parsing serves ...", flush=True)
    serves = build_serves(tour)
    print(f"[{tour}] {len(serves):,} serves; evaluating on holdout ...", flush=True)
    evaluation = evaluate(serves)
    for kind in ("in", "win"):
        e = evaluation[kind]
        print(f"   {kind}: model LL {e['model']['log_loss']}  vs  "
              f"serve# {e['baseline_serve_number']['log_loss']}, "
              f"dir/side {e['baseline_direction_side']['log_loss']}, "
              f"server avg {e['baseline_server_average']['log_loss']}", flush=True)

    print(f"[{tour}] training final models ...", flush=True)
    servers, returners = frequent(serves.server, MIN_SERVES), frequent(serves.returner, MIN_SERVES)
    models = {k: ServeModel(k, C).fit(serves, servers, returners, HALF_LIFE_YEARS)
              for k in ("in", "win")}

    return {
        "tour": {"m": "ATP", "w": "WTA"}[tour],
        "built": str(date.today()),
        "data_through": str(serves.date.max().date()),
        "n_serves": int(len(serves)),
        "n_matches": int(serves.match_id.nunique()),
        "config": {"C": C, "half_life_years": HALF_LIFE_YEARS, "min_serves": MIN_SERVES,
                   "habit_years": HABIT_YEARS},
        "evaluation": evaluation,
        "players": player_table(serves, servers, returners),
        "in": models["in"].coefficients(),
        "win": models["win"].coefficients(),
        "habits": habits(serves, servers),
        "returner_splits": returner_splits(serves, returners),
        "test_vectors": test_vectors(serves, models, servers, returners),
    }


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for tour in ("m", "w"):
        data = build(tour)
        path = OUT / f"model-{tour}.json"
        path.write_text(json.dumps(data, separators=(",", ":")))
        print(f"[{tour}] wrote {path.relative_to(ROOT)} ({path.stat().st_size / 1e6:.1f} MB)")


if __name__ == "__main__":
    main()
