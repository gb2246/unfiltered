"""
Step 2: clean and preprocess the raw YouTube data.

    python src/clean.py

Reads  data/raw/videos.csv, data/raw/comments.csv
Writes data/processed/videos_clean.parquet, data/processed/comments_clean.parquet,
       reports/cleaning_log.csv (every removal step and how many rows it dropped)
"""
import html
import unicodedata
import re
from pathlib import Path

import emoji
import numpy as np
import pandas as pd
from langdetect import DetectorFactory, LangDetectException, detect_langs

DetectorFactory.seed = 0  # language detection is otherwise random between runs

ROOT = Path(__file__).resolve().parents[1]
RAW, OUT, REP = ROOT / "data/raw", ROOT / "data/processed", ROOT / "reports"
OUT.mkdir(parents=True, exist_ok=True)
REP.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------- videos
BRAND_ALIASES = {
    "Rhode": ["rhode"], "Fenty Beauty": ["fenty"], "Huda Beauty": ["huda"],
    "Rare Beauty": ["rare beauty", "rarebeauty"], "e.l.f.": ["elf", "e.l.f"],
    "Laneige": ["laneige", "laniege"], "Dior": ["dior"],
    "Charlotte Tilbury": ["charlotte tilbury", "tilbury", "pillow talk"],
    "Glossier": ["glossier"], "Benefit": ["benefit", "badgal"], "Sugar": ["sugar"],
    "Lakme": ["lakme", "lakmé"], "Kay Beauty": ["kay beauty", "kaybeauty", "kay by katrina"],
    "Swiss Beauty": ["swiss beauty", "swissbeauty"], "Nykaa": ["nykaa"],
    "Minimalist": ["minimalist"], "Summer Fridays": ["summer friday", "summerfriday"],
}

AD_WORDS = ["#ad", "#sponsored", "sponsored", "paid partnership", "in partnership with", "partnered with"]
GIFT_WORDS = ["gifted", "pr package", "#gifted"]
AFFIL_WORDS = ["affiliate", "commission", "use my code", "discount code"]


def video_sponsorship(row):
    """Paid > gifted > affiliate > organic, from YouTube's own paid flag plus description words."""
    sig = str(row["sponsor_signals"]) if pd.notna(row["sponsor_signals"]) else ""
    if row["paid_placement_flag"] == 1 or any(w in sig for w in AD_WORDS):
        if "#notsponsored" not in str(row["description"]).lower() and "not sponsored" not in str(row["title"]).lower():
            return "Paid / #ad"
    if any(w in sig for w in GIFT_WORDS):
        return "Gifted"
    if any(w in sig for w in AFFIL_WORDS):
        return "Affiliate link"
    return "Organic"


def tier(subs):
    if subs < 10_000:
        return "Nano (<10K)"
    if subs < 100_000:
        return "Micro (10K–100K)"
    if subs < 1_000_000:
        return "Mid (100K–1M)"
    return "Mega (1M+)"


def clean_videos(v):
    text = (v["title"].fillna("") + " " + v["description"].fillna("")).str.lower()
    relevant = [b == "Multi" or any(a in t for a in BRAND_ALIASES[b]) for b, t in zip(v["brand"], text)]
    v["brand_checked"] = np.where(relevant, v["brand"], "Multi")
    v["published_at"] = pd.to_datetime(v["published_at"], utc=True)
    v["sponsorship"] = v.apply(video_sponsorship, axis=1)
    v["is_sponsored"] = v["sponsorship"] != "Organic"
    v["influencer_tier"] = v["channel_subscribers"].apply(tier)
    v["format"] = np.where(v["is_short"] == 1, "Short", "Long video")
    return v


# ---------------------------------------------------------------- comments
URL = re.compile(r"https?://\S+|www\.\S+")
EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.]+\b")
PHONE = re.compile(r"(?<!\d)(?:\+?\d[\d\s-]{8,}\d)(?!\d)")
HANDLE = re.compile(r"@[\w.\-]+")
TIMESTAMP = re.compile(r"\b\d{1,2}:\d{2}(?::\d{2})?\b")
SPAM = re.compile(r"check (?:out )?my (?:channel|video|page)|subscribe to (?:me|my)|sub ?4 ?sub|"
                  r"follow me on|whatsapp|telegram|dm me|earn \$|crypto|investment",
                  re.I)
REPEAT = re.compile(r"(.)\1{5,}")  # "loveeeeeee" -> "lovee" (kept readable, not destroyed)

# Romanised Hindi words that rarely appear in English, used to spot Hinglish
HINGLISH = {"hai", "hain", "nahi", "nhi", "kya", "bhi", "bahut", "bohot", "acha", "accha", "achha",
            "mera", "meri", "mere", "yeh", "ye", "woh", "aur", "kaise", "kitna", "kitne", "ka", "ki",
            "ke", "ko", "se", "mein", "mai", "main", "kar", "karo", "karna", "lagta", "lagti", "lag",
            "raha", "rahi", "hota", "hoti", "tha", "thi", "didi", "bhai", "yaar", "kuch", "sab",
            "batao", "bataiye", "chahiye", "wala", "wali", "sasta", "mehenga", "mehnga", "kaha", "kahan",
            "di", "konsa", "konsi", "bataye", "krega", "kregi", "mene", "maine", "rhi", "rha", "ho", "aaj",
            "apne", "apna", "nahin", "jada", "zyada", "karti", "karta", "us", "aaye", "aap", "aapka",
            "aapki", "kyu", "kyun", "lg", "lagi", "chaiye", "sb", "phle", "pehle", "ji", "paisa", "paise",
            "h", "hu", "hoon", "kr", "kro", "krna", "dikh", "dikhta", "pr", "par", "wo", "unka", "isme",
            "iska", "uska", "jo", "toh", "to", "na", "tum", "tera", "teri", "mujhe", "humein", "achi",
            # Marathi (common in Mumbai creators' comments)
            "khup", "aahe", "ahe", "tuze", "tujhe", "tar", "kay", "mala", "ekda", "houn", "aavadle",
            "chan", "chhan", "kasa", "kashi", "sang", "sanga", "pan", "ani"}
ENGLISH_HINTS = {"you", "the", "is", "so", "love", "looks", "it", "this", "that", "and", "my", "are",
                 "your", "she", "her", "beautiful", "gorgeous", "pretty", "i", "what", "shade", "color",
                 "colour", "on", "for", "with", "like", "lip", "girl", "omg", "wow", "nice", "good"}
OTHER_SCRIPT = re.compile(r"[Ѐ-ӿ؀-ۿঀ-෿฀-๿぀-ヿ一-鿿가-힯]")
DEVANAGARI = re.compile(r"[\u0900-\u097F]")

# Beauty slang -> plain words, so later models understand it
SLANG = {
    r"\bhg\b": "holy grail", r"\bdupe(s)?\b": "dupe", r"\bobsessed\b": "love",
    r"\bit'?s giving\b": "it looks like", r"\bslay(s|ed)?\b": "looks amazing",
    r"\bate\b": "looks amazing", r"\bmid\b": "mediocre", r"\bngl\b": "not going to lie",
    r"\btbh\b": "to be honest", r"\bimo\b": "in my opinion", r"\bfr\b": "for real",
    r"\bpr\b": "free promotional products", r"\bspf\b": "sunscreen", r"\bmua\b": "makeup artist",
    r"\bsm\b": "so much", r"\bpls\b|\bplz\b": "please", r"\bu\b": "you", r"\bur\b": "your",
}


def language_of(text):
    """English / Hinglish (incl. Marathi in Latin script) / Hindi / other.
    langdetect alone mislabels short English as Afrikaans or Somali, so it only gets
    the final say on long text it is very sure about."""
    if DEVANAGARI.search(text):
        return "hindi"
    if OTHER_SCRIPT.search(text):
        return "other"
    words = re.findall(r"[a-z]+", text.lower())
    if not words:
        return "emoji only"
    hing = sum(w in HINGLISH for w in words)
    eng = sum(w in ENGLISH_HINTS for w in words)
    if hing >= 2 and hing >= eng:
        return "hinglish"
    if eng >= 1 or len(words) < 6:
        return "en"
    try:
        best = detect_langs(text)[0]
    except LangDetectException:
        return "en"
    if best.lang != "en" and best.prob >= 0.95 and len(words) >= 8:
        return "other"
    return "en"


def normalise(text):
    t = text.lower()
    t = REPEAT.sub(r"\1\1", t)
    for pat, rep in SLANG.items():
        t = re.sub(pat, rep, t)
    t = emoji.demojize(t, delimiters=(" :", ": "))  # 😍 -> :smiling_face_with_heart-eyes:
    return re.sub(r"\s+", " ", t).strip()


def clean_comments(c, videos):
    log = [("Raw comment rows", len(c), "")]

    def step(df, mask, why):
        log.append((why, int((~mask).sum()), ""))
        return df[mask]

    c = step(c, c["comment_id"].notna() & c["text"].notna(), "Removed: empty rows / comments-off markers")
    c = step(c, ~c["comment_id"].duplicated(), "Removed: duplicate comment IDs")

    c = c.copy()
    c["text"] = c["text"].astype(str).map(html.unescape).map(lambda t: unicodedata.normalize("NFKC", t)).str.replace(r"\s+", " ", regex=True).str.strip()
    # privacy: mask anything that identifies a person
    c["text"] = (c["text"].str.replace(EMAIL, "[email]", regex=True)
                 .str.replace(PHONE, "[phone]", regex=True)
                 .str.replace(HANDLE, "@user", regex=True))
    c["has_link"] = c["text"].str.contains(URL)
    c["text"] = c["text"].str.replace(URL, "[link]", regex=True)

    c = step(c, ~c["text"].str.contains(SPAM), "Removed: spam / self-promotion")
    c = step(c, ~c["has_link"], "Removed: comments containing links (mostly promo)")
    # Repeats: short ones ("❤", "Shade name?") are real people saying the same thing, so keep them.
    # Long identical text posted 3+ times is bot-like ("Came for the thumbnail, stayed for the vibes").
    low = c["text"].str.lower()
    long_text = c["text"].str.len() >= 25
    times = low.map(low.value_counts())
    c = step(c, ~(long_text & (times >= 3)), "Removed: generic bot-like comments (same long text 3+ times)")
    key = c["video_id"] + "|" + c["text"].str.lower()
    c = step(c, ~(key.duplicated() & (c["text"].str.len() >= 25)),
             "Removed: same long comment posted twice on one video")

    no_ts = c["text"].str.replace(TIMESTAMP, "", regex=True)
    c["n_words"] = no_ts.str.split().str.len()
    c["emoji_count"] = c["text"].map(emoji.emoji_count)
    c = step(c, (c["n_words"] >= 2) | (c["emoji_count"] >= 1), "Removed: one-word comments with no emoji")

    c["language"] = c["text"].map(language_of)
    c["published_at"] = pd.to_datetime(c["published_at"], utc=True)
    c["text_norm"] = c["text"].map(normalise)

    v = videos[["video_id", "brand_checked", "market", "sponsorship", "is_sponsored",
                "influencer_tier", "format", "published_at"]].rename(
        columns={"brand_checked": "brand", "published_at": "video_published_at"})
    c = c.merge(v, on="video_id", how="inner")
    c["days_after_video"] = (c["published_at"] - c["video_published_at"]).dt.days
    log.append(("Clean comments kept", len(c), ""))
    return c.drop(columns=["has_link"]), pd.DataFrame(log, columns=["step", "rows", "note"])


def main():
    videos = clean_videos(pd.read_csv(RAW / "videos.csv"))
    comments, log = clean_comments(pd.read_csv(RAW / "comments.csv"), videos)
    videos.to_parquet(OUT / "videos_clean.parquet", index=False)
    comments.to_parquet(OUT / "comments_clean.parquet", index=False)
    log.to_csv(REP / "cleaning_log.csv", index=False)
    print(log.to_string(index=False))
    print("\nLanguages:\n", comments["language"].value_counts().head(8).to_string())


if __name__ == "__main__":
    main()
