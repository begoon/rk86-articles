# rk86-articles

A catalog and searchable reader for the Радио-86РК articles printed in «Радио» magazine (1986–1997).
The texts come from [emuverse.ru](https://emuverse.ru/wiki/Категория:Радио-86РК/Публикации).

Site: https://begoon.github.io/rk86-articles/

## Contents

- 66 articles, each with its issue, authors, a link to the original source and a link back to emuverse
- 35 program listings and tables (hex dumps, assembler, BASIC, Pascal, C). Each has its own page and a `.txt` download
- Full-text search over articles and listings with [Pagefind](https://pagefind.app), including Russian stemming
- [`data/catalog.json`](data/catalog.json): the catalog as machine-readable data

## Layout

```
scripts/fetch.py    download pages and images via the emuverse MediaWiki API -> data/raw, data/images
scripts/build.py    clean the HTML and render the static site -> _site, data/catalog.json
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
