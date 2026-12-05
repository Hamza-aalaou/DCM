"""Build data/raw/communes_romandie.csv and data/raw/communes_2026.geojson.

Inputs (paths given as arguments, nothing downloaded here):
  --locations  FTA tax-location list 2026 (BfsID, BfsName, Canton), as shipped in
               data/parsed/2026/locations.json of github.com/devbrains-com/swisstaxcalculator (MIT)
  --maps       folder 2026/ of the npm package swiss-maps (municipalities.shp/.dbf,
               districts.shp/.dbf), generated from swisstopo swissBOUNDARIES3D

Selection rule ("Romandie", decided once, documented in data/README.md):
  * every commune of GE, VD, NE and JU (Moutier is in JU from 1 Jan 2026);
  * FR: districts Broye, Glâne, Gruyère, Sarine, Veveyse, except Jaun (German-speaking);
    Lac (majority German, bilingual) and Sense (German) are excluded;
  * VS: districts Conthey, Entremont, Hérens, Martigny, Monthey, Saint-Maurice, Sierre, Sion;
  * BE: administrative district Jura bernois; bilingual Biel/Bienne district excluded.
Districts are found by placing each commune inside the district polygons, then named
by one anchor commune each (see ANCHORS).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import shapefile                      # pyshp
from dbfread import DBF
from shapely.geometry import mapping, shape

WHOLE_CANTONS = {"GE", "VD", "NE", "JU"}
# district name -> one commune that lies in it (BFS number)
ANCHORS = {
    "FR": {"Broye": 2008, "Glâne": 2097, "Gruyère": 2125, "Sarine": 2196, "Veveyse": 2325},
    "VS": {"Conthey": 6023, "Entremont": 6034, "Hérens": 6083, "Martigny": 6136,
           "Monthey": 6153, "Saint-Maurice": 6217, "Sierre": 6248, "Sion": 6266},
    "BE": {"Jura bernois": 443},  # Saint-Imier
}
EXCLUDED_COMMUNES = {2138: "Jaun (German-speaking, Gruyère district)"}
SIMPLIFY_DEG = 0.0003  # about 30 m, keeps the GeoJSON small


def read_layer(folder: Path, name: str):
    shp = shapefile.Reader(shp=open(folder / f"{name}.shp", "rb"),
                           shx=open(folder / f"{name}.shx", "rb"))
    return [shape(s.__geo_interface__) for s in shp.shapes()], list(DBF(folder / f"{name}.dbf"))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--locations", type=Path, required=True)
    ap.add_argument("--maps", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    a = ap.parse_args()

    locations = {l["BfsID"]: l for l in json.loads(a.locations.read_text(encoding="utf-8"))}
    m_geom, m_rec = read_layer(a.maps, "municipalities")
    d_geom, d_rec = read_layer(a.maps, "districts")
    geom_by_bfs = {r["id"]: g for g, r in zip(m_geom, m_rec)}

    district_of = {}
    for g, r in zip(m_geom, m_rec):
        p = g.representative_point()
        district_of[r["id"]] = next(i for i, (d, dr) in enumerate(zip(d_geom, d_rec))
                                    if dr["KTNR"] == r["KTNR"] and d.contains(p))
    keep_district = {district_of[bfs]: (canton, name)
                     for canton, names in ANCHORS.items() for name, bfs in names.items()}

    rows = []
    for bfs, l in sorted(locations.items()):
        canton = l["Canton"]
        if canton in WHOLE_CANTONS:
            rule = f"whole canton {canton}"
        elif bfs in EXCLUDED_COMMUNES:
            continue
        elif keep_district.get(district_of.get(bfs), (None,))[0] == canton:
            rule = f"district {keep_district[district_of[bfs]][1]}"
        else:
            continue
        if bfs not in geom_by_bfs:
            raise SystemExit(f"commune {bfs} {l['BfsName']} has no boundary in the 2026 map")
        rows.append((bfs, l["BfsName"], canton, rule))

    a.out.mkdir(parents=True, exist_ok=True)
    with open(a.out / "communes_romandie.csv", "w", encoding="utf-8", newline="") as f:
        f.write("bfs_nr,name,canton,selection_rule\n")
        for bfs, name, canton, rule in rows:
            f.write(f'{bfs},"{name}",{canton},{rule}\n')

    features = [{"type": "Feature", "id": bfs,
                 "properties": {"bfs_nr": bfs, "name": name, "canton": canton},
                 "geometry": mapping(geom_by_bfs[bfs].simplify(SIMPLIFY_DEG, preserve_topology=True))}
                for bfs, name, canton, _ in rows]
    geo = json.dumps({"type": "FeatureCollection", "features": features},
                     ensure_ascii=False, separators=(",", ":"))
    # 5 decimals (about 1 m) is plenty for a choropleth
    import re
    geo = re.sub(r"(\d+\.\d{5})\d+", r"\1", geo)
    (a.out / "communes_2026.geojson").write_text(geo, encoding="utf-8")

    by_canton = {}
    for _, _, c, _ in rows:
        by_canton[c] = by_canton.get(c, 0) + 1
    print(f"{len(rows)} communes {by_canton}")


if __name__ == "__main__":
    main()
