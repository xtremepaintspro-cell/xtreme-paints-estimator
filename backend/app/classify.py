"""Page-level indexing: sheet number, title, discipline, revision, date, document types, painting relevance."""
from __future__ import annotations

import re

from .textutil import norm

DISCIPLINES = {
    "G": "General", "A": "Architectural", "I": "Interiors", "ID": "Interiors", "S": "Structural",
    "M": "Mechanical", "E": "Electrical", "P": "Plumbing", "FP": "Fire Protection", "C": "Civil",
    "L": "Landscape", "T": "Telecom", "Q": "Equipment", "AD": "Architectural Demo",
}
OTHER_TRADE_DISCIPLINES = {"Structural", "Mechanical", "Electrical", "Plumbing", "Fire Protection", "Civil",
                           "Landscape", "Telecom", "Equipment"}

SHEET_RE = re.compile(r"^(AD|FP|ID|[GAISMEPCLTQ])\s?[-.]?\s?(\d{1,3}(?:\.\d{1,2})?[A-Z]?)$")
SHEET_INLINE_RE = re.compile(r"\b(AD|FP|ID|[GAISMEPCLTQ])-(\d{1,3}(?:\.\d{1,2})?)\b")
SPEC_SECTION_RE = re.compile(r"\bSECTION\s+(\d{2})\s?(\d{2})\s?(\d{2})\b")
SPEC_REF_RE = re.compile(r"\b(?:SECTION\s+)?(0\d|[1-4]\d)\s(\d{2})\s(\d{2})\b")
ADDENDUM_RE = re.compile(r"\bADDENDUM\s+(?:NO\.?|NUMBER|#)\s*(\d+)\b")
REV_RE = re.compile(r"\bREV(?:ISION)?\.?\s*(?:NO\.?)?\s*[:#]?\s*(\d{1,2}|[A-H])\b")
DATE_RE = re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{2,4})\b|\b(20\d{2})-(\d{2})-(\d{2})\b")

GROUPS = [
    "addenda", "specifications", "finish_schedules", "door_frame_schedules", "floor_plans",
    "reflected_ceiling_plans", "exterior_elevations", "details", "other_trades", "general", "other",
]
GROUP_LABELS = {
    "floor_plans": "Floor plans", "exterior_elevations": "Exterior elevations",
    "reflected_ceiling_plans": "Reflected ceiling plans", "finish_schedules": "Room finish schedules",
    "door_frame_schedules": "Door & frame schedules", "details": "Details / sections / interior elevations",
    "specifications": "Specifications", "addenda": "Addenda", "other_trades": "Other trades",
    "general": "General / cover", "other": "Other",
}

PAINT_WORDS = re.compile(
    r"\b(PAINT(?:ED|ING)?|PRIME[RD]?|PRIMING|COATINGS?|EPOXY|ELASTOMERIC|INTUMESCENT|DRY\s?-?FALL|STAIN(?:ED)?|"
    r"SEALER|BLOCK\s+FILLER|EG-?SHEL+|EGGSHELL|SEMI-?GLOSS|SATIN|ANTI-?GRAFFITI|URETHANE|DTM|COLOR\s+BY\s+OWNER)\b")
FINISH_TAG_RE = re.compile(r"\b(PT|EP|EXT|PNT|HPC|ST|DF)-?(\d{1,2}[A-Z]?)\b")
DIV09_RE = re.compile(r"\b09\s?9[0-9]\s?\d{2}\b")
SPECIALTY_RE = re.compile(r"\b(EPOXY|ELASTOMERIC|INTUMESCENT|DRY\s?-?FALL|ANTI-?GRAFFITI|URETHANE|ZINC|"
                          r"HIGH[- ]PERFORMANCE|MULTI-?COLOR|FLOOR\s+COATING|WATERPROOF)\b")


def detect_sheet_number(lines: list[dict], page_w: float, page_h: float, text: str) -> str:
    t = norm(text)
    m = SPEC_SECTION_RE.search(t)
    if m and ("PART 1" in t or "PART 2" in t or "PART 3" in t or "END OF SECTION" in t):
        sec = f"{m.group(1)} {m.group(2)} {m.group(3)}"
        foot = re.search(re.escape(sec) + r"\s*-\s*(\d+)\b", t)
        if foot and int(foot.group(1)) > 1:
            return f"{sec} p{int(foot.group(1))}"
        return sec
    m = ADDENDUM_RE.search(t)
    if m and not _has_titleblock_sheet(lines, page_w, page_h):
        return f"ADD-{int(m.group(1)):02d}"
    best = None
    for i, ln in enumerate(lines):
        s = norm(ln["text"])
        label_hit = False
        for prefix in ("SHEET NO", "SHEET NUMBER", "SHEET:", "DWG NO", "DRAWING NO"):
            if s.startswith(prefix):
                s = s.split(":", 1)[-1].strip() if ":" in s else s[len(prefix):].strip(" .:")
                label_hit = True
        mm = SHEET_RE.match(s)
        if not mm:
            continue
        x0, y0, x1, y1 = ln["bbox"]
        score = ln.get("size", 8)
        if x0 > page_w * 0.6 and y0 > page_h * 0.6:
            score += 20  # title-block corner
        if label_hit:
            score += 30
        cand = f"{mm.group(1)}-{mm.group(2)}"
        if best is None or score > best[0]:
            best = (score, cand)
    return best[1] if best else ""


def _has_titleblock_sheet(lines, w, h) -> bool:
    for ln in lines:
        s = norm(ln["text"])
        if s.startswith("SHEET NO"):
            return True
    return False


def detect_title(lines: list[dict], sheet: str, text: str) -> str:
    t = norm(text)
    m = SPEC_SECTION_RE.search(t)
    if sheet and re.match(r"^\d{2} \d{2} \d{2}", sheet) and m:
        # the line after "SECTION xx xx xx"
        for i, ln in enumerate(lines):
            if SPEC_SECTION_RE.search(norm(ln["text"])):
                rest = SPEC_SECTION_RE.sub("", norm(ln["text"])).strip(" -")
                if rest:
                    return rest
                if i + 1 < len(lines):
                    return norm(lines[i + 1]["text"])
    for i, ln in enumerate(lines):
        s = norm(ln["text"])
        if s.startswith("SHEET TITLE"):
            rest = s.split(":", 1)[-1].strip() if ":" in s else ""
            if rest:
                return rest
            if i + 1 < len(lines):
                return norm(lines[i + 1]["text"])
    if sheet.startswith("ADD-"):
        m = ADDENDUM_RE.search(t)
        return f"ADDENDUM NO. {m.group(1)}" if m else "ADDENDUM"
    cands = [ln for ln in lines if len(ln["text"]) > 4 and not SHEET_RE.match(norm(ln["text"]))]
    if not cands:
        return ""
    return norm(max(cands, key=lambda ln: ln.get("size", 0))["text"])[:80]


def discipline_for(sheet: str) -> str:
    if not sheet:
        return ""
    if re.match(r"^\d{2} \d{2} \d{2}", sheet):
        return "Specifications"
    if sheet.startswith("ADD-"):
        return "Addendum"
    prefix = sheet.split("-")[0]
    return DISCIPLINES.get(prefix, "")


def detect_revision(lines: list[dict], text: str) -> tuple[str, int]:
    t = norm(text)
    for ln in lines:
        s = norm(ln["text"])
        m = REV_RE.search(s)
        if m and ("REV" in s[:12]):
            val = m.group(1)
            rank = int(val) if val.isdigit() else (ord(val) - ord("A") + 1)
            return val, rank
    m = ADDENDUM_RE.search(t)
    if m:
        return f"ADD {m.group(1)}", int(m.group(1))
    return "0", 0


def detect_date(lines: list[dict], text: str) -> str:
    # prefer a date on a line labeled DATE
    for ln in lines:
        s = norm(ln["text"])
        if "DATE" in s:
            m = DATE_RE.search(s)
            if m:
                return _fmt_date(m)
    m = DATE_RE.search(norm(text))
    return _fmt_date(m) if m else ""


def _fmt_date(m) -> str:
    if m.group(4):
        return f"{m.group(4)}-{m.group(5)}-{m.group(6)}"
    mo, d, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if y < 100:
        y += 2000
    return f"{y:04d}-{mo:02d}-{d:02d}"


def _types_from(t: str) -> list[str]:
    types = []
    if "FINISH SCHEDULE" in t or "ROOM FINISH" in t or "PAINT LEGEND" in t:
        types.append("finish_schedules")
    if re.search(r"\bDOOR (AND|&) FRAME SCHEDULE\b|\bDOOR SCHEDULE\b|\bFRAME SCHEDULE\b", t):
        types.append("door_frame_schedules")
    if "REFLECTED CEILING" in t:
        types.append("reflected_ceiling_plans")
    if re.search(r"\bFLOOR PLAN\b|\bENLARGED\b.*\bPLAN\b", t):
        types.append("floor_plans")
    if "EXTERIOR ELEVATION" in t or (re.search(r"\b(NORTH|SOUTH|EAST|WEST) ELEVATION\b", t) and "INTERIOR ELEVATION" not in t):
        types.append("exterior_elevations")
    if re.search(r"\b(DETAILS?|INTERIOR ELEVATIONS?|BUILDING SECTIONS?|WALL SECTIONS?)\b", t):
        types.append("details")
    return types


def headings(lines: list[dict]) -> str:
    """Short lines (titles, view labels, schedule headers) - sentences in notes are excluded so that
    'SEE FINISH SCHEDULE' in a plan note does not make the plan a schedule."""
    out = []
    for ln in lines:
        s = norm(ln["text"])
        s = re.sub(r"^\d{1,2}\s+", "", s)
        if len(s) <= 40 and not s.startswith("SEE ") and not re.match(r"^\d+\.", s):
            out.append(s)
    return "\n".join(out)


def classify_types(text: str, sheet: str, discipline: str, title: str = "", lines: list | None = None) -> list[str]:
    """Document types on a page, most specific first. Uses the sheet title first, then headings in the text.
    A page can carry several types (e.g. a plan sheet that also holds a finish schedule)."""
    t = norm(text)
    if sheet.startswith("ADD-"):
        return ["addenda"]
    if discipline == "Specifications" or (SPEC_SECTION_RE.search(t) and ("PART 1" in t or "PART 2" in t or "PART 3" in t)):
        return ["specifications"]
    types = _types_from(norm(title))
    head = headings(lines) if lines is not None else t
    if "SHEET INDEX" in t or "DRAWING INDEX" in t or "INDEX OF DRAWINGS" in t:
        if not types:
            return ["general"]
    for x in _types_from(head):
        if x not in types:
            types.append(x)
    if discipline in OTHER_TRADE_DISCIPLINES:
        types.insert(0, "other_trades")
    if "SHEET INDEX" in t or "DRAWING INDEX" in t or "INDEX OF DRAWINGS" in t:
        types.append("general")
    if ADDENDUM_RE.search(t):
        types.append("addenda")  # drawing reissued by addendum
    if not types:
        types.append("other")
    seen = []
    for x in types:
        if x not in seen:
            seen.append(x)
    return seen


def primary_group(types: list[str]) -> str:
    return types[0] if types else "other"


def painting_hits(lines: list[dict], primary: str) -> list[dict]:
    """Find painting-related lines. Returns [{category, keyword, snippet, bbox}]."""
    hits = []
    for ln in lines:
        s = norm(ln["text"])
        kw = None
        m = DIV09_RE.search(s)
        if m:
            kw = m.group(0)
        if not kw:
            m = FINISH_TAG_RE.search(s)
            if m:
                kw = m.group(0)
        if not kw:
            m = PAINT_WORDS.search(s)
            if m:
                kw = m.group(0)
        if not kw:
            continue
        if SPECIALTY_RE.search(s):
            cat = "specialty"
        elif "ALTERNATE" in s:
            cat = "alternate"
        elif primary == "addenda":
            cat = "addendum"
        elif primary == "specifications":
            cat = "spec"
        elif primary in ("finish_schedules", "door_frame_schedules"):
            cat = "schedule"
        elif primary == "other_trades":
            cat = "other_trade"
        elif FINISH_TAG_RE.match(s) and ":" in s[:10]:
            cat = "legend"
        else:
            cat = "note"
        hits.append({"category": cat, "keyword": kw, "snippet": ln["text"][:300], "bbox": ln["bbox"]})
    return hits


def sheet_index_entries(text: str) -> list[str]:
    """Sheets / spec sections listed in a drawing index (cover sheet). Only used when an index header exists."""
    t = norm(text)
    if not ("SHEET INDEX" in t or "DRAWING INDEX" in t or "INDEX OF DRAWINGS" in t):
        return []
    idx = max(t.find("SHEET INDEX"), t.find("DRAWING INDEX"), t.find("INDEX OF DRAWINGS"))
    body = t[idx:]
    out = []
    for m in SHEET_INLINE_RE.finditer(body):
        out.append(f"{m.group(1)}-{m.group(2)}")
    for m in re.finditer(r"\b(\d{2}) (\d{2}) (\d{2})\b", body):
        out.append(f"{m.group(1)} {m.group(2)} {m.group(3)}")
    seen = []
    for x in out:
        if x not in seen:
            seen.append(x)
    return seen


def referenced_specs(text: str) -> list[str]:
    t = norm(text)
    out = []
    for m in re.finditer(r"\bSECTION\s+(\d{2})\s?(\d{2})\s?(\d{2})\b", t):
        out.append(f"{m.group(1)} {m.group(2)} {m.group(3)}")
    return out


def referenced_sheets(text: str) -> list[str]:
    t = norm(text)
    out = []
    for m in re.finditer(r"\bSEE\s+(?:SHEET\s+|DETAIL\s+\S+\s*/\s*)?((?:AD|FP|ID|[GAISMEPCLTQ])-\d{1,3}(?:\.\d{1,2})?)\b", t):
        out.append(m.group(1))
    for m in re.finditer(r"\b\d{1,2}\s*/\s*((?:AD|FP|ID|[GAISMEPCLTQ])-\d{1,3})\b", t):
        out.append(m.group(1))
    return out
