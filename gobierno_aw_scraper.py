"""Scrape the Government of Aruba site (www.gobierno.aw) in Papiamento with its Dutch and English twins.

The site's HTML sitemap (/sitemap) lists the Papiamento pages. Each page's language switcher links to
its translation (/nl/... and /en/...) when one exists; a bare "/en" or "/nl" link means "no translation".
For every Papiamento page this fetches the page and its twins and stores the main content as a list
of text blocks (headings, paragraphs, list items, table cells), in reading order.

Output: <out>/pages.jsonl, one line per Papiamento page:
  {"pap_url", "pap_title", "pap_breadcrumb": [...], "pap_blocks": [...], "nl_url", "nl_title", "nl_blocks", "en_url", "en_title", "en_blocks"}
(missing twins are null). Resumable: Papiamento URLs already in pages.jsonl are skipped.
Polite: one request at a time, --delay seconds between requests (default 1), generic User-Agent,
back-off on 429/5xx. robots.txt only blocks a list of SEO crawlers.

Usage: python gobierno_aw_scraper.py --out ../Papiamento-ML/data/raw/gobierno_aw
       python gobierno_aw_scraper.py --out ... --backfill-breadcrumbs   # add breadcrumbs to older records
"""
import argparse
import json
import time
from pathlib import Path

import requests
from bs4 import BeautifulSoup

SITE = "https://www.gobierno.aw"
UA = {"User-Agent": "Mozilla/5.0 (compatible; research-corpus-bot/1.0)"}
BLOCKS = ["h1", "h2", "h3", "h4", "h5", "h6", "p", "li", "td", "th", "dt", "dd", "figcaption"]


class Client:
    def __init__(self, delay):
        self.delay, self.s = delay, requests.Session()
        self.s.headers.update(UA)

    def get(self, path):
        wait = 10
        for _ in range(6):
            time.sleep(self.delay)
            try:
                r = self.s.get(SITE + path, timeout=60)
            except requests.RequestException as e:
                print(f"  {path}: {e}; retry in {wait}s", flush=True)
                time.sleep(wait)
                wait *= 2
                continue
            if r.status_code == 429 or r.status_code >= 500:
                print(f"  {path}: HTTP {r.status_code}; back off {wait}s", flush=True)
                time.sleep(wait)
                wait *= 2
                continue
            return r
        return None


def parse(html):
    soup = BeautifulSoup(html, "html.parser")
    links = {}
    for a in soup.select("a[hreflang]"):
        lang, href = a.get("hreflang"), a.get("href", "")
        if lang in ("nl", "en") and href.startswith(f"/{lang}/"):  # "/en" alone = no translation
            links[lang] = href
    main = soup.find("main")
    title = soup.title.get_text(" ", strip=True) if soup.title else ""
    blocks = []
    nav = soup.find(id="breadcrumbs") or soup.select_one('[class*="breadcrumb"]')
    breadcrumb = [li.get_text(" ", strip=True) for li in nav.find_all("li")] if nav else []
    if main:
        for t in main(["script", "style", "nav", "noscript", "button", "form"]):
            t.decompose()
        for crumb in main.select('[class*="readcrumb"]'):
            crumb.decompose()
        for el in main.find_all(BLOCKS):
            if el.find(BLOCKS):  # keep the innermost block only (li containing p, etc.)
                continue
            text = " ".join(el.get_text(" ", strip=True).split())
            if text and (not blocks or blocks[-1] != text):
                blocks.append(text)
    return title, blocks, links, breadcrumb


def sitemap_paths(client):
    r = client.get("/sitemap")
    soup = BeautifulSoup(r.text, "html.parser")
    main = soup.find("main") or soup
    paths = []
    for a in main.find_all("a", href=True):
        h = a["href"].split("#")[0].split("?")[0]
        if h.startswith("/") and not h.startswith(("/en", "/nl", "/api")) and len(h) > 1 and h not in paths:
            paths.append(h)
    return paths


def backfill(client, pages):
    recs = [json.loads(l) for l in pages.open(encoding="utf-8")]
    todo = [r for r in recs if "pap_breadcrumb" not in r]
    print(f"backfilling breadcrumbs of {len(todo)} pages", flush=True)
    for n, rec in enumerate(todo, 1):
        r = client.get(rec["pap_url"])
        if r is not None and r.status_code == 200:
            rec["pap_breadcrumb"] = parse(r.text)[3]
        if n % 50 == 0:
            print(f"  {n}/{len(todo)}", flush=True)
    tmp = pages.with_suffix(".tmp")
    tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in recs), encoding="utf-8")
    tmp.replace(pages)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--out", required=True)
    p.add_argument("--delay", type=float, default=1.0)
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--backfill-breadcrumbs", action="store_true",
                   help="re-fetch only the Papiamento pages saved without pap_breadcrumb and add it")
    args = p.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    pages = out / "pages.jsonl"
    done = {json.loads(l)["pap_url"] for l in pages.open(encoding="utf-8")} if pages.exists() else set()
    client = Client(args.delay)
    if args.backfill_breadcrumbs:
        return backfill(client, pages)
    paths = sitemap_paths(client)
    if args.limit:
        paths = paths[: args.limit]
    print(f"{len(paths)} Papiamento pages in the sitemap, {len(done)} already done", flush=True)
    for n, path in enumerate(paths, 1):
        if path in done:
            continue
        r = client.get(path)
        if r is None or r.status_code != 200:
            print(f"[{n}] {path}: {r.status_code if r is not None else 'failed'}", flush=True)
            continue
        title, blocks, links, crumbs = parse(r.text)
        rec = {"pap_url": path, "pap_title": title, "pap_breadcrumb": crumbs, "pap_blocks": blocks}
        for lang in ("nl", "en"):
            rec.update({f"{lang}_url": None, f"{lang}_title": None, f"{lang}_blocks": None})
            if lang in links:
                tr = client.get(links[lang])
                if tr is not None and tr.status_code == 200:
                    t_title, t_blocks, _, _ = parse(tr.text)
                    rec.update({f"{lang}_url": links[lang], f"{lang}_title": t_title, f"{lang}_blocks": t_blocks})
        with pages.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        print(f"[{n}/{len(paths)}] {path}: pap {len(blocks)} blocks, nl {len(rec['nl_blocks'] or [])}, "
              f"en {len(rec['en_blocks'] or [])}", flush=True)


if __name__ == "__main__":
    main()
