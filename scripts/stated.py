"""Collect checksums printed in the article text (block tables such as
"6000-60FF 4C3E"), plus hand-entered ones from data/stated-checksums.json.
"""

import html
import json
import pathlib
import re

from dumps import norm, HEX4, find_dumps

ROOT = pathlib.Path(__file__).resolve().parent.parent
MANUAL = ROOT / "data" / "stated-checksums.json"

H = r"[0-9A-FА-ЯOЗ]{4}"
TOKEN = re.compile(rf"(?P<r>(?<![0-9A-Za-zА-Яа-я])({H})[HН]?\s*[-—–]\s*({H})[HН]?(?![0-9A-Za-zА-Яа-я]))|(?P<v>(?<![0-9A-Za-zА-Яа-я:])({H})(?:H|Н)?(?![0-9A-Za-zА-Яа-я:]))")


def _hex(s):
    v, _ = norm(s)
    return int(v, 16) if HEX4.match(v) else None


def text_of(h):
    # keep each table row on one line: the whitespace MediaWiki puts between
    # cells would otherwise read as blank lines and split a row into chunks
    h = re.sub(r"<table.*?</table>", lambda m: re.sub(r">\s+|\s+<", lambda w: w.group(0).strip(), m.group(0)), h, flags=re.S)
    h = re.sub(r"</(td|th)>", " \t ", h)
    h = re.sub(r"</tr>|<br\s*/?>|</p>|</pre>|</li>|</h\d>", "\n", h)
    return html.unescape(re.sub(r"<[^>]+>", "", h))


def harvest(text):
    """Pairs (start, end, cs) from block checksum tables in the text."""
    out = []
    for chunk in re.split(r"\n\s*\n", text):
        toks = []
        for m in TOKEN.finditer(chunk):
            if m.group("r"):
                s, e = _hex(m.group(2)), _hex(m.group(3))
                if s is not None and e is not None and e - s >= 0x0F:
                    toks.append(("r", (s, e), m.start()))
            else:
                v = _hex(m.group(5))
                if v is not None:
                    toks.append(("v", v, m.start()))
        i = 0
        while i < len(toks):
            if toks[i][0] != "r":
                i += 1
                continue
            j = i
            while j < len(toks) and toks[j][0] == "r":
                j += 1
            k = j
            while k < len(toks) and toks[k][0] == "v":
                k += 1
            ranges, values = toks[i:j], toks[j:k]
            if len(ranges) == 1 and values and values[0][1] not in ranges[0][1]:
                # "6000Н-63FFH … по адресу 63FFH" is an address, not a checksum
                out.append((*ranges[0][1], values[0][1]))
                i = j + 1
            elif len(ranges) > 1 and len(values) == len(ranges):
                out += [(*r[1], v[1]) for r, v in zip(ranges, values)]
                i = k
            elif len(ranges) > 1 and values and len(values) < len(ranges):
                # "R V R V" interleaved is handled by the single-range branch;
                # unequal columns are ambiguous, skip them
                i = j
            else:
                i = j
    return out


def stated_for(article_title, pages_html):
    """All stated checksums for an article (its own page and its subpages)."""
    found = []
    for title, h in pages_html:
        for pre in re.findall(r"<pre[^>]*>.*?</pre>", h, flags=re.S):
            if find_dumps(html.unescape(re.sub(r"<[^>]+>", "", pre))):
                h = h.replace(pre, "\n")
        for s, e, cs in harvest(text_of(h)):
            found.append({"start": s, "end": e, "cs": cs, "where": "в таблице контрольных сумм статьи"})
    manual = json.loads(MANUAL.read_text(encoding="utf-8")) if MANUAL.exists() else {}
    for item in manual.get(article_title, []):
        found.append(
            {
                "start": int(item["start"], 16) if "start" in item else None,
                "end": int(item["end"], 16) if "end" in item else None,
                "cs": int(item["cs"], 16),
                "where": item.get("where", "в тексте статьи"),
                "table": item.get("table"),
            }
        )
    # de-duplicate
    seen, uniq = set(), []
    for f in found:
        key = (f["start"], f["end"], f["cs"])
        if key not in seen:
            seen.add(key)
            uniq.append(f)
    return uniq
