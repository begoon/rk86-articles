#!/usr/bin/env python3
"""Build the static site into _site/ from data/raw (see fetch.py).

Also writes data/catalog.json. Search index is built afterwards by Pagefind.
"""

import html
import json
import pathlib
import re
import shutil
import urllib.parse

import dumps
import llms
import stated

ROOT = pathlib.Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
IMAGES = ROOT / "data" / "images"
STATIC = ROOT / "static"
RESTORED = ROOT / "data" / "restored.json"
OUT = ROOT / "_site"

WIKI = "https://emuverse.ru/wiki/"
CATEGORY_URL = WIKI + urllib.parse.quote("Категория:Радио-86РК/Публикации")
REPO_URL = "https://github.com/begoon/rk86-articles"
PREFIX = "Радио-86РК/"

MONTHS = ["", "январь", "февраль", "март", "апрель", "май", "июнь", "июль", "август", "сентябрь", "октябрь", "ноябрь", "декабрь"]

TRANSLIT = dict(
    zip(
        "абвгдеёжзийклмнопрстуфхцчшщъыьэюя",
        ["a", "b", "v", "g", "d", "e", "e", "zh", "z", "i", "y", "k", "l", "m", "n", "o", "p", "r", "s", "t", "u", "f", "kh", "ts", "ch", "sh", "shch", "", "y", "", "e", "yu", "ya"],
    )
)


def slugify(s):
    s = "".join(TRANSLIT.get(c, c) for c in s.lower())
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s


def wiki_url(title):
    return WIKI + urllib.parse.quote(title.replace(" ", "_"), safe="/:,")


def esc(s):
    return html.escape(s, quote=True)


# ---------------------------------------------------------------- metadata


def parse_issue(label):
    """'Радио 04-07-86' -> (1986, [4, 7], 'Радио № 4–7, 1986')"""
    m = re.fullmatch(r"Радио (.+)-(\d\d)", label)
    months_part, yy = m.group(1), int(m.group(2))
    year = 1900 + yy
    nums = [int(x) for x in re.split(r"[-,]", months_part)]
    sep = "–" if "-" in months_part else ", "
    pretty = f"«Радио» № {sep.join(str(n) for n in nums)}, {year}"
    return year, nums, pretty


def parse_template(wikitext):
    m = re.search(r"\{\{ДИ\s*\|(.*?)\}\}", wikitext, re.S)
    out = {}
    if m:
        for part in m.group(1).split("|"):
            if "=" in part:
                k, v = part.split("=", 1)
                out[k.strip()] = v.strip()
    return out


NAME_RE = re.compile(r"([A-ZА-ЯЁ]\.\s*(?:[A-ZА-ЯЁ]\.\s*)?)([A-ZА-ЯЁ][A-ZА-ЯЁa-zа-яё-]+)")


def parse_authors(s):
    names = []
    for initials, surname in NAME_RE.findall(s or ""):
        initials = re.sub(r"\s+", "", initials).translate(str.maketrans("ABCEHKMOPTX", "АВСЕНКМОРТХ")).replace(".", ". ").strip()
        surname = surname[0] + surname[1:].lower()
        surname = "-".join(p[:1].upper() + p[1:] for p in surname.split("-"))
        names.append(f"{initials} {surname}")
    return names


# ---------------------------------------------------------------- html cleanup


def image_name(src):
    src = urllib.parse.unquote(src)
    m = re.search(r"/w/images/thumb/[0-9a-f]/[0-9a-f]{2}/([^/]+)/", src) or re.search(r"/w/images/[0-9a-f]/[0-9a-f]{2}/([^/?]+)", src)
    return m.group(1) if m else None


def clean_html(raw, titles_to_url, depth):
    up = "../" * depth
    s = raw
    s = re.sub(r'^<div class="mw-parser-output">', "", s)
    s = re.sub(r"</div>\s*$", "", s)
    # copyright / source box (rendered into page header instead)
    s = re.sub(r'<table cellspacing="8"[^>]*background-color:#f1f1de.*?</table>', "", s, count=1, flags=re.S)
    # TOCright wrapper and plain TOC
    s = re.sub(r'<table align="right"[^>]*>.*?</table>', "", s, flags=re.S)
    s = re.sub(r'<div id="toc".*?</ul>\s*</div>', "", s, flags=re.S)
    s = re.sub(r"<!--.*?-->", "", s, flags=re.S)

    def img(m):
        tag = m.group(0)
        src = re.search(r'src="([^"]+)"', tag).group(1)
        name = image_name(src)
        if not name:
            return tag
        w = re.search(r'width="(\d+)"', tag)
        h = re.search(r'height="(\d+)"', tag)
        wh = (f' width="{w.group(1)}"' if w else "") + (f' height="{h.group(1)}"' if h else "")
        return f'<img src="{up}images/{esc(name)}" alt=""{wh} loading="lazy" decoding="async">'

    s = re.sub(r"<img [^>]*>", img, s)

    def link(m):
        attrs = m.group(1)
        href = re.search(r'href="([^"]*)"', attrs)
        if not href:
            return m.group(0)
        h = html.unescape(href.group(1))
        if h.startswith("/wiki/"):
            target = urllib.parse.unquote(h[6:])
            frag = ""
            if "#" in target:
                target, frag = target.split("#", 1)
                frag = "#" + frag
            title = target.replace("_", " ")
            if title.startswith("Файл:"):
                return f'<a href="{up}images/{esc(title[5:].replace(" ", "_"))}" class="img-link">'
            if title in titles_to_url:
                return f'<a href="{up}{titles_to_url[title]}{esc(frag)}">'
            return f'<a href="{esc(wiki_url(title))}{esc(frag)}" class="ext" rel="noopener">'
        if h.startswith("/"):
            return f'<a href="https://emuverse.ru{esc(h)}" class="ext" rel="noopener">'
        if h.startswith("#"):
            return f'<a href="{esc(h)}">'
        return f'<a href="{esc(h)}" class="ext" rel="nofollow noopener">'

    s = re.sub(r"<a ([^>]*)>", link, s)
    # strip presentational attributes
    junk = re.compile(r'\s(?:style|cellspacing|cellpadding|decoding|typeof|bgcolor|valign|width|height|border)="[^"]*"')
    s = re.sub(r"<(?!img\b)([a-z0-9]+)(\s[^>]*)>", lambda m: f"<{m.group(1)}{junk.sub('', m.group(2))}>", s)
    s = re.sub(r'<table([^>]*)\salign="center"', r'<table\1 data-center', s)
    s = s.replace('<figcaption></figcaption>', "")
    s = re.sub(r'<span class="mw-headline" id="([^"]+)">(.*?)</span>', r'\2', s)
    # headings: keep ids for toc anchors
    s = re.sub(r"<p>\s*<br\s*/?>\s*</p>", "", s)
    # wrap tables for horizontal scrolling
    s = re.sub(r"(<table.*?</table>)", r'<div class="table-wrap">\1</div>', s, flags=re.S)
    return s.strip()


def headings(s):
    out = []
    for m in re.finditer(r'<h([23]) id="([^"]+)">(.*?)</h\1>', s, re.S):
        text = re.sub(r"<[^>]+>", "", m.group(3)).strip()
        out.append((int(m.group(1)), m.group(2), html.unescape(text)))
    return out


def pre_text(raw_html):
    blocks = re.findall(r"<pre[^>]*>(.*?)</pre>", raw_html, re.S)
    return "\n\n".join(html.unescape(re.sub(r"<[^>]+>", "", b)).strip("\n") for b in blocks)


CHIP_RE = re.compile(r"(?<![А-ЯЁA-Z0-9])(?:К[А-Я]{0,2})?(\d{3,4})([А-Я]{2}\d{1,3}[А-Я]?)(?![А-ЯЁA-Z0-9])")


def chip_aliases(s):
    """Add the short forms of chip names for search right after each name,
    hidden: КР580ВГ75 -> КР580ВГ75<span hidden> 580ВГ75 ВГ75</span>."""

    def alias(m):
        forms = [m.group(1) + m.group(2)] if m.group(0) != m.group(1) + m.group(2) else []
        return f"{m.group(0)}<span hidden> {' '.join(forms + [m.group(2)])}</span>"

    parts = re.split(r"(<[^>]+>)", s)
    return "".join(p if p.startswith("<") else CHIP_RE.sub(alias, p) for p in parts)


def tune_headings(s):
    """MediaWiki puts the id on the span; move it to the heading."""
    # an empty legacy-anchor span (<span id=".D0.91..."></span>) may come first
    return re.sub(r'<h([23])>(?:<span id="[^"]*"></span>)?<span class="mw-headline" id="([^"]+)">(.*?)</span></h\1>', r'<h\1 id="\2">\3</h\1>', s, flags=re.S)


# ---------------------------------------------------------------- templates


STATUS_TEXT = {
    ("ok", True): ("ok", "✓ контрольные суммы сходятся"),
    ("ok", False): ("plain", "контрольных сумм для проверки нет"),
    ("warn", True): ("warn", "⚠ контрольные суммы сходятся, есть замечания"),
    ("warn", False): ("warn", "⚠ есть замечания"),
    ("err", True): ("err", "✗ есть расхождения"),
    ("err", False): ("err", "✗ есть расхождения"),
}


EMULATOR = "https://rk86.ru/"


def emulator_url(mode, rkr_path):
    """rk86.ru autoload link: ?run= loads and starts, ?load= only loads."""
    return f"{EMULATOR}?{mode}=" + urllib.parse.quote(llms.SITE + rkr_path, safe="")


def load_restored(title):
    """Restored dump for a page from data/restored.json, or None."""
    manifest = json.loads(RESTORED.read_text(encoding="utf-8")) if RESTORED.exists() else {}
    item = manifest.get(title)
    if item is None:
        return None
    notes = [(n["kind"], n["text"]) for n in item.get("notes", [])]
    if "file" in item:
        # a whole listing from another source
        mem = dumps.parse_restored((RESTORED.parent / item["file"]).read_text(encoding="utf-8"))
    else:
        # single bytes, each with the reason: {"647E": ["C8", "why"]}
        mem = {int(a, 16): int(v, 16) for a, (v, _) in item["bytes"].items()}
        notes += [("fix", f"{a}: {why}") for a, (_, why) in item["bytes"].items()]
    return {"mem": mem, "source": item["source"], "url": item.get("url"), "name": item.get("name"), "notes": notes}


def listing(segments):
    """Hex listing of segments, 16 bytes per line aligned to the address."""
    rows = []
    for g in segments:
        for line in range(g["start"] & ~0xF, g["end"] + 1, 16):
            cells = [f"{g['data'][a - g['start']]:02X}" if g["start"] <= a <= g["end"] else None for a in range(line, line + 16)]
            rows.append((line, cells))
    return rows


def restored_view(rest, replaced, segments, txt_name):
    """Collapsible restored dump with the replaced bytes highlighted."""
    old = {a: p for a, p, _ in replaced}
    rows = []
    for line, cells in listing(segments):
        out = []
        for i, c in enumerate(cells):
            a = line + i
            if c is None:
                out.append("  ")
            elif a in old:
                was = "нет в таблице" if old[a] is None else f"в журнале: {old[a]}"
                out.append(f'<mark title="{fmt_addr(a)} {esc(was)}">{c}</mark>')
            else:
                out.append(c)
        rows.append(f"{fmt_addr(line)} " + " ".join(out))
    source = esc(rest["source"])
    if rest["url"] and rest["name"]:
        source = source.replace(esc(rest["name"]), f'<a href="{esc(rest["url"])}" rel="noopener">{esc(rest["name"])}</a>', 1)
    return (
        f"<details class='dump-restored'><summary>Исправленная таблица · заменено {len(replaced)} {dumps.bytes_word(len(replaced))}</summary>"
        f"<p>Сверена с {source}. Выделены байты, которые отличаются от напечатанных; при наведении видно, что было в журнале. "
        f'<a href="{txt_name}" download>Скачать .txt</a></p>'
        f"<pre>{chr(10).join(rows)}</pre></details>"
    )


def plural(n, one, few, many):
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def segments_of(dump_records):
    return [g for x in dump_records for g in x["segments"]]


def run_chip(seg, label="▶ запустить"):
    return (
        f'<a class="chip run" href="{emulator_url("run", seg["rkr"])}" target="_blank" rel="noopener" '
        f'title="Загрузить в эмулятор rk86.ru и запустить с адреса {seg["start"]}">{label}</a>'
    )


def fmt_addr(a):
    return f"{a:04X}"


def process_dumps(raw_html, page_title, page_name, is_listing, out_dir, url_dir, stated_all):
    """Find hex dumps in a page, write .bin/.rkr files and return
    (records for catalog, {pre index: bar html})."""
    records, bars, used = [], {}, set()
    restored = load_restored(page_title)
    pres = re.findall(r"<pre[^>]*>(.*?)</pre>", raw_html, re.S)
    found = []
    for i, pre in enumerate(pres):
        d = dumps.find_dumps(html.unescape(re.sub(r"<[^>]+>", "", pre)))
        if d:
            found.append((i, d))
    for n, (i, d) in enumerate(found, 1):
        if is_listing and len(found) == 1:
            label = page_name
        else:
            label = d["label"] or (f"Коды программы {n}" if len(found) > 1 else "Коды программы")
        own = [s for s in stated_all if s.get("table") in (None, label, page_name)]
        # a restored dump is keyed by page, so it applies to a page's only dump
        rest = restored if len(found) == 1 else None
        a = dumps.analyse(d, own, rest)
        base = slugify(label.replace(".txt", "")) or f"dump-{n}"
        restored_txt = None
        if rest is not None:
            restored_txt = f"{base}-restored.txt"
            text = ""
            for line, cells in listing(a["segments"]):
                first = next(i for i, c in enumerate(cells) if c)
                text += f"{fmt_addr(line + first)} {' '.join(c for c in cells if c)}\n"
            (out_dir / restored_txt).write_text(text, encoding="utf-8")
        segs = []
        for seg in a["segments"]:
            name = base if len(a["segments"]) == 1 else f"{base}-{seg['start']:04x}"
            while name in used:
                name += "-x"
            used.add(name)
            (out_dir / f"{name}.bin").write_bytes(seg["data"])
            (out_dir / f"{name}.rkr").write_bytes(dumps.rkr(seg))
            segs.append(
                {
                    "start": f"{seg['start']:04X}",
                    "end": f"{seg['end']:04X}",
                    "size": len(seg["data"]),
                    "checksum": f"{seg['cs']:04X}",
                    "bin": f"{url_dir}{name}.bin",
                    "rkr": f"{url_dir}{name}.rkr",
                    "_file": name,
                }
            )
        cls, status_text = STATUS_TEXT[(a["status"], a["verified"])]
        rec = {
            "label": label,
            "status": a["status"],
            "verified": a["verified"],
            "line_checksums": a["line_cs"] and {k: a["line_cs"][k] for k in ("algo", "lines", "bad")},
            "block_checksums": a["block_cs"] and {k: a["block_cs"][k] for k in ("algo", "blocks", "bad")},
            "stated_checksums": [
                {"start": f"{x['start']:04X}", "end": f"{x['end']:04X}", "stated": [f"{v:04X}" for v in x["stated"]], "computed": f"{x['computed']:04X}", "ok": x["ok"]}
                for x in a["stated"]
            ],
            "segments": [{k: v for k, v in g.items() if k != "_file"} for g in segs],
            "notes": [{"kind": k, "text": t} for k, t in a["notes"]],
        }
        if restored_txt:
            rec["restored"] = {
                "txt": f"{url_dir}{restored_txt}",
                "source": rest["url"],
                "replaced": [{"addr": f"{x:04X}", "printed": p, "value": f"{v:02X}"} for x, p, v in a["replaced"]],
            }
        records.append(rec)
        files = "".join(
            f'<span class="dump-seg"><span class="mono">{g["start"]}–{g["end"]} · {g["size"]} байт · КС {g["checksum"]}</span>'
            f'<a class="chip" href="{g["_file"]}.bin" download>.bin</a><a class="chip" href="{g["_file"]}.rkr" download title="Формат ленты «Радио-86РК»: E6, начало, конец, данные, 00 00 E6, контрольная сумма">.rkr</a>'
            f"{run_chip(g)}"
            f'<a class="chip" href="{emulator_url("load", g["rkr"])}" target="_blank" rel="noopener" title="Загрузить в эмулятор rk86.ru без запуска">загрузить без запуска</a></span>'
            for g in segs
        )
        icon = {"ok": "ok", "fix": "fix", "warn": "warn", "err": "err"}
        items = "".join(f'<li class="n-{icon[k]}">{esc(t)}</li>' for k, t in a["notes"])
        n_issues = sum(1 for k, _ in a["notes"] if k in ("warn", "err"))
        summary = "Проверка и исправления" + (f" · {n_issues} замечаний" if n_issues else "")
        details = f"<details><summary>{summary}</summary><ul class='dump-notes'>{items}</ul></details>" if items else ""
        if restored_txt:
            details += restored_view(rest, a["replaced"], a["segments"], restored_txt)
        bars[i] = (
            f'<div class="dump-bar s-{cls}" data-pagefind-ignore>'
            f'<div class="dump-head"><b>{esc(label)}</b><span class="dump-status">{status_text}</span></div>'
            f'<div class="dump-files">{files}</div>{details}</div>'
        )
    return records, bars


def inject_bars(cleaned, bars):
    """Insert dump bars before the n-th <pre> of cleaned html."""
    if not bars:
        return cleaned
    parts = re.split(r"(<pre[^>]*>)", cleaned)
    out, n = [], -1
    for part in parts:
        if part.startswith("<pre"):
            n += 1
            if n in bars:
                out.append(bars[n])
        out.append(part)
    return "".join(out)


GA_ID = "G-71HZ96YPN4"


def page(title, body, depth, description="", extra_head="", body_class="", root=None):
    up = root if root is not None else "../" * depth
    return f"""<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<script async src="https://www.googletagmanager.com/gtag/js?id={GA_ID}"></script>
<script>
window.dataLayer = window.dataLayer || [];
function gtag(){{dataLayer.push(arguments);}}
gtag('js', new Date());

gtag('config', '{GA_ID}');
</script>
<title>{esc(title)}</title>
<meta name="description" content="{esc(description)}">
<link rel="icon" href="{up}favicon.svg" type="image/svg+xml">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;600&family=IBM+Plex+Sans:ital,wght@0,400;0,600;0,700;1,400&family=PT+Serif:ital,wght@0,400;0,700;1,400&display=swap" rel="stylesheet">
<link rel="stylesheet" href="{up}style.css">
<script>try{{const t=localStorage.getItem("theme");if(t)document.documentElement.dataset.theme=t;if(localStorage.getItem("navFolded")==="1")document.documentElement.classList.add("nav-folded");if(localStorage.getItem("wrapLines")==="1")document.documentElement.classList.add("wrap-lines")}}catch(e){{}}</script>
{extra_head}
</head>
<body class="{body_class}" data-root="{up}">
<header class="topbar">
  <button class="icon-btn nav-toggle" aria-label="Список статей" title="Свернуть или показать список статей" data-action="nav">☰</button>
  <a class="brand" href="{up}index.html"><span class="brand-mark">РК</span><span class="brand-text">Радио-86РК <span class="muted">· публикации</span></span></a>
  <button class="search-trigger" data-action="search" aria-label="Поиск"><span>Поиск по статьям…</span><kbd>/</kbd></button>
  <a class="emu-link" href="https://rk86.ru/" title="Эмулятор «Радио-86РК» в браузере">Эмулятор ↗</a>
  <button class="icon-btn" data-action="theme" aria-label="Тема">◐</button>
</header>
{body}
<div class="search-modal" hidden>
  <div class="search-backdrop" data-action="close"></div>
  <div class="search-panel" role="dialog" aria-label="Поиск">
    <div class="search-box">
      <input type="search" placeholder="Искать: КР580ВГ75, ассемблер, Бейсик, магнитофон…" autocomplete="off" spellcheck="false">
      <button class="icon-btn" data-action="close" aria-label="Закрыть">✕</button>
    </div>
    <div class="search-filters"></div>
    <div class="search-results" aria-live="polite"></div>
    <div class="search-foot"><span><kbd>↑</kbd><kbd>↓</kbd> выбор</span><span><kbd>Enter</kbd> открыть</span><span><kbd>Esc</kbd> закрыть</span></div>
  </div>
</div>
<button class="to-top" data-action="top" aria-label="Наверх" title="Наверх" hidden>↑</button>
<script src="{up}app.js" defer></script>
</body>
</html>
"""


def sidebar(articles, current_slug, depth):
    up = "../" * depth
    years = {}
    for a in articles:
        years.setdefault(a["year"], []).append(a)
    parts = ['<nav class="sidebar" aria-label="Статьи по годам"><div class="sidebar-inner">']
    for y, items in years.items():
        open_ = any(a["slug"] == current_slug for a in items)
        parts.append(f'<details class="year"{" open" if open_ else ""}><summary>{y} <span class="count">{len(items)}</span></summary><ul>')
        for a in items:
            cur = ' aria-current="page"' if a["slug"] == current_slug else ""
            parts.append(f'<li><a href="{up}{a["url"]}"{cur}><span class="iss">{esc(a["issue_short"]).replace("/", "/<wbr>")}</span>{esc(a["name"])}</a></li>')
        parts.append("</ul></details>")
    parts.append("</div></nav>")
    return "".join(parts)


# ---------------------------------------------------------------- build


def main():
    recs = {}
    for f in RAW.glob("*.json"):
        if f.name == "index.json":
            continue
        r = json.loads(f.read_text(encoding="utf-8"))
        recs[r["title"]] = r

    # split into articles and subpages
    articles, subs = {}, {}
    for t, r in recs.items():
        rest = t[len(PREFIX) :].split("/")
        if len(rest) == 2:
            articles[t] = r
        else:
            subs[t] = r

    meta = []
    for t, r in articles.items():
        issue_label, name = t[len(PREFIX) :].split("/")
        year, months, pretty = parse_issue(issue_label)
        tpl = parse_template(r["wikitext"])
        slug = f"{year}-{months[0]:02d}-{slugify(name)}"
        meta.append(
            {
                "title": t,
                "name": name,
                "issue_label": issue_label,
                "issue": pretty,
                "issue_short": f"{'/'.join(f'{m:02d}' for m in months)}",
                "year": year,
                "months": months,
                "slug": slug,
                "url": f"a/{slug}/",
                "authors": parse_authors(tpl.get("Автор", "")),
                "authors_raw": tpl.get("Автор", ""),
                "source": tpl.get("Источник", ""),
                "emuverse": wiki_url(t),
                "listings": [],
            }
        )
    meta.sort(key=lambda a: (a["year"], a["months"][0], a["name"]))
    by_title = {a["title"]: a for a in meta}

    for t, r in sorted(subs.items()):
        parent_title = PREFIX + "/".join(t[len(PREFIX) :].split("/")[:2])
        parent = by_title[parent_title]
        sub_name = t.split("/")[-1]
        sub_slug = slugify(sub_name.replace(".txt", "")) or "listing"
        tpl = parse_template(r["wikitext"])
        parent["listings"].append(
            {
                "title": t,
                "name": sub_name,
                "slug": sub_slug,
                "url": f"{parent['url']}{sub_slug}/",
                "txt": f"{parent['url']}{sub_slug}/{sub_slug}.txt",
                "source": tpl.get("Источник", "") or parent["source"],
                "emuverse": wiki_url(t),
            }
        )
    for a in meta:
        a["listings"].sort(key=lambda s: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", s["name"])])

    titles_to_url = {a["title"]: a["url"] for a in meta}
    for a in meta:
        for s in a["listings"]:
            titles_to_url[s["title"]] = s["url"]

    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    shutil.copytree(IMAGES, OUT / "images")
    for f in STATIC.iterdir():
        shutil.copy(f, OUT / f.name)
    (OUT / ".nojekyll").write_text("")

    # ---- article pages
    for i, a in enumerate(meta):
        r = articles[a["title"]]
        d = OUT / a["url"]
        d.mkdir(parents=True)
        pages_html = [(a["title"], r["html"])] + [(x["title"], subs[x["title"]]["html"]) for x in a["listings"]]
        a["_stated"] = stated.stated_for(a["title"], pages_html)
        a["dumps"], bars = process_dumps(r["html"], a["title"], a["name"], False, d, a["url"], a["_stated"])
        a["_clean"] = clean_html(tune_headings(r["html"]), titles_to_url, 2)
        body_html = inject_bars(a["_clean"], bars)
        toc = headings(body_html)
        words = len(re.findall(r"\w+", re.sub(r"<pre.*?</pre>|<[^>]+>", " ", a["_clean"], flags=re.S)))
        a["words"] = words
        a["figures"] = body_html.count("<img ")
        prev_a = meta[i - 1] if i > 0 else None
        next_a = meta[i + 1] if i + 1 < len(meta) else None

        authors = ", ".join(a["authors"]) or esc(a["authors_raw"])
        links = [f'<a href="{esc(a["emuverse"])}" class="chip ext" rel="noopener">emuverse</a>']
        if a["source"]:
            links.append(f'<a href="{esc(a["source"])}" class="chip ext" rel="nofollow noopener">первоисточник</a>')

        aside = ""
        if toc or a["listings"]:
            items = "".join(f'<li class="l{lvl}"><a href="#{esc(hid)}">{esc(text)}</a></li>' for lvl, hid, text in toc)
            lst = "".join(f'<li><a href="../../{s["url"]}">{esc(s["name"])}</a></li>' for s in a["listings"])
            aside = '<aside class="toc"><div class="toc-inner">'
            if items:
                aside += f"<h2>Содержание</h2><ul>{items}</ul>"
            if lst:
                aside += f"<h2>Листинги</h2><ul>{lst}</ul>"
            aside += "</div></aside>"

        # ---- listing pages
        for s in a["listings"]:
            sr = subs[s["title"]]
            text = pre_text(sr["html"])
            sd = OUT / s["url"]
            sd.mkdir(parents=True)
            s["dumps"], sbars = process_dumps(sr["html"], s["title"], s["name"], True, sd, s["url"], a["_stated"])
            sbody = inject_bars(clean_html(tune_headings(sr["html"]), titles_to_url, 3), sbars)
            (sd / f"{s['slug']}.txt").write_text(text + "\n", encoding="utf-8")
            s["lines"] = text.count("\n") + 1
            s["_text"] = text
            siblings = "".join(
                f'<a class="chip{" on" if o is s else ""}" href="../../../{o["url"]}">{esc(o["name"])}</a>' for o in a["listings"]
            )
            lbody = f"""<div class="layout">
{sidebar(meta, a["slug"], 3)}
<main class="content wide" data-pagefind-body>
<article class="article listing-page">
  <header class="article-head">
    <p class="kicker" data-pagefind-ignore><a href="../../../index.html#y{a["year"]}">{esc(a["issue"])}</a> · <a href="../">{esc(a["name"])}</a></p>
    <h1 data-pagefind-meta="title:{esc(a["name"])} — {esc(s["name"])}">{esc(s["name"])}</h1>
    <p class="byline">к статье «<a href="../">{esc(a["name"])}</a>» · {esc(authors)}</p>
    <p class="chips" data-pagefind-ignore>
      <a class="chip primary" href="{esc(s["slug"])}.txt" download>Скачать .txt</a>
      <button class="chip" data-action="copy">Копировать</button>
      <button class="chip" data-action="wrap" aria-pressed="false" title="Переносить строки, которые не помещаются по ширине" hidden>Перенос строк</button>
      <a href="{esc(s["emuverse"])}" class="chip ext" rel="noopener">emuverse</a>
    </p>
    <div hidden data-pagefind-ignore><span data-pagefind-filter="Год">{a["year"]}</span><span data-pagefind-filter="Тип">листинг</span><span data-pagefind-meta="issue">{esc(a["issue"])}</span></div>
  </header>
  {f'<p class="siblings" data-pagefind-ignore>{siblings}</p>' if len(a["listings"]) > 1 else ""}
  <div class="prose listing">
{chip_aliases(sbody)}
  </div>
</article>
</main>
</div>"""
            (sd / "index.html").write_text(page(f"{s['name']} — {a['name']} · Радио-86РК", lbody, 3, f"{s['name']} к статье «{a['name']}», {a['issue']}"), encoding="utf-8")

        listings_block = ""
        if a["listings"]:

            def card_run(s):
                segs = segments_of(s["dumps"])
                return run_chip(segs[0], "▶") if len(segs) == 1 else ""

            cards = "".join(
                f'<li><a href="../../{s["url"]}"><span class="lst-icon">▤</span>{esc(s["name"])}</a>{card_run(s)}'
                f'<a class="dl" href="../../{s["txt"]}" download title="Скачать .txt">.txt ↓</a></li>'
                for s in a["listings"]
            )
            listings_block = f'<section class="listings" id="listings"><h2>Листинги и таблицы</h2><ul>{cards}</ul></section>'

        # what the article offers besides text, shown under the title
        if bars:
            body_html = body_html.replace('<div class="dump-bar', '<div id="programs" class="dump-bar', 1)
        all_segs = segments_of(a["dumps"]) + [g for s in a["listings"] for g in segments_of(s["dumps"])]
        offers = []
        if a["listings"]:
            n = len(a["listings"])
            offers.append(f'<a class="chip" href="#listings">▤ {n} {plural(n, "листинг", "листинга", "листингов")}</a>')
        if len(all_segs) == 1:
            offers.append(run_chip(all_segs[0], "▶ запустить в эмуляторе"))
        elif all_segs:
            n = len(all_segs)
            target = "#listings" if a["listings"] and not a["dumps"] else "#programs"
            offers.append(f'<a class="chip run" href="{target}">▶ {n} {plural(n, "программа", "программы", "программ")} для эмулятора</a>')
        offers_html = f'<p class="chips offers" data-pagefind-ignore>{"".join(offers)}</p>' if offers else ""

        toc_inline = ""
        if len(toc) >= 3:
            items = "".join(f'<li class="l{lvl}"><a href="#{esc(hid)}">{esc(text)}</a></li>' for lvl, hid, text in toc)
            if a["listings"]:
                items += '<li class="l2"><a href="#listings">Листинги и таблицы</a></li>'
            toc_inline = f'<details class="toc-inline" data-pagefind-ignore><summary>Содержание <span class="muted">· {len(toc)}</span></summary><ul>{items}</ul></details>'

        pager = '<nav class="pager">'
        pager += f'<a class="prev" href="../../{prev_a["url"]}"><small>← {esc(prev_a["issue"])}</small>{esc(prev_a["name"])}</a>' if prev_a else "<span></span>"
        pager += f'<a class="next" href="../../{next_a["url"]}"><small>{esc(next_a["issue"])} →</small>{esc(next_a["name"])}</a>' if next_a else "<span></span>"
        pager += "</nav>"

        body = f"""<div class="layout">
{sidebar(meta, a["slug"], 2)}
<main class="content{"" if aside else " wide"}" data-pagefind-body>
<article class="article">
  <header class="article-head">
    <p class="kicker"><a href="../../index.html#y{a["year"]}" data-pagefind-ignore>{esc(a["issue"])}</a></p>
    <h1 data-pagefind-meta="title">{esc(a["name"])}</h1>
    <p class="byline">{esc(authors)}</p>
    {offers_html}
    <p class="chips" data-pagefind-ignore>{"".join(links)}</p>
    <div hidden data-pagefind-ignore><span data-pagefind-filter="Год">{a["year"]}</span><span data-pagefind-filter="Тип">статья</span><span data-pagefind-meta="issue">{esc(a["issue"])}</span></div>
  </header>
  {toc_inline}
  <div class="prose">
{chip_aliases(body_html)}
  </div>
  {listings_block}
  <p class="copyright" data-pagefind-ignore>Материал защищён авторскими правами и опубликован в журнале «Радио». Размещён для образовательных некоммерческих целей; текст взят с <a href="{esc(a["emuverse"])}">emuverse.ru</a>.</p>
</article>
<div data-pagefind-ignore>{pager}</div>
</main>
{aside}
</div>"""
        desc = f"{a['name']} — {a['issue']}. {', '.join(a['authors'])}"
        (d / "index.html").write_text(page(f"{a['name']} · Радио-86РК", body, 2, desc, extra_head='<link rel="alternate" type="text/markdown" href="index.md">', body_class="article-page"), encoding="utf-8")

    # ---- home page
    years = {}
    for a in meta:
        years.setdefault(a["year"], []).append(a)
    timeline = "".join(f'<a href="#y{y}"><b>{y}</b><span>{len(v)}</span></a>' for y, v in years.items())
    rows = []
    for y, items in years.items():
        rows.append(f'<tbody id="y{y}" data-year="{y}"><tr class="year-row"><th colspan="4">{y}</th></tr>')
        for a in items:
            lst = f'<span class="badge" title="листинги">▤ {len(a["listings"])}</span>' if a["listings"] else ""
            fig = f'<span class="badge" title="рисунки">◫ {a["figures"]}</span>' if a["figures"] else ""
            n_bin = sum(len(x["segments"]) for x in a["dumps"]) + sum(len(x["segments"]) for s in a["listings"] for x in s["dumps"])
            if n_bin:
                fig += f'<span class="badge" title="двоичные файлы .bin/.rkr">⬇ {n_bin}</span>'
            m_badges = (f' <span class="m-badge" title="листинги">▤{len(a["listings"])}</span>' if a["listings"] else "") + (
                ' <span class="m-badge run" title="есть программы для эмулятора">▶</span>' if n_bin else ""
            )
            hay = " ".join([a["name"], a["issue"], a["authors_raw"], " ".join(a["authors"])]).lower()
            rows.append(
                f'<tr data-hay="{esc(hay)}" data-sort-issue="{a["year"]}{a["months"][0]:02d}" data-sort-title="{esc(a["name"].lower())}" data-sort-author="{esc((a["authors"] or [a["authors_raw"]])[0].split(" ")[-1].lower())}">'
                f'<td class="c-issue">{esc(a["issue_short"])}.{str(a["year"])[2:]}</td>'
                f'<td class="c-title"><a href="{a["url"]}">{esc(a["name"])}</a>{m_badges}'
                f'<div class="m-author">{esc(", ".join(a["authors"]) or a["authors_raw"])}</div></td>'
                f'<td class="c-author">{esc(", ".join(a["authors"]) or a["authors_raw"])}</td>'
                f'<td class="c-extra">{lst}{fig}</td></tr>'
            )
        rows.append("</tbody>")
    n_listings = sum(len(a["listings"]) for a in meta)
    n_figs = sum(a["figures"] for a in meta)
    home = f"""<main class="home">
<section class="hero">
  <div class="hero-text">
    <h1>Радио-86РК в журнале «Радио»</h1>
    <p class="lead">Все статьи о Радио-86РК, вышедшие в журнале «Радио» с {meta[0]["year"]} по {meta[-1]["year"]} год: схемы, доработки, программы и листинги в кодах. Есть полнотекстовый поиск, в том числе по листингам.</p>
    <p class="stats"><span><b>{len(meta)}</b> статей</span><span><b>{n_listings}</b> листингов</span><span><b>{n_figs}</b> рисунков</span><span><b>{meta[0]["year"]}–{meta[-1]["year"]}</b></span></p>
    <button class="hero-search" data-action="search"><span>Поиск по статьям и листингам…</span><kbd>/</kbd></button>
  </div>
  <pre class="hero-screen" aria-hidden="true">РАДИО-86РК
-->D0,FF
0000 C3 13 00 C3 2A 00 AF 0C
0008 00 00 47 0C 50 02 C0 00
-->G6000
<span class="cursor">█</span></pre>
</section>
<section class="catalog">
  <div class="catalog-sticky">
  <nav class="timeline" aria-label="Годы">{timeline}</nav>
  <div class="catalog-bar">
    <input type="search" id="filter" placeholder="Фильтр по названию, автору, номеру…" autocomplete="off">
    <div class="sort" role="group" aria-label="Сортировка">
      <button data-sort="issue" class="on">по номеру</button><button data-sort="title">по названию</button><button data-sort="author">по автору</button>
    </div>
  </div>
  </div>
  <table class="catalog-table" id="catalog">
    <thead><tr><th>№</th><th>Статья</th><th>Авторы</th><th></th></tr></thead>
    {"".join(rows)}
  </table>
  <p class="empty" hidden>Ничего не найдено. Попробуйте <button class="linkish" data-action="search">полнотекстовый поиск</button>.</p>
</section>
<footer class="foot">
  <p>Тексты взяты из раздела <a href="{CATEGORY_URL}">Радио-86РК/Публикации</a> на emuverse.ru. Статьи защищены авторскими правами и размещены для образовательных некоммерческих целей. Каталог: <a href="catalog.json">catalog.json</a> · для LLM: <a href="llms.txt">llms.txt</a> · <a href="{REPO_URL}">исходный код</a>.</p>
</footer>
</main>"""
    (OUT / "index.html").write_text(
        page("Радио-86РК · публикации в журнале «Радио»", home, 0, "Каталог и поиск по статьям о Радио-86РК из журнала «Радио», 1986–1996", body_class="home-page"),
        encoding="utf-8",
    )

    # ---- markdown for LLMs
    full = [llms.llms_txt(meta).rstrip(), ""]
    for a in meta:
        md = llms.article_md(a)
        (OUT / a["url"] / "index.md").write_text(md, encoding="utf-8")
        full.append(md)
    (OUT / "llms.txt").write_text(llms.llms_txt(meta), encoding="utf-8")
    (OUT / "llms-full.txt").write_text("\n\n".join(full), encoding="utf-8")

    (OUT / "404.html").write_text(
        page("Не найдено · Радио-86РК", '<main class="home"><section class="hero"><div class="hero-text"><h1>?SN ERROR</h1><p class="lead">Страница не найдена. <a href="/">К каталогу</a></p></div></section></main>', 0, root="/"),
        encoding="utf-8",
    )

    catalog = [
        {k: a[k] for k in ("slug", "name", "issue", "issue_label", "year", "months", "authors", "source", "emuverse", "url", "words", "figures")}
        | {"dumps": a["dumps"]}
        | {"listings": [{k: s[k] for k in ("name", "url", "txt", "source", "emuverse", "lines", "dumps")} for s in a["listings"]]}
        for a in meta
    ]
    text = json.dumps(catalog, ensure_ascii=False, indent=1)
    (ROOT / "data" / "catalog.json").write_text(text + "\n", encoding="utf-8")
    (OUT / "catalog.json").write_text(text + "\n", encoding="utf-8")
    print(f"{len(meta)} articles, {n_listings} listings, {n_figs} figures -> {OUT}")


if __name__ == "__main__":
    main()
