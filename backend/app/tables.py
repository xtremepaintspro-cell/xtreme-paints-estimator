"""Header-driven table reader for schedules. Works on vector text and on OCR words from skewed scans."""
from __future__ import annotations

import re
from statistics import median

from .textutil import norm


def _cx(w):
    return (w[0] + w[2]) / 2


def _cy(w):
    return (w[1] + w[3]) / 2


def find_header(words: list, columns: dict[str, list[str]], min_cols: int = 3) -> list[dict] | None:
    """Locate a header row. columns maps key -> list of alternative phrases (e.g. {'ceiling_ht': ['CLG HT']}).
    Returns [{key, x0, y, words}] sorted by x, or None."""
    toks = [(i, norm(w[4]).strip(":.|")) for i, w in enumerate(words)]
    matches = []  # (key, [word idx])
    phrases = []
    for key, alts in columns.items():
        for alt in alts:
            phrases.append((key, alt.split()))
    phrases.sort(key=lambda p: -len(p[1]))  # longest first ("ROOM NAME" before "ROOM")
    used = set()
    # index words by approximate row for phrase matching
    order = sorted(range(len(words)), key=lambda i: (round(_cy(words[i]) / 4), words[i][0]))
    for key, parts in phrases:
        for pos, i in enumerate(order):
            if i in used or toks[i][1] != parts[0]:
                continue
            seq = [i]
            ok = True
            last = i
            for part in parts[1:]:
                nxt = _next_right(words, last, order)
                if nxt is None or nxt in used or norm(words[nxt][4]).strip(":.|") != part:
                    ok = False
                    break
                seq.append(nxt)
                last = nxt
            if ok:
                matches.append((key, seq))
                used.update(seq)
    if not matches:
        return None
    # cluster matches by y; header = largest cluster with distinct keys
    best = None
    for key, seq in matches:
        y = _cy(words[seq[0]])
        x = words[seq[0]][0]
        cluster = {}
        for k2, s2 in matches:
            w2 = words[s2[0]]
            # allow for scan skew: up to ~1.5% of the horizontal distance
            if abs(_cy(w2) - y) <= 4 + 0.015 * abs(w2[0] - x):
                if k2 not in cluster:
                    cluster[k2] = s2
        if best is None or len(cluster) > len(best):
            best = cluster
    if len(best) < min_cols:
        return None
    hdr = []
    for k, seq in best.items():
        ws = [words[i] for i in seq]
        hdr.append({"key": k, "x0": min(w[0] for w in ws), "x1": max(w[2] for w in ws),
                    "y": median(_cy(w) for w in ws), "h": max(w[3] - w[1] for w in ws)})
    hdr.sort(key=lambda c: c["x0"])
    return hdr


def _next_right(words, i, order):
    w = words[i]
    best = None
    for j in order:
        if j == i:
            continue
        v = words[j]
        if v[0] >= w[2] - 1 and v[0] - w[2] < 2.5 * max(w[3] - w[1], 4) and abs(_cy(v) - _cy(w)) < 0.6 * max(w[3] - w[1], 4):
            if best is None or v[0] < words[best][0]:
                best = j
    return best


def read_table(words: list, columns: dict[str, list[str]], key_col: str, key_pattern: str,
               min_cols: int = 3, max_gap_rows: float = 2.6) -> list[dict]:
    """Read rows under a header. A row starts at each word in the key column matching key_pattern.
    Returns [{cells: {key: text}, bbox: [..], key: str}]."""
    hdr = find_header(words, columns, min_cols)
    if not hdr or key_col not in [c["key"] for c in hdr]:
        return []
    # skew from header word centres (least squares slope y over x)
    xs = [c["x0"] for c in hdr]
    ys = [c["y"] for c in hdr]
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    den = sum((x - mx) ** 2 for x in xs) or 1
    slope = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / den
    if abs(slope) > 0.05:
        slope = 0.0
    x_ref = hdr[0]["x0"]
    hy = hdr[0]["y"] - slope * (hdr[0]["x0"] - x_ref)

    def dy(w):  # de-skewed y centre
        return _cy(w) - slope * (w[0] - x_ref)

    bounds = []
    for i, c in enumerate(hdr):
        left = c["x0"] - 6
        right = hdr[i + 1]["x0"] - 6 if i + 1 < len(hdr) else c["x0"] + 400
        bounds.append((c["key"], left, right))

    kb = next(b for b in bounds if b[0] == key_col)
    pat = re.compile(key_pattern)
    below = [w for w in words if dy(w) > hy + hdr[0]["h"] * 0.8]
    anchors = sorted([w for w in below if kb[1] <= w[0] < kb[2] and pat.match(norm(w[4]).strip("|[]_ "))], key=dy)
    if not anchors:
        return []
    # stop at the first large vertical gap between anchors (end of table)
    pitch = median([dy(b) - dy(a) for a, b in zip(anchors, anchors[1:])]) if len(anchors) > 1 else 16
    rows_anchor = [anchors[0]]
    for a in anchors[1:]:
        if dy(a) - dy(rows_anchor[-1]) > max_gap_rows * pitch:
            break
        rows_anchor.append(a)
    if dy(rows_anchor[0]) - hy > max_gap_rows * pitch * 1.5:
        return []
    rows = []
    for idx, a in enumerate(rows_anchor):
        yc = dy(a)
        cells: dict[str, list] = {}
        members = []
        for w in below:
            if abs(dy(w) - yc) <= 0.45 * pitch:
                for key, l, r in bounds:
                    if l <= w[0] < r:
                        cells.setdefault(key, []).append(w)
                        members.append(w)
                        break
        out = {k: " ".join(str(w[4]) for w in sorted(v, key=lambda w: w[0])).strip(" |[]_") for k, v in cells.items()}
        bb = [min(w[0] for w in members), min(w[1] for w in members), max(w[2] for w in members), max(w[3] for w in members)]
        rows.append({"cells": out, "bbox": [round(v, 2) for v in bb], "key": norm(a[4]).strip("|[]_ ")})
    return rows
