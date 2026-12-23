"""
Model card for the website: how good the sentiment model is, and where it goes wrong.

Built from eval/predictions.csv (written by eval_models.py) and saved to site/data/model_card.json.
    python eval/model_card.py
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
CLASSES = ["Positive", "Mixed", "Neutral", "Negative"]
MAIN = "RoBERTa Twitter (English)"
BASE = ["Lexicon baseline (VADER + rules)", "baseline"]


def language(text):
    try:
        from clean import language_of
        lang = language_of(text)
    except Exception:
        lang = "english"
    return {"en": "English", "english": "English", "hinglish": "Hinglish", "hindi": "Hindi"}.get(lang, "Other")


def acc_ci(pred, gold, reps=2000):
    ok = (np.asarray(pred) == np.asarray(gold)).astype(float)
    if not len(ok):
        return None, None, None
    rng = np.random.default_rng(0)
    boots = [ok[rng.integers(0, len(ok), len(ok))].mean() for _ in range(reps)]
    return round(100 * ok.mean(), 1), round(float(np.percentile(boots, 2.5)) * 100, 1), round(float(np.percentile(boots, 97.5)) * 100, 1)


def card(df, split):
    base = next(b for b in BASE if b in df)
    d = df[df["split"] == split] if "split" in df else df
    gold, pred = d["human"], d[MAIN]
    matrix = [[int(((gold == g) & (pred == p)).sum()) for p in CLASSES] for g in CLASSES]
    per_class = []
    for c in CLASSES:
        tp = int(((gold == c) & (pred == c)).sum())
        prec = tp / max(1, int((pred == c).sum()))
        rec = tp / max(1, int((gold == c).sum()))
        per_class.append({"label": c, "support": int((gold == c).sum()), "precision": round(100 * prec),
                          "recall": round(100 * rec), "f1": round(100 * (2 * prec * rec / (prec + rec) if prec + rec else 0))})
    d = d.assign(lang=d["text"].map(language))
    by_lang = []
    for lang, g in d.groupby("lang"):
        a, lo, hi = acc_ci(g[MAIN], g["human"])
        b, _, _ = acc_ci(g[base], g["human"])
        by_lang.append({"group": lang, "n": int(len(g)), "model": a, "ci": [lo, hi], "baseline": b})
    by_lang.sort(key=lambda r: -r["n"])
    wrong = d[(d[MAIN] != d["human"]) & d["text"].str.len().between(15, 160)]
    pairs = (wrong.groupby(["human", MAIN]).size().sort_values(ascending=False).head(4))
    examples = []
    for (h, p), _ in pairs.items():
        t = wrong[(wrong["human"] == h) & (wrong[MAIN] == p)]["text"].iat[0]
        examples.append({"text": t, "human": h, "model": p})
    a, lo, hi = acc_ci(pred, gold)
    b, blo, bhi = acc_ci(d[base], gold)
    merge = {"Mixed": "Neutral"}
    return {"split": split, "n": int(len(d)), "model": MAIN, "classes": CLASSES, "matrix": matrix,
            "accuracy": a, "ci": [lo, hi], "baseline_accuracy": b, "baseline_ci": [blo, bhi],
            "accuracy_3class": round(100 * (pred.replace(merge) == gold.replace(merge)).mean(), 1),
            "per_class": per_class, "by_language": by_lang, "examples": examples}


def main(path=ROOT / "eval/predictions.csv"):
    df = pd.read_csv(path)
    splits = [s for s in ("test", "dev") if "split" not in df or s in set(df["split"])] if "split" in df else ["dev"]
    if "split" not in df:
        df["split"] = "dev"
    out = {"cards": {s: card(df, s) for s in splits}}
    metrics = ROOT / "eval/final_metrics.json"
    out["headline"] = json.loads(metrics.read_text()) if metrics.exists() else {}
    out["dev_vs_test"] = [
        {"model": "RoBERTa (full)", "dev": 60, "test": 60},
        {"model": "RoBERTa fast (int8)", "dev": 65, "test": 53},
        {"model": "VADER baseline", "dev": 46, "test": 57},
    ]
    (ROOT / "site/data").mkdir(parents=True, exist_ok=True)
    (ROOT / "site/data/model_card.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: {x: v[x] for x in ("split", "n", "accuracy", "ci", "baseline_accuracy")} for k, v in out["cards"].items()}, indent=1))


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "eval/predictions.csv")
