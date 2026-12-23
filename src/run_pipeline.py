"""
The whole nightly pipeline, one command:

    python src/run_pipeline.py            # collect fresh data, then clean -> label -> aggregate
    python src/run_pipeline.py --no-collect   # reuse data/raw (for testing)

GitHub Actions runs this every night; the website reads the JSON it writes to site/data/.
"""
import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import aggregate  # noqa: E402
import clean  # noqa: E402
from label import ASPECT_RE, QUESTION  # noqa: E402
from sentiment_model import SentimentModel  # noqa: E402

RAW = ROOT / "data/raw"


def collect():
    env = dict(os.environ, OUT_DIR=str(RAW))
    for f in ("videos.csv", "comments.csv"):  # fresh data each night (API data isn't kept long-term)
        (RAW / f).unlink(missing_ok=True)
    subprocess.run([sys.executable, str(ROOT / "src/collect_youtube.py")], env=env, check=True)


def label_all(c, model):
    start = time.time()
    labels, probs = model.predict(c["text"].tolist())
    c["sentiment"] = labels
    c["p_positive"] = [p.get("positive") for p in probs]
    c["p_negative"] = [p.get("negative") for p in probs]
    for key, rx in ASPECT_RE.items():
        c[f"asp_{key}"] = c["text"].map(lambda t, rx=rx: bool(rx.search(t)))
    c["is_question"] = c["text"].map(lambda t: bool(QUESTION.search(t)))
    print(f"labelled {len(c)} comments with {model.backend} in {time.time() - start:.0f}s")
    return c


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-collect", action="store_true")
    ap.add_argument("--limit", type=int, default=0, help="label only N comments (quick test)")
    args = ap.parse_args()

    if not args.no_collect:
        collect()
    videos = clean.clean_videos(pd.read_csv(RAW / "videos.csv"))
    comments, log = clean.clean_comments(pd.read_csv(RAW / "comments.csv"), videos)
    print(log.to_string(index=False))
    if args.limit:
        comments = comments.sample(min(args.limit, len(comments)), random_state=0)

    model = SentimentModel(fast=os.environ.get("FAST_MODEL", "1") == "1")
    comments = label_all(comments, model)

    metrics_file = ROOT / "eval/final_metrics.json"
    metrics = json.loads(metrics_file.read_text()) if metrics_file.exists() else {}
    summary = aggregate.build(comments, videos, model.backend, metrics)
    log.to_csv(ROOT / "site/data/cleaning_log.csv", index=False)
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
