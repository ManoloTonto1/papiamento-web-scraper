# papiamento-web-scraper

Scrapers that collect Papiamento text (with a focus on Aruban Papiamento) for the
[Papiamento-ML](https://github.com/ManoloTonto1/Papiamento-ML) project. Every scraper is polite (one request at a time, a fixed delay
between requests, a generic User-Agent, back-off on errors) and resumable (re-running skips what is
already on disk).

**2026 update.** The original Selenium scraper (`webscraper.py`, 2022) is replaced by API-based scrapers that are faster,
gentler on the sites and resumable. Together they collected about 32k news posts, 1,256 gobierno.aw pages (with
Dutch and English twins for alignment) and several thousand archive.org newspaper issues from the Biblioteca
Nacional Aruba. Scraped text is copyrighted and is used locally only; this repo contains code, not data.

Requirements: Python 3.10+, `requests`, and `beautifulsoup4` for `gobierno_aw_scraper.py`.

| Script | Source | Output |
|---|---|---|
| `archive_text_scraper.py` | archive.org OCR text of Papiamento items | one `.txt` per item |
| `wp_news_scraper.py` | any WordPress site's REST API (used for a local Aruban news site) | `posts.jsonl` + category/tag maps |
| `gobierno_aw_scraper.py` | www.gobierno.aw, Papiamento pages with their Dutch/English twins | `pages.jsonl` |
| `storyweaver_scraper.py` | StoryWeaver (CC BY 4.0 children's books) metadata for one language | `books.jsonl` |
| `webscraper.py` | legacy Selenium scraper | broken, kept for reference only |

## archive_text_scraper.py

Downloads the ready-made OCR text (`<id>_djvu.txt`) of archive.org items instead of PDFs. Most
Papiamento items on archive.org belong to the Biblioteca Nacional Aruba (`BNA-DIG-*`, collection
`bibliotecanacionalaruba`), about 48k text items, including scanned Aruban newspapers.

```bash
# every Papiamento text item in a collection (default: educationaruba)
python archive_text_scraper.py --out ./texts --collection educationaruba
# any archive.org search query
python archive_text_scraper.py --out ./texts --query 'identifier:BNA-DIG-LAGO* AND mediatype:texts'
# a list of identifiers, one per line
python archive_text_scraper.py --out ./texts --ids-file ids.txt --limit 100
```

- Output: `<out>/<identifier>.txt` (raw OCR text). Items without OCR text are listed in `<out>/_no_text.txt` so
  they are not retried.
- Politeness: `--delay` seconds between requests (default 1). Uses the scrape API, which pages past 10k results.
- Licences differ per item (many are "In Copyright" or "Copyright Not Evaluated"); check the `licenseurl`
  field before redistributing anything.

## wp_news_scraper.py

Downloads every post of a WordPress site through `/wp-json/wp/v2/posts` (no HTML page scraping), oldest
id first so pagination stays stable while new posts are published.

```bash
python wp_news_scraper.py --site https://example-news.aw --out ../Papiamento-ML/data/raw/news_site
```

- Output: `<out>/posts.jsonl`, one JSON object per post: `id, date, modified, link, title, excerpt, text,
  categories, tags` (the HTML is stripped to plain text, one paragraph per line, entities unescaped;
  `categories`/`tags` are ids). `<out>/categories.json` and `<out>/tags.json` map ids to names.
- Resumable: fetched pages are listed in `<out>/_pages_done.txt`; posts already in `posts.jsonl` are not
  written twice.
- Politeness: `--delay` seconds between requests (default 2), exponential back-off on 429/5xx (honours
  `Retry-After`). Check the site's robots.txt and terms first.
- News content is copyrighted: keep the output local, do not commit or publish it.

## gobierno_aw_scraper.py

Scrapes the Government of Aruba site. The HTML sitemap (`/sitemap`) lists the Papiamento pages, and
each page's language switcher links to its Dutch (`/nl/...`) and English (`/en/...`) translation when one
exists (a bare `/en` link means there is none).

```bash
python gobierno_aw_scraper.py --out ../Papiamento-ML/data/raw/gobierno_aw [--limit 10]
```

- Output: `<out>/pages.jsonl`, one JSON object per Papiamento page: `pap_url, pap_title, pap_blocks,
  nl_url, nl_title, nl_blocks, en_url, en_title, en_blocks`. `*_blocks` is the page's main content as a
  list of headings, paragraphs, list items and table cells in reading order (`null` when there is no twin).
  Some English twins are untranslated Dutch; the aligner in Papiamento-ML (`nmt/align_gobierno.py`)
  detects and skips them.
- Resumable: pages already in `pages.jsonl` are skipped.
- Politeness: `--delay` seconds between requests (default 1), back-off on 429/5xx. robots.txt only blocks
  a list of SEO crawlers.

## storyweaver_scraper.py

Lists every StoryWeaver book in a language (default `Papiamento (Aruba)`) through StoryWeaver's public API and
records what CC BY 4.0 attribution needs: title, URL, level, publication date, translator/authors,
illustrators, publisher, and the original story it was translated from (title, URL, authors).

```bash
python storyweaver_scraper.py --out ../Papiamento-ML/data/raw/storyweaver [--language "Papiamento (Aruba)"]
```

- Output: `<out>/books.jsonl`, one JSON object per book. Resumable.
- It does not download page text: StoryWeaver's reading endpoint requires an authorised user. The Aruban
  books' text is on archive.org as OCR (`identifier:BNA-DIG-STORYWEAVER-*`, fetch with
  `archive_text_scraper.py --query`), and a registered StoryWeaver user can download books as PDF/ePub.
- Politeness: `--delay` seconds between requests (default 2), back-off on 429/5xx.

## webscraper.py (legacy)

The original Selenium/geckodriver scraper for archive.org. It no longer works and is superseded by
`archive_text_scraper.py`.
