"""Collect the metadata (attribution) of StoryWeaver books in a language through StoryWeaver's public API.

StoryWeaver (storyweaver.org.in, Pratham Books) publishes children's books under CC BY 4.0. This script
lists every book in a language (default "Papiamento (Aruba)") and records, per book, what CC BY 4.0
attribution needs: title, authors/translators, illustrators, publisher, URL, published date, level, and
the English (or other) original it was translated from.

It does NOT download page text: the reading endpoint (/api/v1/stories/<slug>/read) answers 401 for
anonymous clients, and this script does not log in or work around that. Page text for the Aruban books
is available as OCR on archive.org (identifier:BNA-DIG-STORYWEAVER-*, use archive_text_scraper.py), and
book files can be downloaded by a registered StoryWeaver user.

Output: <out>/books.jsonl (one line per book, with an "original" object), resumable.
Polite: --delay seconds between requests (default 2), generic User-Agent.

Usage: python storyweaver_scraper.py --out ../Papiamento-ML/data/raw/storyweaver [--language "Papiamento (Aruba)"]
"""
import argparse
import json
import time
from pathlib import Path

import requests

API = "https://storyweaver.org.in/api/v1"
SITE = "https://storyweaver.org.in/en/stories/"
UA = {"User-Agent": "Mozilla/5.0 (compatible; research-corpus-bot/1.0)", "Accept": "application/json"}


def get(s, url, params=None, delay=2.0):
    for wait in (10, 30, 90):
        time.sleep(delay)
        r = s.get(url, params=params, timeout=60)
        if r.status_code == 429 or r.status_code >= 500:
            time.sleep(wait)
            continue
        return r
    return r


def people(xs):
    return [x.get("name") for x in (xs or []) if x.get("name")]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", required=True)
    p.add_argument("--language", default="Papiamento (Aruba)")
    p.add_argument("--delay", type=float, default=2.0)
    args = p.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    books_file = out / "books.jsonl"
    done = {json.loads(l)["id"] for l in books_file.open(encoding="utf-8")} if books_file.exists() else set()
    s = requests.Session()
    s.headers.update(UA)

    slugs, page = [], 1
    while True:
        r = get(s, f"{API}/books-search", {"languages[]": args.language, "page": page, "per_page": 24}, args.delay).json()
        slugs += [b["slug"] for b in r["data"]]
        if page >= r["metadata"]["totalPages"]:
            break
        page += 1
    print(f"{len(slugs)} books in {args.language}", flush=True)

    for n, slug in enumerate(slugs, 1):
        if int(slug.split("-")[0]) in done:
            continue
        d = get(s, f"{API}/stories/{slug}", delay=args.delay).json().get("data", {})
        o = d.get("originalStory") or {}
        rec = {
            "id": d.get("id"), "slug": slug, "title": d.get("name"), "language": d.get("language"),
            "url": SITE + slug, "level": d.get("level"), "published": d.get("publishedDate"),
            "description": d.get("description"), "is_translation": d.get("isTranslation"),
            "authors_or_translators": people(d.get("authors")), "illustrators": people(d.get("illustrators")),
            "publisher": (d.get("publisher") or {}).get("name"), "copyright_notice": d.get("copyrightNotice"),
            "licence": "CC BY 4.0",
            "original": {"id": o.get("id"), "title": o.get("name"), "slug": o.get("slug"),
                         "url": SITE + o["slug"] if o.get("slug") else None,
                         "authors": people(o.get("authors"))} if o else None,
        }
        with books_file.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        print(f"[{n}/{len(slugs)}] {rec['title']} <- {(rec['original'] or {}).get('title')}", flush=True)


if __name__ == "__main__":
    main()
