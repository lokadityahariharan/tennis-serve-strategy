"""Feature definitions and model fitting for the serve strategy engine.

Two regularized logistic regressions per tour:
  in-model   P(serve lands in | direction, serve number, side, server, context)
  win-model  P(server wins the point | serve landed in, direction, ..., server, returner)

Every feature is a readable string such as "S=Jannik Sinner|d=T|side=ad". The web app
rebuilds the same strings (web/model.js) and sums the exported coefficients, so the two
implementations MUST stay in sync. `export.py` writes test vectors that check this.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.feature_extraction import DictVectorizer
from sklearn.linear_model import LogisticRegression

DIRS = ("wide", "body", "T")
SIDES = ("deuce", "ad")
SURFACES = ("Hard", "Clay", "Grass")
PRESSURES = ("normal", "game_point", "break_point", "tiebreak")


def features(kind, d, sn, side, surf, pressure, sh, rh, server=None, returner=None):
    """Feature names for one serve. server/returner are None when not modeled individually."""
    f = [
        f"sn={sn}",
        f"d={d}|sn={sn}",
        f"d={d}|sn={sn}|side={side}",
        f"d={d}|sn={sn}|side={side}|sh={sh}|rh={rh}",
        f"d={d}|sn={sn}|surf={surf}",
        f"sn={sn}|p={pressure}",
        f"d={d}|sn={sn}|p={pressure}",
    ]
    if server is not None:
        f += [
            f"S={server}|sn={sn}",
            f"S={server}|d={d}|sn={sn}",
            f"S={server}|d={d}|side={side}",
            f"S={server}|surf={surf}",
        ]
    if kind == "win" and returner is not None:
        f += [
            f"R={returner}|sn={sn}",
            f"R={returner}|d={d}|side={side}",
            f"R={returner}|surf={surf}",
        ]
    return f


def feature_dicts(df: pd.DataFrame, kind: str, servers: set, returners: set) -> list[dict]:
    out = []
    for r in df.itertuples(index=False):
        names = features(
            kind,
            r.direction,
            r.serve_no,
            r.side,
            r.surface,
            r.pressure,
            r.server_hand,
            r.returner_hand,
            r.server if r.server in servers else None,
            r.returner if r.returner in returners else None,
        )
        out.append(dict.fromkeys(names, 1))
    return out


def recency_weights(dates: pd.Series, as_of: pd.Timestamp, half_life_years: float | None):
    if not half_life_years:
        return np.ones(len(dates))
    age = (as_of - dates).dt.days.to_numpy() / 365.25
    return 0.5 ** (np.clip(age, 0, None) / half_life_years)


class ServeModel:
    """One logistic regression (either the in-model or the win-model)."""

    def __init__(self, kind: str, C: float):
        self.kind, self.C = kind, C
        self.vec = DictVectorizer()
        self.clf = LogisticRegression(C=C, max_iter=2000, solver="lbfgs")

    @staticmethod
    def _xy(df, kind):
        if kind == "win":
            df = df[df["landed_in"]]
            return df, df["server_won"].to_numpy()
        return df, df["landed_in"].to_numpy()

    def fit(self, df, servers, returners, half_life_years=None):
        self.servers, self.returners = servers, returners
        df, y = self._xy(df, self.kind)
        X = self.vec.fit_transform(feature_dicts(df, self.kind, servers, returners))
        w = recency_weights(df["date"], df["date"].max(), half_life_years)
        self.clf.fit(X, y, sample_weight=w)
        return self

    def evaluate_on(self, df):
        """(y_true, p_pred) on the rows this model applies to."""
        df, y = self._xy(df, self.kind)
        return y, self.predict(df)

    def predict(self, df):
        X = self.vec.transform(feature_dicts(df, self.kind, self.servers, self.returners))
        return self.clf.predict_proba(X)[:, 1]

    def coefficients(self, digits=5, min_abs=1e-5) -> dict:
        names = self.vec.get_feature_names_out()
        w = self.clf.coef_[0]
        return {
            "intercept": round(float(self.clf.intercept_[0]), digits),
            "w": {n: round(float(x), digits) for n, x in zip(names, w) if abs(x) >= min_abs},
        }


def frequent(series: pd.Series, min_count: int) -> set:
    counts = series.value_counts()
    return set(counts[counts >= min_count].index)
