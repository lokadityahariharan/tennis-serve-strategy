"""Turn Match Charting Project point rows into one row per serve attempt.

Serve notation (from the MCP 'Instructions' tab):
  - leading 'c'           a let (can repeat: 'cc6*')
  - first digit           direction: 4 = wide, 5 = body, 6 = T, 0 = unknown
  - optional '+'          server serve-and-volleyed
  - next character        n/w/d/x/g/e/!/V = fault; anything else (* ace, # unreturned,
                          a return-shot letter) means the serve landed in
Point-penalty codes (S, R, P, Q) and serves with no recorded direction are skipped.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd

RAW = Path(__file__).resolve().parent.parent / "data" / "raw"

DIRECTIONS = {"4": "wide", "5": "body", "6": "T"}
FAULT_CODES = set("nwdxge!V")
GAME_POINTS = {"0": 0, "15": 1, "30": 2, "40": 3, "AD": 4}
SURFACES = {"hard": "Hard", "clay": "Clay", "grass": "Grass", "carpet": "Carpet"}


def parse_serve(code) -> tuple[str | None, bool | None]:
    """Return (direction, landed_in) for one serve code, or (None, None) if unusable."""
    if not isinstance(code, str):
        return None, None
    s = code.lstrip("c")
    if not s or s[0] not in DIRECTIONS:
        return None, None
    direction = DIRECTIONS[s[0]]
    rest = s[1:].lstrip("+")
    landed_in = not (rest[:1] in FAULT_CODES and rest != "")
    return direction, landed_in


def point_context(pts: str, tiebreak: bool) -> tuple[str | None, str]:
    """Return (court side, pressure) from the server-first point score, e.g. '30-40'."""
    try:
        s, r = str(pts).split("-")
    except ValueError:
        return None, "normal"
    if tiebreak:
        try:
            a, b = int(s), int(r)
        except ValueError:
            return None, "tiebreak"
        return ("deuce" if (a + b) % 2 == 0 else "ad"), "tiebreak"
    if s not in GAME_POINTS or r not in GAME_POINTS:
        return None, "normal"
    a, b = GAME_POINTS[s], GAME_POINTS[r]
    side = "deuce" if (a + b) % 2 == 0 else "ad"
    if (b == 3 and a < 3) or b == 4:
        pressure = "break_point"
    elif (a == 3 and b < 3) or a == 4:
        pressure = "game_point"
    else:
        pressure = "normal"
    return side, pressure


def is_tiebreak(row) -> bool:
    try:
        g1, g2 = int(row.Gm1), int(row.Gm2)
    except (TypeError, ValueError):
        return False
    return g1 == g2 and g1 in (6, 12) and str(row.TbSet).strip().lower() in ("true", "1")


def load_matches(tour: str) -> pd.DataFrame:
    m = pd.read_csv(RAW / f"charting-{tour}-matches.csv", dtype=str, encoding="latin-1")
    m["surface"] = m["Surface"].str.strip().str.lower().map(SURFACES)
    m["date"] = pd.to_datetime(m["Date"], format="%Y%m%d", errors="coerce")
    # A few rows in the source file have shifted columns (e.g. Date == "RR"); drop them.
    m = m.dropna(subset=["date"]).drop_duplicates("match_id")
    return m.set_index("match_id")


def load_points(tour: str) -> pd.DataFrame:
    files = sorted(RAW.glob(f"charting-{tour}-points-*.csv"))
    return pd.concat(
        (pd.read_csv(f, dtype=str, encoding="latin-1") for f in files), ignore_index=True
    )


def build_serves(tour: str) -> pd.DataFrame:
    """One row per serve attempt with direction, in/out, context and point outcome."""
    matches = load_matches(tour)
    pts = load_points(tour)
    pts = pts[pts["match_id"].isin(matches.index) & pts["Svr"].isin(["1", "2"])]

    meta = matches.loc[pts["match_id"]]
    svr_is_p1 = (pts["Svr"] == "1").to_numpy()
    p1, p2 = meta["Player 1"].to_numpy(), meta["Player 2"].to_numpy()
    h1, h2 = meta["Pl 1 hand"].to_numpy(), meta["Pl 2 hand"].to_numpy()

    base = pd.DataFrame(
        {
            "match_id": pts["match_id"].to_numpy(),
            "date": meta["date"].to_numpy(),
            "surface": meta["surface"].to_numpy(),
            "server": [a if f else b for a, b, f in zip(p1, p2, svr_is_p1)],
            "returner": [b if f else a for a, b, f in zip(p1, p2, svr_is_p1)],
            "server_hand": [a if f else b for a, b, f in zip(h1, h2, svr_is_p1)],
            "returner_hand": [b if f else a for a, b, f in zip(h1, h2, svr_is_p1)],
            "server_won": (pts["PtWinner"] == pts["Svr"]).to_numpy(),
        }
    )
    tb = [is_tiebreak(r) for r in pts[["Gm1", "Gm2", "TbSet"]].itertuples(index=False)]
    ctx = [point_context(p, t) for p, t in zip(pts["Pts"], tb)]
    base["side"] = [c[0] for c in ctx]
    base["pressure"] = [c[1] for c in ctx]

    rows = []
    for serve_no, col in ((1, "1st"), (2, "2nd")):
        parsed = [parse_serve(c) for c in pts[col]]
        df = base.copy()
        df["serve_no"] = serve_no
        df["direction"] = [p[0] for p in parsed]
        df["landed_in"] = [p[1] for p in parsed]
        rows.append(df)
    serves = pd.concat(rows, ignore_index=True)

    serves = serves.dropna(subset=["direction", "side", "surface", "date"])
    serves = serves[serves["surface"] != "Carpet"]  # tiny, discontinued surface
    for col in ("server_hand", "returner_hand"):
        serves[col] = serves[col].where(serves[col].isin(["R", "L"]), "R")
    serves["landed_in"] = serves["landed_in"].astype(bool)
    serves["server_won"] = serves["server_won"].astype(bool)
    return serves.reset_index(drop=True)
