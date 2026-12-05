#!/usr/bin/env python3
"""Download the Радио-86РК publications from emuverse.ru via the MediaWiki API.

Writes data/raw/<pageid>.json (title, wikitext, rendered html, images)
and data/raw/index.json, plus data/images/<file> for every image used.
"""

import json
import pathlib
import sys
import time
import urllib.parse
import urllib.request

API = "https://emuverse.ru/w/api.php"
CATEGORY = "Категория:Радио-86РК/Публикации"
UA = "rk86-articles-fetch/1.0"

ROOT = pathlib.Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
IMAGES = ROOT / "data" / "images"


def get(params):
    params = {**params, "format": "json", "formatversion": "2"}
    url = API + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.load(r)
        except Exception as e:  # noqa: BLE001
            print(f"  retry {attempt + 1}: {e}", file=sys.stderr)
            time.sleep(2 + attempt * 3)
    raise SystemExit(f"failed: {url}")


def download(url, dest):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=120) as r:
        dest.write_bytes(r.read())


def members():
    out, cont = [], {}
    while True:
        d = get({"action": "query", "list": "categorymembers", "cmtitle": CATEGORY, "cmlimit": "500", **cont})
        out += d["query"]["categorymembers"]
        if "continue" not in d:
            return out
        cont = d["continue"]


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    IMAGES.mkdir(parents=True, exist_ok=True)
    pages = members()
    print(f"{len(pages)} pages")
    index, all_images = [], set()
    for i, p in enumerate(pages, 1):
        print(f"[{i}/{len(pages)}] {p['title']}")
        d = get({"action": "parse", "pageid": p["pageid"], "prop": "wikitext|text|images|displaytitle", "disablelimitreport": "1", "disableeditsection": "1"})["parse"]
        rec = {
            "pageid": p["pageid"],
            "title": d["title"],
            "wikitext": d["wikitext"],
            "html": d["text"],
            "images": d["images"],
        }
        (RAW / f"{p['pageid']}.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
        index.append({"pageid": p["pageid"], "title": d["title"]})
        all_images.update(d["images"])
        time.sleep(0.3)
    (RAW / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")

    names = sorted(all_images)
    print(f"{len(names)} images")
    for k in range(0, len(names), 40):
        chunk = names[k : k + 40]
        d = get({"action": "query", "titles": "|".join("Файл:" + n for n in chunk), "prop": "imageinfo", "iiprop": "url"})
        for page in d["query"]["pages"]:
            info = page.get("imageinfo")
            if not info:
                print(f"  missing: {page['title']}")
                continue
            name = page["title"].split(":", 1)[1].replace(" ", "_")
            dest = IMAGES / name
            if not dest.exists():
                print(f"  {name}")
                download(info[0]["url"], dest)
                time.sleep(0.2)


if __name__ == "__main__":
    main()
