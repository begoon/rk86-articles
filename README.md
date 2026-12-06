# rk86-articles

A catalog and searchable reader for the Радио-86РК articles printed in «Радио» magazine (1986–1997).
The texts come from [emuverse.ru](https://emuverse.ru/wiki/Категория:Радио-86РК/Публикации).

Site: https://articles.rk86.ru/ (also reachable as https://rk86.ru/articles). Programs from the dumps open
in the [Радио-86РК emulator](https://rk86.ru) with one click.

## Contents

- 66 articles, each with its issue, authors, a link to the original source and a link back to emuverse
- 35 program listings and tables (hex dumps, assembler, BASIC, Pascal, C). Each has its own page and a `.txt` download
- Full-text search over articles and listings with [Pagefind](https://pagefind.app), including Russian stemming
- [`data/catalog.json`](data/catalog.json): the catalog as machine-readable data
- Binary images of the 33 hex dumps printed in the articles, with checksum verification (see below)
- [`llms.txt`](https://articles.rk86.ru/llms.txt), `llms-full.txt` and an `index.md` next to every
  article page, so LLMs can read the site as Markdown ([llmstxt.org](https://llmstxt.org))

## Binary files from hex dumps

Every hex dump in an article or listing gets two files next to its page:

- `.bin`: the raw bytes from the start address to the end address
- `.rkr`: a Радио-86РК tape image: `E6`, start and end address (big-endian), the data, `00 00 E6`,
  then the Monitor checksum (big-endian)

The dumps come from scanned magazine pages, so `scripts/dumps.py` corrects the scan and checks the result:

- Look-alike characters are mapped to hex digits: Cyrillic А/В/С/Е/О/З/Д/Г, `O`→`0`, `P`→`F`, `S`→`5`
- An address that breaks the line sequence is repaired by a majority vote of neighbouring lines
- Per-line checksums (`… 5B57` or `CS=5D61`) are verified. The algorithm (Monitor routine F82A, or the
  variant that adds every byte into the high byte) is picked by which matches most lines.
  - An unreadable byte is recovered from the line checksum when exactly one value fits
  - A mismatching line is corrected only when exactly one single-digit change fits (8↔B, 0↔D, …).
    Otherwise it is reported.
- "Контрольная сумма блока" lines inside a dump are verified
- Block and total checksums printed in the article text are verified. They are collected
  automatically by `scripts/stated.py`, plus totals stated in prose listed in
  [`data/stated-checksums.json`](data/stated-checksums.json).

Each fix and each mismatch is listed under the dump on the site and in `catalog.json`.
Unreadable bytes are written as `00`.

When the scan is too damaged to repair, a dump can be restored from another source (for example a tape
file from the [rk86.ru](https://rk86.ru) catalog). [`data/restored.json`](data/restored.json) maps the page
title to a hex listing in `data/restored/` (or, for a few bytes, to `"bytes": {"647E": ["C8", "reason"]}`),
names the source and gives notes on how it was reconciled.
Its bytes replace the scanned ones in `.bin` and `.rkr`, every replaced byte is listed in the notes,
the article's checksums still verify the result, and the corrected listing is offered as `<name>-restored.txt`.

## Layout

```
scripts/fetch.py    download pages and images via the emuverse MediaWiki API -> data/raw, data/images
scripts/build.py    clean the HTML and render the static site -> _site, data/catalog.json
scripts/dumps.py    parse hex dumps, repair OCR errors, verify checksums, write .bin/.rkr
scripts/stated.py   collect checksums printed in the article text
scripts/llms.py     Markdown export: llms.txt, llms-full.txt, a/<slug>/index.md
static/             style.css, app.js, favicon
```

## Build locally

```sh
python3 scripts/fetch.py               # only to refresh data/ from emuverse
python3 scripts/build.py
npx -y pagefind@1.3.0 --site _site
python3 -m http.server -d _site 8000
```

Every push to `main` deploys to GitHub Pages through `.github/workflows/pages.yml`.

## Copyright

The articles are © their authors and «Радио» magazine. They are reproduced here, as on emuverse.ru,
for non-commercial educational use, and every page credits the authors and links to its source.
