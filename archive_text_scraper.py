"""Download the OCR text of Papiamento items on archive.org.

Uses archive.org's search and download APIs instead of driving a browser, and fetches the
ready-made OCR text (`*_djvu.txt`) instead of PDFs. Resumable: items already on disk are skipped
(items without OCR text are remembered in <out>/_no_text.txt so they are not retried).

Usage:
  python archive_text_scraper.py --out ./texts [--collection educationaruba]
  python archive_text_scraper.py --out ./texts --query 'identifier:BNA-DIG-LAGO* AND mediatype:texts'
  python archive_text_scraper.py --out ./texts --ids-file ids.txt [--limit 100]
"""
import argparse
import time
from pathlib import Path

import requests

SCRAPE = "https://archive.org/services/search/v1/scrape"
UA = {"User-Agent": "Mozilla/5.0 (compatible; research-corpus-bot/1.0)"}
PAP = "language:(Papiamento OR pap OR papiamentu)"


def search(query, delay):
    """All identifiers matching an archive.org query (the scrape API pages past 10k results)."""
    ids, cursor = [], None
    while True:
        params = {"q": query, "fields": "identifier", "count": 10000}
        if cursor:
            params["cursor"] = cursor
        r = requests.get(SCRAPE, params=params, headers=UA, timeout=120)
        r.raise_for_status()
        data = r.json()
        ids += [d["identifier"] for d in data["items"]]
        cursor = data.get("cursor")
        if not cursor:
            return ids
        time.sleep(delay)


def fetch_text(session, identifier, delay):
    """OCR text of an item: try the usual `<id>_djvu.txt` name first, else look it up in the file list."""
    r = session.get(f"https://archive.org/download/{identifier}/{identifier}_djvu.txt", timeout=120)
    if r.ok:
        return r.text
    time.sleep(delay)
    files = session.get(f"https://archive.org/metadata/{identifier}/files", timeout=60).json().get("result", [])
    name = next((f["name"] for f in files if f["name"].endswith("_djvu.txt") and not f["name"].startswith("history/")), None)
    if not name:
        return None
    time.sleep(delay)
    r = session.get(f"https://archive.org/download/{identifier}/{requests.utils.quote(name)}", timeout=120)
    r.raise_for_status()
    return r.text


def main():
    p = argparse.ArgumentParser()
    src = p.add_mutually_exclusive_group()
    src.add_argument("--collection", default="educationaruba", help="Papiamento texts in this collection")
    src.add_argument("--query", help="raw archive.org search query")
    src.add_argument("--ids-file", help="file with one identifier per line")
    p.add_argument("--out", default="./texts")
    p.add_argument("--limit", type=int, default=0, help="stop after this many identifiers (0 = all)")
    p.add_argument("--delay", type=float, default=1.0, help="seconds between requests (keep >= 1)")
    args = p.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    if args.ids_file:
        ids = [l.strip() for l in Path(args.ids_file).read_text().splitlines() if l.strip()]
    else:
        ids = search(args.query or f"collection:{args.collection} AND mediatype:texts AND {PAP}", args.delay)
    if args.limit:
        ids = ids[: args.limit]
    no_text_file = out / "_no_text.txt"
    no_text = set(no_text_file.read_text().split()) if no_text_file.exists() else set()
    print(f"{len(ids)} items", flush=True)

    session = requests.Session()
    session.headers.update(UA)
    for n, ident in enumerate(ids, 1):
        dest = out / f"{ident}.txt"
        if dest.exists() or ident in no_text:
            continue
        try:
            text = fetch_text(session, ident, args.delay)
            if text is None:
                print(f"[{n}] {ident}: no OCR text", flush=True)
                with no_text_file.open("a") as f:
                    f.write(ident + "\n")
            else:
                dest.write_text(text, encoding="utf-8")
                print(f"[{n}/{len(ids)}] {ident}: {len(text) // 1024} KB", flush=True)
        except (requests.RequestException, ValueError) as e:
            print(f"[{n}] {ident}: {e}", flush=True)
        time.sleep(args.delay)


if __name__ == "__main__":
    main()
