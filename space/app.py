"""
Unfiltered live check: the engine behind "Check a new product".

Runs on a Hugging Face Space (Gradio + ZeroGPU). For a product name it fetches recent
YouTube review comments, cleans them with the same code as the nightly pipeline,
labels sentiment with RoBERTa and topics with keyword patterns, and returns a report card.

Secret needed in the Space settings: YT_API_KEY.
"""
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timezone

import gradio as gr
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import aggregate  # noqa: E402
import clean  # noqa: E402
from collect_youtube import iso_seconds, sponsored_signals  # noqa: E402
from label import ASPECT_RE, QUESTION  # noqa: E402
from sentiment_model import MODEL_ID, to_label  # noqa: E402

API = "https://www.googleapis.com/youtube/v3/"
KEY = os.environ.get("YT_API_KEY", "")
VIDEOS, COMMENTS_PER_VIDEO, MAX_COMMENTS = 8, 50, 300
DAILY_LIMIT = int(os.environ.get("DAILY_LIMIT", "40"))  # fresh checks a day, to protect the free quota
CACHE_HOURS = 24
INDIAN = ["sugar", "lakme", "lakmé", "kay beauty", "swiss beauty", "nykaa", "minimalist", "mamaearth",
          "plum", "dot and key", "mars", "insight", "faces canada", "myglamm", "renee"]

# ------------------------------------------------------------------ model (GPU when ZeroGPU is on)
try:
    import spaces
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer
    TOK = AutoTokenizer.from_pretrained(MODEL_ID)
    MODEL = AutoModelForSequenceClassification.from_pretrained(MODEL_ID).eval()
    NAMES = [MODEL.config.id2label[i].lower() for i in range(MODEL.config.num_labels)]
    DEVICE = "cuda" if torch.cuda.is_available() or os.environ.get("SPACES_ZERO_GPU") else "cpu"
    MODEL.to(DEVICE)

    @spaces.GPU(duration=30)
    def classify(texts):
        out = []
        with torch.inference_mode():
            for i in range(0, len(texts), 64):
                enc = TOK(texts[i:i + 64], padding=True, truncation=True, max_length=96,
                          return_tensors="pt").to(MODEL.device)
                out += torch.softmax(MODEL(**enc).logits, dim=-1).tolist()
        return [to_label(dict(zip(NAMES, row))) for row in out]
    HAVE_MODEL = True
except Exception as e:  # local test without a GPU stack: fall back to the lexicon baseline
    print("transformer unavailable, using lexicon:", e)
    HAVE_MODEL = False

from label import sentiment as _lex  # noqa: E402


def lexicon(texts):
    return [_lex(t)[0] for t in texts]


def read_feelings(texts):
    """RoBERTa on the GPU. If ZeroGPU refuses (busy, or the visitor's free GPU time is used up),
    fall back to the word-list model so the visitor still gets an answer."""
    if HAVE_MODEL:
        try:
            return classify(texts), "RoBERTa"
        except Exception as e:
            print("GPU step failed, using the word-list model:", repr(e)[:300])
    return lexicon(texts), "word-list (GPU was busy)"


# ------------------------------------------------------------------ YouTube
def yt(endpoint, **params):
    params["key"] = KEY
    url = API + endpoint + "?" + urllib.parse.urlencode(params)
    try:
        with urllib.request.urlopen(url, timeout=20) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", "replace")
        if "quotaExceeded" in body:
            raise RuntimeError("quota")
        if "commentsDisabled" in body or e.code in (403, 404):
            return None
        raise


def fetch(product):
    res = yt("search", part="snippet", q=f"{product} review", type="video", maxResults=VIDEOS,
             relevanceLanguage="en", order="relevance", publishedAfter="2024-01-01T00:00:00Z") or {}
    ids = [i["id"]["videoId"] for i in res.get("items", [])]
    if not ids:
        return pd.DataFrame(), pd.DataFrame()
    vres = yt("videos", part="snippet,statistics,contentDetails", id=",".join(ids)) or {}
    ch_ids = sorted({v["snippet"]["channelId"] for v in vres.get("items", [])})
    cres = yt("channels", part="statistics", id=",".join(ch_ids)) or {}
    subs = {c["id"]: c.get("statistics", {}).get("subscriberCount", 0) for c in cres.get("items", [])}
    market = "India" if any(b in product.lower() for b in INDIAN) else "Global"
    vids, coms = [], []
    for v in vres.get("items", []):
        sn, st = v["snippet"], v.get("statistics", {})
        secs = iso_seconds(v.get("contentDetails", {}).get("duration", ""))
        vids.append({"video_id": v["id"], "brand": "Multi", "query": product, "title": sn.get("title", ""),
                     "channel": sn.get("channelTitle", ""), "published_at": sn.get("publishedAt"),
                     "views": st.get("viewCount", 0), "likes": st.get("likeCount", 0),
                     "comment_count": st.get("commentCount", 0), "duration_sec": secs,
                     "is_short": int(secs != "" and secs <= 180), "channel_id": sn.get("channelId"),
                     "channel_subscribers": float(subs.get(sn.get("channelId"), 0) or 0), "market": market,
                     "paid_placement_flag": None,
                     "sponsor_signals": sponsored_signals(sn.get("title", "") + " " + sn.get("description", "")),
                     "description": sn.get("description", "")[:2000]})
        r = yt("commentThreads", part="snippet", videoId=v["id"], maxResults=COMMENTS_PER_VIDEO,
               order="relevance", textFormat="plainText") or {}
        for t in r.get("items", []):
            c = t["snippet"]["topLevelComment"]
            coms.append({"video_id": v["id"], "comment_id": c["id"], "text": c["snippet"].get("textDisplay", ""),
                         "likes": c["snippet"].get("likeCount", 0), "replies": t["snippet"].get("totalReplyCount", 0),
                         "published_at": c["snippet"].get("publishedAt")})
    return pd.DataFrame(vids), pd.DataFrame(coms)


# ------------------------------------------------------------------ is it a beauty product?
BEAUTY = re.compile(
    r"make\s?-?up|lipstick|lip\s?(gloss|balm|oil|tint|liner|stain|mask)|\bgloss\b|\bbalm\b|\btint\b|blush|bronzer|"
    r"highlighter|foundation|concealer|primer|mascara|eye\s?liner|kajal|kohl|eye\s?shadow|brow|lash|"
    r"serum|moisturi[sz]er|sunscreen|\bspf\b|cleanser|toner|skin\s?care|face\s?wash|face\s?(cream|mask|pack)|"
    r"night cream|body (lotion|wash|butter|mist)|shampoo|conditioner|hair\s?(oil|mask|serum|care)|perfume|"
    r"fragrance|nail\s?(polish|paint)|beauty|cosmetic|swatch|grwm|nykaa|sephora|ulta|dupe|setting spray|"
    r"lip\b|lips\b|skin type|oily skin|dry skin|acne|pimple|glow|\bhair\b|curl|blow\s?dr|straighten|"
    r"niacinamide|retinol|hyaluronic|vitamin c|salicylic|ceramide|deodorant|body spray", re.I)
NOT_BEAUTY = re.compile(
    r"i\s?phone|smart\s?phone|android|samsung galaxy|pixel \d|oneplus|laptop|macbook|i\s?pad|tablet|camera|"
    r"\bcar\b|\bbike\b|scooter|\bev\b|gaming|\bgame\b|console|ps5|xbox|headphone|earbuds|airpods|"
    r"smart\s?watch|\btv\b|monitor|processor|\bgpu\b|\bcpu\b|\bmovie\b|trailer|unboxing|specs", re.I)


def looks_like_beauty(videos):
    """True when most of the review videos found are clearly about beauty, not phones, cars or films."""
    if videos.empty:
        return False
    text = (videos["title"].fillna("") + " " + videos["description"].fillna("").str[:400])
    beauty = text.map(lambda t: bool(BEAUTY.search(t)) and not NOT_BEAUTY.search(t))
    return beauty.mean() >= 0.4


NOT_BEAUTY_MSG = ("Unfiltered only reads makeup, skincare, haircare and fragrance reviews. "
                  "“{q}” doesn't look like a beauty product, so there's nothing to swatch. "
                  "Try a lipstick, serum, foundation or similar.")


# ------------------------------------------------------------------ cache + daily limit
CACHE, USED = {}, {"day": None, "n": 0}


def check(product: str):
    """Analyse recent YouTube comments for a product. Returns a JSON report card."""
    try:
        return _check(product)
    except Exception as e:  # never crash: tell the website what went wrong
        import traceback
        traceback.print_exc()
        return {"error": f"Something went wrong while reading the comments ({type(e).__name__}). Try again in a minute."}


def _check(product: str):
    q = re.sub(r"\s+", " ", (product or "")).strip()
    if not (3 <= len(q) <= 80) or re.search(r"https?://|www\.", q):
        return {"error": "Type a product name between 3 and 80 characters, with no links."}
    if NOT_BEAUTY.search(q) and not BEAUTY.search(q):
        return {"error": NOT_BEAUTY_MSG.format(q=q)}
    key = q.lower()
    hit = CACHE.get(key)
    if hit and time.time() - hit["at"] < CACHE_HOURS * 3600:
        return {"card": hit["card"], "cached": True}
    today = datetime.now(timezone.utc).date().isoformat()
    if USED["day"] != today:
        USED.update(day=today, n=0)
    if USED["n"] >= DAILY_LIMIT:
        return {"error": "Today's live checks are used up. Try again tomorrow, or search the products already analysed."}
    if not KEY:
        return {"error": "The live engine isn't set up yet (missing YouTube key)."}
    try:
        videos, comments = fetch(q)
    except RuntimeError:
        return {"error": "YouTube's daily limit is reached. Try again tomorrow."}
    USED["n"] += 1
    if not looks_like_beauty(videos):
        return {"error": NOT_BEAUTY_MSG.format(q=q)}
    if comments.empty:
        return {"error": f"No recent review videos with comments found for “{q}”. Try the brand and product name."}
    v = clean.clean_videos(videos)
    c, _ = clean.clean_comments(comments, v)
    c = c.sort_values("likes", ascending=False).head(MAX_COMMENTS)
    if len(c) < 20:
        return {"error": f"Only {len(c)} usable comments for “{q}”, too few to say anything."}
    c["sentiment"], engine = read_feelings(c["text"].tolist())
    for k, rx in ASPECT_RE.items():
        c[f"asp_{k}"] = c["text"].map(lambda t, rx=rx: bool(rx.search(t)))
    c["is_question"] = c["text"].map(lambda t: bool(QUESTION.search(t)))
    c["is_sponsored"] = c["is_sponsored"].astype(bool)
    card = aggregate.card(c, q.title(), "live")
    card["engine"] = engine
    CACHE[key] = {"card": card, "at": time.time()}
    return {"card": card, "cached": False}


with gr.Blocks(title="Unfiltered live check") as demo:
    gr.Markdown("# Unfiltered: live check\nThe engine behind the website's *Check a new product*. "
                "Type a product to see what recent YouTube comments say.")
    inp = gr.Textbox(label="product", placeholder="e.g. Rhode peptide lip tint")
    out = gr.JSON(label="report card")
    gr.Button("Check product").click(check, inp, out, api_name="check")

if __name__ == "__main__":
    demo.queue(default_concurrency_limit=2).launch()
