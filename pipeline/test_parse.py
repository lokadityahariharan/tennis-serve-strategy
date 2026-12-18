import pytest

from parse import parse_serve, point_context


@pytest.mark.parametrize(
    "code, expected",
    [
        ("6*", ("T", True)),            # ace down the T
        ("4f18f1f+1*", ("wide", True)),  # wide serve, forehand return, rally
        ("5b3d#", ("body", True)),       # body serve, backhand return
        ("6#", ("T", True)),             # unreturnable
        ("4n", ("wide", False)),         # wide fault into the net
        ("6d", ("T", False)),            # long
        ("4x", ("wide", False)),         # wide and long
        ("6+d", ("T", False)),           # serve-and-volley attempt, fault
        ("5+s3z1f3w#", ("body", True)),  # serve-and-volley, in
        ("cc6*", ("T", True)),           # two lets, then an ace
        ("c4w", ("wide", False)),        # let, then fault
        ("0n", (None, None)),            # unknown direction
        ("S", (None, None)),             # point penalty
        ("n", (None, None)),             # fault with no direction
        (None, (None, None)),
        (float("nan"), (None, None)),
    ],
)
def test_parse_serve(code, expected):
    assert parse_serve(code) == expected


@pytest.mark.parametrize(
    "pts, tb, expected",
    [
        ("0-0", False, ("deuce", "normal")),
        ("15-0", False, ("ad", "normal")),
        ("40-40", False, ("deuce", "normal")),
        ("AD-40", False, ("ad", "game_point")),
        ("40-AD", False, ("ad", "break_point")),
        ("30-40", False, ("ad", "break_point")),
        ("0-40", False, ("ad", "break_point")),
        ("15-40", False, ("deuce", "break_point")),
        ("40-30", False, ("ad", "game_point")),
        ("40-15", False, ("deuce", "game_point")),
        ("0-0", True, ("deuce", "tiebreak")),
        ("3-2", True, ("ad", "tiebreak")),
        ("6-6", True, ("deuce", "tiebreak")),
        ("garbage", False, (None, "normal")),
    ],
)
def test_point_context(pts, tb, expected):
    assert point_context(pts, tb) == expected
