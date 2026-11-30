"""Download every post of a WordPress site through its REST API (/wp-json/wp/v2/posts).

Fetches posts in a stable order (oldest id first), strips the HTML to plain text and writes one JSON
line per post: id, date, modified, link, title, excerpt, text, categories, tags (category/tag ids).
Also saves the id -> name maps of categories and tags (categories.json, tags.json).

Resumable: pages already fetched are listed in <out>/_pages_done.txt and skipped on the next run.
Polite: one request at a time, --delay seconds between requests (default 2), generic User-Agent,
exponential back-off on 429 and 5xx responses (honours Retry-After).

Usage: python wp_news_scraper.py --site https://24ora.com --out ../Papiamento-ML/data/raw/news_24ora
"""
import argparse
import html
import json
import re
import time
from pathlib import Path

import requests

UA = {"User-Agent": "Mozilla/5.0 (compatible; research-corpus-bot/1.0)"}
FIELDS = "id,date,modified,link,title,excerpt,content,categories,tags"
BLOCK_TAGS = re.compile(r"</?(p|div|br|h[1-6]|li|ul|ol|blockquote|figure|figcaption|tr|table|section)\b[^>]*>", re.I)
DROP_TAGS = re.compile(r"<(script|style|figcaption|iframe|noscript)\b.*?</\1>", re.I | re.S)


def html_to_text(s):
    s = DROP_TAGS.sub(" ", s or "")
    s = BLOCK_TAGS.sub("\n", s)
    s = re.sub(r"<[^>]+>", "", s)
    s = html.unescape(s).replace(" ", " ")
    lines = [re.sub(r"[ \t]+", " ", l).strip() for l in s.split("\n")]
    return "\n".join(l for l in lines if l)


class Client:
    def __init__(self, delay):
        self.delay, self.s = delay, requests.Session()
        self.s.headers.update(UA)

    def get(self, url, params):
        wait = 10
        for attempt in range(8):
            time.sleep(self.delay)
            try:
                r = self.s.get(url, params=params, timeout=120)
            except requests.RequestException as e:
                print(f"  {e}; retrying in {wait}s", flush=True)
                time.sleep(wait)
                wait = min(wait * 2, 600)
                continue
            if r.status_code == 429 or r.status_code >= 500:
                retry = r.headers.get("Retry-After")
                pause = int(retry) if retry and retry.isdigit() else wait
                print(f"  HTTP {r.status_code}; backing off {pause}s", flush=True)
                time.sleep(pause)
                wait = min(wait * 2, 600)
                continue
            return r
        raise RuntimeError(f"giving up on {url} {params}")


def fetch_terms(client, api, kind, out):
    terms, page = {}, 1
    while True:
        r = client.get(f"{api}/{kind}", {"per_page": 100, "page": page, "_fields": "id,name,slug,count,parent"})
        if r.status_code == 400:  # past the last page
            break
        r.raise_for_status()
        batch = r.json()
        terms.update({t["id"]: t for t in batch})
        if page >= int(r.headers.get("X-WP-TotalPages", page)) or not batch:
            break
        page += 1
    (out / f"{kind}.json").write_text(json.dumps(terms, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"{kind}: {len(terms)}", flush=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--site", required=True, help="site root, e.g. https://news.example.com")
    p.add_argument("--out", required=True)
    p.add_argument("--per-page", type=int, default=100)
    p.add_argument("--delay", type=float, default=2.0, help="seconds between requests (keep >= 2)")
    p.add_argument("--skip-terms", action="store_true", help="do not (re)fetch categories.json / tags.json")
    args = p.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    api = args.site.rstrip("/") + "/wp-json/wp/v2"
    client = Client(args.delay)

    if not args.skip_terms:
        fetch_terms(client, api, "categories", out)
        fetch_terms(client, api, "tags", out)

    done_file, posts_file = out / "_pages_done.txt", out / "posts.jsonl"
    done = set(map(int, done_file.read_text().split())) if done_file.exists() else set()
    seen = set()
    if posts_file.exists():
        seen = {json.loads(l)["id"] for l in posts_file.open(encoding="utf-8")}
    params = {"per_page": args.per_page, "orderby": "id", "order": "asc", "_fields": FIELDS}
    page, total_pages = 1, None
    while total_pages is None or page <= total_pages:
        if page in done and total_pages is not None:
            page += 1
            continue
        r = client.get(f"{api}/posts", {**params, "page": page})
        if r.status_code == 400:
            break
        r.raise_for_status()
        total_pages = int(r.headers.get("X-WP-TotalPages", 1))
        new = 0
        with posts_file.open("a", encoding="utf-8") as f:
            for post in r.json():
                if post["id"] in seen:
                    continue
                seen.add(post["id"])
                new += 1
                f.write(json.dumps({
                    "id": post["id"], "date": post.get("date"), "modified": post.get("modified"),
                    "link": post.get("link"),
                    "title": html_to_text(post.get("title", {}).get("rendered", "")),
                    "excerpt": html_to_text(post.get("excerpt", {}).get("rendered", "")),
                    "text": html_to_text(post.get("content", {}).get("rendered", "")),
                    "categories": post.get("categories", []), "tags": post.get("tags", []),
                }, ensure_ascii=False) + "\n")
        with done_file.open("a") as f:
            f.write(f"{page}\n")
        print(f"page {page}/{total_pages}: {new} new posts ({len(seen)} total)", flush=True)
        page += 1


if __name__ == "__main__":
    main()
