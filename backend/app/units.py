"""Parsing and formatting of architectural dimensions and drawing scales. Deterministic, no guessing."""
from __future__ import annotations

import re
from fractions import Fraction

# 12'-6", 12' - 6 1/2", 12'6", 12', 9'-0"
FT_IN_RE = re.compile(
    r"(?<![\d/])(\d{1,4})\s*['’′]\s*(?:-?\s*(\d{1,2})(?:\s+(\d{1,2})/(\d{1,2}))?\s*(?:\"|”|″|''))?"
)
INCH_ONLY_RE = re.compile(r"(?<![\d'/])(\d{1,3})(?:\s+(\d{1,2})/(\d{1,2}))?\s*(?:\"|”|″)")

# SCALE: 1/8" = 1'-0"   |  1/4"=1'-0"  | 1" = 20'  | 3/16" = 1'-0"
SCALE_RE = re.compile(
    r"(?:(\d+)\s+)?(\d+)(?:/(\d+))?\s*(?:\"|”|″)\s*=\s*(\d+)\s*['’′]\s*(?:-?\s*(\d+)\s*(?:\"|”|″))?"
)
NTS_RE = re.compile(r"\b(N\.?\s?T\.?\s?S\.?|NOT\s+TO\s+SCALE)\b", re.I)


def parse_ft_in(text: str) -> float | None:
    """Return feet for the first explicit feet-inches dimension in text, else None."""
    if not text:
        return None
    m = FT_IN_RE.search(text)
    if m:
        ft = int(m.group(1))
        inch = Fraction(int(m.group(2))) if m.group(2) else Fraction(0)
        if m.group(3) and m.group(4) and int(m.group(4)) != 0:
            inch += Fraction(int(m.group(3)), int(m.group(4)))
        return float(ft + inch / 12)
    return None


def find_all_dimensions(text: str) -> list[tuple[str, float]]:
    out = []
    for m in FT_IN_RE.finditer(text or ""):
        val = parse_ft_in(m.group(0))
        if val is not None:
            out.append((m.group(0).strip(), val))
    return out


def fmt_ft_in(feet: float | None) -> str:
    if feet is None:
        return ""
    total_in = round(feet * 12 * 4) / 4  # nearest 1/4"
    ft = int(total_in // 12)
    inch = total_in - ft * 12
    if abs(inch - round(inch)) < 1e-9:
        return f"{ft}'-{int(round(inch))}\""
    whole = int(inch)
    frac = Fraction(inch - whole).limit_denominator(4)
    return f"{ft}'-{whole} {frac.numerator}/{frac.denominator}\""


def parse_scale(text: str) -> list[dict]:
    """Find stated drawing scales. Returns [{text, ft_per_pt}] where a PDF point is 1/72 inch on paper.

    A stated scale is only a reference: measurements always require a user calibration.
    """
    out = []
    for m in SCALE_RE.finditer(text or ""):
        whole = int(m.group(1)) if m.group(1) else 0
        num = int(m.group(2))
        den = int(m.group(3)) if m.group(3) else 1
        if den == 0:
            continue
        paper_in = whole + Fraction(num, den)
        real_ft = int(m.group(4)) + (Fraction(int(m.group(5)), 12) if m.group(5) else 0)
        if paper_in <= 0 or real_ft <= 0:
            continue
        ft_per_pt = float(Fraction(real_ft) / (paper_in * 72))
        out.append({"text": m.group(0).strip(), "ft_per_pt": ft_per_pt})
    return out


def is_nts(text: str) -> bool:
    return bool(NTS_RE.search(text or ""))
