"""
Reddit Scraper — r/Millennials × "gym"
Uses Reddit's public JSON API — NO credentials required.
Outputs: posts.csv, comments.csv
Usage:
    python reddit_scraper_no_auth.py
"""

import csv
import html
import re
import time
import os
import sys
from datetime import datetime, timezone

import requests

# ── Config ─────────────────────────────────────────────────────────────────────
SUBREDDIT   = "Millennials"
QUERY       = "gym"
SORT        = "top"          # relevance | top | new | hot
TIME_FILTER = "all"          # hour | day | week | month | year | all
MAX_POSTS   = 1000
OUT_DIR     = "data"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; gym-research-scraper/1.0; qualitative-research)"
}

SESSION = requests.Session()
SESSION.headers.update(HEADERS)

# ── Text cleaning ──────────────────────────────────────────────────────────────

def clean_text(text):
    if not text or text in ("[deleted]", "[removed]"):
        return text or ""
    text = html.unescape(text)
    text = re.sub(r"[\u200b\u200c\u200d\ufeff]", "", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


# ── HTTP with retry ────────────────────────────────────────────────────────────

def get_json(url, params=None, max_retries=6):
    for attempt in range(1, max_retries + 1):
        try:
            resp = SESSION.get(url, params=params, timeout=30)
            if resp.status_code == 429:
                wait = int(resp.headers.get("Retry-After", 10)) + 2
                print(f"  [rate-limit] sleeping {wait}s …", flush=True)
                time.sleep(wait)
                continue
            if resp.status_code in (500, 502, 503, 504):
                wait = 5 * attempt
                print(f"  [server error {resp.status_code}] retry {attempt} in {wait}s …", flush=True)
                time.sleep(wait)
                continue
            resp.raise_for_status()
            return resp.json()
        except requests.exceptions.RequestException as e:
            if attempt == max_retries:
                print(f"  [failed after {max_retries} attempts: {e}]", flush=True)
                return None
            time.sleep(5 * attempt)
    return None


# ── Fetch all posts via search pagination ──────────────────────────────────────

def fetch_posts():
    """
    Reddit search returns up to 100 results per page.
    We paginate using 'after' token until we hit MAX_POSTS or run out.
    """
    url    = f"https://www.reddit.com/r/{SUBREDDIT}/search.json"
    after  = None
    posts  = []
    page   = 0

    while len(posts) < MAX_POSTS:
        page += 1
        params = {
            "q":           QUERY,
            "sort":        SORT,
            "t":           TIME_FILTER,
            "restrict_sr": "true",   # search only this subreddit
            "limit":       100,
            "raw_json":    1,
        }
        if after:
            params["after"] = after

        print(f"  Fetching posts page {page} (collected so far: {len(posts)}) …", flush=True)
        data = get_json(url, params=params)

        if not data:
            print("  No data returned — stopping pagination.", flush=True)
            break

        children = data.get("data", {}).get("children", [])
        if not children:
            print("  No more posts found.", flush=True)
            break

        for child in children:
            if len(posts) >= MAX_POSTS:
                break
            posts.append(child["data"])

        after = data.get("data", {}).get("after")
        if not after:
            print("  Reached end of results.", flush=True)
            break

        time.sleep(1.5)   # be polite between pages

    return posts


# ── Fetch comments for a single post ──────────────────────────────────────────

def fetch_comments(post_id):
    """
    Returns a flat list of comment dicts by recursively walking the comment tree.
    Uses Reddit's .json endpoint for the post's comment page.
    """
    url  = f"https://www.reddit.com/r/{SUBREDDIT}/comments/{post_id}.json"
    data = get_json(url, params={"raw_json": 1, "limit": 500})

    if not data or len(data) < 2:
        return []

    comment_listing = data[1]  # data[0] = post, data[1] = comments
    return _walk_comments(comment_listing.get("data", {}).get("children", []), post_id)


def _walk_comments(children, post_id, depth=0):
    rows = []
    for child in children:
        kind = child.get("kind")
        if kind == "more":
            # "more" objects require extra API calls; fetch them
            more_ids = child.get("data", {}).get("children", [])
            if more_ids:
                rows.extend(_fetch_more_comments(more_ids, post_id, depth))
            continue

        if kind != "t1":
            continue

        d = child["data"]
        parent_id_full = d.get("parent_id", "")
        parent_comment_id = (
            parent_id_full.split("_", 1)[1]
            if parent_id_full.startswith("t1_")
            else ""
        )

        rows.append({
            "comment_id":        d.get("id", ""),
            "post_id":           post_id,
            "parent_comment_id": parent_comment_id,
            "author":            d.get("author", "[deleted]"),
            "body":              clean_text(d.get("body", "")),
            "score":             d.get("score", 0),
            "created_utc":       datetime.fromtimestamp(
                                     d.get("created_utc", 0), tz=timezone.utc
                                 ).strftime("%Y-%m-%d %H:%M:%S"),
            "depth":             depth,
        })

        # Recurse into replies
        replies = d.get("replies", "")
        if replies and isinstance(replies, dict):
            reply_children = replies.get("data", {}).get("children", [])
            rows.extend(_walk_comments(reply_children, post_id, depth + 1))

    return rows


def _fetch_more_comments(ids, post_id, depth, batch_size=100):
    """Fetch 'MoreComments' objects via the morechildren API endpoint."""
    rows = []
    for i in range(0, len(ids), batch_size):
        batch = ids[i:i + batch_size]
        data  = get_json(
            "https://www.reddit.com/api/morechildren.json",
            params={
                "link_id":  f"t3_{post_id}",
                "children": ",".join(batch),
                "api_type": "json",
                "raw_json": 1,
            },
        )
        if not data:
            continue

        things = data.get("json", {}).get("data", {}).get("things", [])
        rows.extend(_walk_comments(things, post_id, depth))
        time.sleep(1.0)

    return rows


# ── Main ───────────────────────────────────────────────────────────────────────

def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    posts_path    = f"{OUT_DIR}/posts.csv"
    comments_path = f"{OUT_DIR}/comments.csv"

    POSTS_FIELDS = [
        "post_id", "title", "body", "score", "upvote_ratio",
        "num_comments", "author", "created_utc", "url",
    ]
    COMMENTS_FIELDS = [
        "comment_id", "post_id", "parent_comment_id",
        "author", "body", "score", "created_utc", "depth",
    ]

    print(f"🔍  Searching r/{SUBREDDIT} for '{QUERY}' (sort={SORT}, limit={MAX_POSTS}) …\n", flush=True)
    posts = fetch_posts()
    print(f"\n✅  Found {len(posts)} posts. Now fetching comments …\n", flush=True)

    total_comments = 0

    with open(posts_path, "w", newline="", encoding="utf-8") as pf, \
         open(comments_path, "w", newline="", encoding="utf-8") as cf:

        pw = csv.DictWriter(pf, fieldnames=POSTS_FIELDS,    extrasaction="ignore")
        cw = csv.DictWriter(cf, fieldnames=COMMENTS_FIELDS, extrasaction="ignore")
        pw.writeheader()
        cw.writeheader()

        for i, post in enumerate(posts, 1):
            post_id = post.get("id", "")
            title   = clean_text(post.get("title", ""))
            print(f"[{i}/{len(posts)}] {post_id} — {title[:65]}", flush=True)

            pw.writerow({
                "post_id":       post_id,
                "title":         title,
                "body":          clean_text(post.get("selftext", "")),
                "score":         post.get("score", 0),
                "upvote_ratio":  post.get("upvote_ratio", ""),
                "num_comments":  post.get("num_comments", 0),
                "author":        post.get("author", "[deleted]"),
                "created_utc":   datetime.fromtimestamp(
                                     post.get("created_utc", 0), tz=timezone.utc
                                 ).strftime("%Y-%m-%d %H:%M:%S"),
                "url":           f"https://www.reddit.com{post.get('permalink', '')}",
            })

            comments = fetch_comments(post_id)
            for row in comments:
                cw.writerow(row)
            total_comments += len(comments)
            print(f"         → {len(comments)} comments", flush=True)

            time.sleep(1.2)   # polite delay between posts

    print(f"\n🎉  Done!")
    print(f"   Posts:    {len(posts):,}  → {posts_path}")
    print(f"   Comments: {total_comments:,} → {comments_path}")


if __name__ == "__main__":
    main()
