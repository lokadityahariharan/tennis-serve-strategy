"""Download the Match Charting Project match and point files into data/raw/.

Data: The Tennis Abstract Match Charting Project, by Jeff Sackmann and contributors.
License: CC BY-NC-SA 4.0 (attribution required, non-commercial use only).
https://github.com/JeffSackmann/tennis_MatchChartingProject
"""

from pathlib import Path
import sys
import urllib.request

BASE = "https://raw.githubusercontent.com/JeffSackmann/tennis_MatchChartingProject/master/"
RAW = Path(__file__).resolve().parent.parent / "data" / "raw"

FILES = [
    f"charting-{tour}-{kind}.csv"
    for tour in ("m", "w")
    for kind in ("matches", "points-to-2009", "points-2010s", "points-2020s")
]


def main(force: bool = False) -> None:
    RAW.mkdir(parents=True, exist_ok=True)
    for name in FILES:
        dest = RAW / name
        if dest.exists() and not force:
            print(f"  have {name}")
            continue
        print(f"  downloading {name} ...", flush=True)
        urllib.request.urlretrieve(BASE + name, dest)
    print("done")


if __name__ == "__main__":
    main(force="--force" in sys.argv)
