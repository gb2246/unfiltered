"""
Topic discovery: find what people talk about without being told what to look for.

The aspect patterns in label.py only find topics I thought of in advance (shade, price...).
This finds the rest, such as "smells like vanilla" or "broke in my bag".

Main path: BERTopic. Sentence embeddings (multilingual MiniLM, so Hinglish works) are
reduced with UMAP and clustered with HDBSCAN, and each cluster is described by its most
distinctive words (class-based TF-IDF).
Fallback when BERTopic isn't installed: TF-IDF + NMF (non-negative matrix factorisation).

Writes site/data/topics.json:
  topics      every topic: words, size, how positive or negative it is, an example comment
  by_product  for each product, the topics that are unusually common for it (lift)
"""
import re

import numpy as np
import pandas as pd
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, CountVectorizer, TfidfVectorizer

EMBED_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
MAX_DOCS = 20000
MIN_TOPIC = 40
# words that say nothing about the product, in English, Hinglish and YouTube talk
EXTRA_STOP = """
hai hain ka ki ke ko se me mein bhi ye yeh wo woh aur nahi na toh to tha thi kya kar karo kr ho hota hoti
bhai yaar di didi ji plz pls please mam maam ma'am sis girl guys video videos channel subscribe like likes
comment comments watch watching just really thank thanks thankyou omg wow lol haha ur u im it's i'm don't
dont can't cant got get gonna wanna use used using want need know think make makes made look looks looking
one also even still much many way thing things lot lots good great nice love loved loving best amazing
beautiful pretty cute awesome so very soo sooo yes yeah ok okay
don did does doesn didn you're tell share actually definitely real try trying absolutely gorgeous
""".split()
STOP = sorted(set(ENGLISH_STOP_WORDS) | set(EXTRA_STOP))
TOKEN = r"(?u)\b[a-zA-Z][a-zA-Z']{2,}\b"


def _docs(c):
    d = c[c["text"].str.len().between(20, 400)]
    if len(d) > MAX_DOCS:
        d = d.sample(MAX_DOCS, random_state=0)
    return d.reset_index(drop=True)


def _bertopic(texts):
    from bertopic import BERTopic
    from bertopic.representation import KeyBERTInspired
    vec = CountVectorizer(stop_words=STOP, token_pattern=TOKEN, ngram_range=(1, 2), min_df=5)
    model = BERTopic(embedding_model=EMBED_MODEL, vectorizer_model=vec, min_topic_size=MIN_TOPIC,
                     representation_model=KeyBERTInspired(), calculate_probabilities=False, verbose=True)
    topics, _ = model.fit_transform(texts)
    topics = model.reduce_outliers(texts, topics, strategy="c-tf-idf", threshold=0.1)
    words = {t: [w for w, _ in model.get_topic(t)][:6] for t in set(topics) if t != -1}
    return np.array(topics), words, "BERTopic (multilingual MiniLM + UMAP + HDBSCAN)"


def _nmf(texts, k=24):
    from sklearn.decomposition import NMF
    vec = TfidfVectorizer(stop_words=STOP, token_pattern=TOKEN, ngram_range=(1, 2), min_df=8, max_df=0.3)
    X = vec.fit_transform(texts)
    nmf = NMF(n_components=k, random_state=0, init="nndsvda", max_iter=400)
    W = nmf.fit_transform(X)
    vocab = np.array(vec.get_feature_names_out())
    words = {t: vocab[np.argsort(-row)][:6].tolist() for t, row in enumerate(nmf.components_)}
    topics = np.where(W.max(axis=1) > 0.02, W.argmax(axis=1), -1)
    return topics, words, "TF-IDF + NMF (fallback)"


def _clean_words(ws):
    """Drop words that repeat inside a longer phrase ('shade', 'shade range' -> 'shade range')."""
    out = []
    for w in ws:
        if any(w != o and (w in o.split()) for o in ws):
            continue
        if w not in out:
            out.append(w)
    return out[:4]


def _example(g):
    g = g[g["text"].str.len().between(25, 140) & ~g["text"].str.contains(r"https?://|@", regex=True)]
    if not len(g):
        return None
    return g.sort_values("likes", ascending=False)["text"].iat[0]


def build(comments, product_col="product"):
    d = _docs(comments)
    try:
        topics, words, method = _bertopic(d["text"].tolist())
    except Exception as e:  # not installed or no model download: still produce topics
        print("BERTopic unavailable, using NMF:", str(e)[:120])
        topics, words, method = _nmf(d["text"].tolist())
    d["topic"] = topics
    d = d[d["topic"] != -1]

    out = []
    for t, g in d.groupby("topic"):
        if len(g) < MIN_TOPIC or t not in words:
            continue
        op = g[g["sentiment"].isin(["Positive", "Negative", "Mixed"])]
        pos = (op["sentiment"] == "Positive").mean() * 100 if len(op) else None
        neg = (op["sentiment"] == "Negative").mean() * 100 if len(op) else None
        ws = _clean_words(words[t])
        out.append({"id": int(t), "words": ws, "label": ", ".join(ws[:3]), "size": int(len(g)),
                    "share": round(100 * len(g) / len(d), 1),
                    "positive_pct": None if pos is None else round(pos, 1),
                    "negative_pct": None if neg is None else round(neg, 1),
                    "example": _example(g)})
    out.sort(key=lambda r: -r["size"])
    keep = {r["id"] for r in out}
    base = d[d["topic"].isin(keep)]["topic"].value_counts(normalize=True)

    by_product = {}
    if product_col in d:
        for p, g in d[d["topic"].isin(keep)].groupby(product_col):
            if len(g) < 60:
                continue
            share = g["topic"].value_counts(normalize=True)
            rows = []
            for t, s in share.items():
                n = int((g["topic"] == t).sum())
                if n < 8 or s < 0.03:
                    continue
                rows.append({"id": int(t), "share": round(100 * s, 1), "lift": round(s / base[t], 2), "n": n})
            rows.sort(key=lambda r: -(r["lift"] * r["share"]))
            by_product[p] = rows[:5]
    for r in out:
        r["top_products"] = sorted(((p, x["lift"]) for p, xs in by_product.items() for x in xs if x["id"] == r["id"]),
                                   key=lambda z: -z[1])[:3]
        r["top_products"] = [p for p, _ in r["top_products"]]
    return {"method": method, "docs": int(len(d)), "topics": out, "by_product": by_product}
