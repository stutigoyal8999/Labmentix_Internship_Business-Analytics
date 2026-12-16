import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import plotly.express as px
import streamlit as st

st.set_page_config(page_title="Tourism Experience Analytics", page_icon="🌴", layout="wide")

BASE = Path(__file__).parent
if not (BASE / "data").exists():      # app.py sits inside an app/ subfolder
    BASE = BASE.parent
DATA = BASE / "data" / "processed"
MODELS = BASE / "models"

MODE_ORDER = ["Couples", "Family", "Friends", "Solo", "Business"]


@st.cache_data
def load_visits():
    df = pd.read_csv(DATA / "tourism_clean_merged.csv", parse_dates=["VisitDate"])
    return df


@st.cache_data
def load_profiles():
    return pd.read_csv(DATA / "attraction_profiles.csv")


@st.cache_resource
def load_recommender():
    return joblib.load(MODELS / "recommender.joblib")


@st.cache_resource
def load_classifier():
    obj = joblib.load(MODELS / "visitmode_classifier.joblib")
    return obj["model"] if isinstance(obj, dict) else obj


@st.cache_data
def load_classifier_meta():
    meta = json.load(open(MODELS / "visitmode_features.json"))
    lookup = json.load(open(MODELS / "visitmode_lookup.json"))
    return meta, lookup


df = load_visits()
profiles = load_profiles()
rec = load_recommender()

st.sidebar.title("🌴 Tourism Analytics")
page = st.sidebar.radio(
    "Go to",
    ["Popular attractions", "Regions and segments", "Recommendations", "Visit-mode prediction"],
)
st.sidebar.caption(
    f"{len(df):,} visits · {df['UserId'].nunique():,} travellers · "
    f"{df['AttractionId'].nunique()} attractions in Indonesia"
)


# ---------------------------------------------------------------- Page 1
if page == "Popular attractions":
    st.title("Popular attractions")
    st.write("Which attractions draw the most visitors, how happy are they, and when do people come?")

    c1, c2 = st.columns(2)
    areas = c1.multiselect("Area", sorted(df["Area"].unique()), default=sorted(df["Area"].unique()))
    types = c2.multiselect("Attraction type", sorted(df["AttractionType"].unique()),
                           default=sorted(df["AttractionType"].unique()))
    view = df[df["Area"].isin(areas) & df["AttractionType"].isin(types)]

    if view.empty:
        st.warning("No visits match these filters. Select at least one area and type.")
        st.stop()

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Visits", f"{len(view):,}")
    k2.metric("Travellers", f"{view['UserId'].nunique():,}")
    k3.metric("Average rating", f"{view['Rating'].mean():.2f} ★")
    k4.metric("Rated 4-5 stars", f"{(view['Rating'] >= 4).mean():.0%}")

    stats = (view.groupby(["Attraction", "AttractionType", "Area"])
                 .agg(Visits=("Rating", "size"), AvgRating=("Rating", "mean"),
                      Latitude=("Latitude", "first"), Longitude=("Longitude", "first"))
                 .reset_index())
    stats["AvgRating"] = stats["AvgRating"].round(2)

    left, right = st.columns(2)
    top_n = left.slider("Attractions to show", 5, 30, 10)
    top = stats.sort_values("Visits", ascending=False).head(top_n).sort_values("Visits")
    fig = px.bar(top, x="Visits", y="Attraction", color="AvgRating", orientation="h",
                 color_continuous_scale="RdYlGn", range_color=(3.3, 4.8),
                 hover_data=["AttractionType", "Area"], title="Most visited attractions (colour = average rating)")
    fig.update_layout(yaxis_title="", height=450)
    left.plotly_chart(fig, width="stretch")

    fig = px.scatter(stats, x="Visits", y="AvgRating", size="Visits", color="Area",
                     hover_name="Attraction", hover_data=["AttractionType"], title="Popularity vs satisfaction")
    fig.add_hline(y=view["Rating"].mean(), line_dash="dot", annotation_text="overall average")
    fig.update_layout(height=450)
    right.plotly_chart(fig, width="stretch")
    st.caption("Attractions in the bottom right are busy but disappointing: the best places to improve.")

    st.subheader("Hotspot map")
    geo = stats.dropna(subset=["Latitude", "Longitude"])
    if geo.empty:
        st.info("No coordinates available for the selected attractions.")
    else:
        # plotly does not centre the map on the data by itself, so I set the centre and zoom
        span = max(geo["Latitude"].max() - geo["Latitude"].min(),
                   geo["Longitude"].max() - geo["Longitude"].min(), 0.2)
        zoom = float(np.clip(np.log2(460 / span), 5, 11))
        centre = dict(lat=float((geo["Latitude"].min() + geo["Latitude"].max()) / 2),
                      lon=float((geo["Longitude"].min() + geo["Longitude"].max()) / 2))
        geo = geo.assign(MarkerSize=geo["Visits"] ** 0.5)   # compresses the size range so quiet places stay visible
        fig = px.scatter_map(geo, lat="Latitude", lon="Longitude", size="MarkerSize", color="AvgRating",
                             color_continuous_scale="RdYlGn", range_color=(3.3, 4.8),
                             hover_name="Attraction", hover_data=["AttractionType", "Visits"],
                             size_max=30, center=centre, zoom=zoom, map_style="open-street-map")
        fig.update_layout(height=520, margin=dict(l=0, r=0, t=0, b=0))
        st.plotly_chart(fig, width="stretch")

    st.subheader("Seasonality and trend")
    t1, t2 = st.columns(2)
    monthly = view.groupby("VisitMonth").size().reset_index(name="Visits")
    fig = px.bar(monthly, x="VisitMonth", y="Visits", title="Visits by month")
    fig.update_xaxes(dtick=1)
    t1.plotly_chart(fig, width="stretch")
    yearly = view.groupby("VisitYear").size().reset_index(name="Visits")
    fig = px.line(yearly, x="VisitYear", y="Visits", markers=True, title="Visits by year")
    t2.plotly_chart(fig, width="stretch")


# ---------------------------------------------------------------- Page 2
elif page == "Regions and segments":
    st.title("Regions and traveller segments")
    st.write("Where do visitors come from, and how do different kinds of travellers behave?")

    users = df.drop_duplicates("UserId")
    known = users[users["Country"] != "Unknown"]

    a, b = st.columns(2)
    n_c = a.slider("Top origin countries", 5, 20, 10)
    countries = known["Country"].value_counts().head(n_c).sort_values().reset_index()
    countries.columns = ["Country", "Travellers"]
    fig = px.bar(countries, x="Travellers", y="Country", orientation="h", title="Top origin countries")
    fig.update_layout(yaxis_title="", height=420)
    a.plotly_chart(fig, width="stretch")

    regions = known[known["Region"] != "Unknown"]["Region"].value_counts().head(10).reset_index()
    regions.columns = ["Region", "Travellers"]
    fig = px.treemap(regions, path=["Region"], values="Travellers", title="Where travellers come from (regions)")
    fig.update_layout(height=420)
    b.plotly_chart(fig, width="stretch")

    st.subheader("Visit-mode mix by continent")
    mix = (df[df["Continent"].notna()].groupby(["Continent", "VisitMode"]).size()
             .reset_index(name="Visits"))
    mix["Share"] = mix["Visits"] / mix.groupby("Continent")["Visits"].transform("sum")
    fig = px.bar(mix, x="Continent", y="Share", color="VisitMode", barmode="stack",
                 category_orders={"VisitMode": MODE_ORDER}, title="How each continent travels")
    fig.update_yaxes(tickformat=".0%")
    st.plotly_chart(fig, width="stretch")

    st.subheader("Segment explorer")
    st.write("Pick a type of traveller to see where they go and where they come from.")
    mode = st.selectbox("Visit mode", MODE_ORDER)
    seg = df[df["VisitMode"] == mode]
    s1, s2, s3 = st.columns(3)
    s1.metric("Visits", f"{len(seg):,}")
    s2.metric("Average rating", f"{seg['Rating'].mean():.2f} ★")
    s3.metric("Share of all visits", f"{len(seg) / len(df):.1%}")

    p, q = st.columns(2)
    top_att = seg["Attraction"].value_counts(normalize=True).head(5).sort_values().reset_index()
    top_att.columns = ["Attraction", "Share"]
    fig = px.bar(top_att, x="Share", y="Attraction", orientation="h", title=f"Favourite attractions: {mode}")
    fig.update_xaxes(tickformat=".0%")
    fig.update_layout(yaxis_title="")
    p.plotly_chart(fig, width="stretch")

    top_cty = (seg[seg["Country"] != "Unknown"]["Country"].value_counts(normalize=True)
                  .head(5).sort_values().reset_index())
    top_cty.columns = ["Country", "Share"]
    fig = px.bar(top_cty, x="Share", y="Country", orientation="h", title=f"Main origin countries: {mode}")
    fig.update_xaxes(tickformat=".0%")
    fig.update_layout(yaxis_title="")
    q.plotly_chart(fig, width="stretch")
    if mode == "Business":
        st.caption("Business travellers are only about 1% of visits, so treat these shares with caution.")


# ---------------------------------------------------------------- Page 3
elif page == "Recommendations":
    st.title("Where should I go next?")
    st.write("Tell me about yourself and I will rank the 30 attractions for you.")

    item_names = list(rec["item_names"])
    name_to_idx = {n: i for i, n in enumerate(item_names)}
    countries = sorted(rec["country_share"].keys())

    def zscore(a):
        return (a - a.mean()) / (a.std() + 1e-9)

    def recommend(visited, country, mode, n):
        if not visited:
            cs = rec["country_share"].get(country, rec["base_share"])
            ms = rec["mode_share"].get(mode, rec["base_share"])
            score = (cs + ms) / 2
            method = "Popularity among travellers from your country and with your visit mode"
        else:
            b = np.zeros(len(item_names))
            b[[name_to_idx[v] for v in visited]] = 1
            prof = b @ rec["content"]
            norm = np.linalg.norm(prof)
            ct = (prof / (norm if norm else 1)) @ rec["content"].T
            score = (zscore(rec["pop"]) + rec["w_cf"] * zscore(b @ rec["S"])
                     + rec["w_content"] * zscore(ct))
            method = "Hybrid of popularity, travellers who visited the same places, and attraction type"
        score = np.where(np.isin(np.arange(len(item_names)), [name_to_idx[v] for v in visited]), -np.inf, score)
        order = np.argsort(-score, kind="stable")[:n]
        out = pd.DataFrame({"Attraction": [item_names[i] for i in order]})
        out = out.merge(profiles[["Attraction", "AttractionType", "Area", "Visits", "AvgRating"]],
                        on="Attraction", how="left")
        out.insert(0, "Rank", range(1, len(out) + 1))
        return out, method

    c1, c2, c3 = st.columns(3)
    country = c1.selectbox("Your country", countries,
                           index=countries.index("Australia") if "Australia" in countries else 0)
    mode = c2.selectbox("Travelling as", MODE_ORDER)
    n = c3.slider("How many suggestions", 3, 10, 5)
    visited = st.multiselect("Attractions you have already visited (optional)", item_names)

    result, method = recommend(visited, country, mode, n)
    st.caption(f"Method used: {method}.")

    for _, row in result.iterrows():
        with st.container(border=True):
            left, right = st.columns([4, 1])
            left.markdown(f"**{row['Rank']}. {row['Attraction']}**  \n"
                          f"{row['AttractionType']} · {row['Area']}")
            right.metric("Avg rating", f"{row['AvgRating']:.2f} ★")

    st.download_button("Download my list (CSV)", result.to_csv(index=False), "my_recommendations.csv")


# ---------------------------------------------------------------- Page 4
elif page == "Visit-mode prediction":
    st.title("Predict the visit mode")
    st.write("Describe a visit and the model estimates whether it is a Couples, Family, Friends, "
             "Solo or Business trip.")

    if not (MODELS / "visitmode_lookup.json").exists():
        st.error("The file models/visitmode_lookup.json is missing. Run the last cell of "
                 "04_classification.ipynb to create it, then reload this page.")
        st.stop()

    meta, lookup = load_classifier_meta()
    model = load_classifier()
    features, classes = meta["features"], meta["classes"]

    c1, c2 = st.columns(2)
    country = c1.selectbox("Visitor's country", sorted(lookup["countries"]),
                           index=sorted(lookup["countries"]).index("Australia"))
    attraction = c2.selectbox("Attraction", sorted(lookup["attractions"]))

    d1, d2 = st.columns(2)
    years = sorted(int(y) for y in lookup["years"])
    year = d1.select_slider("Visit year", options=years, value=2019 if 2019 in years else years[-1])
    month = d2.select_slider("Visit month", options=list(range(1, 13)), value=8)

    with st.expander("Has this traveller visited before? (optional, improves the prediction)"):
        st.caption("Enter how many earlier visits of each type this traveller has made.")
        hcols = st.columns(5)
        prev = {m: hcols[i].number_input(m, min_value=0, max_value=20, value=0, step=1)
                for i, m in enumerate(classes)}

    n_prev = sum(prev.values())
    row = dict.fromkeys(features, 0.0)
    row.update(lookup["countries"][country])
    row.update(lookup["attractions"][attraction])
    row.update(lookup["months"][str(month)])
    row.update(lookup["years"][str(year)])
    row.update({"VisitYear": year, "VisitMonth": month,
                "UserVisitCount": n_prev + 1, "IsRepeatVisitor": int(n_prev > 0),
                "UserPrev_Visits": n_prev})
    for m in classes:
        row[f"UserPrev_{m}"] = prev[m] / n_prev if n_prev else 0.0

    X = pd.DataFrame([row])[features].astype(float)
    proba = model.predict_proba(X)[0]
    best = int(np.argmax(proba))
    order = np.argsort(-proba)

    st.subheader(f"Most likely: {classes[best]} ({proba[best]:.0%})")
    st.write(f"Second most likely: {classes[order[1]]} ({proba[order[1]]:.0%}).")

    chart = pd.DataFrame({"Visit mode": classes, "Probability": proba})
    fig = px.bar(chart, x="Probability", y="Visit mode", orientation="h",
                 color=(chart["Visit mode"] == classes[best]).map({True: "Predicted", False: "Other"}),
                 color_discrete_map={"Predicted": "#1f77b4", "Other": "#b0b7c3"},
                 category_orders={"Visit mode": classes[::-1]}, title="Probability of each visit mode")
    fig.update_xaxes(tickformat=".0%", range=[0, 1])
    fig.update_layout(showlegend=False, height=330, yaxis_title="")
    st.plotly_chart(fig, width="stretch")

    st.caption("On unseen visits this model is right about 59% of the time. Couples is the easiest "
               "to spot; Business is rare (about 1% of visits) and the hardest. A traveller's earlier "
               "visits are the strongest clue, so fill them in when you know them.")