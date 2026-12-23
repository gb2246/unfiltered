"""
Compare sentiment models against the human labels in eval/human_labels.csv.

    python eval/eval_models.py

Models: the lexicon baseline (src/label.py) and existing pretrained transformers from
Hugging Face. Nothing is trained here: each model is used as is and scored.

Writes eval/results.md and eval/predictions.csv. On GitHub Actions the table also
appears on the run's summary page.
"""
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "eval"))
from label import sentiment as lexicon_sentiment  # noqa: E402

LABELS = pd.read_csv(ROOT / "eval/human_labels.csv")
CANDIDATES = [
    # (short name, Hugging Face id, note)
    ("XLM-R Twitter (multilingual)", "cardiffnlp/twitter-xlm-roberta-base-sentiment",
     "Multilingual, trained on tweets in several languages incl. Hindi"),
    ("DistilBERT multilingual (small)", "lxyuan/distilbert-base-multilingual-cased-sentiments-student",
     "Smaller and faster multilingual model"),
    ("RoBERTa Twitter (English)", "cardiffnlp/twitter-roberta-base-sentiment-latest",
     "English-only, trained on recent tweets"),
]
MIXED_MIN = 0.25  # call it Mixed when both positive and negative get at least this probability


def to_label(probs):
    """probs: dict of positive/neutral/negative -> our 4 labels."""
    p, n = probs.get("positive", 0.0), probs.get("negative", 0.0)
    if p >= MIXED_MIN and n >= MIXED_MIN:
        return "Mixed"
    return {"positive": "Positive", "negative": "Negative", "neutral": "Neutral"}[max(probs, key=probs.get)]


def score(pred, gold):
    pred, gold = pd.Series(pred), pd.Series(gold)
    four = (pred == gold).mean()
    merge = {"Mixed": "Neutral"}
    three = (pred.replace(merge) == gold.replace(merge)).mean()
    rng = np.random.default_rng(0)
    idx = np.arange(len(gold))
    boots = [(pred.iloc[s] .values == gold.iloc[s].values).mean()
             for s in (rng.choice(idx, len(idx)) for _ in range(2000))]
    return four, three, np.percentile(boots, 2.5), np.percentile(boots, 97.5)


def run_transformer(model_id, texts, store=None):
    from transformers import pipeline
    clf = pipeline("text-classification", model=model_id, top_k=None, truncation=True, max_length=128)
    start = time.time()
    out = clf(list(texts), batch_size=16)
    per_200 = (time.time() - start) / len(texts) * 200
    probs = [{d["label"].lower(): d["score"] for d in row} for row in out]
    if store is not None:
        store.extend(probs)
    preds = [to_label(pr) for pr in probs]
    return preds, per_200


def main():
    texts, gold = LABELS["text"].tolist(), LABELS["human_sentiment"].tolist()
    split = LABELS["split"]
    preds_all = {"row": LABELS["row"], "split": split, "text": texts, "human": gold}
    timing, notes = {}, {}

    t = time.time()
    preds_all["Lexicon baseline (VADER + rules)"] = [lexicon_sentiment(x)[0] for x in texts]
    timing["Lexicon baseline (VADER + rules)"] = (time.time() - t) / len(texts) * 200

    # the same RoBERTa, compressed for speed (int8, shorter inputs): the live check and nightly job use this
    try:
        from sentiment_model import SentimentModel
        fast = SentimentModel(fast=True)
        if fast.backend != "lexicon":
            t = time.time()
            p, probs = fast.predict(texts)
            name = "RoBERTa fast (int8, 64 tokens)"
            preds_all[name], timing[name] = p, (time.time() - t) / len(texts) * 200
            CANDIDATES.append((name, "same model, compressed", "used live"))
    except Exception as e:
        print("fast model failed:", e)

    for name, model_id, note in [c for c in CANDIDATES if c[1] != "same model, compressed"]:
        try:
            probs = []
            p, per_200 = run_transformer(model_id, texts, probs)
            preds_all[name], timing[name] = p, per_200
            for k in ("positive", "neutral", "negative"):
                preds_all[f"{name} | p_{k}"] = [round(pr.get(k, 0.0), 4) for pr in probs]
            print(f"done: {name}")
        except Exception as e:
            notes[name] = f"FAILED: {e}"[:120]
            print(f"failed: {name}: {e}")

    pred_df = pd.DataFrame(preds_all)
    pred_df.to_csv(ROOT / "eval/predictions.csv", index=False)
    models = ["Lexicon baseline (VADER + rules)"] + list(dict.fromkeys(n for n, _, _ in CANDIDATES))

    lines = []
    for part, title in (("test", "TEST set (unseen, the honest score)"), ("dev", "Dev set (used to choose the model)")):
        m = pred_df["split"] == part
        lines += [f"## {title}: {int(m.sum())} human labels\n",
                  "| Model | Accuracy (4 classes) | 95% range | Accuracy (pos / neg / other) | Seconds per 200 comments |",
                  "|---|---|---|---|---|"]
        for name in models:
            if name not in pred_df:
                lines.append(f"| {name} | {notes.get(name, 'failed')} | | | |")
                continue
            a4, a3, lo, hi = score(pred_df.loc[m, name].tolist(), pred_df.loc[m, "human"].tolist())
            lines.append(f"| {name} | {a4:.0%} | {lo:.0%}–{hi:.0%} | {a3:.0%} | {timing[name]:.1f} |")
        lines.append("")
    lines.append("4 classes = Positive / Negative / Mixed / Neutral. "
                 "Mixed = positive and negative probability both >= 0.25.")
    md = "# Sentiment models vs human labels\n\n" + "\n".join(lines)
    (ROOT / "eval/results.md").write_text(md + "\n", encoding="utf-8")
    print(md)
    try:  # confusion matrix, accuracy by language, example mistakes -> site/data/model_card.json
        import model_card
        model_card.main(ROOT / "eval/predictions.csv")
    except Exception as e:
        print("model card failed:", e)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(md + "\n")


if __name__ == "__main__":
    main()
