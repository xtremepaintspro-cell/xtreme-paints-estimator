"""Generates the demo bid package: a fictional tenant-improvement project.

Files produced (in backend/sample_data/bid_package):
  01_Bid_Set_2026-10-01.pdf      G-001 cover + index, A-101 floor plan (Rev 0), A-201 exterior elevations,
                                 A-601 finish schedule + paint legend, 09 91 23 spec, S-101 structural
  02_A-602_Door_Schedule_SCAN.png scanned (raster) door & frame schedule -> exercises OCR fallback
  03_Addendum_01_2026-10-15.pdf  addendum narrative, A-101 Rev 1 (supersedes), A-601 re-issued (exact duplicate)

Deliberate problems built in for testing: conflicting finish tags (room 104), conflicting sheen (PT-2 at
doors/frames), missing wall height (room 103), color by owner (PT-3), missing documents (A-701, 09 91 13,
09 96 00), unclear responsibility (exposed steel), superseded and duplicate sheets, NTS detail.
"""
from __future__ import annotations

import io
import random
from pathlib import Path

import pymupdf
from PIL import Image, ImageFilter

OUT_DIR = Path(__file__).resolve().parent.parent / "sample_data" / "bid_package"
PT_PER_FT = 9.0          # 1/8" = 1'-0"
PT_PER_FT_ENL = 18.0     # 1/4" = 1'-0"
TAB = (1224, 792)        # 17 x 11 in landscape
FONT = "helv"
BOLD = "hebo"

EXT_T = 8 / 12
INT_T = 5 / 12
# Clear interior room rectangles in feet (x0, y0, x1, y1) measured from the building's outside corner.
ROOMS = {
    "101": ("LOBBY", (EXT_T, EXT_T, 30.0, 19.5 + 1 / 12)),
    "102": ("OFFICE", (30.0 + INT_T, EXT_T, 50.0, 19.5 + 1 / 12)),
    "103": ("OFFICE", (50.0 + INT_T, EXT_T, 80 - EXT_T, 19.5 + 1 / 12)),
    "105": ("CORRIDOR", (EXT_T, 20.0, 80 - EXT_T, 26.0)),
    "104": ("CONFERENCE", (EXT_T, 26.0 + INT_T, 40.0, 50 - EXT_T)),
    "106": ("RESTROOM", (40.0 + INT_T, 26.0 + INT_T, 52.0, 50 - EXT_T)),
    "107": ("STORAGE", (52.0 + INT_T, 26.0 + INT_T, 80 - EXT_T, 50 - EXT_T)),
}
PROJECT = "RIVERSIDE MEDICAL OFFICE - TENANT IMPROVEMENT"
ARCH = "HARBOR LINE ARCHITECTS (FICTIONAL)"


def fmt(ft: float) -> str:
    total = round(ft * 12)
    return f"{total // 12}'-{total % 12}\""


def text(page, x, y, s, size=7, font=FONT, color=(0, 0, 0), rotate=0):
    page.insert_text((x, y), s, fontsize=size, fontname=font, color=color, rotate=rotate)


def title_block(page, title: str, sheet: str, rev: str, date: str, rev_note: str = ""):
    w, h = page.rect.width, page.rect.height
    x0, y0 = w - 250, h - 170
    page.draw_rect(pymupdf.Rect(x0, y0, w - 20, h - 20), color=(0, 0, 0), width=1)
    text(page, x0 + 8, y0 + 16, ARCH, 7, BOLD)
    text(page, x0 + 8, y0 + 30, "PROJECT: RIVERSIDE MEDICAL OFFICE", 6.5)
    text(page, x0 + 8, y0 + 40, "TENANT IMPROVEMENT", 6.5)
    text(page, x0 + 8, y0 + 60, f"SHEET TITLE: {title}", 8, BOLD)
    text(page, x0 + 8, y0 + 80, f"REV: {rev}", 8)
    text(page, x0 + 90, y0 + 80, f"DATE: {date}", 8)
    if rev_note:
        text(page, x0 + 8, y0 + 94, rev_note, 6.5)
    text(page, x0 + 8, y0 + 118, f"SHEET NO: {sheet}", 9, BOLD)
    text(page, x0 + 140, y0 + 140, sheet, 20, BOLD)


def draw_dim_h(page, x0, x1, y, label, size=7):
    page.draw_line((x0, y), (x1, y), color=(0, 0, 0), width=0.4)
    for x in (x0, x1):
        page.draw_line((x, y - 4), (x, y + 4), color=(0, 0, 0), width=0.4)
        page.draw_line((x - 2.5, y + 2.5), (x + 2.5, y - 2.5), color=(0, 0, 0), width=0.6)
    tw = pymupdf.get_text_length(label, fontname=FONT, fontsize=size)
    text(page, (x0 + x1) / 2 - tw / 2, y - 3, label, size)


def draw_dim_v(page, x, y0, y1, label, size=7):
    page.draw_line((x, y0), (x, y1), color=(0, 0, 0), width=0.4)
    for y in (y0, y1):
        page.draw_line((x - 4, y), (x + 4, y), color=(0, 0, 0), width=0.4)
        page.draw_line((x - 2.5, y + 2.5), (x + 2.5, y - 2.5), color=(0, 0, 0), width=0.6)
    text(page, x - 4, (y0 + y1) / 2 + 12, label, size, rotate=90)


def door(page, hinge, leaf_len, direction):
    """Door leaf + swing arc (curves are ignored by the wall/room detector)."""
    hx, hy = hinge
    dx, dy = direction
    end = (hx + dx * leaf_len, hy + dy * leaf_len)
    page.draw_line(hinge, end, color=(0, 0, 0), width=0.5)


def floor_plan(doc, rev: int):
    page = doc.new_page(width=TAB[0], height=TAB[1])
    ox, oy = 70, 95
    s = PT_PER_FT
    P = lambda x, y: (ox + x * s, oy + y * s)  # noqa: E731
    # walls = outline filled grey, rooms white on top
    outer = pymupdf.Rect(*P(0, 0), *P(80, 50))
    page.draw_rect(outer, color=(0, 0, 0), fill=(0.75, 0.75, 0.75), width=0.9)
    for num, (name, (x0, y0, x1, y1)) in ROOMS.items():
        r = pymupdf.Rect(*P(x0, y0), *P(x1, y1))
        page.draw_rect(r, color=(0, 0, 0), fill=(1, 1, 1), width=0.6)
        cx, cy = (r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2
        tw = pymupdf.get_text_length(name, fontname=BOLD, fontsize=8)
        text(page, cx - tw / 2, cy - 2, name, 8, BOLD)
        page.draw_rect(pymupdf.Rect(cx - 11, cy + 2, cx + 11, cy + 13), color=(0, 0, 0), width=0.4)
        text(page, cx - 7.5, cy + 10.5, num, 7.5)
    # doors (leaf lines) and door tags
    doors = [("101A", P(14, 19.5833), (0, -1)), ("102", P(32, 19.5833), (0, -1)), ("103", P(53, 19.5833), (0, -1)),
             ("104A", P(10, 26.4167), (0, 1)), ("106", P(42, 26.4167), (0, 1)), ("107", P(55, 26.4167), (0, 1))]
    if rev >= 1:
        doors.append(("104B", P(30, 26.4167), (0, 1)))
    for tag, hinge, d in doors:
        door(page, hinge, 3 * s, d)
        tx, ty = hinge[0] + 6, hinge[1] + (14 if d[1] < 0 else -8)
        text(page, tx, ty, tag, 6)
    # storefront entry on north wall
    text(page, ox + 12 * s, oy - 6, "STOREFRONT ENTRY", 6)
    # dimensions
    draw_dim_h(page, ox, ox + 80 * s, oy - 30, fmt(80))
    draw_dim_v(page, ox - 30, oy, oy + 50 * s, fmt(50))
    draw_dim_h(page, P(30 + INT_T, 0)[0], P(50, 0)[0], oy - 14, fmt(50 - 30 - INT_T), 6.5)
    draw_dim_h(page, P(EXT_T, 50)[0], P(40, 50)[0], oy + 50 * s + 16, fmt(40 - EXT_T), 6.5)
    text(page, ox, oy + 50 * s + 40, "1  FIRST FLOOR PLAN", 10, BOLD)
    text(page, ox, oy + 50 * s + 52, "SCALE: 1/8\" = 1'-0\"", 8)

    # enlarged restroom plan at 1/4"
    ex, ey = 880, 95
    e = PT_PER_FT_ENL
    name, (x0, y0, x1, y1) = ROOMS["106"]
    w, h = x1 - x0, y1 - y0
    page.draw_rect(pymupdf.Rect(ex - 0.4167 * e, ey - 0.4167 * e, ex + (w + 0.4167) * e, ey + (h + 0.6667) * e),
                   color=(0, 0, 0), fill=(0.75, 0.75, 0.75), width=0.8)
    page.draw_rect(pymupdf.Rect(ex, ey, ex + w * e, ey + h * e), color=(0, 0, 0), fill=(1, 1, 1), width=0.6)
    text(page, ex + w * e / 2 - 20, ey + h * e / 2, "RESTROOM", 8, BOLD)
    page.draw_rect(pymupdf.Rect(ex + w * e / 2 - 11, ey + h * e / 2 + 4, ex + w * e / 2 + 11, ey + h * e / 2 + 15), color=(0, 0, 0), width=0.4)
    text(page, ex + w * e / 2 - 7.5, ey + h * e / 2 + 12.5, "106", 7.5)
    for i in range(3):
        page.draw_rect(pymupdf.Rect(ex + 6, ey + 30 + i * 60, ex + 30, ey + 60 + i * 60), color=(0, 0, 0), width=0.4)
    draw_dim_h(page, ex, ex + w * e, ey + h * e + 26, fmt(w))
    draw_dim_v(page, ex + w * e + 26, ey, ey + h * e, fmt(h))
    text(page, ex - 10, ey + h * e + 50, "2  ENLARGED RESTROOM PLAN", 9, BOLD)
    text(page, ex - 10, ey + h * e + 61, "SCALE: 1/4\" = 1'-0\"", 8)

    notes = [
        "GENERAL NOTES:",
        "1. ALL GYPSUM BOARD WALLS TO RECEIVE PT-1 UNLESS NOTED OTHERWISE. SEE FINISH SCHEDULE.",
        "2. PAINT ALL EXPOSED STRUCTURE, DUCTWORK AND DECK IN ROOM 107 WITH PT-4 DRYFALL.",
        "3. LOBBY 101 SOUTH WALL ACCENT PT-3: COLOR BY OWNER.",
        "4. ROOM 104 WALLS: PT-1.",
        "5. SEE 1/A-701 FOR RESTROOM INTERIOR ELEVATIONS.",
    ]
    for i, n in enumerate(notes):
        text(page, 400, 640 + i * 11, n, 7, BOLD if i == 0 else FONT)
    title_block(page, "FIRST FLOOR PLAN", "A-101", str(rev), "10/15/2026" if rev else "10/01/2026",
                "REV 1 - ADDENDUM NO. 1: ADDED DOOR 104B" if rev else "ISSUED FOR BID")
    if rev:
        # revision cloud-ish marker around new door
        c = P(30, 26.4167)
        page.draw_circle(c, 22, color=(0.8, 0, 0), width=0.8)
        text(page, c[0] + 18, c[1] + 26, "1", 7, BOLD, color=(0.8, 0, 0))
    return page


def elevations(doc):
    page = doc.new_page(width=TAB[0], height=TAB[1])
    s = PT_PER_FT
    ox, gy = 90, 330
    E = lambda x, y: (ox + x * s, gy - y * s)  # noqa: E731
    outline = [(0, 0), (80, 0), (80, 18), (50, 18), (50, 24), (30, 24), (30, 18), (0, 18), (0, 0)]
    page.draw_polyline([E(*p) for p in outline], color=(0, 0, 0), width=1.0)
    for wx in (6, 18, 58):
        page.draw_rect(pymupdf.Rect(*E(wx, 9), *E(wx + 8, 3)), color=(0, 0, 0), width=0.6)
    page.draw_rect(pymupdf.Rect(*E(36, 8), *E(42, 0)), color=(0, 0, 0), width=0.6)
    page.draw_line(E(-3, 0), E(83, 0), color=(0, 0, 0), width=1.4)
    draw_dim_h(page, E(0, 0)[0], E(80, 0)[0], gy + 22, fmt(80))
    draw_dim_v(page, E(83, 0)[0] + 10, E(0, 18)[1], gy, fmt(18))
    draw_dim_v(page, E(-3, 0)[0] - 10, E(0, 24)[1], gy, fmt(24))
    text(page, E(84, 18)[0] + 18, E(84, 18)[1] + 3, "T.O. PARAPET 18'-0\"", 6.5)
    text(page, E(50, 24)[0] + 4, E(50, 24)[1] - 4, "T.O. FEATURE PARAPET 24'-0\"", 6.5)
    text(page, E(20, 14)[0], E(20, 14)[1], "EXT-1 ELASTOMERIC COATING ON CMU", 7)
    text(page, E(6, 3)[0], E(6, 3)[1] + 12, "STOREFRONT (TYP) - NOT PAINTED", 6)
    text(page, ox, gy + 46, "1  NORTH ELEVATION", 10, BOLD)
    text(page, ox, gy + 58, "SCALE: 1/8\" = 1'-0\"", 8)

    gy2 = 610
    E2 = lambda x, y: (ox + x * s, gy2 - y * s)  # noqa: E731
    page.draw_rect(pymupdf.Rect(*E2(0, 18), *E2(80, 0)), color=(0, 0, 0), width=1.0)
    for dx in (10, 64):
        page.draw_rect(pymupdf.Rect(*E2(dx, 7), *E2(dx + 3, 0)), color=(0, 0, 0), width=0.6)
    draw_dim_h(page, E2(0, 0)[0], E2(80, 0)[0], gy2 + 22, fmt(80))
    draw_dim_v(page, E2(80, 0)[0] + 20, E2(0, 18)[1], gy2, fmt(18))
    text(page, E2(20, 12)[0], E2(20, 12)[1], "EXT-1 ELASTOMERIC COATING ON CMU", 7)
    text(page, E2(10, 7)[0], E2(10, 7)[1] - 4, "HM DOOR PT-2 (TYP)", 6)
    text(page, ox, gy2 + 46, "2  SOUTH ELEVATION", 10, BOLD)
    text(page, ox, gy2 + 58, "SCALE: 1/8\" = 1'-0\"", 8)

    # NTS detail
    dx0, dy0 = 1000, 120
    page.draw_polyline([(dx0, dy0 + 120), (dx0, dy0), (dx0 + 60, dy0), (dx0 + 60, dy0 + 20), (dx0 + 20, dy0 + 20), (dx0 + 20, dy0 + 120)],
                       color=(0, 0, 0), width=0.8)
    text(page, dx0 - 10, dy0 + 150, "3  PARAPET CAP DETAIL", 9, BOLD)
    text(page, dx0 - 10, dy0 + 161, "SCALE: NOT TO SCALE", 8)
    text(page, dx0 + 64, dy0 + 60, "EXT-1 CONTINUOUS TO CAP", 6)

    notes = ["EXTERIOR FINISH NOTES:",
             "1. ALL EXPOSED CMU: 1 COAT BLOCK FILLER + 2 COATS EXT-1 ELASTOMERIC. SEE SECTION 09 91 13.",
             "2. EXT-1: SHERWIN-WILLIAMS SW 7036 ACCESSIBLE BEIGE, CONFLEX XL ELASTOMERIC, FLAT.",
             "3. HOLLOW METAL DOORS AND FRAMES: PT-2 SEMI-GLOSS."]
    for i, n in enumerate(notes):
        text(page, 640, 470 + i * 11, n, 7, BOLD if i == 0 else FONT)
    title_block(page, "EXTERIOR ELEVATIONS", "A-201", "0", "10/01/2026", "ISSUED FOR BID")


FINISH_ROWS = [
    ("101", "LOBBY", "LVT-1", "RB-1", "PT-1", "PT-1", "PT-3", "PT-1", "ACT-1", "12'-0\"", "SOUTH WALL ACCENT"),
    ("102", "OFFICE", "CPT-1", "RB-1", "PT-1", "PT-1", "PT-1", "PT-1", "GYP/PT-1", "9'-0\"", ""),
    ("103", "OFFICE", "CPT-1", "RB-1", "PT-1", "PT-1", "PT-1", "PT-1", "GYP/PT-1", "", "SEE NOTE 2"),
    ("104", "CONFERENCE", "CPT-1", "RB-1", "PT-2", "PT-2", "PT-2", "PT-2", "ACT-1", "10'-0\"", ""),
    ("105", "CORRIDOR", "LVT-1", "RB-1", "PT-1", "PT-1", "PT-1", "PT-1", "GYP/PT-1", "9'-0\"", ""),
    ("106", "RESTROOM", "CT-1", "CT-1", "PT-1", "PT-1", "PT-1", "PT-1", "GYP/PT-1", "8'-0\"", "SEE ALT 1"),
    ("107", "STORAGE", "SC", "RB-1", "PT-1", "PT-1", "PT-1", "PT-1", "EXPOSED/PT-4", "14'-0\"", "OPEN TO STRUCTURE"),
]
FINISH_COLS = ["ROOM", "ROOM NAME", "FLOOR", "BASE", "NORTH", "EAST", "SOUTH", "WEST", "CEILING", "CLG HT", "REMARKS"]
FINISH_X = [40, 80, 160, 210, 255, 300, 345, 390, 435, 515, 565, 700]

LEGEND = [
    "PAINT LEGEND:",
    "PT-1: SHERWIN-WILLIAMS SW 7006 EXTRA WHITE - PROMAR 200 ZERO VOC - EG-SHEL",
    "PT-2: SHERWIN-WILLIAMS SW 7674 PEPPERCORN - PROMAR 200 ZERO VOC - EG-SHEL",
    "PT-3: COLOR BY OWNER - PROMAR 200 ZERO VOC - EG-SHEL",
    "PT-4: SHERWIN-WILLIAMS SW 7006 EXTRA WHITE - PRO INDUSTRIAL WATERBORNE DRYFALL - FLAT",
    "EP-1: SHERWIN-WILLIAMS SW 7006 EXTRA WHITE - PRO INDUSTRIAL WATER BASED CATALYZED EPOXY - SEMI-GLOSS",
]


def schedule_sheet(doc):
    page = doc.new_page(width=TAB[0], height=TAB[1])
    text(page, 40, 50, "ROOM FINISH SCHEDULE", 11, BOLD)
    top = 62
    rh = 16
    nrows = len(FINISH_ROWS) + 1
    for i in range(nrows + 1):
        page.draw_line((FINISH_X[0], top + i * rh), (FINISH_X[-1], top + i * rh), color=(0, 0, 0), width=0.5)
    for x in FINISH_X:
        page.draw_line((x, top), (x, top + nrows * rh), color=(0, 0, 0), width=0.5)
    for j, c in enumerate(FINISH_COLS):
        text(page, FINISH_X[j] + 3, top + 11, c, 6.5, BOLD)
    for i, row in enumerate(FINISH_ROWS):
        for j, val in enumerate(row):
            if val:
                text(page, FINISH_X[j] + 3, top + (i + 1) * rh + 11, val, 6.5)
    ny = top + nrows * rh + 20
    for i, n in enumerate(["SCHEDULE NOTES:", "1. WALL FINISHES LISTED BY ELEVATION (NORTH/EAST/SOUTH/WEST).",
                           "2. CEILING HEIGHT AT OFFICE 103 TO BE CONFIRMED.",
                           "3. ACT = ACOUSTICAL CEILING TILE, NOT PAINTED."]):
        text(page, 40, ny + i * 11, n, 7, BOLD if i == 0 else FONT)
    ly = ny + 70
    for i, n in enumerate(LEGEND):
        text(page, 40, ly + i * 12, n, 7.5, BOLD if i == 0 else FONT)
    title_block(page, "SCHEDULES", "A-601", "0", "10/01/2026", "ISSUED FOR BID")


DOOR_ROWS = [
    ("101A", "101", "6'-0\" X 8'-0\"", "ALUM", "FACTORY", "ALUM", "FACTORY", "STOREFRONT - NOT PAINTED"),
    ("102", "102", "3'-0\" X 7'-0\"", "WD", "FACTORY", "HM", "PT-2", ""),
    ("103", "103", "3'-0\" X 7'-0\"", "WD", "FACTORY", "HM", "PT-2", ""),
    ("104A", "104", "3'-0\" X 7'-0\"", "WD", "FACTORY", "HM", "PT-2", ""),
    ("106", "106", "3'-0\" X 7'-0\"", "HM", "PT-1", "HM", "PT-1", ""),
    ("107", "107", "3'-0\" X 7'-0\"", "HM", "PT-2", "HM", "PT-2", "PAINT BOTH SIDES"),
]
DOOR_COLS = ["DOOR", "ROOM", "SIZE", "DOOR MATL", "DOOR FINISH", "FRAME MATL", "FRAME FINISH", "REMARKS"]
DOOR_X = [40, 100, 160, 280, 360, 450, 535, 625, 860]


def door_schedule_page(doc):
    page = doc.new_page(width=TAB[0], height=TAB[1])
    text(page, 40, 60, "DOOR AND FRAME SCHEDULE", 16, BOLD)
    top = 80
    rh = 26
    nrows = len(DOOR_ROWS) + 1
    for i in range(nrows + 1):
        page.draw_line((DOOR_X[0], top + i * rh), (DOOR_X[-1], top + i * rh), color=(0, 0, 0), width=0.8)
    for x in DOOR_X:
        page.draw_line((x, top), (x, top + nrows * rh), color=(0, 0, 0), width=0.8)
    for j, c in enumerate(DOOR_COLS):
        text(page, DOOR_X[j] + 4, top + 17, c, 9, BOLD)
    for i, row in enumerate(DOOR_ROWS):
        for j, val in enumerate(row):
            if val:
                text(page, DOOR_X[j] + 4, top + (i + 1) * rh + 17, val, 10)
    y = top + nrows * rh + 30
    for i, n in enumerate(["DOOR NOTES:", "1. WOOD DOORS ARE FACTORY FINISHED - NOT IN PAINT SCOPE.",
                           "2. HOLLOW METAL FRAMES ARE SHOP PRIMED BY FRAME SUPPLIER. FIELD PAINT PER SCHEDULE."]):
        text(page, 40, y + i * 16, n, 10, BOLD if i == 0 else FONT)
    title_block(page, "DOOR AND FRAME SCHEDULE", "A-602", "0", "10/01/2026", "ISSUED FOR BID")
    return page


def cover(doc):
    page = doc.new_page(width=TAB[0], height=TAB[1])
    text(page, 60, 90, PROJECT, 20, BOLD)
    text(page, 60, 115, "BID SET - 10/01/2026", 12)
    text(page, 60, 135, ARCH, 10)
    idx = ["SHEET INDEX:", "G-001 COVER SHEET", "A-101 FIRST FLOOR PLAN", "A-201 EXTERIOR ELEVATIONS", "A-601 SCHEDULES",
           "A-602 DOOR AND FRAME SCHEDULE", "A-701 INTERIOR ELEVATIONS", "S-101 FRAMING PLAN", "SPECIFICATIONS:",
           "09 91 13 EXTERIOR PAINTING", "09 91 23 INTERIOR PAINTING"]
    for i, n in enumerate(idx):
        text(page, 60, 190 + i * 14, n, 9, BOLD if n.endswith(":") else FONT)
    title_block(page, "COVER SHEET", "G-001", "0", "10/01/2026", "ISSUED FOR BID")


SPEC = """SECTION 09 91 23 - INTERIOR PAINTING
PART 1 - GENERAL
1.1 SUMMARY
A. Section includes surface preparation and field application of paint systems on interior substrates:
gypsum board, hollow metal doors and frames, and exposed structure and deck.
B. Related sections: SECTION 09 96 00 HIGH-PERFORMANCE COATINGS (epoxy at Alternate No. 1);
SECTION 05 12 00 STRUCTURAL STEEL FRAMING (shop priming).
1.2 SUBMITTALS: Product data and two drawdowns of each color and sheen.
PART 2 - PRODUCTS
2.1 MANUFACTURERS: Sherwin-Williams Company (basis of design). Substitutions per Division 01.
2.2 COLORS AND SHEENS: Per Paint Legend on Sheet A-601, except as follows:
A. PT-2 AT HOLLOW METAL DOORS AND FRAMES: SEMI-GLOSS.
PART 3 - EXECUTION
3.1 PREPARATION
A. Gypsum board: fill and sand minor defects, spot prime patched areas.
B. Ferrous metal: remove rust and mill scale, solvent clean, touch up shop primer.
3.2 INTERIOR PAINT SYSTEMS
A. GYPSUM BOARD (PT-1, PT-2, PT-3): 1 COAT PROMAR 200 ZERO VOC PRIMER; 2 FINISH COATS.
B. HOLLOW METAL DOORS AND FRAMES (PT-1, PT-2): 1 COAT PRO INDUSTRIAL PRO-CRYL UNIVERSAL PRIMER; 2 FINISH COATS.
C. EXPOSED STRUCTURE AND DECK (PT-4): 0 COAT PRIMER OVER SHOP PRIMER; 1 FINISH COAT.
D. EPOXY (EP-1): 1 COAT PRO INDUSTRIAL PRO-CRYL UNIVERSAL PRIMER; 2 FINISH COATS. SEE SECTION 09 96 00.
3.3 CLEANING: Remove spatter, touch up damaged finishes, leave work areas broom clean.
END OF SECTION 09 91 23
09 91 23 - 1"""


def spec_page(doc):
    page = doc.new_page(width=612, height=792)
    y = 60
    for ln in SPEC.split("\n"):
        bold = ln.startswith("SECTION") or ln.startswith("PART")
        text(page, 54, y, ln, 7.6, BOLD if bold else FONT)
        y += 13 if bold else 11.5


def structural(doc):
    page = doc.new_page(width=TAB[0], height=TAB[1])
    ox, oy, s = 70, 95, PT_PER_FT
    for gx in range(0, 81, 20):
        page.draw_line((ox + gx * s, oy), (ox + gx * s, oy + 50 * s), color=(0.2, 0.2, 0.6), width=0.8, dashes="[6 3] 0")
    for gy in (0, 25, 50):
        page.draw_line((ox, oy + gy * s), (ox + 80 * s, oy + gy * s), color=(0.2, 0.2, 0.6), width=0.8, dashes="[6 3] 0")
    text(page, ox, oy + 50 * s + 40, "1  ROOF FRAMING PLAN", 10, BOLD)
    text(page, ox, oy + 50 * s + 52, "SCALE: 1/8\" = 1'-0\"", 8)
    for i, n in enumerate(["STRUCTURAL NOTES:", "1. ALL STRUCTURAL STEEL SHALL BE SHOP PRIMED.",
                           "2. FIELD PAINTING OF EXPOSED STEEL BY OTHERS WHERE EXPOSED TO VIEW.",
                           "3. GALVANIZED LINTELS: NO FIELD FINISH REQUIRED."]):
        text(page, 400, 640 + i * 11, n, 7, BOLD if i == 0 else FONT)
    title_block(page, "ROOF FRAMING PLAN", "S-101", "0", "10/01/2026", "ISSUED FOR BID")


ADDENDUM = [
    ("ADDENDUM NO. 1", 16, True), ("DATE: 10/15/2026", 10, False), (PROJECT, 10, True),
    ("This addendum forms part of the bid documents and modifies them as follows.", 9, False), ("", 9, False),
    ("ITEM 1 - SHEET A-101 FIRST FLOOR PLAN: REISSUED AS REV 1. ADDED DOOR 104B. SUPERSEDES PREVIOUS ISSUE.", 9, False),
    ("ITEM 2 - SHEET A-601 SCHEDULES: REISSUED FOR REFERENCE, NO CHANGE.", 9, False),
    ("ITEM 3 - ADD ALTERNATE NO. 1: PROVIDE EP-1 EPOXY COATING AT ALL WALLS OF RESTROOM 106 IN LIEU OF PT-1.", 9, False),
    ("ITEM 4 - CLARIFICATION: ALL HOLLOW METAL FRAMES TO BE PAINTED PT-2 SEMI-GLOSS.", 9, False),
    ("ITEM 5 - BIDDER QUESTION: CEILING HEIGHT IN OFFICE 103. ARCHITECT TO RESPOND IN A FUTURE ADDENDUM.", 9, False),
    ("", 9, False), ("END OF ADDENDUM NO. 1", 9, True),
]


def addendum_page(doc):
    page = doc.new_page(width=612, height=792)
    y = 70
    for ln, size, bold in ADDENDUM:
        if ln:
            # wrap long lines
            words = ln.split()
            cur = ""
            for w in words:
                trial = (cur + " " + w).strip()
                if pymupdf.get_text_length(trial, fontname=BOLD if bold else FONT, fontsize=size) > 500:
                    text(page, 54, y, cur, size, BOLD if bold else FONT)
                    y += size + 4
                    cur = w
                else:
                    cur = trial
            text(page, 54, y, cur, size, BOLD if bold else FONT)
        y += size + 6


def scanned_image(page, dpi=200, angle=0.6, seed=7) -> bytes:
    pix = page.get_pixmap(dpi=dpi, alpha=False)
    img = Image.open(io.BytesIO(pix.tobytes("png"))).convert("L")
    img = img.rotate(angle, resample=Image.BICUBIC, expand=False, fillcolor=255)
    rnd = random.Random(seed)
    px = img.load()
    w, h = img.size
    for _ in range(w * h // 300):  # speckle noise like a photocopy
        x, y = rnd.randrange(w), rnd.randrange(h)
        px[x, y] = rnd.choice((90, 140, 200))
    img = img.filter(ImageFilter.GaussianBlur(0.5))
    out = io.BytesIO()
    img.save(out, format="PNG", dpi=(dpi, dpi))
    return out.getvalue()


def build(out_dir: Path = OUT_DIR) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    bid = pymupdf.open()
    cover(bid)
    floor_plan(bid, 0)
    elevations(bid)
    schedule_sheet(bid)
    spec_page(bid)
    structural(bid)
    p1 = out_dir / "01_Bid_Set_2026-10-01.pdf"
    bid.save(str(p1), garbage=3, deflate=True)

    tmp = pymupdf.open()
    door_schedule_page(tmp)
    p2 = out_dir / "02_A-602_Door_Schedule_SCAN.png"
    p2.write_bytes(scanned_image(tmp[0]))

    add = pymupdf.open()
    addendum_page(add)
    floor_plan(add, 1)
    schedule_sheet(add)  # identical re-issue -> duplicate detection
    p3 = out_dir / "03_Addendum_01_2026-10-15.pdf"
    add.save(str(p3), garbage=3, deflate=True)
    return [p1, p2, p3]


if __name__ == "__main__":
    for p in build():
        print(p)
