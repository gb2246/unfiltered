"""
Turn labelled comments into the small JSON files the website shows.

Only aggregates and a few short, anonymous example comments leave this step: raw comment
data is not published (YouTube API rules limit storing it).

Writes site/data/{summary,brands,products,findings,rhode_timeline}.json
"""
import json
import re
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from moderation import is_quotable

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site/data"

ASPECTS = ["shade", "price", "texture", "longevity", "skin", "packaging", "dupe", "creator", "trust"]
ASPECT_NAMES = {"shade": "Shade / colour", "price": "Price / value", "texture": "Texture / finish",
                "longevity": "Longevity / wear", "skin": "Skin effect", "packaging": "Packaging / scent",
                "dupe": "Dupes / alternatives", "creator": "About the creator", "trust": "Sponsorship / trust"}
OPINION = ["Positive", "Negative", "Mixed"]
DUPE_BRANDS = ["e.l.f.", "elf", "nyx", "maybelline", "lakme", "wet n wild", "milani", "colourpop",
               "essence", "makeup revolution", "revolution", "l'oreal", "loreal", "mac", "nykaa",
               "sugar", "swiss beauty", "kay beauty", "vaseline", "aquaphor", "burt's bees",
               "laneige", "summer fridays", "rhode", "fenty", "rare beauty", "dior", "glossier",
               "charlotte tilbury", "huda", "benefit", "mars", "insight", "faces canada",
               "minimalist", "the ordinary", "cerave", "dot and key", "plum"]
EVENTS = [{"date": "2025-05-28", "label": "e.l.f. Beauty agrees to buy Rhode"},
          {"date": "2025-09-01", "label": "Rhode launches at Sephora (Sept 2025)"}]
MIN_COMMENTS = 80  # below this a card is marked "low data"


def hype(df):
    """Share of opinionated comments that are positive (0-100)."""
    op = df["sentiment"].isin(OPINION)
    return float(100 * (df.loc[op, "sentiment"] == "Positive").mean()) if op.any() else np.nan


def cluster_ci(df, stat=hype, reps=400, seed=0):
    """95% interval that resamples whole videos (comments on one video are alike)."""
    vids = df["video_id"].unique()
    if len(vids) < 3:
        return [None, None]
    groups = {v: g for v, g in df.groupby("video_id")}
    rng = np.random.default_rng(seed)
    vals = []
    for _ in range(reps):
        pick = rng.choice(vids, len(vids))
        vals.append(stat(pd.concat([groups[v] for v in pick])))
    vals = [v for v in vals if not np.isnan(v)]
    return [round(float(np.percentile(vals, 2.5)), 1), round(float(np.percentile(vals, 97.5)), 1)] if vals else [None, None]


def quotes(df, sentiment, n=3):
    ok = df[(df["sentiment"] == sentiment) & df["text"].str.len().between(25, 220)
            & df["language"].isin(["en", "hinglish"]) & ~df["asp_creator"]
            & df[[f"asp_{a}" for a in ASPECTS[:6]]].any(axis=1)]  # about the product, not the video
    ok = ok[ok["text"].map(is_quotable)]  # no swearing or remarks about the creator's looks
    ok = ok.sort_values("likes", ascending=False).drop_duplicates("text").head(n)
    return [{"text": t, "likes": int(l)} for t, l in zip(ok["text"], ok["likes"].fillna(0))]


def dupes(df, own):
    own_l = own.lower()
    counts = {}
    for t in df.loc[df["asp_dupe"], "text"].str.lower():
        for b in DUPE_BRANDS:
            if b in own_l or own_l.startswith(b):
                continue
            if re.search(rf"(?<![a-z]){re.escape(b)}(?![a-z])", t):
                key = "e.l.f." if b in ("elf", "e.l.f.") else ("L'Oréal" if "oreal" in b else b.title())
                counts[key] = counts.get(key, 0) + 1
    return [{"brand": k, "mentions": v} for k, v in sorted(counts.items(), key=lambda x: -x[1])[:5]]


def tiles(df, n=64, seed=0):
    """A sample of short comments for the mosaic: one tile per comment, coloured by sentiment."""
    ok = df[df["text"].str.len().between(8, 140) & df["language"].isin(["en", "hinglish"])]
    ok = ok[ok["text"].map(is_quotable)]
    if ok.empty:
        return []
    take = ok.sample(min(n, len(ok)), random_state=seed)
    code = {"Positive": "pos", "Negative": "neg", "Mixed": "mix", "Neutral": "neu"}
    return [{"t": t, "s": code.get(s, "neu")} for t, s in zip(take["text"], take["sentiment"])]


def card(df, name, kind):
    n = len(df)
    shares = df["sentiment"].value_counts(normalize=True).mul(100).round(1).to_dict()
    aspects = []
    for a in ASPECTS:
        m = df[f"asp_{a}"]
        if m.sum() == 0:
            continue
        sub = df[m]
        aspects.append({"key": a, "name": ASPECT_NAMES[a],
                        "mention_pct": round(100 * m.mean(), 1), "mentions": int(m.sum()),
                        "positive_pct": round(100 * (sub["sentiment"] == "Positive").mean(), 1),
                        "negative_pct": round(100 * (sub["sentiment"] == "Negative").mean(), 1)})
    aspects.sort(key=lambda x: -x["mention_pct"])
    spons = {}
    for label, g in (("Sponsored", df[df["is_sponsored"]]), ("Organic", df[~df["is_sponsored"]])):
        if len(g) >= 30:
            spons[label] = {"hype": round(hype(g), 1), "comments": int(len(g))}
    return {"name": name, "kind": kind, "comments": int(n), "videos": int(df["video_id"].nunique()),
            "low_data": bool(n < MIN_COMMENTS), "hype": round(hype(df), 1), "hype_ci": cluster_ci(df),
            "sentiment_pct": {k: shares.get(k, 0.0) for k in ["Positive", "Mixed", "Neutral", "Negative"]},
            "questions_pct": round(100 * df["is_question"].mean(), 1),
            "aspects": aspects, "loves": quotes(df, "Positive"), "complaints": quotes(df, "Negative"),
            "dupes": dupes(df, name), "sponsored_vs_organic": spons,
            "tiles": tiles(df),
            "market": df["market"].mode().iat[0] if len(df) else None}


def product_name(q):
    q = re.sub(r"\b(review|honest|worth the hype|viral products)\b", "", q, flags=re.I)
    return re.sub(r"\s+", " ", q).strip().title().replace("Elf ", "e.l.f. ")


def group_stats(df, col, order=None):
    out = []
    for val, g in df.groupby(col):
        if len(g) < 100:
            continue
        out.append({"group": str(val), "comments": int(len(g)), "videos": int(g["video_id"].nunique()),
                    "hype": round(hype(g), 1), "hype_ci": cluster_ci(g),
                    "trust_talk_pct": round(100 * g["asp_trust"].mean(), 1),
                    "creator_talk_pct": round(100 * g["asp_creator"].mean(), 1),
                    "product_talk_pct": round(100 * g[[f"asp_{a}" for a in ASPECTS[:7]]].any(axis=1).mean(), 1),
                    "questions_pct": round(100 * g["is_question"].mean(), 1)})
    if order:
        out.sort(key=lambda r: order.index(r["group"]) if r["group"] in order else 99)
    return out


def write(name, obj):
    SITE.mkdir(parents=True, exist_ok=True)
    (SITE / f"{name}.json").write_text(json.dumps(obj, ensure_ascii=False, indent=1), encoding="utf-8")


def build(comments, videos, model_name, metrics=None):
    c = comments
    c["is_sponsored"] = c["is_sponsored"].astype(bool)
    brands = [card(g, b, "brand") for b, g in c[c["brand"] != "Multi"].groupby("brand")]
    brands.sort(key=lambda x: -x["comments"])
    vq = videos[["video_id", "query"]]
    cq = c.merge(vq, on="video_id", how="left")
    import timeseries
    products = []
    for q, g in cq.groupby("query"):
        if len(g) >= 40:
            cd = card(g, product_name(q), "product")
            try:
                cd["timeline"] = timeseries.series(g)
            except Exception as e:
                print("timeline failed:", q, e)
            products.append(cd)
    products.sort(key=lambda x: -x["comments"])
    try:  # topic discovery is a bonus: never let it break the nightly build
        import topics
        cq["product"] = cq["query"].map(lambda q: product_name(q) if isinstance(q, str) else None)
        write("topics", topics.build(cq))
    except Exception as e:
        print("topics failed:", e)
    try:  # brand map: dupe network + Girvan–Newman communities
        import graphs
        g = graphs.build(c)
        if g:
            write("graph", g)
    except Exception as e:
        print("graph failed:", e)

    c["sponsorship_simple"] = np.where(c["is_sponsored"], "Sponsored / gifted / affiliate", "Organic")
    findings = {
        "sponsorship": group_stats(c, "sponsorship_simple"),
        "sponsorship_detail": group_stats(c, "sponsorship", ["Organic", "Affiliate link", "Gifted", "Paid / #ad"]),
        "influencer_tier": group_stats(c, "influencer_tier", ["Nano (<10K)", "Micro (10K–100K)", "Mid (100K–1M)", "Mega (1M+)"]),
        "format": group_stats(c, "format", ["Short", "Long video"]),
        "market": group_stats(c, "market", ["India", "Global"]),
        "aspect_overall": [{"key": a, "name": ASPECT_NAMES[a], "mention_pct": round(100 * c[f"asp_{a}"].mean(), 1)}
                           for a in ASPECTS],
        "aspect_by_market": {m: {a: round(100 * g[f"asp_{a}"].mean(), 1) for a in ASPECTS}
                             for m, g in c.groupby("market")},
    }
    r = c[c["brand"] == "Rhode"].copy()
    r["week"] = r["published_at"].dt.tz_convert(None).dt.to_period("M").dt.start_time
    timeline = [{"month": d.strftime("%Y-%m"), "comments": int(len(g)), "hype": round(hype(g), 1)}
                for d, g in r.groupby("week") if len(g) >= 20]
    summary = {"updated": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
               "comments": int(len(c)), "videos": int(c["video_id"].nunique()),
               "brands": int(c.loc[c["brand"] != "Multi", "brand"].nunique()),
               "date_from": c["published_at"].min().strftime("%Y-%m-%d"),
               "date_to": c["published_at"].max().strftime("%Y-%m-%d"),
               "sentiment_model": model_name, "model_metrics": metrics or {},
               "hype_overall": round(hype(c), 1)}
    write("summary", summary)
    write("brands", brands)
    write("products", products)
    write("findings", findings)
    write("rhode_timeline", {"months": timeline, "events": EVENTS})
    return summary
