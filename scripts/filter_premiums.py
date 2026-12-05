"""Filter the FOPH 2026 premium file to the Romandie cantons.

    python scripts/filter_premiums.py --foph path/to/Prämien_CH_2026.xlsx --out data/raw/

Source: FOPH (BAG/OFSP), "Krankenversicherungsprämien 2026", opendata.swiss /
priminfo.admin.ch, sheet "Export" (217,472 rows, CHF per month).
Keeps cantons GE, VD, NE, JU, FR, VS, BE and age classes 19-25 (AKL-JUG) and 26+ (AKL-ERW).
All of BE, FR and VS is kept: the commune list decides which communes are used.
The full file (16 MB) is not committed; this filtered CSV is.
"""

import argparse
from pathlib import Path

import pandas as pd

CANTONS = ["GE", "VD", "NE", "JU", "FR", "VS", "BE"]
AGE_CLASSES = ["AKL-ERW", "AKL-JUG"]
RENAME = {"Kanton": "canton", "Region": "region", "Altersklasse": "age_class",
          "Unfalleinschluss": "accident", "Tariftyp": "model", "Franchise": "franchise",
          "Versicherer": "insurer", "Prämie": "chf_month"}

ap = argparse.ArgumentParser()
ap.add_argument("--foph", type=Path, required=True)
ap.add_argument("--out", type=Path, required=True)
a = ap.parse_args()

df = pd.read_excel(a.foph, sheet_name="Export")
assert (df["Geschäftsjahr"] == 2026).all(), "not the 2026 premium file"
kept = df[df["Kanton"].isin(CANTONS) & df["Altersklasse"].isin(AGE_CLASSES)]
out = kept.rename(columns=RENAME)[list(RENAME.values())]
out.to_csv(a.out / "foph_premiums_2026_romandie.csv", index=False)
print(f"{len(df):,} rows in, {len(out):,} rows kept")
print(out.groupby("canton")["region"].unique().to_string())
