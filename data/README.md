# Data

Everything the app uses is rebuilt from the files in `data/raw/` with one command:

```bash
python src/build_db.py          # writes data/processed/income.db
```

`data/raw/` holds snapshots that are committed and never edited by hand. Hashes, row counts and retrieval date are in `data/raw/manifest.json`.

## Sources

| File | Publisher / origin | Year | Units | How it was made |
|---|---|---|---|---|
| `foph_premiums_2026_romandie.csv` | FOPH (BAG/OFSP), approved LAMal premiums, opendata.swiss | 2026 | CHF per month | `scripts/filter_premiums.py` from `Prämien_CH_2026.xlsx` (217,472 rows → 32,816: cantons GE VD NE JU FR VS BE, ages 19-25 and 26+). The full file (16 MB) is not committed. |
| `foph_premium_regions_2026.xlsx` | FOPH annex of the DFI ordinance on premium regions, state 1 Jan 2026 | 2026 | – | Copied unchanged |
| `communes_romandie.csv` | FTA tax-location list 2026, swisstopo boundaries | 2026 | – | `scripts/make_communes.py` (607 communes, rule below) |
| `communes_2026.geojson` | swisstopo swissBOUNDARIES3D, via the npm package `swiss-maps` 4.7.0 | 2026 | LV95 metres (EPSG:2056); converted to WGS84 when the app loads (`src/geo.py`) | `scripts/make_communes.py` (simplified to about 30 m) |
| `commune_mergers.csv` | Hand-written | 2026 | – | One row per merger the FOPH annex does not know yet |
| `fta_tax_locations_2026.csv` | FTA tax-location IDs (needed to call the calculator) | 2026 | – | Export of the FTA location list |
| `fta_tax_grid_2026.csv` | FTA tax calculator, swisstaxcalculator.estv.admin.ch | 2026 | CHF per year | 16,389 calls to `API_calculateDetailedTaxes` on 5 Dec 2026 (same request as `src/fetch_taxes.py`), see below |

The FTA location list comes from the open-source project [swisstaxcalculator](https://github.com/devbrains-com/swisstaxcalculator) (MIT licence), which stores the FTA's own data files (`data/parsed/2026/locations.json`). Its BFS numbers were cross-checked against the 2026 swisstopo boundaries (every commune has a polygon) and the FOPH annex (every commune gets a premium region).

## Which communes count as "Romandie"

Decided once, applied by `scripts/make_communes.py`:

- **Whole cantons:** GE (45), VD (300), NE (24), JU (51, including Moutier, which joined JU on 1 Jan 2026).
- **FR (89):** districts Broye, Glâne, Gruyère, Sarine, Veveyse, without Jaun (German-speaking). Lac (majority German, bilingual) and Sense (German) are left out.
- **VS (59):** districts Conthey, Entremont, Hérens, Martigny, Monthey, Saint-Maurice, Sierre, Sion.
- **BE (39):** administrative district Jura bernois. The bilingual Biel/Bienne district is left out.

Total: 607 communes. Districts are found by placing each commune inside the district polygons of the 2026 map.

## Joins and known issues

- **Join key:** the BFS/OFS commune number, never the name.
- **Premium regions:** the FOPH annex lists only cantons with several regions. GE, NE and JU communes are not in it and get region 0 (as in the premium file).
- **Mergers:** Fétigny and Ménières (FR) merged into Fétigny-Ménières (2056). The FTA list already has the new commune; the FOPH annex (1 Jan 2026) still lists both old ones, both in region 2. `commune_mergers.csv` maps them; the build refuses a merger whose old communes are in different regions.
- **Premiums** are the 2026 approved premiums. Default in the app: adult (26+), standard model, no accident cover, deductible 2,500.
- **Taxes:** single, no children, no church tax, age 30, gross salary, no wealth, tax year 2026, salary steps every 5,000 from 20,000 to 100,000 and every 10,000 up to 200,000 (27 steps). Between steps the app interpolates linearly; above 200,000 it refuses.
- **Licences:** FOPH and swisstopo data are open government data (opendata.swiss terms of use, source must be cited). swiss-maps and swisstaxcalculator are MIT.

## How the tax grid was fetched

The FTA does not publish commune-level tax tables after 2018, so the grid comes from the FTA's online calculator. `src/fetch_taxes.py` makes exactly the calls needed and can rebuild the file from any computer with internet access.

The committed snapshot (5 Dec 2026) was collected with the same request, sent from the calculator's own web page in a browser, because our build machine could not reach admin.ch. All 16,389 calls succeeded (first the 10,000 steps, then the 5,000 steps below 100,000, added after the validation showed the 10,000 grid was too coarse in Vaud). The file was checked against the browser data with a checksum over all communal taxes and the sums of all 12 numeric columns (identical).

What the snapshot shows about the FTA's model (useful for the README):
- Federal tax and the social contributions depend only on the salary, not the commune.
- Cantonal tax and cantonal taxable income are the same for every commune of a canton; only the communal tax (and in GE and VS a small personal tax of 25 / 24 CHF, and 6-10 CHF in some VD communes) differs.
- Church tax is 0 everywhere (profile without religion).
- The FTA assumes non-occupational accident insurance of 0.4 % and pension contributions of 3.5 % on the whole salary above the coordination deduction (no upper cap). `src/income.py` uses the same assumptions, and `tests/test_data.py` checks that our social contributions and federal tax match the FTA at every salary step.
