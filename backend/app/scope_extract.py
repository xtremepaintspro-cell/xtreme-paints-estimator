"""Rule-based paint scope extraction and cross-referencing.

Reads current (non-superseded, non-duplicate) pages and builds scope items from finish schedules, door/frame
schedules, paint legends, Division 09 spec systems, plan/elevation notes and addenda. Every value carries its
source; anything missing or contradictory becomes an issue on the item and a finding/GC question.
Nothing is guessed: if a value is not in the documents it stays blank and is flagged.
"""
from __future__ import annotations

import re

from . import db
from .analysis import FindingSink
from .tables import read_table
from .textutil import norm
from .units import fmt_ft_in, parse_ft_in

TAG = r"(?:PT|EP|EXT|PNT|HPC|ST|DF)-\d{1,2}[A-Z]?"
TAG_RE = re.compile(rf"\b({TAG})\b")
SHEEN_PATTERNS = [
    ("SEMI-GLOSS", r"\bSEMI-?\s?GLOSS\b"), ("EG-SHEL", r"\bEG-?SHEL+\b|\bEGGSHELL\b"), ("SATIN", r"\bSATIN\b"),
    ("LOW SHEEN", r"\bLOW[- ]SHEEN\b"), ("MATTE", r"\bMATTE?\b"), ("FLAT", r"\bFLAT\b"), ("GLOSS", r"(?<!SEMI-)(?<!SEMI )\bGLOSS\b"),
]
MANUFACTURERS = ["SHERWIN-WILLIAMS", "SHERWIN WILLIAMS", "BENJAMIN MOORE", "PPG", "DUNN-EDWARDS", "DUNN EDWARDS",
                 "BEHR", "KELLY-MOORE", "RODDA", "TNEMEC", "CARBOLINE", "INTERNATIONAL", "MILLER", "VISTA"]
COLOR_CODE_RE = re.compile(r"\b(SW\s?\d{4}|BM\s?(?:[A-Z]{2}-)?\d{2,4}(?:-\d{1,2})?|PPG\d{4}-\d|DE[A-Z]?\s?\d{3,4}|HC-\d{1,3}|OC-\d{1,3})\b")
DIRS = ["NORTH", "EAST", "SOUTH", "WEST"]

FINISH_COLS = {"room": ["ROOM", "RM", "ROOM NO", "ROOM NUMBER"], "name": ["ROOM NAME", "NAME"], "floor": ["FLOOR"],
               "base": ["BASE"], "north": ["NORTH", "N"], "east": ["EAST", "E"], "south": ["SOUTH", "S"],
               "west": ["WEST", "W"], "walls": ["WALLS", "WALL"], "ceiling": ["CEILING", "CLG"],
               "ceiling_ht": ["CLG HT", "CEILING HT", "CEILING HEIGHT", "CLG HGT", "CLG. HT."],
               "remarks": ["REMARKS", "NOTES", "COMMENTS"]}
DOOR_COLS = {"door": ["DOOR", "DOOR NO", "MARK", "DOOR NO."], "room": ["ROOM"], "size": ["SIZE"],
             "door_matl": ["DOOR MATL", "DOOR MATERIAL", "DOOR MAT'L"], "door_finish": ["DOOR FINISH", "DOOR FIN"],
             "frame_matl": ["FRAME MATL", "FRAME MATERIAL", "FRAME MAT'L"], "frame_finish": ["FRAME FINISH", "FRAME FIN"],
             "remarks": ["REMARKS", "NOTES"]}
MATL = {"HM": "Hollow metal", "WD": "Wood", "ALUM": "Aluminum", "STL": "Steel", "FRP": "FRP"}


def sheen_of(s: str) -> str:
    for name, pat in SHEEN_PATTERNS:
        if re.search(pat, s):
            return name
    return ""


def _src(page: dict, snippet: str, bbox) -> dict:
    return {"page_id": page["id"], "sheet": page["sheet_number"], "pdf_page": page["pdf_page_number"],
            "file": page.get("filename", ""), "snippet": (snippet or "")[:240], "bbox": bbox}


def _issue(items: list[dict], typ: str, message: str, question: str = "", finding: str = "") -> None:
    """Attach an issue to items. `finding` links it to a project finding so the GC question list
    asks it once."""
    for it in items:
        if not any(i["message"] == message for i in it["issues"]):
            it["issues"].append({"type": typ, "message": message, "question": question, "finding": finding})


def paragraphs(lines: list[dict]) -> list[dict]:
    """Join wrapped lines into outline paragraphs (A., 1., 1.1, PART, SECTION)."""
    out = []
    for ln in lines:
        t = norm(ln["text"])
        starts = re.match(r"^([A-Z]\.|\d+\.\d*|\d+\.|PART\s|SECTION\s|END OF|ITEM\s)", t)
        close = False
        if out:
            pb = out[-1]["last"]
            h = max(pb[3] - pb[1], 4)
            close = 0 <= ln["bbox"][1] - pb[3] < 0.9 * h and abs(ln["bbox"][0] - out[-1]["bbox"][0]) < 40
        if out and close and not starts and not t.endswith(":") and len(out[-1]["text"]) < 600 and not out[-1]["text"].endswith(":"):
            out[-1]["text"] += " " + t
            b = out[-1]["bbox"]
            out[-1]["bbox"] = [min(b[0], ln["bbox"][0]), min(b[1], ln["bbox"][1]), max(b[2], ln["bbox"][2]), max(b[3], ln["bbox"][3])]
            out[-1]["last"] = ln["bbox"]
        else:
            out.append({"text": t, "bbox": list(ln["bbox"]), "last": ln["bbox"]})
    return out


class Extractor:
    def __init__(self, project_id: int):
        self.pid = project_id
        self.sink = FindingSink(project_id, "s:")
        self.pages = db.q(
            """SELECT p.*, d.filename FROM pages p JOIN documents d ON d.id=p.document_id
               WHERE p.project_id=? AND p.superseded_by IS NULL AND p.duplicate_of IS NULL
               ORDER BY d.upload_seq, p.page_index""", (project_id,))
        self.items: dict[str, dict] = {}
        self.rooms: dict[str, dict] = {}
        self.legend: dict[str, list[dict]] = {}
        self.systems: list[dict] = []
        self.preps: list[dict] = []
        self.sheen_rules: list[dict] = []
        self.gyp_wall_note = None

    # ---------- helpers
    def new_item(self, key: str, **kw) -> dict:
        it = {"extract_key": key, "building": "", "level": "", "room_number": "", "room_name": "", "elevation": "",
              "surface": "", "substrate": "", "prep": "", "primer": "", "finish_coats": None, "product": "",
              "system_code": "", "manufacturer": "", "color_name": "", "color_code": "", "sheen": "", "notes": "",
              "finish_tag": "", "alternate": "", "in_scope": 1, "responsibility": "painting contractor",
              "sources": [], "issues": [], "alt_replaces": [], "size_note": ""}
        it.update(kw)
        self.items[key] = it
        return it

    def by_group(self, *groups) -> list[dict]:
        return [p for p in self.pages if any(g in (p["doc_types"] or []) for g in groups)]

    # ---------- 1. paint legend
    def parse_legends(self):
        for p in self.pages:
            for ln in p["lines"]:
                t = norm(ln["text"])
                m = re.match(rf"^(?:\d+\.\s*)?({TAG})\s*:\s*(.+)$", t)
                if not m:
                    continue
                tag, body = m.group(1), m.group(2)
                d = self.parse_definition(body)
                d["src"] = _src(p, ln["text"], ln["bbox"])
                self.legend.setdefault(tag, []).append(d)
        for tag, defs in self.legend.items():
            sig = {(d["color_code"], d["color_name"], d["sheen"], d["product"]) for d in defs}
            if len(sig) > 1:
                msg = f"Finish tag {tag} is defined differently in {len(defs)} places: " + "; ".join(
                    f"{d['src']['sheet']}: {d['raw']}" for d in defs)
                self.sink.add(f"legend:{tag}", "conflict", "blocker", msg,
                              [{"page_id": d["src"]["page_id"], "bbox": d["src"]["bbox"], "snippet": d["raw"]} for d in defs])

    def parse_definition(self, body: str) -> dict:
        d = {"raw": body, "manufacturer": "", "color_code": "", "color_name": "", "product": "", "sheen": "", "by_owner": False}
        segs = [s.strip(" .") for s in re.split(r"\s+-\s+|;\s*|,\s+", body) if s.strip(" .")]
        prod = []
        for s in segs:
            if "COLOR BY OWNER" in s or "COLOR BY ARCHITECT" in s or "COLOR TBD" in s:
                d["color_name"] = s
                d["by_owner"] = True
                continue
            man = next((m for m in MANUFACTURERS if m in s), "")
            cc = COLOR_CODE_RE.search(s)
            sh = sheen_of(s)
            if man or cc:
                d["manufacturer"] = man.replace("SHERWIN WILLIAMS", "SHERWIN-WILLIAMS") if man else d["manufacturer"]
                if cc:
                    d["color_code"] = cc.group(1)
                    rest = s.replace(man, "").replace(cc.group(1), "").strip(" ,:")
                    d["color_name"] = rest
                elif man and len(s) > len(man) + 3:
                    prod.append(s.replace(man, "").strip(" ,"))
                continue
            if sh and len(s) <= 14:
                d["sheen"] = sh
                continue
            if sh:
                d["sheen"] = sh
            prod.append(s)
        d["product"] = " - ".join(prod)
        return d

    # ---------- 2. specs
    def parse_specs(self):
        for p in self.by_group("specifications"):
            for para in paragraphs(p["lines"]):
                t = para["text"]
                m = re.match(r"^[A-Z]\.\s+(.+?)\s*\(([^)]*)\)\s*:\s*(.+)$", t)
                if m and TAG_RE.search(m.group(2)):
                    tags = TAG_RE.findall(m.group(2))
                    body = m.group(3)
                    primer = ""
                    pm = re.search(r"(\d+)\s+COATS?\s+(?:OF\s+)?([^;]+?(?:PRIMER|FILLER|SEALER)[^;.]*)", body)
                    if pm:
                        primer = "" if pm.group(1) == "0" else f"{pm.group(1)} coat {pm.group(2).strip().title()}"
                        if pm.group(1) == "0":
                            primer = "None (" + pm.group(2).strip().lower() + ")"
                    fm = re.search(r"(\d+)\s+FINISH\s+COATS?", body)
                    self.systems.append({"substrate": m.group(1).strip(), "tags": tags, "primer": primer,
                                         "coats": int(fm.group(1)) if fm else None, "raw": t,
                                         "src": _src(p, t, para["bbox"])})
                    continue
                m = re.match(r"^[A-Z]\.\s+([A-Z][A-Z \-/]{2,40}):\s*(.+)$", t)
                if m and re.search(r"\b(FILL|SAND|CLEAN|REMOVE|PATCH|SCRAPE|WASH|ABRADE|TOUCH UP)\b", m.group(2)):
                    self.preps.append({"substrate": m.group(1).strip(), "text": m.group(2).strip(" ."), "src": _src(p, t, para["bbox"])})

    def sheen_rules_scan(self):
        for p in self.pages:
            if "finish_schedules" in (p["doc_types"] or []) and "door_frame_schedules" not in (p["doc_types"] or []):
                pass
            for para in paragraphs(p["lines"]):
                t = para["text"]
                if re.match(rf"^(?:\d+\.\s*)?{TAG}\s*:", t):
                    continue  # legend line
                tags = TAG_RE.findall(t)
                sh = sheen_of(t)
                if not tags or not sh:
                    continue
                surfaces = set()
                if re.search(r"\bDOORS?\b", t):
                    surfaces.add("door")
                if re.search(r"\bFRAMES?\b", t):
                    surfaces.add("frame")
                if surfaces:
                    self.sheen_rules.append({"tags": tags, "surfaces": surfaces, "sheen": sh, "src": _src(p, t, para["bbox"])})

    # ---------- 3. finish schedule -> rooms, walls, ceilings
    def parse_finish_schedules(self):
        for p in self.by_group("finish_schedules"):
            rows = read_table(p["words"], FINISH_COLS, "room", r"^\d{1,4}[A-Z]?$")
            for r in rows:
                c = r["cells"]
                num = r["key"]
                name = c.get("name", "")
                ht_txt = c.get("ceiling_ht", "")
                ht = parse_ft_in(ht_txt)
                src = _src(p, " | ".join(f"{k.upper()}: {v}" for k, v in c.items()), r["bbox"])
                room = {"number": num, "name": name, "ceiling_height_ft": ht,
                        "height_source": f"{p['sheet_number']} finish schedule, room {num}: CLG HT {ht_txt}" if ht else "",
                        "height_basis": "explicit" if ht else "", "height_ref": src if ht else {}, "src": src}
                self.rooms[num] = room
                # walls
                by_tag: dict[str, list[str]] = {}
                if any(c.get(d.lower()) for d in DIRS):
                    for d in DIRS:
                        for tag in TAG_RE.findall(norm(c.get(d.lower(), ""))):
                            by_tag.setdefault(tag, []).append(d[0])
                elif c.get("walls"):
                    for tag in TAG_RE.findall(norm(c["walls"])):
                        by_tag.setdefault(tag, []).append("ALL")
                for tag, dirs in by_tag.items():
                    elev = "All" if (len(dirs) == 4 or dirs == ["ALL"]) else ", ".join(dirs)
                    it = self.new_item(f"room:{num}:wall:{tag}", room_number=num, room_name=name, surface="wall",
                                       elevation=elev, finish_tag=tag, sources=[src])
                    if c.get("remarks"):
                        it["notes"] = f"Schedule remark: {c['remarks']}"
                    if ht is None:
                        _issue([it], "missing_height",
                               f"Missing wall height: {p['sheet_number']} finish schedule gives no ceiling height for room {num}.",
                               f"Please confirm the wall/ceiling height for Room {num} {name}. Finish schedule {p['sheet_number']} leaves CLG HT blank.")
                # ceiling
                ceil = norm(c.get("ceiling", ""))
                for tag in TAG_RE.findall(ceil):
                    exposed = bool(re.search(r"EXPOSED|OPEN|STRUCT|DECK", ceil))
                    self.new_item(f"room:{num}:{'exposed' if exposed else 'ceiling'}:{tag}", room_number=num, room_name=name,
                                  surface="exposed_structure" if exposed else "ceiling", finish_tag=tag,
                                  substrate="Gypsum board" if "GYP" in ceil else ("Exposed structure / deck" if exposed else ""),
                                  sources=[src], notes=f"Schedule ceiling: {ceil}")
            # schedule notes mentioning heights
        for p in self.pages:
            for ln in p["lines"]:
                t = norm(ln["text"])
                if "HEIGHT" in t:
                    for num in re.findall(r"\b(\d{3}[A-Z]?)\b", t):
                        if num in self.rooms:
                            for it in self.items.values():
                                if it["room_number"] == num and it["surface"] == "wall":
                                    it["sources"].append(_src(p, ln["text"], ln["bbox"]))

    # ---------- 4. door & frame schedule
    def parse_door_schedules(self):
        for p in self.by_group("door_frame_schedules"):
            rows = read_table(p["words"], DOOR_COLS, "door", r"^\d{1,4}[A-Z]?$")
            for r in rows:
                c = r["cells"]
                did = r["key"]
                room = c.get("room", "")
                size = c.get("size", "")
                src = _src(p, " | ".join(f"{k.upper()}: {v}" for k, v in c.items()), r["bbox"])
                remarks = c.get("remarks", "")
                for part in ("door", "frame"):
                    fin = norm(c.get(f"{part}_finish", ""))
                    matl = norm(c.get(f"{part}_matl", ""))
                    tags = TAG_RE.findall(fin)
                    sub = MATL.get(matl, matl.title())
                    name = self.rooms.get(room, {}).get("name", "")
                    if tags:
                        self.new_item(f"door:{did}:{part}:{tags[0]}", room_number=room, room_name=name, surface=part,
                                      elevation=f"Door {did}", finish_tag=tags[0], substrate=sub, sources=[src],
                                      size_note=size, notes=(f"Remark: {remarks}" if remarks else ""))
                    elif fin:
                        self.new_item(f"door:{did}:{part}:excluded", room_number=room, room_name=name, surface=part,
                                      elevation=f"Door {did}", substrate=sub, sources=[src], size_note=size, in_scope=0,
                                      notes=f"Not in paint scope: {part} finish '{fin}'" + (f"; {remarks}" if remarks else ""))

    # ---------- 5. exterior elevations
    def parse_exterior(self):
        for p in self.by_group("exterior_elevations"):
            labels = []
            for ln in p["lines"]:
                m = re.match(r"^(?:\d+\s+)?(NORTH|SOUTH|EAST|WEST)\s+ELEVATION\b", norm(ln["text"]))
                if m:
                    labels.append((m.group(1), ln))
            page_text = norm(p["text"])
            page_tags = [t for t in TAG_RE.findall(page_text) if t.startswith("EXT")]
            primer = ""
            coats = None
            pm = re.search(r"(\d+)\s+COATS?\s+(BLOCK FILLER|[A-Z \-]*PRIMER|[A-Z \-]*SEALER)", page_text)
            if pm:
                primer = f"{pm.group(1)} coat {pm.group(2).strip().title()}"
            for label, ln in labels:
                x0, y0 = ln["bbox"][0], ln["bbox"][1]
                near = [l2 for l2 in p["lines"] if y0 - 420 < l2["bbox"][1] < y0 and x0 - 60 < l2["bbox"][0] < x0 + 820]
                tags = [t for l2 in near for t in TAG_RE.findall(norm(l2["text"])) if t.startswith("EXT")] or page_tags
                near_txt = " ".join(norm(l2["text"]) for l2 in near)
                sub = next((s for s in ("CMU", "STUCCO", "EIFS", "CONCRETE", "SIDING", "BRICK") if s in near_txt or s in page_text), "")
                for tag in dict.fromkeys(tags):
                    fm = re.search(rf"(\d+)\s+COATS?\s+{re.escape(tag)}", page_text)
                    coats = int(fm.group(1)) if fm else None
                    tag_line = next((l2 for l2 in near if tag in norm(l2["text"])), ln)
                    it = self.new_item(f"ext:{label}:{tag}", elevation=f"{label.title()} elevation", surface="exterior_wall",
                                       finish_tag=tag, substrate=sub, primer=primer, finish_coats=coats,
                                       sources=[_src(p, ln["text"], ln["bbox"]), _src(p, tag_line["text"], tag_line["bbox"])])
                    if pm:
                        it["sources"].append(_src(p, pm.group(0), None))
                    if "NOT PAINTED" in near_txt:
                        it["notes"] = "Storefront noted NOT PAINTED - deduct openings."

    # ---------- 6. notes on plans / addenda that cross-check the schedule
    def cross_check_notes(self):
        note_pages = [p for p in self.pages if not set(p["doc_types"] or []) & {"finish_schedules", "door_frame_schedules", "specifications"}]
        for p in note_pages:
            for para in paragraphs(p["lines"]):
                t = para["text"]
                if "GYPSUM BOARD WALLS" in t or "GYP BD WALLS" in t:
                    self.gyp_wall_note = _src(p, t, para["bbox"])
                if "ALTERNATE" in t:
                    continue
                tags = TAG_RE.findall(t)
                if not tags:
                    continue
                rooms = [n for n in re.findall(r"\b(\d{3}[A-Z]?)\b", t) if n in self.rooms]
                for num in rooms:
                    surf = None
                    if re.search(r"\bWALLS?\b", t):
                        surf = "wall"
                    elif re.search(r"EXPOSED|STRUCTURE|DECK|DUCT", t):
                        surf = "exposed_structure"
                    elif re.search(r"\bCEILINGS?\b|\bCLG\b", t):
                        surf = "ceiling"
                    if not surf:
                        continue
                    direction = next((d for d in DIRS if re.search(rf"\b{d}\s+WALL", t)), None)
                    cands = [it for it in self.items.values() if it["room_number"] == num and it["surface"] == surf and not it["alternate"]]
                    if direction:
                        cands = [it for it in cands if it["elevation"] == "All" or direction[0] in it["elevation"].split(", ")]
                    src = _src(p, t, para["bbox"])
                    matching = [it for it in cands if it["finish_tag"] in tags]
                    if matching:
                        for it in matching:
                            it["sources"].append(src)
                            if "DUCT" in t and "ductwork" not in it["notes"].lower():
                                it["notes"] = (it["notes"] + "; " if it["notes"] else "") + "Includes ductwork per plan note."
                    elif cands:
                        sched = ", ".join(sorted({it["finish_tag"] for it in cands}))
                        msg = (f"Conflicting finish for room {num} {surf.replace('_', ' ')}: finish schedule says {sched}; "
                               f"{p['sheet_number']} note says {', '.join(tags)} (\"{t[:120]}\").")
                        q = f"Room {num} {self.rooms[num]['name']} {surf.replace('_', ' ')}s: finish schedule shows {sched} but {p['sheet_number']} note shows {', '.join(tags)}. Which governs?"
                        _issue(cands, "conflict", msg, q, f"s:conflict:{num}:{surf}")
                        for it in cands:
                            it["sources"].append(src)
                        self.sink.add(f"conflict:{num}:{surf}", "conflict", "blocker", msg,
                                      [{"page_id": src["page_id"], "bbox": src["bbox"], "snippet": t}] +
                                      [{"page_id": s["page_id"], "bbox": s["bbox"], "snippet": s["snippet"]} for it in cands for s in it["sources"][:1]])

    # ---------- 7. responsibility statements
    def shop_primed(self):
        for p in self.pages:
            for para in paragraphs(p["lines"]):
                t = para["text"]
                if "SHOP PRIMED" not in t:
                    continue
                surfs = set()
                if re.search(r"STEEL|STRUCTUR", t):
                    surfs.add("exposed_structure")
                if re.search(r"\bFRAMES?\b", t):
                    surfs.add("frame")
                if re.search(r"\bDOORS?\b", t):
                    surfs.add("door")
                src = _src(p, t, para["bbox"])
                for it in self.items.values():
                    if it["surface"] in surfs and it["in_scope"]:
                        if "shop primed" not in it["prep"].lower():
                            it["prep"] = (it["prep"] + "; " if it["prep"] else "") + "Shop primed by others - touch up only"
                        it["sources"].append(src)

    def responsibility(self):
        pat = re.compile(r"\bBY\s+(OTHERS|OWNER|GC|GENERAL CONTRACTOR)\b|\bN\.?I\.?C\.?\b|NOT IN CONTRACT")
        for p in self.pages:
            for para in paragraphs(p["lines"]):
                t = para["text"]
                m = pat.search(t)
                if not m or not re.search(r"\bPAINT|FINISH|COAT|PRIME", t):
                    continue
                surfaces = set()
                if re.search(r"STEEL|STRUCTURE|DECK|JOIST", t):
                    surfaces.add("exposed_structure")
                if re.search(r"\bDOORS?\b", t) and "FACTORY" not in t:
                    surfaces.add("door")
                if re.search(r"\bFRAMES?\b", t) and not re.search(r"SHOP PRIMED", t):
                    surfaces.add("frame")
                src = _src(p, t, para["bbox"])
                affected = [it for it in self.items.values() if it["surface"] in surfaces and it["in_scope"]]
                if affected:
                    msg = f"Unclear responsibility: {p['sheet_number']} says \"{t[:140]}\" but these surfaces are scheduled for paint elsewhere."
                    key = f"resp:{p['sheet_number']}:{'-'.join(sorted(surfaces))}"
                    fp = self.sink.add(key, "unresolved", "warning", msg,
                                       [{"page_id": p["id"], "bbox": para["bbox"], "snippet": t}])
                    _issue(affected, "responsibility", msg,
                           f"{p['sheet_number']} states \"{t[:140]}\". Confirm whether field painting of these surfaces is in the painting contract.", fp)
                    for it in affected:
                        it["responsibility"] = "UNCLEAR - confirm with GC"
                        it["sources"].append(src)

    # ---------- 8. alternates
    def alternates(self):
        for p in self.pages:
            for para in paragraphs(p["lines"]):
                t = para["text"]
                m = re.search(r"ALTERNATE\s+(?:NO\.?\s*)?(\d+)", t)
                if not m:
                    continue
                tags = TAG_RE.findall(t)
                if not tags:
                    continue
                alt = f"ALT-{m.group(1)}"
                new_tag = tags[0]
                lieu = re.search(rf"IN LIEU OF\s+({TAG})", t)
                old_tag = lieu.group(1) if lieu else None
                rooms = [n for n in re.findall(r"\b(\d{3}[A-Z]?)\b", t) if n in self.rooms]
                surf = "wall" if re.search(r"\bWALLS?\b", t) else ("ceiling" if "CEILING" in t else None)
                src = _src(p, t, para["bbox"])
                made = False
                for num in rooms:
                    for base in list(self.items.values()):
                        if base["room_number"] != num or base["alternate"] or (surf and base["surface"] != surf):
                            continue
                        if old_tag and base["finish_tag"] != old_tag:
                            continue
                        key = f"{alt.lower()}:{base['extract_key']}"
                        self.new_item(key, room_number=num, room_name=base["room_name"], surface=base["surface"],
                                      elevation=base["elevation"], substrate=base["substrate"], finish_tag=new_tag,
                                      alternate=alt, alt_replaces=[base["extract_key"]] if old_tag else [],
                                      sources=[src], notes=f"{alt}: {new_tag}" + (f" in lieu of {old_tag} (price shown as add over base)" if old_tag else ""))
                        made = True
                if not made:
                    self.new_item(f"{alt.lower()}:general:{new_tag}", finish_tag=new_tag, alternate=alt, surface=surf or "specialty",
                                  sources=[src], notes=t[:200])

    # ---------- 9. apply legend, systems, sheens and checks
    def finalize(self):
        missing_ext_spec = db.q1("SELECT id FROM findings WHERE project_id=? AND fingerprint='a:missing:09 91 13'", (self.pid,))
        for it in self.items.values():
            tag = it["finish_tag"]
            if not it["in_scope"]:
                continue
            if tag:
                it["system_code"] = tag
                defs = self.legend.get(tag)
                if not defs:
                    _issue([it], "undefined_tag", f"Finish tag {tag} is not defined in any paint legend.",
                           f"Finish tag {tag} is used but not defined in the paint legend. Please provide product, color and sheen.")
                else:
                    d = defs[-1]  # latest-received definition
                    it["manufacturer"] = d["manufacturer"].title() if d["manufacturer"] else ""
                    it["color_code"] = d["color_code"]
                    it["color_name"] = d["color_name"].title()
                    it["product"] = d["product"].title()
                    it["sheen"] = d["sheen"]
                    it["sources"].append(d["src"])
                    if d["by_owner"]:
                        it["color_name"] = "COLOR BY OWNER"
                        _issue([it], "color_by_owner", f"{tag} color is 'by owner' - no color selected.",
                               f"Please provide the color selection for {tag} ({self._where(it)}); the paint legend states COLOR BY OWNER.")
                    if len(defs) > 1 and len({(x['color_code'], x['sheen'], x['product']) for x in defs}) > 1:
                        _issue([it], "conflict", f"{tag} is defined differently on several sheets.",
                               f"{tag} has conflicting definitions; please confirm product/color/sheen.")
                # door / frame sheen rules
                if it["surface"] in ("door", "frame"):
                    rules = [r for r in self.sheen_rules if tag in r["tags"] and it["surface"] in r["surfaces"]]
                    if rules:
                        want = rules[-1]["sheen"]
                        for r in rules:
                            it["sources"].append(r["src"])
                        if it["sheen"] and it["sheen"] != want:
                            where = ", ".join(sorted({r["src"]["sheet"] for r in rules}))
                            msg = (f"Sheen conflict for {tag} at {it['surface']}s: paint legend says {it['sheen']}; "
                                   f"{where} say{'s' if len(rules) == 1 else ''} {want}. Using {want} (surface-specific) - confirm.")
                            _issue([it], "conflict", msg, f"{tag} at hollow metal {it['surface']}s: legend shows {it['sheen']} but {where} show {want}. Please confirm sheen.",
                                   f"s:sheen:{tag}:{it['surface']}")
                            self.sink.add(f"sheen:{tag}:{it['surface']}", "conflict", "warning", msg,
                                          [{"page_id": r["src"]["page_id"], "bbox": r["src"]["bbox"], "snippet": r["src"]["snippet"]} for r in rules])
                        it["sheen"] = want
                # coating system from spec
                sysm = self._system_for(it)
                if sysm:
                    if not it["primer"]:
                        it["primer"] = sysm["primer"]
                    if it["finish_coats"] is None:
                        it["finish_coats"] = sysm["coats"]
                    it["sources"].append(sysm["src"])
                elif it["surface"] == "exterior_wall":
                    if missing_ext_spec:
                        _issue([it], "missing_spec", "Exterior painting spec 09 91 13 is listed but not in the package; system taken from elevation notes only.",
                               "Please issue Section 09 91 13 Exterior Painting (listed in the sheet index, not included).", "a:missing:09 91 13")
                else:
                    _issue([it], "no_system", f"No Division 09 coating system found for {tag} on {it['surface']}; primer/coats unknown.",
                           f"Please confirm the coating system (primer and number of finish coats) for {tag} at {self._where(it)}.")
                prep = self._prep_for(it)
                if prep and prep["text"].lower() not in it["prep"].lower():
                    it["prep"] = (prep["text"].capitalize() + ("; " + it["prep"] if it["prep"] else ""))
                    it["sources"].append(prep["src"])
            if it["finish_coats"] is None and tag:
                _issue([it], "missing_coats", "Number of finish coats not stated.", f"Please confirm number of finish coats for {tag} at {self._where(it)}.")
            if it["surface"] == "wall" and not it["substrate"]:
                if self.gyp_wall_note:
                    it["substrate"] = "Gypsum board"
                    it["sources"].append(self.gyp_wall_note)
                else:
                    _issue([it], "missing_substrate", "Wall substrate not stated.", f"Please confirm wall substrate for {self._where(it)}.")
            if it["alternate"] and re.search(r"EPOXY|ELASTOMERIC|INTUMESCENT|DRYFALL", it["product"].upper()):
                pass
            # de-duplicate sources
            seen = set()
            uniq = []
            for s in it["sources"]:
                k = (s["page_id"], s["snippet"])
                if k not in seen:
                    seen.add(k)
                    uniq.append(s)
            it["sources"] = uniq
        # specialty coatings flagged in the scope
        for it in self.items.values():
            if re.search(r"EPOXY|ELASTOMERIC|INTUMESCENT|DRYFALL|URETHANE|ANTI-?GRAFFITI", (it["product"] or "").upper()):
                it["notes"] = (it["notes"] + "; " if it["notes"] else "") + "Specialty coating" if "Specialty coating" not in it["notes"] else it["notes"]

    def _where(self, it):
        if it["room_number"]:
            return f"Room {it['room_number']} {it['room_name']} {it['surface'].replace('_', ' ')}"
        return f"{it['elevation']} {it['surface'].replace('_', ' ')}"

    def _system_for(self, it):
        kw = {"wall": ["GYPSUM", "GYP"], "ceiling": ["GYPSUM", "GYP"], "door": ["METAL", "DOOR"], "frame": ["METAL", "FRAME"],
              "exposed_structure": ["STRUCTURE", "DECK", "STEEL"], "exterior_wall": ["MASONRY", "CMU", "CONCRETE"],
              "trim": ["TRIM", "WOOD"], "specialty": []}.get(it["surface"], [])
        if it["substrate"].upper().startswith("WOOD"):
            kw = ["WOOD"]
        cands = [s for s in self.systems if it["finish_tag"] in s["tags"]]
        for s in cands:
            if any(k in s["substrate"].upper() for k in kw):
                return s
        if len(cands) == 1:
            return cands[0]
        return None

    def _prep_for(self, it):
        kw = {"wall": ["GYPSUM"], "ceiling": ["GYPSUM"], "door": ["FERROUS", "METAL"], "frame": ["FERROUS", "METAL"],
              "exposed_structure": ["FERROUS", "METAL", "STEEL"], "exterior_wall": ["MASONRY", "CMU"]}.get(it["surface"], [])
        for pr in self.preps:
            if any(k in pr["substrate"].upper() for k in kw):
                return pr
        return None

    # ---------- 10. rooms on plans
    def plan_rooms(self):
        plans = self.by_group("floor_plans")
        found = set()
        for p in plans:
            lines = p["lines"]
            for i, ln in enumerate(lines):
                t = norm(ln["text"])
                if not re.match(r"^\d{3}[A-Z]?$", t):
                    continue
                above = [l2 for l2 in lines if 0 < ln["bbox"][1] - l2["bbox"][3] < 14 and abs(l2["bbox"][0] - ln["bbox"][0]) < 40
                         and re.match(r"^[A-Z][A-Z /&]{2,}$", norm(l2["text"]))]
                if not above:
                    continue
                found.add(t)
                if t in self.rooms and "plan" not in self.rooms[t]:
                    self.rooms[t]["plan"] = {"page_id": p["id"], "bbox": ln["bbox"], "name": norm(above[0]["text"])}
                elif t not in self.rooms:
                    self.sink.add(f"room-noschedule:{t}", "unresolved", "warning",
                                  f"Room {t} ({norm(above[0]['text'])}) appears on {p['sheet_number']} but has no finish schedule entry.",
                                  [{"page_id": p["id"], "bbox": ln["bbox"], "snippet": t}])
        sched_doors = {it["elevation"].replace("Door ", "") for it in self.items.values() if it["surface"] in ("door", "frame")}
        if sched_doors:
            for p in plans:
                for ln in p["lines"]:
                    t = norm(ln["text"])
                    if re.match(r"^\d{3}[A-Z]$", t) and t not in sched_doors and t not in self.rooms:
                        self.sink.add(f"door-nosched:{t}", "unresolved", "warning",
                                      f"Door {t} is shown on {p['sheet_number']} (rev {p['revision']}) but is not in the door & frame schedule - door/frame finish unknown.",
                                      [{"page_id": p["id"], "bbox": ln["bbox"], "snippet": t}])
        if plans:
            for num, r in self.rooms.items():
                if num not in found:
                    self.sink.add(f"room-noplan:{num}", "unresolved", "info",
                                  f"Room {num} is in the finish schedule but its tag was not found on any current floor plan.",
                                  [{"page_id": r["src"]["page_id"], "bbox": r["src"]["bbox"]}])

    # ---------- persist
    def persist(self, pricebook_match=None):
        existing_rooms = {r["number"]: r for r in db.q("SELECT * FROM rooms WHERE project_id=?", (self.pid,))}
        for num, r in self.rooms.items():
            vals = {"name": r["name"], "schedule_area_sf": None}
            plan = r.get("plan")
            if plan:
                vals["on_plan_page_id"] = plan["page_id"]
                vals["plan_tag_bbox"] = plan["bbox"]
            if num in existing_rooms:
                ex = existing_rooms[num]
                if ex["height_basis"] in ("", "explicit"):  # never overwrite an estimator-entered height
                    vals.update({"ceiling_height_ft": r["ceiling_height_ft"], "height_source": r["height_source"],
                                 "height_basis": r["height_basis"], "height_ref": r["height_ref"]})
                db.update("rooms", ex["id"], vals)
            else:
                db.insert("rooms", {"project_id": self.pid, "number": num, **vals,
                                    "ceiling_height_ft": r["ceiling_height_ft"], "height_source": r["height_source"],
                                    "height_basis": r["height_basis"], "height_ref": r["height_ref"]})
        # items
        existing = {x["extract_key"]: x for x in db.q("SELECT * FROM scope_items WHERE project_id=? AND origin='rules'", (self.pid,))}
        for key, it in self.items.items():
            if pricebook_match:
                pricebook_match(it)
            if key in existing:
                ex = existing[key]
                locked = set(ex["locked_fields"] or [])
                vals = {k: v for k, v in it.items() if k not in locked}
                # keep the estimator's issue resolutions and review status across re-extraction
                done = {(i["type"], i["message"]): i for i in (ex["issues"] or []) if i.get("resolved")}
                done_types = {i["type"]: i for i in done.values()}
                for iss in vals.get("issues") or []:
                    prev = done.get((iss["type"], iss["message"])) or done_types.get(iss["type"])
                    if prev:
                        iss["resolved"], iss["resolution"] = True, prev.get("resolution", "")
                if ex["review_status"] == "confirmed":
                    vals.pop("review_status", None)
                db.update("scope_items", ex["id"], vals)
            else:
                db.insert("scope_items", {"project_id": self.pid, "origin": "rules", **it})
        for key, ex in existing.items():
            if key in self.items:
                continue
            used = db.q1("SELECT 1 FROM measurements WHERE scope_item_id=?", (ex["id"],)) or db.q1(
                "SELECT 1 FROM scope_edits WHERE scope_item_id=?", (ex["id"],))
            if used:
                issues = ex["issues"] or []
                if not any(i["type"] == "stale" for i in issues):
                    issues.append({"type": "stale", "message": "No longer found in the current documents (sheet revised or removed).",
                                   "question": ""})
                db.update("scope_items", ex["id"], {"issues": issues})
            else:
                db.execute("DELETE FROM scope_items WHERE id=?", (ex["id"],))

    def run(self, pricebook_match=None) -> dict:
        self.parse_legends()
        self.parse_specs()
        self.sheen_rules_scan()
        self.parse_finish_schedules()
        self.parse_door_schedules()
        self.parse_exterior()
        self.cross_check_notes()
        self.alternates()
        self.shop_primed()
        self.responsibility()
        self.finalize()
        self.plan_rooms()
        self.persist(pricebook_match)
        self.sink.sync()
        regenerate_questions(self.pid)
        return {"items": len(self.items), "rooms": len(self.rooms), "legend_tags": len(self.legend),
                "systems": len(self.systems)}


def regenerate_questions(project_id: int) -> None:
    """Rebuild the auto-generated GC question list from open item issues and open findings.
    Manual questions and answered questions are kept."""
    keep = {q["fingerprint"]: q for q in db.q("SELECT * FROM questions WHERE project_id=? AND auto=1", (project_id,))}
    wanted: dict[str, dict] = {}
    linked: set[str] = set()
    for it in db.q("SELECT * FROM scope_items WHERE project_id=? AND in_scope=1", (project_id,)):
        for iss in it["issues"] or []:
            if iss.get("finding"):
                linked.add(iss["finding"])
            if iss.get("question") and not iss.get("resolved"):
                fp = f"q:{iss['question']}"
                ref = "; ".join(f"{s['sheet']} p.{s['pdf_page']}" for s in (it["sources"] or [])[:2])
                wanted.setdefault(fp, {"question": iss["question"], "reference": ref, "scope_item_id": it["id"], "finding_id": None})
    for f in db.q("SELECT * FROM findings WHERE project_id=? AND status='open' AND kind IN ('conflict','missing_document','unresolved')", (project_id,)):
        if f["kind"] == "missing_document":
            qtext = f"{f['message']} Please issue it or confirm it is not required."
        else:
            qtext = f"{f['message']} Please clarify."
        if f["fingerprint"] in linked:
            continue
        fp = f"qf:{f['fingerprint']}"
        wanted[fp] = {"question": qtext, "reference": "", "scope_item_id": None, "finding_id": f["id"]}
    # de-duplicate near-identical questions (same text)
    for fp, qq in keep.items():
        if fp not in wanted and qq["status"] == "open":
            db.execute("DELETE FROM questions WHERE id=?", (qq["id"],))
    for fp, w in wanted.items():
        if fp in keep:
            db.update("questions", keep[fp]["id"], {"question": w["question"], "reference": w["reference"]})
        else:
            db.insert("questions", {"project_id": project_id, "auto": 1, "fingerprint": fp, "status": "open", **w})


def extract(project_id: int, pricebook_match=None) -> dict:
    return Extractor(project_id).run(pricebook_match)


__all__ = ["extract", "regenerate_questions", "fmt_ft_in"]
