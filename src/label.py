"""
Step 3: label every clean comment automatically. Fast and CPU-only, so the nightly
refresh can run it.

    python src/label.py

Sentiment: VADER (a social-media sentiment lexicon that understands caps, "!!!" and emoji)
           + a small Hinglish lexicon + rules for questions/requests and for mixed opinions.
Aspects:   keyword patterns in English and Hinglish for 9 topics.

Reads  data/processed/comments_clean.parquet
Writes data/processed/comments_labelled.parquet
"""
import re
from pathlib import Path

import pandas as pd
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data/processed"

# ---------------------------------------------------------------- sentiment
VADER = SentimentIntensityAnalyzer()
VADER.lexicon.update({
    # beauty and internet words VADER doesn't know or misreads
    "dupe": 0.0, "obsessed": 2.0, "slay": 2.0, "slayed": 2.0, "ate": 1.5, "hg": 2.5,
    "gorgeous": 2.8, "stunning": 2.8, "pretty": 2.0, "prettyy": 2.0, "glowy": 1.8,
    "sticky": -1.2, "patchy": -1.8, "cakey": -1.8, "flaky": -1.5, "oxidized": -1.5,
    "oxidizes": -1.5, "overhyped": -2.2, "overpriced": -2.2, "mid": -1.2, "meh": -1.0,
    "drying": -1.2, "broke": -1.0, "refund": -1.5, "waste": -2.0,
    # Hinglish / Hindi in Latin letters
    "accha": 1.8, "acha": 1.8, "achha": 1.8, "achi": 1.8, "acchi": 1.8, "mast": 2.0,
    "badhiya": 2.2, "badiya": 2.2, "zabardast": 2.5, "sundar": 2.2, "pyari": 2.0,
    "pyaari": 2.0, "kamaal": 2.2, "best": 2.0, "bekar": -2.2, "bekaar": -2.2,
    "bakwas": -2.5, "bakwaas": -2.5, "faltu": -2.0, "ghatiya": -2.5, "mehenga": -1.2,
    "mehnga": -1.2, "chipchipa": -1.5, "kharab": -2.0, "kharaab": -2.0, "bura": -1.8,
    # Marathi
    "chan": 1.8, "chhan": 1.8, "bhari": 1.8,
})

QUESTION = re.compile(
    r"\?|^\s*(pl[sz]+|please|can (you|u)|could (you|u)|which|what|where|how|is (it|this)|does|do (you|u)|"
    r"review|try|link|shade name|name of|kya|kaun|konsa|konsi|kitne|kitna|kaha|kaise)\b",
    re.I)
CONTRAST = re.compile(r"\b(but|however|though|although|except|lekin|par|pr)\b", re.I)


def sentiment(text):
    """Positive / Negative / Mixed / Neutral, plus VADER's compound score."""
    s = VADER.polarity_scores(text)
    comp, pos, neg = s["compound"], s["pos"], s["neg"]
    has_contrast = bool(CONTRAST.search(text))
    if pos >= 0.12 and neg >= 0.08 and (has_contrast or abs(comp) < 0.5):
        label = "Mixed"
    elif comp >= 0.3:
        label = "Positive"
    elif comp <= -0.25:
        label = "Negative"
    else:
        label = "Neutral"
    # A request or question with no clear opinion is Neutral ("plz review X", "kitne ka hai?")
    if label == "Positive" and QUESTION.search(text) and comp < 0.6:
        label = "Neutral"
    return label, comp


# ---------------------------------------------------------------- aspects
ASPECTS = {
    "shade": r"\bshades?\b|\bcolou?rs?\b|\btone\b|\bundertone|\bpale\b|\bfair\b|\bdusky|\bdeep\b|"
             r"\btan\b|\bbrown (girl|skin)|\bmatch(es|ed)?\b|orange|ashy|pigment|\bnude\b|\bberry\b|"
             r"\bpink\b|\bred\b|\bcoral\b|\bpeach",
    "price": r"\bprice|\bpricey\b|\bcost|\bexpensive|\bcheap|\bafford|\bbudget|\bmoney\b|\bworth\b|"
             r"\bvalue\b|\boverpriced|\bsale\b|\bdiscount|\b(rs|inr|usd|\$|₹)\s?\d|\d+\s?(rs|rupees|dollars)\b|"
             r"\bpaise|\bpaisa|\bkitne\b|\bkitna\b|\bmehenga|\bmehnga|\bsasta|\bsaste\b",
    "texture": r"\bsticky|\bgreasy|\boily\b|\bcreamy|\bmatte\b|\bdewy|\bglossy|\bshiny|\bsmooth|\bpatchy|"
               r"\bcakey|\bflaky|\bthick\b|\bthin\b|\blightweight|\bheavy\b|\btexture|\bfinish\b|"
               r"\bformula\b|\bblend|\bchipchip|\bchip chip|\bgritty|\bchunky|\bpilling|\bglide",
    "longevity": r"\blast(s|ed|ing)?\b|\blong ?lasting|\bwear (time|test)|\ball day|\bhours?\b|\bfade|"
                 r"\btransfer|\bsmudge|\bwater ?proof|\bsweat ?proof|\bseparat|\bbudge|\bstay(s|ed)?\b|"
                 r"\bwears? off|\bcrease",
    "skin": r"\bbreak ?out|\bacne\b|\bpimple|\bpimpal|\birritat|\bburn(s|ed|ing)?\b|\brash|\bitch|"
            r"\bhydrat|\bmoistur|\bdry(ing|ness)?\b|\bpeel|\bchapped|\bglow|\bdark spots?|\bpigmentation|"
            r"\bsensitive skin|\boily skin|\bpores?\b|\bnishan|\bdaag|\bhealthy skin|\bplump",
    "packaging": r"\bpackag|\bbottle|\btube\b|\bapplicator|\bwand\b|\bpump\b|\bcap\b|\blid\b|\bcase\b|"
                 r"\bcompact\b|\bdesign\b|\bsmell|\bscent|\bfragrance|\bperfume|\bodou?r|\btaste|"
                 r"\bflavou?r|\bsquirt|\bleak",
    "dupe": r"\bdupes?\b|\balternative|\binstead of\b|\bcheaper (version|option)|\bsame as\b|"
            r"\bsimilar to\b|\bbetter than\b|\bswap\b|\bvs\b|\bcompared? to\b",
    "creator": r"\byou('re| are)? (look|so|very|soo+)\b|\bur (so|look)|\byour (smile|eyes?|hair|face|skin|voice|"
               r"vibe|outfit|nails|wedding|husband|boyfriend|channel|videos?|content)|\bshe('s| is) so\b|"
               r"\b(di+|didi|sis|sister|mam|ma'?am|bro|girl|queen)\b.*\b(pretty|beautiful|gorgeous|cute)|"
               r"\bbig fan\b|\blove (you|u|ur|your|her)\b|\bso (pretty|beautiful|gorgeous|cute)\b|"
               r"\bbeautiful (eyes|smile|lady|girl)|\bhailey\b|\bselena\b|\brihanna\b|\bkatrina\b|\bhuda\b",
    "trust": r"\bsponsor|\b#?ad\b|\bpaid\b|\bpr package|\bgifted|\bhonest|\btrust|\bbots?\b|\bfake\b|"
             r"\bscam|\bcommission|\baffiliate|\bcode\b|\bcollab|\bpromot|\bbiased|\bgenuine|\breal review",
}
ASPECT_RE = {k: re.compile(v, re.I) for k, v in ASPECTS.items()}
ASPECT_NAMES = {"shade": "Shade / colour", "price": "Price / value", "texture": "Texture / finish",
                "longevity": "Longevity / wear", "skin": "Skin effect", "packaging": "Packaging / scent",
                "dupe": "Dupe / alternative", "creator": "About the creator", "trust": "Sponsorship / trust"}


def label_frame(df):
    out = df.copy()
    res = out["text"].map(sentiment)
    out["sentiment"] = res.str[0]
    out["sentiment_score"] = res.str[1]
    for key, rx in ASPECT_RE.items():
        out[f"asp_{key}"] = out["text"].map(lambda t, rx=rx: bool(rx.search(t)))
    out["is_question"] = out["text"].map(lambda t: bool(QUESTION.search(t)))
    return out


def main():
    c = pd.read_parquet(DATA / "comments_clean.parquet")
    c = label_frame(c)
    c.to_parquet(DATA / "comments_labelled.parquet", index=False)
    print(c["sentiment"].value_counts(normalize=True).round(3).to_string())
    print((c[[f"asp_{k}" for k in ASPECTS]].mean() * 100).round(1).to_string())


if __name__ == "__main__":
    main()
