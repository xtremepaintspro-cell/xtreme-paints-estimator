"""Helpers for working with positioned words and lines."""
from __future__ import annotations

import re


def group_lines(words: list, gap_factor: float = 2.5) -> list[dict]:
    """Group positioned words into text lines. Splits a row where the horizontal gap is large
    (so separate note columns / table cells on a drawing are not merged into one sentence)."""
    if not words:
        return []
    ws = sorted(words, key=lambda w: ((w[1] + w[3]) / 2, w[0]))
    rows: list[list] = []
    for w in ws:
        cy = (w[1] + w[3]) / 2
        h = max(w[3] - w[1], 1)
        placed = False
        for row in rows[-6:]:
            ry0 = min(x[1] for x in row)
            ry1 = max(x[3] for x in row)
            rcy = (ry0 + ry1) / 2
            if abs(rcy - cy) < 0.5 * max(h, ry1 - ry0):
                row.append(w)
                placed = True
                break
        if not placed:
            rows.append([w])
    lines = []
    for row in rows:
        row.sort(key=lambda w: w[0])
        cur = [row[0]]
        for w in row[1:]:
            prev = cur[-1]
            h = max(prev[3] - prev[1], w[3] - w[1], 1)
            if w[0] - prev[2] > gap_factor * h:
                lines.append(_mk_line(cur))
                cur = [w]
            else:
                cur.append(w)
        lines.append(_mk_line(cur))
    lines.sort(key=lambda ln: (round(ln["bbox"][1] / 3), ln["bbox"][0]))
    return lines


def _mk_line(ws: list) -> dict:
    x0 = min(w[0] for w in ws)
    y0 = min(w[1] for w in ws)
    x1 = max(w[2] for w in ws)
    y1 = max(w[3] for w in ws)
    return {"text": " ".join(str(w[4]) for w in ws), "bbox": [round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2)],
            "size": round(y1 - y0, 2)}


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").upper()).strip()


def bbox_union(boxes: list) -> list:
    return [min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes)]


def words_in(words: list, bbox: list) -> list:
    x0, y0, x1, y1 = bbox
    return [w for w in words if (w[0] + w[2]) / 2 >= x0 and (w[0] + w[2]) / 2 <= x1 and (w[1] + w[3]) / 2 >= y0 and (w[1] + w[3]) / 2 <= y1]
