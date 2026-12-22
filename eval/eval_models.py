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


def run_transformer(model_id, texts):
    from transformers import pipeline
    clf = pipeline("text-classification", model=model_id, top_k=None, truncation=True, max_length=128)
    start = time.time()
    out = clf(list(texts), batch_size=16)
    per_200 = (time.time() - start) / len(texts) * 200
    preds = [to_label({d["label"].lower(): d["score"] for d in row}) for row in out]
    return preds, per_200


def main():
    texts, gold = LABELS["text"].tolist(), LABELS["human_sentiment"].tolist()
    rows, preds_all = [], {"row": LABELS["row"], "text": texts, "human": gold}

    t = time.time()
    base = [lexicon_sentiment(x)[0] for x in texts]
    base_time = (time.time() - t) / len(texts) * 200
    rows.append(("Lexicon baseline (VADER + rules)", "-", *score(base, gold), base_time, "Word lists, no ML"))
    preds_all["baseline"] = base

    for name, model_id, note in CANDIDATES:
        try:
            p, per_200 = run_transformer(model_id, texts)
            rows.append((name, model_id, *score(p, gold), per_200, note))
            preds_all[name] = p
            print(f"done: {name}")
        except Exception as e:  # a model that fails to load shouldn't stop the others
            rows.append((name, model_id, np.nan, np.nan, np.nan, np.nan, np.nan, f"FAILED: {e}"[:120]))
            print(f"failed: {name}: {e}")

    res = pd.DataFrame(rows, columns=["model", "hf_id", "acc_4class", "acc_3class", "ci_low", "ci_high",
                                      "sec_per_200_comments", "note"])
    pd.DataFrame(preds_all).to_csv(ROOT / "eval/predictions.csv", index=False)

    lines = [f"# Sentiment models vs {len(gold)} human labels\n",
             "| Model | Accuracy (4 classes) | 95% range | Accuracy (pos / neg / other) | Seconds per 200 comments |",
             "|---|---|---|---|---|"]
    for r in res.itertuples():
        if pd.isna(r.acc_4class):
            lines.append(f"| {r.model} | failed | | | |")
        else:
            lines.append(f"| {r.model} | {r.acc_4class:.0%} | {r.ci_low:.0%}–{r.ci_high:.0%} | "
                         f"{r.acc_3class:.0%} | {r.sec_per_200_comments:.1f} |")
    lines.append("\n4 classes = Positive / Negative / Mixed / Neutral. "
                 "Mixed = positive and negative probability both >= 0.25.")
    md = "\n".join(lines)
    (ROOT / "eval/results.md").write_text(md + "\n", encoding="utf-8")
    print(md)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(md + "\n")


if __name__ == "__main__":
    main()
