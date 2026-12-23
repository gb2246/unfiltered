"""
Collect recent YouTube comments on beauty review videos, using the official
YouTube Data API v3 (free). Runs with plain Python 3: no installs needed.

Usage (on your Mac, in Terminal):
    export YT_API_KEY="paste-your-key-here"
    python3 collect_youtube.py

Writes two files next to this script:
    videos.csv    one row per video (title, channel, date, views, sponsored signals)
    comments.csv  one row per top-level comment (text, likes, date) - no usernames

It stops safely if the daily quota runs out; run it again tomorrow and it
skips videos it already has.
"""

import csv
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

API = "https://www.googleapis.com/youtube/v3/"
KEY = os.environ.get("YT_API_KEY", "").strip()
HERE = os.environ.get("OUT_DIR") or os.path.dirname(os.path.abspath(__file__))
os.makedirs(HERE, exist_ok=True)
VIDEOS_CSV = os.path.join(HERE, "videos.csv")
COMMENTS_CSV = os.path.join(HERE, "comments.csv")

PUBLISHED_AFTER = "2024-01-01T00:00:00Z"
VIDEOS_PER_QUERY = 25          # search.list costs 100 quota units per call
COMMENT_PAGES_PER_VIDEO = 3    # up to 300 top comments per video (1 unit per page)

INDIAN_BRANDS = {"Sugar", "Lakme", "Kay Beauty", "Swiss Beauty", "Nykaa", "Minimalist"}

# (brand, search query). Each query costs 100 units; the free quota is 10,000 a day.
QUERIES = [
    ("Rhode", "rhode peptide lip tint review"),
    ("Rhode", "rhode pocket blush review"),
    ("Rhode", "rhode glazing milk review"),
    ("Rhode", "rhode skin honest review"),
    ("Rare Beauty", "rare beauty soft pinch blush review"),
    ("Rare Beauty", "rare beauty honest review"),
    ("Fenty Beauty", "fenty beauty foundation review"),
    ("Fenty Beauty", "fenty beauty gloss bomb review"),
    ("Huda Beauty", "huda beauty lip contour review"),
    ("Huda Beauty", "huda beauty easy bake review"),
    ("e.l.f.", "elf cosmetics viral products review"),
    ("e.l.f.", "elf dupes review"),
    ("Summer Fridays", "summer fridays lip butter balm review"),
    ("Laneige", "laneige lip sleeping mask review"),
    ("Dior", "dior lip glow oil review"),
    ("Charlotte Tilbury", "charlotte tilbury pillow talk review"),
    ("Glossier", "glossier honest review"),
    ("Benefit", "benefit badgal bounce mascara review"),
    ("Sugar", "sugar cosmetics lipstick review"),
    ("Lakme", "lakme 9to5 review"),
    ("Kay Beauty", "kay beauty review"),
    ("Swiss Beauty", "swiss beauty makeup review"),
    ("Nykaa", "nykaa cosmetics review"),
    ("Minimalist", "minimalist skincare honest review"),
    ("Multi", "viral makeup worth the hype"),
    ("Multi", "makeup dupes vs high end"),
]

SPONSOR_WORDS = ["#ad", "#sponsored", "sponsored", "paid partnership", "in partnership with",
                 "gifted", "pr package", "#gifted", "affiliate", "commission", "use my code",
                 "discount code", "partnered with"]


def call(endpoint, **params):
    params["key"] = KEY
    url = API + endpoint + "?" + urllib.parse.urlencode(params)
    for attempt in range(3):
        try:
            with urllib.request.urlopen(url, timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")
            if "quotaExceeded" in body or "dailyLimitExceeded" in body:
                raise QuotaOut()
            if "commentsDisabled" in body or e.code == 404:
                return None
            if e.code in (500, 503) and attempt < 2:
                time.sleep(2 * (attempt + 1))
                continue
            if e.code == 400 and endpoint == "videos":
                raise BadRequest(body)
            if e.code in (400, 403):
                sys.exit(f"\nYouTube said no ({e.code}). Check your API key and that "
                         f"YouTube Data API v3 is enabled.\nDetails: {body[:300]}")
            raise
        except urllib.error.URLError:
            if attempt < 2:
                time.sleep(3)
                continue
            raise
    return None


class QuotaOut(Exception):
    pass


class BadRequest(Exception):
    pass


def load_existing():
    done_videos, done_comments = set(), set()
    if os.path.exists(VIDEOS_CSV):
        with open(VIDEOS_CSV, newline="", encoding="utf-8") as f:
            done_videos = {row["video_id"] for row in csv.DictReader(f)}
    if os.path.exists(COMMENTS_CSV):
        with open(COMMENTS_CSV, newline="", encoding="utf-8") as f:
            done_comments = {row["video_id"] for row in csv.DictReader(f)}
    return done_videos, done_comments


def writer(path, fields):
    new = not os.path.exists(path)
    f = open(path, "a", newline="", encoding="utf-8")
    w = csv.DictWriter(f, fieldnames=fields)
    if new:
        w.writeheader()
    return f, w


def iso_seconds(d):
    """PT1H2M3S -> 3723 (YouTube durations)."""
    import re
    m = re.fullmatch(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", d or "")
    if not m:
        return ""
    dd, h, mi, se = (int(x) if x else 0 for x in m.groups())
    return dd * 86400 + h * 3600 + mi * 60 + se


def sponsored_signals(text):
    t = (text or "").lower()
    return ";".join(sorted({w for w in SPONSOR_WORDS if w in t}))


def main():
    if not KEY:
        sys.exit('No API key found. First run:  export YT_API_KEY="your-key"')

    done_videos, done_comments = load_existing()
    vf, vw = writer(VIDEOS_CSV, ["video_id", "brand", "query", "title", "channel", "published_at",
                                 "views", "likes", "comment_count", "duration_sec", "is_short",
                                 "channel_id", "channel_subscribers", "market", "paid_placement_flag",
                                 "sponsor_signals", "description"])
    cf, cw = writer(COMMENTS_CSV, ["video_id", "comment_id", "text", "likes", "replies",
                                   "published_at"])
    found = {}  # video_id -> (brand, query)
    subs = {}   # channel_id -> subscriber count
    try:
        # 1. Find videos
        for i, (brand, q) in enumerate(QUERIES, 1):
            print(f"[search {i}/{len(QUERIES)}] {q}")
            res = call("search", part="snippet", q=q, type="video", maxResults=VIDEOS_PER_QUERY,
                       publishedAfter=PUBLISHED_AFTER, relevanceLanguage="en", order="relevance")
            for item in (res or {}).get("items", []):
                vid = item["id"]["videoId"]
                found.setdefault(vid, (brand, q))
            time.sleep(0.2)

        # 2. Video details (50 per call, 1 unit each)
        new_ids = [v for v in found if v not in done_videos]
        print(f"\n{len(found)} videos found, {len(new_ids)} new. Getting details...")
        for start in range(0, len(new_ids), 50):
            batch = new_ids[start:start + 50]
            try:
                res = call("videos", part="snippet,statistics,contentDetails,paidProductPlacementDetails",
                           id=",".join(batch))
            except BadRequest:  # older API without the paid-placement field
                res = call("videos", part="snippet,statistics,contentDetails", id=",".join(batch))
            # channel sizes (1 unit per 50 channels)
            ch_ids = sorted({v["snippet"]["channelId"] for v in (res or {}).get("items", [])
                             if v["snippet"].get("channelId") and v["snippet"]["channelId"] not in subs})
            for cs in range(0, len(ch_ids), 50):
                cres = call("channels", part="statistics", id=",".join(ch_ids[cs:cs + 50]))
                for ch in (cres or {}).get("items", []):
                    st_ = ch.get("statistics", {})
                    subs[ch["id"]] = "" if st_.get("hiddenSubscriberCount") else st_.get("subscriberCount", "")
            for v in (res or {}).get("items", []):
                sn, st = v.get("snippet", {}), v.get("statistics", {})
                paid = v.get("paidProductPlacementDetails", {}).get("hasPaidProductPlacement")
                desc = sn.get("description", "")
                brand, q = found[v["id"]]
                secs = iso_seconds(v.get("contentDetails", {}).get("duration", ""))
                ch_id = sn.get("channelId", "")
                vw.writerow({
                    "video_id": v["id"], "brand": brand, "query": q,
                    "title": sn.get("title", ""), "channel": sn.get("channelTitle", ""),
                    "published_at": sn.get("publishedAt", ""),
                    "views": st.get("viewCount", ""), "likes": st.get("likeCount", ""),
                    "comment_count": st.get("commentCount", ""),
                    "duration_sec": secs, "is_short": "" if secs == "" else int(secs <= 180),
                    "channel_id": ch_id, "channel_subscribers": subs.get(ch_id, ""),
                    "market": "India" if brand in INDIAN_BRANDS else "Global",
                    "paid_placement_flag": "" if paid is None else int(bool(paid)),
                    "sponsor_signals": sponsored_signals(sn.get("title", "") + " " + desc),
                    "description": desc[:2000],
                })
                done_videos.add(v["id"])
            vf.flush()

        # 3. Comments (top-level only, no usernames kept)
        todo = [v for v in found if v not in done_comments]
        print(f"\nCollecting comments for {len(todo)} videos...")
        total = 0
        for n, vid in enumerate(todo, 1):
            page_token, got = None, 0
            for _ in range(COMMENT_PAGES_PER_VIDEO):
                params = dict(part="snippet", videoId=vid, maxResults=100,
                              order="relevance", textFormat="plainText")
                if page_token:
                    params["pageToken"] = page_token
                res = call("commentThreads", **params)
                if not res:
                    break
                for t in res.get("items", []):
                    c = t["snippet"]["topLevelComment"]
                    s = c["snippet"]
                    cw.writerow({"video_id": vid, "comment_id": c["id"],
                                 "text": s.get("textDisplay", "").replace("\r", " "),
                                 "likes": s.get("likeCount", 0),
                                 "replies": t["snippet"].get("totalReplyCount", 0),
                                 "published_at": s.get("publishedAt", "")})
                    got += 1
                page_token = res.get("nextPageToken")
                if not page_token:
                    break
            if got == 0:  # comments off: record an empty marker so we skip it next time
                cw.writerow({"video_id": vid, "comment_id": "", "text": "", "likes": "",
                             "replies": "", "published_at": ""})
            total += got
            cf.flush()
            if n % 25 == 0:
                print(f"  {n}/{len(todo)} videos, {total} comments so far")
        print(f"\nDone: {total} new comments saved.")
    except QuotaOut:
        print("\nDaily quota used up. Everything so far is saved. Run again tomorrow to continue.")
    finally:
        vf.close()
        cf.close()
    print(f"Files:\n  {VIDEOS_CSV}\n  {COMMENTS_CSV}")


if __name__ == "__main__":
    main()
