"""Where in Romandie do I keep the most money each month?

Run from the repository root:

    streamlit run app/streamlit_app.py

The app only reads data/processed/income.db (built by src/build_db.py). It never
touches the internet or the raw files.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src import db, geo, income  # noqa: E402

GEOJSON = ROOT / "data" / "raw" / "communes_2026.geojson"
AGE_CLASSES = {"26 and older": "AKL-ERW", "19 to 25": "AKL-JUG"}
CANTON_NAMES = {"GE": "Geneva", "VD": "Vaud", "NE": "Neuchâtel", "JU": "Jura",
                "FR": "Fribourg (French-speaking)", "VS": "Valais (French-speaking)",
                "BE": "Bernese Jura"}

st.set_page_config(page_title="Disposable income in Romandie", layout="wide")


# ---------------------------------------------------------------------------
# Data (cached: read once per session)
# ---------------------------------------------------------------------------

def connection():
    return db.connect()


@st.cache_data
def grid_limits() -> tuple[int, int]:
    g = db.query(connection(), "tax_grid_all")
    return int(g["gross_chf"].min()), int(g["gross_chf"].max())


@st.cache_data
def franchises(age_class: str) -> list[int]:
    return db.query(connection(), "franchise_options", age_class=age_class)["franchise"].tolist()


@st.cache_data
def meta() -> dict[str, str]:
    return dict(db.query(connection(), "build_meta").values)


@st.cache_data
def geojson() -> dict:
    raw = json.loads(GEOJSON.read_text(encoding="utf-8"))
    return geo.geojson_lv95_to_wgs84(raw)


@st.cache_data
def ranking(gross: float, rent: float, age_class: str, franchise: int, stat: str) -> pd.DataFrame:
    return db.rank_communes(connection(), gross, rent, age_class=age_class,
                            franchise=franchise, stat=stat)


def chf(x: float) -> str:
    return f"CHF {x:,.0f}".replace(",", "'")


# ---------------------------------------------------------------------------
# Inputs
# ---------------------------------------------------------------------------

try:
    lo, hi = grid_limits()
except FileNotFoundError:
    st.error("The database is missing. Build it first: `python src/build_db.py`")
    st.stop()
except Exception as e:  # e.g. built with --skip-tax
    st.error(f"The database cannot be used: {e}")
    st.stop()

st.title("Where in Romandie do I keep the most money each month?")
st.caption("Monthly disposable income = (gross salary − social contributions − income tax) / 12 "
           "− health insurance premium − rent. Single person, no children, salaried, no church tax.")

with st.sidebar:
    st.header("Your situation")
    gross = st.number_input("Gross salary (CHF per year)", min_value=lo, max_value=hi,
                            value=80_000, step=1_000,
                            help=f"Tax data exists from CHF {lo:,} to CHF {hi:,} per year.")
    rent = st.number_input("Rent (CHF per month)", min_value=0, max_value=10_000,
                           value=1_500, step=50,
                           help="Your own rent. The same amount is used in every commune.")
    age_label = st.radio("Age", list(AGE_CLASSES), horizontal=True)
    age_class = AGE_CLASSES[age_label]
    options = franchises(age_class)
    franchise = st.select_slider("Health insurance deductible (CHF per year)", options=options,
                                 value=2_500 if 2_500 in options else options[-1])
    stat_label = st.radio("Health insurance premium", ["Median insurer", "Cheapest insurer"],
                          horizontal=True)
    stat = "median" if stat_label == "Median insurer" else "min"
    cantons = st.multiselect("Cantons", list(CANTON_NAMES), default=list(CANTON_NAMES),
                             format_func=lambda c: f"{c} · {CANTON_NAMES[c]}")

    st.divider()
    st.subheader("Data")
    m = meta()
    st.markdown(
        "- **Income tax 2026:** FTA tax calculator (federal, cantonal, communal)\n"
        "- **Health premiums 2026:** FOPH, standard model, without accident cover\n"
        "- **Communes:** 2026 boundaries (swisstopo)\n"
        f"- Database built {m.get('built_at_utc', '?')[:10]}")
    st.caption("Estimates for one standard profile. Real deductions (3rd pillar, commuting, meals), "
               "church tax and wealth tax are left out. Rent is your input. See README for limits.")

df = ranking(float(gross), float(rent), age_class, int(franchise), stat)
df = df[df["canton"].isin(cantons)].reset_index(drop=True)
if df.empty:
    st.warning("Choose at least one canton.")
    st.stop()
df["rank"] = df.index + 1

# ---------------------------------------------------------------------------
# Headline
# ---------------------------------------------------------------------------

best, worst = df.iloc[0], df.iloc[-1]
c1, c2, c3 = st.columns(3)
c1.metric("Best commune", best["name"], f"{chf(best['disposable'])} per month", delta_color="off")
c2.metric("Lowest", worst["name"], f"{chf(worst['disposable'])} per month", delta_color="off")
c3.metric("Gap per year", chf(12 * (best["disposable"] - worst["disposable"])))

negative = int((df["disposable"] < 0).sum())
if df["rent_exceeds_net"].any():
    st.warning(f"With a rent of {chf(rent)} per month, rent is higher than your net salary in "
               f"{int(df['rent_exceeds_net'].sum())} commune(s).")
elif negative:
    st.warning(f"Nothing is left at the end of the month in {negative} commune(s): "
               "premium and rent are higher than your net salary there.")

tab_map, tab_table, tab_detail, tab_compare = st.tabs(
    ["Map", "Ranking", "One commune in detail", "Compare communes"])

# ---------------------------------------------------------------------------
# Map
# ---------------------------------------------------------------------------

with tab_map:
    fig = px.choropleth_map(
        df, geojson=geojson(), locations="bfs_nr", featureidkey="properties.bfs_nr",
        color="disposable", color_continuous_scale="Viridis",
        hover_name="name",
        hover_data={"bfs_nr": False, "canton": True, "disposable": ":,.0f",
                    "tax": ":,.0f", "premium": ":,.0f"},
        labels={"disposable": "Left per month (CHF)", "tax": "Tax per month",
                "premium": "Premium per month", "canton": "Canton"},
        map_style="carto-positron", center={"lat": 46.55, "lon": 6.75}, zoom=7.3,
        opacity=0.8, height=620)
    fig.update_layout(margin={"l": 0, "r": 0, "t": 0, "b": 0})
    st.plotly_chart(fig, width="stretch")
    st.caption("Same salary and rent everywhere: the colours show only the effect of where you live "
               "(tax and health premium).")

# ---------------------------------------------------------------------------
# Ranking
# ---------------------------------------------------------------------------

with tab_table:
    show = df[["rank", "name", "canton", "disposable", "net_salary", "tax", "premium", "social"]].rename(
        columns={"rank": "Rank", "name": "Commune", "canton": "Canton",
                 "disposable": "Left per month", "net_salary": "Net salary per month",
                 "tax": "Income tax per month", "premium": "Health premium per month",
                 "social": "Social contributions per month"})
    money = [c for c in show.columns if "month" in c]
    st.dataframe(show, hide_index=True, width="stretch", height=560,
                 column_config={c: st.column_config.NumberColumn(c, format="CHF %.0f") for c in money})
    st.download_button("Download this table (CSV)", show.to_csv(index=False).encode("utf-8"),
                       file_name="disposable_income_ranking.csv", mime="text/csv")

# ---------------------------------------------------------------------------
# Detail
# ---------------------------------------------------------------------------

def waterfall(row: pd.Series) -> go.Figure:
    steps = [("Gross salary", row["social"] + row["tax"] + row["net_salary"], "absolute"),
             ("Social contributions", -row["social"], "relative"),
             ("Income tax", -row["tax"], "relative"),
             ("Health premium", -row["premium"], "relative"),
             ("Rent", -row["rent"], "relative"),
             ("Left", row["disposable"], "total")]
    fig = go.Figure(go.Waterfall(
        x=[s[0] for s in steps], y=[s[1] for s in steps], measure=[s[2] for s in steps],
        text=[chf(abs(s[1])) for s in steps], textposition="outside"))
    fig.update_layout(yaxis_title="CHF per month", showlegend=False, height=430,
                      margin={"t": 30})
    return fig


with tab_detail:
    pick = st.selectbox("Commune", df["name"].tolist(), index=0)
    row = df[df["name"] == pick].iloc[0]
    st.plotly_chart(waterfall(row), width="stretch")
    st.markdown(
        f"**{row['name']}** ({row['canton']}) ranks **{int(row['rank'])} of {len(df)}**. "
        f"Each month: income tax {chf(row['tax'])}, health premium {chf(row['premium'])}, "
        f"social contributions {chf(row['social'])}.")

# ---------------------------------------------------------------------------
# Compare
# ---------------------------------------------------------------------------

with tab_compare:
    default = [df.iloc[0]["name"], df.iloc[len(df) // 2]["name"], df.iloc[-1]["name"]]
    chosen = st.multiselect("Choose 2 or 3 communes", df["name"].tolist(), default=default,
                            max_selections=3)
    if len(chosen) >= 2:
        sub = df[df["name"].isin(chosen)].set_index("name").loc[chosen]
        parts = pd.DataFrame({"Income tax": sub["tax"], "Health premium": sub["premium"],
                              "Left": sub["disposable"].clip(lower=0)})
        fig = px.bar(parts, orientation="h", labels={"value": "CHF per month", "name": "",
                                                     "variable": ""}, height=320)
        fig.update_layout(legend_orientation="h", margin={"t": 10})
        st.plotly_chart(fig, width="stretch")
        a, b = sub.iloc[0], sub.iloc[-1]
        st.markdown(f"Living in **{a.name}** instead of **{b.name}** leaves you "
                    f"**{chf(abs(a['disposable'] - b['disposable']) * 12)} per year** "
                    f"{'more' if a['disposable'] >= b['disposable'] else 'less'}.")
    else:
        st.info("Choose at least two communes.")
