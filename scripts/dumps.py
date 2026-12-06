"""Parse hex dumps printed in the articles, verify their checksums and
produce binary images (.bin raw bytes, .rkr Радио-86РК tape format).

Dump lines look like one of

    0000 C3 1C 00 00 0A 00 20 3A 1B 76 B7 C8 3A 33 76 B7
    0000: 31 FF 73 CD 2B 01 CD 83 05 01 00 00 21 00 21 23   5B57
    6000  21 34 60 CD 18 F8 11 00 50 21 B0 79 0E 08 06 08   CS=5D61

and come from scanned magazine pages, so they contain OCR noise (Cyrillic
look-alike letters, O for 0, P for F, ? for unreadable digits). Everything
that is corrected, repaired or left unresolved is recorded in the notes.
"""

import re

# OCR look-alikes -> hex digit. Only unambiguous substitutions.
OCR = str.maketrans(
    {
        "А": "A", "В": "B", "С": "C", "Е": "E", "О": "0", "о": "0", "O": "0", "o": "0",
        "З": "3", "з": "3", "I": "1", "l": "1", "|": "1", "S": "5", "P": "F", "Б": "6",
        "а": "A", "в": "B", "с": "C", "е": "E", "Ь": "B", "Д": "D", "Г": "F", "Z": "2",
        "Q": "0",
    }
)
HEX4 = re.compile(r"^[0-9A-F]{4}$")
HEX2 = re.compile(r"^[0-9A-F]{2}$")
ADDR_TOKEN = re.compile(r"^[0-9A-Fa-fА-ЯOolISPQZ]{4}:?$")
CS_PREFIX = re.compile(r"^[CС0OО][S5]=", re.I)
BLOCK_CS = re.compile(r"[Кк]онтрольная сумма блока\s+(\S{4})")
MIN_SEGMENT = 64
LABEL = re.compile(r"(Таблиц[аa]\s*\d*|ТАБЛИЦА\s*\d*)", re.I)


def norm(tok):
    """Return (normalised token, changed?)."""
    t = tok.strip().upper() if all(c in "0123456789abcdefABCDEF" for c in tok.strip()) else tok.strip()
    fixed = t.translate(OCR).upper()
    return fixed, fixed != tok.strip().upper()


# ---------------------------------------------------------------- checksums


def rk_checksum(data):
    """Радио-86РК Monitor checksum (routine at F82A): the low byte is the sum of
    all bytes, the high byte the sum with carries of all bytes but the last."""
    lo = hi = 0
    n = len(data)
    for i, b in enumerate(data):
        s = lo + b
        lo = s & 0xFF
        if i < n - 1:
            hi = (hi + b + (s >> 8)) & 0xFF
    return (hi << 8) | lo


def rk_full(data):
    """Same as rk_checksum but the last byte also goes into the high byte."""
    lo = hi = 0
    for b in data:
        s = lo + b
        lo = s & 0xFF
        hi = (hi + b + (s >> 8)) & 0xFF
    return (hi << 8) | lo


def sum16(data):
    return sum(data) & 0xFFFF


LINE_ALGOS = {"rk": rk_checksum, "rk-full": rk_full, "sum16": sum16}
ALGO_TITLES = {
    "rk": "алгоритм МОНИТОРа «Радио-86РК»",
    "rk-full": "алгоритм МОНИТОРа, все байты в старшем разряде",
    "sum16": "16-разрядная сумма байтов",
}


# ---------------------------------------------------------------- parsing


def parse_line(raw):
    """Parse one dump line. Returns dict or None if the line is not a dump line."""
    s = raw.replace("\t", " ").strip()
    # separators the scanner inserted between bytes: "64-FE", "72.61"
    s = re.sub(r"(?<=\S)[-.,](?=\S)", " ", s)
    if not s:
        return None
    toks = s.split()
    if not ADDR_TOKEN.match(toks[0]):
        return None
    addr_txt, addr_fixed = norm(toks[0].rstrip(":"))
    if not HEX4.match(addr_txt):
        return None
    rest = toks[1:]
    line_cs = None
    if rest and CS_PREFIX.match(rest[-1]):
        line_cs = rest[-1][3:]
        rest = rest[:-1]
    elif rest and len(rest[-1]) == 4 and len(rest) >= 2:
        line_cs = rest[-1]
        rest = rest[:-1]
    elif len(rest) == 1 and len(rest[0]) == 4:
        # "0BF0: 9898" cannot happen; treat a lone 4-char token as data pair
        pass
    if not rest:
        return None
    # data tokens must be (mostly) two characters; tolerate split/merged OCR tokens
    joined = "".join(rest)
    if all(len(t) == 2 for t in rest):
        tokens = rest
    elif len(joined) % 2 == 0 and len(joined) <= 32:
        tokens = [joined[i : i + 2] for i in range(0, len(joined), 2)]
    else:
        return None
    # reject assembler listings: too many tokens that are clearly words
    data, fixes, unknown = [], [], []
    for i, t in enumerate(tokens):
        v, changed = norm(t)
        if HEX2.match(v):
            data.append(int(v, 16))
            if changed:
                fixes.append((i, t, v))
        else:
            data.append(None)
            unknown.append((i, t))
    # many unreadable tokens means this is text, unless they are printed as "??"
    if sum(1 for _, t in unknown if "?" not in t) > len(tokens) // 2:
        return None
    cs_val = None
    cs_fixed = False
    if line_cs is not None:
        v, cs_fixed = norm(line_cs)
        cs_val = int(v, 16) if HEX4.match(v) else None
    return {
        "addr": int(addr_txt, 16),
        "addr_raw": toks[0],
        "addr_fixed": addr_fixed,
        "data": data,
        "fixes": fixes,
        "unknown": unknown,
        "cs": cs_val,
        "cs_raw": line_cs,
        "raw": raw.rstrip(),
    }


def find_dumps(pre_text):
    """Split a <pre> text into dump candidates. Returns list of dicts or []."""
    lines = pre_text.split("\n")
    parsed, label, block_marks, others, rejected = [], None, [], 0, []
    for raw in lines:
        if not raw.strip():
            continue
        p = parse_line(raw)
        if p:
            parsed.append(p)
            continue
        m = BLOCK_CS.search(raw)
        if m:
            block_marks.append((len(parsed), m.group(1)))
            continue
        lm = LABEL.search(raw)
        if lm and label is None and not parsed:
            label = re.sub(r"\s+", " ", lm.group(1)).strip().capitalize().replace("Таблицa", "Таблица")
            continue
        others += 1
        rejected.append(raw.rstrip())
    if len(parsed) < 4 or others > len(parsed) * 0.4:
        return None
    # assembler listings with addresses: lines have few bytes and mnemonics -> rejected above
    full = sum(1 for p in parsed if len(p["data"]) >= 8)
    if full < len(parsed) * 0.6:
        return None
    return {"lines": parsed, "label": label, "block_marks": block_marks, "rejected": rejected}


# ---------------------------------------------------------------- analysis


def fmt(a):
    return f"{a:04X}"


def repair_addresses(lines, notes):
    """Fix addresses that break an otherwise regular sequence (OCR errors).

    For every line take offset = address - (bytes printed before it). Lines of a
    contiguous table share one offset. A short run (up to 3 lines) whose offset
    differs while the lines on both sides agree is a misread; so is a first or
    last line whose address is one hex digit away from the expected one. The
    decision uses the printed addresses only, so one fix never cascades.
    """
    n = len(lines)
    pos, off = 0, []
    for p in lines:
        off.append(p["addr"] - pos)
        pos += len(p["data"])
    def one_digit(a, b):
        return sum(1 for x, y in zip(fmt(a & 0xFFFF), fmt(b & 0xFFFF)) if x != y) == 1

    lens = [len(p["data"]) for p in lines]
    row = max(set(lens), key=lens.count)
    fixed = {}
    for i in range(n):
        window = off[max(0, i - 4) : i + 5]
        counts = {}
        for o in window:
            counts[o] = counts.get(o, 0) + 1
        major = max(counts, key=counts.get)
        if off[i] == major or counts[major] < 3:
            continue
        # a short line followed by a third offset is a separate piece (a patch
        # such as "1995 05 CA 80 …"), not a misread row of the table
        if len(lines[i]["data"]) < row and i + 1 < n and off[i + 1] not in (major, off[i]):
            continue
        pos_i = lines[i]["addr"] - off[i]
        if counts[off[i]] == 1 or one_digit(lines[i]["addr"], major + pos_i):
            fixed[i] = major
    # whole runs (e.g. 16 lines of 0Dxx printed as 00xx) that exactly fill a
    # hole between two parts of one table
    eff = [fixed.get(k, off[k]) for k in range(n)]
    runs = []
    for k in range(n):
        if runs and eff[k] == eff[runs[-1][0]]:
            runs[-1][1] = k
        else:
            runs.append([k, k])
    for r in range(1, len(runs) - 1):
        a, b = runs[r]
        o_prev, o_cur, o_next = eff[runs[r - 1][0]], eff[a], eff[runs[r + 1][0]]
        if o_prev == o_next != o_cur:
            pos_a = lines[a]["addr"] - off[a]
            if one_digit(o_cur + pos_a, o_prev + pos_a):
                for k in range(a, b + 1):
                    fixed[k] = o_prev
    pos = 0
    for k, p in enumerate(lines):
        if k in fixed:
            new = fixed[k] + pos
            notes.append(("fix", f"Адрес строки «{p['addr_raw']}» исправлен на {fmt(new)} по соседним строкам."))
            p["addr"] = new
        pos += len(p["data"])


def pick_line_algo(lines):
    """Choose the line checksum algorithm that matches most lines. Scans can be
    noisy, so a clear winner (twice the runner-up, at least 3 lines) is enough."""
    candidates = [p for p in lines if p["cs"] is not None and not p["unknown"]]
    if len(candidates) < 3:
        return None, 0, len(candidates)
    scores = sorted(((sum(1 for p in candidates if fn(p["data"]) == p["cs"]), name) for name, fn in LINE_ALGOS.items()), reverse=True)
    (best, name), (second, _) = scores[0], scores[1]
    if best < 3 or (best < 2 * second and best <= len(candidates) // 2):
        return None, best, len(candidates)
    return name, best, len(candidates)


# hex digits a scanner confuses with each other
CONFUSE = {
    "0": "8DC9", "1": "74", "2": "7", "3": "8B5", "4": "A1", "5": "63", "6": "58B", "7": "12F",
    "8": "0B369", "9": "08", "A": "4", "B": "8E3D", "C": "0E", "D": "0B", "E": "BFC", "F": "E7",
}


def _range_variants(s, e):
    """Ranges with one hex digit of start or end replaced by a look-alike."""
    for which in (0, 1):
        txt = fmt(e if which else s)
        for k in range(4):
            for alt in CONFUSE[txt[k]]:
                v = int(txt[:k] + alt + txt[k + 1 :], 16)
                yield (s, v) if which else (v, e)


def ocr_fix_line(p, fn):
    """Find single-digit OCR corrections that make a line match its checksum.
    Returns list of (kind, index, old, new) with kind "byte" or "cs"."""
    sols = []
    for i, b in enumerate(p["data"]):
        txt = f"{b:02X}"
        for k in (0, 1):
            for alt in CONFUSE[txt[k]]:
                nv = int(txt[:k] + alt + txt[k + 1 :], 16)
                d = list(p["data"])
                d[i] = nv
                if fn(d) == p["cs"]:
                    sols.append(("byte", i, b, nv))
    want = fn(p["data"])
    cs_txt = f"{p['cs']:04X}"
    for k in range(4):
        for alt in CONFUSE[cs_txt[k]]:
            if int(cs_txt[:k] + alt + cs_txt[k + 1 :], 16) == want:
                sols.append(("cs", k, p["cs"], want))
    return sols


def bytes_word(n):
    """"байт" with the Russian plural ending for n."""
    if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        return "байта"
    return "байт"


def parse_restored(text):
    """Hex listing of a restored dump ("7000 C3 62 71 ...") -> {address: byte}."""
    mem = {}
    for line in text.splitlines():
        toks = line.split()
        if not toks:
            continue
        a = int(toks[0], 16)
        for i, t in enumerate(toks[1:]):
            mem[a + i] = int(t, 16)
    return mem


def analyse(dump, stated=None, restored=None):
    """Turn a parsed dump into segments with bytes, checksums and notes.

    stated: optional list of {"start","end","cs","where"} checksums printed in the article.
    restored: optional {"mem": {address: byte}, "source": text, "notes": [(kind, text)]},
    a dump restored from another source; its bytes replace the scanned ones and
    "replaced" lists (address, printed token or None, new byte) for each change.
    """
    notes = []  # (kind, text) kind: ok | fix | warn | err
    lines = sorted(dump["lines"], key=lambda p: p["addr"]) if False else dump["lines"]
    repair_addresses(lines, notes)

    # OCR fixes summary
    n_fix = sum(len(p["fixes"]) for p in lines) + sum(1 for p in lines if p["addr_fixed"])
    if n_fix:
        notes.append(("fix", f"Исправлено распознавание {n_fix} знаков (буквы кириллицы, O→0, P→F и т. п.)."))

    # line checksums
    algo, ok, total = pick_line_algo(lines)
    line_cs_info = None
    if any(p["cs"] is not None for p in lines):
        if algo is None:
            notes.append(("warn", f"Построчные контрольные суммы есть, но алгоритм не определён ({ok} из {total} совпадений)."))
        else:
            fn = LINE_ALGOS[algo]
            bad = []
            for p in lines:
                if p["cs"] is None:
                    continue
                if p["unknown"]:
                    if len(p["unknown"]) == 1:
                        idx = p["unknown"][0][0]
                        sols = []
                        for v in range(256):
                            d = list(p["data"])
                            d[idx] = v
                            if fn(d) == p["cs"]:
                                sols.append(v)
                        if len(sols) == 1:
                            p["data"][idx] = sols[0]
                            notes.append(("fix", f"{fmt(p['addr'] + idx)}: нечитаемый байт «{p['unknown'][0][1]}» восстановлен по контрольной сумме строки как {sols[0]:02X}."))
                            p["unknown"] = []
                    continue
                if fn(p["data"]) != p["cs"]:
                    sols = ocr_fix_line(p, fn)
                    if len(sols) == 1:
                        kind, i, old, new = sols[0]
                        if kind == "byte":
                            p["data"][i] = new
                            notes.append(("fix", f"{fmt(p['addr'] + i)}: байт {old:02X} исправлен на {new:02X} — единственная правка, при которой сходится контрольная сумма строки."))
                        else:
                            notes.append(("fix", f"{fmt(p['addr'])}: данные строки верны, а её контрольная сумма, видимо, прочитана с ошибкой ({old:04X} вместо {new:04X})."))
                        continue
                    p["candidates"] = len(sols)
                    bad.append(p)
            if restored is not None:
                # a line the restored bytes repair is a fix, not an error
                still = []
                for p in bad:
                    data = [restored["mem"].get(p["addr"] + i, b) for i, b in enumerate(p["data"])]
                    if None not in data and fn(data) == p["cs"]:
                        notes.append(("fix", f"{fmt(p['addr'])}: контрольная сумма строки {p['cs']:04X} сходится после исправления по {restored['source']}."))
                    else:
                        still.append(p)
                bad = still
            matched = sum(1 for p in lines if p["cs"] is not None and not p["unknown"]) - len(bad)
            line_cs_info = {"algo": algo, "title": ALGO_TITLES[algo], "lines": matched + len(bad), "bad": len(bad)}
            if len(bad) > 12:
                addrs = ", ".join(fmt(p["addr"]) for p in bad)
                notes.append(("err", f"Не сходятся контрольные суммы {len(bad)} строк из {matched + len(bad)} — скан таблицы сильно искажён: {addrs}."))
            elif bad:
                for p in bad:
                    hint = f" (подходят {p['candidates']} разных однозначных правок)" if p.get("candidates") else ""
                    notes.append(("err", f"{fmt(p['addr'])}: контрольная сумма строки {p['cs']:04X}, вычислено {fn(p['data']):04X}{hint}."))
            else:
                notes.append(("ok", f"Все построчные контрольные суммы ({matched}) совпали ({ALGO_TITLES[algo]})."))

    # unresolved bytes; "??" is printed in the magazine itself (value not given)
    blanks = []
    for p in lines:
        for idx, tok in p["unknown"]:
            if restored is not None and p["addr"] + idx in restored["mem"]:
                continue
            if tok == "??":
                blanks.append(p["addr"] + idx)
            else:
                notes.append(("err", f"{fmt(p['addr'] + idx)}: нечитаемый байт «{tok}», в файл записан 00."))
    if blanks:
        notes.append(("warn", f"{len(blanks)} байт в таблице не указаны («??», {fmt(blanks[0])}–{fmt(blanks[-1])}); в файл записаны нули."))

    # assemble memory, detect duplicates/gaps, split into segments
    mem = {}
    dups = 0
    for p in lines:
        for i, b in enumerate(p["data"]):
            a = p["addr"] + i
            if a in mem:
                dups += 1
            mem[a] = 0 if b is None else b
    if dups:
        notes.append(("warn", f"{dups} байт встречаются в таблице дважды; взято последнее значение."))
    replaced = []
    if restored is not None:
        printed = {p["addr"] + idx: tok for p in lines for idx, tok in p["unknown"]}
        changed = sorted(a for a, b in restored["mem"].items() if a in printed or mem.get(a) != b)
        replaced = [(a, printed.get(a, f"{mem[a]:02X}" if a in mem else None), restored["mem"][a]) for a in changed]
        unread = [a for a in changed if a in printed]
        text = f"Таблица сверена с {restored['source']}: "
        if changed:
            text += f"заменено {len(changed)} {bytes_word(len(changed))}"
            if unread:
                text += f", из них {len(unread)} нечитаемых или не указанных в журнале"
            text += ". Они выделены в исправленной таблице."
        else:
            text += "расхождений нет."
        notes.append(("fix", text))
        notes.extend(restored["notes"])
        mem.update(restored["mem"])
    addrs = sorted(mem)
    segments = []
    start = prev = addrs[0]
    for a in addrs[1:]:
        if a != prev + 1:
            segments.append((start, prev))
            start = a
        prev = a
    segments.append((start, prev))
    patches = [(s, e) for s, e in segments if e - s + 1 < MIN_SEGMENT]
    segments = [(s, e) for s, e in segments if e - s + 1 >= MIN_SEGMENT]
    if patches:
        parts = ", ".join(f"{fmt(s)}–{fmt(e)}" if e > s else fmt(s) for s, e in patches)
        notes.append(("warn", f"Короткие фрагменты (заплатки) по адресам {parts} в файлы не включены."))
    order_jumps = sum(1 for i in range(1, len(lines)) if lines[i]["addr"] < lines[i - 1]["addr"])
    if order_jumps:
        notes.append(("warn", "Строки таблицы идут не по порядку адресов; в файле они упорядочены."))

    out_segments = []
    for s, e in segments:
        gaps = sum(1 for a in range(s, e + 1) if a not in mem)
        data = bytes(mem.get(a, 0) for a in range(s, e + 1))
        if gaps:
            notes.append(("warn", f"В области {fmt(s)}–{fmt(e)} пропущено {gaps} байт (нет строк таблицы); в файл записаны нули."))
        out_segments.append({"start": s, "end": e, "data": data, "cs": rk_checksum(data)})

    # block checksums printed inside the dump ("Контрольная сумма блока XXXX")
    block_cs_info = None
    if dump["block_marks"]:
        blocks = []
        prev_i = 0
        for line_i, txt in dump["block_marks"]:
            v, _ = norm(txt)
            block_lines = lines[prev_i:line_i]
            prev_i = line_i
            if not block_lines or not HEX4.match(v):
                continue
            bs = block_lines[0]["addr"]
            be = block_lines[-1]["addr"] + len(block_lines[-1]["data"]) - 1
            blocks.append((bs, be, bytes(mem.get(a, 0) for a in range(bs, be + 1)), int(v, 16)))
        if blocks:
            name = max(LINE_ALGOS, key=lambda n: sum(LINE_ALGOS[n](d) == w for _, _, d, w in blocks))
            fn = LINE_ALGOS[name]
            bad = [(bs, be, w, fn(d)) for bs, be, d, w in blocks if fn(d) != w]
            block_cs_info = {"algo": name, "title": ALGO_TITLES[name], "blocks": len(blocks), "bad": len(bad)}
            for bs, be, want, got in bad:
                notes.append(("err", f"Блок {fmt(bs)}–{fmt(be)}: контрольная сумма в таблице {want:04X}, вычислено {got:04X}."))
            if not bad:
                notes.append(("ok", f"Все контрольные суммы блоков ({len(blocks)}) совпали ({ALGO_TITLES[name]})."))

    # checksums stated in the article text, grouped by range: an article can
    # print several tables over the same addresses (one per program), so a
    # range is confirmed when any of the values given for it matches
    main = max(out_segments, key=lambda g: len(g["data"])) if out_segments else None
    groups = {}
    for st in stated or []:
        s, e = st["start"], st["end"]
        if s is None:
            if main is None:
                continue
            s, e = main["start"], main["end"]
        seg = next((g for g in out_segments if g["start"] <= s and e <= g["end"]), None)
        if seg is None:
            continue
        groups.setdefault((s, e), []).append(st)
    stated_info = []
    for (s, e), items in sorted(groups.items()):
        data = bytes(mem.get(a, 0) for a in range(s, e + 1))
        got, got_full = rk_checksum(data), rk_full(data)
        hit = next((it for it in items if it["cs"] in (got, got_full)), None)
        values = " / ".join(f"{it['cs']:04X}" for it in items)
        where = items[0].get("where", "в статье")
        fixed_range = None
        if not hit:
            # the printed range itself may be misread (1CEF for 1CFF)
            for s2, e2 in _range_variants(s, e):
                seg = next((g for g in out_segments if g["start"] <= s2 and e2 <= g["end"]), None)
                if seg is None or e2 < s2:
                    continue
                d2 = bytes(mem.get(a, 0) for a in range(s2, e2 + 1))
                hit = next((it for it in items if it["cs"] in (rk_checksum(d2), rk_full(d2))), None)
                if hit:
                    fixed_range = (s2, e2)
                    break
        stated_info.append({"start": s, "end": e, "stated": [it["cs"] for it in items], "computed": got, "ok": bool(hit)})
        if hit and fixed_range:
            notes.append(("ok", f"Контрольная сумма {fmt(fixed_range[0])}–{fmt(fixed_range[1])} совпала с указанной {hit.get('where', where)}: {hit['cs']:04X} (в статье диапазон, видимо, распознан как {fmt(s)}–{fmt(e)})."))
        elif hit:
            notes.append(("ok", f"Контрольная сумма {fmt(s)}–{fmt(e)} совпала с указанной {hit.get('where', where)}: {hit['cs']:04X}."))
        else:
            notes.append(("err", f"Контрольная сумма {fmt(s)}–{fmt(e)}: {where} указано {values}, вычислено {got:04X}."))

    status = "ok"
    if any(k == "err" for k, _ in notes):
        status = "err"
    elif any(k == "warn" for k, _ in notes):
        status = "warn"
    verified = any(k == "ok" for k, _ in notes)
    return {"segments": out_segments, "replaced": replaced, "notes": notes, "line_cs": line_cs_info, "block_cs": block_cs_info, "stated": stated_info, "status": status, "verified": verified}


def rkr(segment):
    """Радио-86РК tape image: E6 sync, start, end (big-endian), data,
    00 00 trailer, E6 sync, checksum (big-endian)."""
    s, e, data = segment["start"], segment["end"], segment["data"]
    cs = rk_checksum(data)
    return bytes([0xE6, s >> 8, s & 0xFF, e >> 8, e & 0xFF]) + data + bytes([0x00, 0x00, 0xE6, cs >> 8, cs & 0xFF])
