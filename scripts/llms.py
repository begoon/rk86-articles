"""Markdown export of the site for LLMs: llms.txt, llms-full.txt and an
index.md next to every article page (https://llmstxt.org)."""

import html
import re
import urllib.parse

SITE = "https://demin.ws/rk86-articles/"


def _abs(href, page_url):
    return urllib.parse.urljoin(SITE + page_url, href)


def html_to_md(h, page_url):
    """Convert the cleaned article HTML produced by build.clean_html to Markdown."""
    blocks = []

    def keep(text):
        blocks.append(text)
        return f"\n\x00{len(blocks) - 1}\x00\n"

    def pre(m):
        body = html.unescape(re.sub(r"<[^>]+>", "", m.group(1))).strip("\n")
        return keep(f"```\n{body}\n```")

    h = re.sub(r"<pre[^>]*>(.*?)</pre>", pre, h, flags=re.S)

    def table(m):
        rows = []
        for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", m.group(0), re.S):
            cells = re.findall(r"<t[hd][^>]*>(.*?)</t[hd]>", tr, re.S)
            cells = [html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", c))).strip().replace("|", "\\|") for c in cells]
            rows.append("| " + " | ".join(cells) + " |")
        if not rows:
            return ""
        width = rows[0].count(" | ") + 1
        rows.insert(1, "|" + " --- |" * width)
        return keep("\n".join(rows))

    h = re.sub(r'<div class="table-wrap">\s*<table.*?</table>\s*</div>', table, h, flags=re.S)
    h = re.sub(r"<table.*?</table>", table, h, flags=re.S)
    h = re.sub(r'<img [^>]*src="([^"]+)"[^>]*>', lambda m: f"![]({_abs(html.unescape(m.group(1)), page_url)})", h)
    h = re.sub(r"<h2[^>]*>(.*?)</h2>", r"\n\n## \1\n\n", h, flags=re.S)
    h = re.sub(r"<h3[^>]*>(.*?)</h3>", r"\n\n### \1\n\n", h, flags=re.S)

    def link(m):
        text = re.sub(r"<[^>]+>", "", m.group(2)).strip()
        if not text or text.startswith("!["):
            return m.group(2)
        return f"[{text}]({_abs(html.unescape(m.group(1)), page_url)})"

    h = re.sub(r'<a [^>]*href="([^"]+)"[^>]*>(.*?)</a>', link, h, flags=re.S)
    h = re.sub(r"</?(b|strong)>", "**", h)
    h = re.sub(r"</?(i|em)>", "*", h)
    h = re.sub(r"<li[^>]*>", "\n- ", h)
    h = re.sub(r"<dt[^>]*>", "\n\n**", h)
    h = re.sub(r"</dt>", "**\n", h)
    h = re.sub(r"<br\s*/?>", "  \n", h)
    h = re.sub(r"</p>|</ul>|</ol>|</dl>|</figure>", "\n\n", h)
    h = html.unescape(re.sub(r"<[^>]+>", "", h))
    h = re.sub(r"[ \t]+\n", "\n", h)
    h = re.sub(r"\n{3,}", "\n\n", h).strip()
    return re.sub(r"\x00(\d+)\x00", lambda m: blocks[int(m.group(1))], h)


def dump_lines(dumps, page_url):
    out = []
    for d in dumps:
        for g in d["segments"]:
            out.append(
                f"- {d['label']}: {g['start']}–{g['end']}, {g['size']} байт, контрольная сумма {g['checksum']} — "
                f"[.bin]({SITE}{g['bin']}) · [.rkr]({SITE}{g['rkr']}) (проверка: {d['status']})"
            )
        for n in d["notes"]:
            if n["kind"] in ("err", "warn"):
                out.append(f"  - {n['text']}")
    return out


def article_md(a):
    authors = ", ".join(a["authors"]) or a["authors_raw"]
    head = [f"# {a['name']}", "", f"{a['issue']}. Авторы: {authors}.", "", f"Страница: {SITE}{a['url']}  ", f"Источник: {a['emuverse']}"]
    if a["source"]:
        head.append(f"Первоисточник: {a['source']}")
    parts = ["\n".join(head), html_to_md(a["_clean"], a["url"])]
    bins = dump_lines(a["dumps"], a["url"])
    if bins:
        parts.append("## Двоичные файлы\n\n" + "\n".join(bins))
    for s in a["listings"]:
        sec = [f"## {s['name']}", "", f"Страница: {SITE}{s['url']} · текст: {SITE}{s['txt']}"]
        sb = dump_lines(s["dumps"], s["url"])
        if sb:
            sec += ["", *sb]
        sec += ["", "```", s["_text"].strip("\n"), "```"]
        parts.append("\n".join(sec))
    parts.append("---\nМатериал защищён авторскими правами и опубликован в журнале «Радио»; размещён для образовательных некоммерческих целей.")
    return "\n\n".join(parts) + "\n"


def llms_txt(meta):
    lines = [
        "# Радио-86РК в журнале «Радио»",
        "",
        f"> Каталог и полные тексты {len(meta)} статей о любительском компьютере «Радио-86РК» "
        f"(КР580ВМ80А), опубликованных в журнале «Радио» в {meta[0]['year']}–{meta[-1]['year']} годах: схемы, "
        "доработки, программы, листинги и коды. Коды программ из статей доступны как двоичные файлы "
        ".bin и .rkr (формат ленты «Радио-86РК») с проверкой контрольных сумм.",
        "",
        "Тексты на русском языке, взяты с emuverse.ru. Каждая статья доступна в Markdown по ссылке ниже; "
        "полный текст всех статей — в llms-full.txt. Формат .rkr: E6, начальный и конечный адрес "
        "(старший байт первым), данные, 00 00 E6, контрольная сумма МОНИТОРа (старший байт первым).",
        "",
        "## Статьи",
        "",
    ]
    for a in meta:
        authors = ", ".join(a["authors"]) or a["authors_raw"]
        extra = []
        if a["listings"]:
            extra.append(f"листингов: {len(a['listings'])}")
        n_bin = sum(len(x["segments"]) for x in a["dumps"]) + sum(len(x["segments"]) for s in a["listings"] for x in s["dumps"])
        if n_bin:
            extra.append(f"двоичных файлов: {n_bin}")
        tail = f" ({'; '.join(extra)})" if extra else ""
        lines.append(f"- [{a['name']}]({SITE}{a['url']}index.md): {a['issue']}, {authors}{tail}")
    lines += [
        "",
        "## Данные",
        "",
        f"- [Каталог в JSON]({SITE}catalog.json): статьи, авторы, листинги, двоичные файлы и результаты проверки контрольных сумм",
        f"- [Все статьи одним файлом]({SITE}llms-full.txt)",
        "",
        "## Optional",
        "",
        f"- [Исходный код сайта](https://github.com/begoon/rk86-articles)",
        f"- [Раздел на emuverse.ru](https://emuverse.ru/wiki/Категория:Радио-86РК/Публикации)",
    ]
    return "\n".join(lines) + "\n"
