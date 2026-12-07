"""Takeoff service: calibrations, measurements, suggestions, approval rules (no double counting)."""
from __future__ import annotations

import re

from . import db, geometry, ingest
from .textutil import norm
from .units import parse_ft_in

QTY_FIELDS = {"points", "segment_heights", "height_ft", "deductions", "faces_per_unit", "sf_per_unit", "tool", "measure_kind",
              "quantity", "basis", "calibration_id", "scope_item_id"}
MEAS_FIELDS = {"page_id", "calibration_id", "scope_item_id", "tool", "points", "measure_kind", "label", "height_ft",
               "height_source", "height_basis", "deductions", "faces_per_unit", "sf_per_unit", "quantity", "unit",
               "basis", "basis_note", "notes", "duplicate_ok_reason", "source_ref", "segment_heights", "color"}
KIND_FOR_SURFACE = {"wall": "wall_area", "exterior_wall": "area", "ceiling": "ceiling_area", "exposed_structure": "ceiling_area",
                    "door": "count", "frame": "count", "trim": "length", "specialty": "area"}


class TakeoffError(ValueError):
    pass


def page_row(page_id: int) -> dict:
    p = db.q1("SELECT p.*, d.work_pdf_path, d.filename FROM pages p JOIN documents d ON d.id=p.document_id WHERE p.id=?", (page_id,))
    if not p:
        raise TakeoffError("Page not found")
    return p


def add_calibration(page_id: int, data: dict) -> dict:
    p = page_row(page_id)
    typed = (data.get("typed_scale") or "").strip()
    if not typed and (not data.get("p1") or not data.get("p2") or data.get("known_length_ft") in (None, "")):
        raise TakeoffError("Pick both ends of a known dimension and enter its length, or type the drawing scale.")
    cal = geometry.calibrate(
        data.get("p1"), data.get("p2"), float(data["known_length_ft"]) if not typed else None, p,
        data.get("check_p1"), data.get("check_p2"),
        float(data["check_known_ft"]) if data.get("check_known_ft") not in (None, "") else None,
        data.get("region"), typed_scale=typed,
    )
    cid = db.insert("calibrations", {
        "page_id": page_id, "name": data.get("name") or ("Viewport" if data.get("region") else "Sheet"),
        "known_source": data.get("known_source", "") or (f"Typed scale {cal['typed_scale']}" if typed else ""), "override_reason": data.get("override_reason", ""),
        "created_at": db.now_iso(), **cal,
    })
    recompute_page(page_id)
    return db.get("calibrations", cid)


def delete_calibration(cid: int) -> None:
    c = db.get("calibrations", cid)
    if not c:
        return
    db.execute("UPDATE measurements SET calibration_id=NULL WHERE calibration_id=?", (cid,))
    db.execute("DELETE FROM calibrations WHERE id=?", (cid,))
    recompute_page(c["page_id"])


def recompute_page(page_id: int) -> None:
    for m in db.q("SELECT id FROM measurements WHERE page_id=?", (page_id,)):
        recompute(m["id"])


def _cal_for(m: dict) -> dict | None:
    if not m.get("page_id"):
        return None
    cals = db.q("SELECT * FROM calibrations WHERE page_id=? ORDER BY id", (m["page_id"],))
    if m.get("calibration_id"):
        c = next((c for c in cals if c["id"] == m["calibration_id"]), None)
        if c:
            return c
    pts = m.get("points") or []
    if not pts:
        return None
    return geometry.calibration_for_point(cals, pts[0])


def recompute(mid: int) -> dict:
    m = db.get("measurements", mid)
    cal = _cal_for(m) if m["tool"] != "manual" else None
    res = geometry.compute(m, cal)
    problems = res.pop("problems")
    vals = {k: v for k, v in res.items()}
    if m["tool"] == "manual":
        vals.pop("quantity", None)
    vals["problems"] = problems
    if cal:
        vals["calibration_id"] = cal["id"]
    # approved quantities that become invalid drop back to draft
    if m["status"] == "approved" and (problems or vals.get("quantity", m["quantity"]) is None):
        vals["status"] = "draft"
        vals["approved_at"] = None
    db.update("measurements", mid, vals)
    return db.get("measurements", mid)


def _defaults_from_scope(data: dict) -> dict:
    si = db.get("scope_items", data["scope_item_id"]) if data.get("scope_item_id") else None
    if not si:
        return data
    data.setdefault("measure_kind", KIND_FOR_SURFACE.get(si["surface"], "area"))
    if data["measure_kind"] == "wall_area" and data.get("height_ft") is None and si["room_number"]:
        room = db.q1("SELECT * FROM rooms WHERE project_id=? AND number=?", (si["project_id"], si["room_number"]))
        if room and room["ceiling_height_ft"] is not None:
            data["height_ft"] = room["ceiling_height_ft"]
            data["height_source"] = room["height_source"]
            data["height_basis"] = room["height_basis"] or "explicit"
    if si["surface"] in geometry.DEFAULT_SF_PER_UNIT and data.get("sf_per_unit") is None:
        sf = geometry.DEFAULT_SF_PER_UNIT[si["surface"]]
        if si["surface"] == "door" and si.get("size_note"):
            dims = re.findall(r"(\d+'\s*-?\s*\d*\"?)", si["size_note"])
            vals = [parse_ft_in(x) for x in dims]
            vals = [v for v in vals if v]
            if len(vals) >= 2:
                sf = round(vals[0] * vals[1], 2)
        data["sf_per_unit"] = sf
    if si["surface"] in geometry.DEFAULT_FACES and data.get("faces_per_unit") is None:
        data["faces_per_unit"] = geometry.DEFAULT_FACES[si["surface"]]
    if not data.get("label"):
        data["label"] = _label(si)
    return data


def _label(si: dict) -> str:
    where = f"{si['room_number']} {si['room_name']}".strip() or si["elevation"]
    el = f" ({si['elevation']})" if si["elevation"] and si["room_number"] else ""
    return f"{where} {si['surface'].replace('_', ' ')}{el} {si['finish_tag']}{' ' + si['alternate'] if si['alternate'] else ''}".strip()


def _height_defaults(data: dict) -> dict:
    """A height the estimator types is final: no source needed (it is recorded as entered by the estimator)."""
    if data.get("height_ft") not in (None, ""):
        if not data.get("height_basis"):
            data["height_basis"] = "explicit"
        if not (data.get("height_source") or "").strip():
            data["height_source"] = "Entered by estimator"
    return data


def create_measurement(project_id: int, data: dict) -> dict:
    data = {k: v for k, v in data.items() if k in MEAS_FIELDS}
    data = _height_defaults(_defaults_from_scope(data))
    data.setdefault("measure_kind", "area")
    if data.get("page_id"):
        p = page_row(data["page_id"])
        if p["superseded_by"] or p["duplicate_of"]:
            raise TakeoffError(f"Sheet {p['sheet_number']} on this page is superseded or a duplicate. Measure on the current sheet.")
    mid = db.insert("measurements", {"project_id": project_id, "status": "draft", **data})
    return recompute(mid)


def update_measurement(mid: int, data: dict) -> dict:
    m = db.get("measurements", mid)
    if not m:
        raise TakeoffError("Measurement not found")
    data = {k: v for k, v in data.items() if k in MEAS_FIELDS}
    if data.get("scope_item_id") and data["scope_item_id"] != m["scope_item_id"]:
        data = _defaults_from_scope({**data})
    if "height_ft" in data and data.get("height_ft") not in (None, "") and data["height_ft"] != m["height_ft"] \
            and not (data.get("height_source") or "").strip():
        data["height_source"] = ""
    data = _height_defaults(data) if "height_ft" in data else data
    if m["status"] == "approved" and any(k in QTY_FIELDS and data[k] != m[k] for k in data):
        data["status"] = "draft"
        data["approved_at"] = None
    if m["status"] == "suggested" and data:
        data.setdefault("status", "draft")
    db.update("measurements", mid, data)
    return recompute(mid)


def approve(mid: int, duplicate_ok_reason: str | None = None) -> dict:
    m = recompute(mid)
    errors = list(m["problems"] or [])
    if m["quantity"] is None and not errors:
        errors.append("Quantity is unresolved.")
    if not m["scope_item_id"]:
        errors.append("Link the measurement to a paint scope item first.")
    else:
        si = db.get("scope_items", m["scope_item_id"])
        if si and not si["in_scope"]:
            errors.append("The linked scope item is marked not in scope.")
    if m["page_id"]:
        p = page_row(m["page_id"])
        if p["superseded_by"]:
            sup = db.get("pages", p["superseded_by"])
            errors.append(f"Sheet {p['sheet_number']} on this page was superseded by Rev {sup['revision']}. Re-measure on the current sheet.")
        if p["duplicate_of"]:
            errors.append("This page is a duplicate copy of another sheet; measure on the original.")
    if m["basis"] in ("explicit", "allowance") and not (m["basis_note"] or "").strip():
        errors.append("Explicit and allowance quantities need a source or reason.")
    if errors:
        raise TakeoffError(" ".join(errors))
    dups = duplicate_check(m)
    reason = (duplicate_ok_reason or m["duplicate_ok_reason"] or "").strip()
    if dups and not reason:
        raise TakeoffError("Possible double count: " + " ".join(d["message"] for d in dups) +
                           " If this is intentional (e.g. separate wall segments), approve with a reason.")
    db.update("measurements", mid, {"status": "approved", "approved_at": db.now_iso(), "duplicate_ok_reason": reason})
    return db.get("measurements", mid)


def unapprove(mid: int) -> dict:
    db.update("measurements", mid, {"status": "draft", "approved_at": None})
    return db.get("measurements", mid)


def duplicate_check(m: dict) -> list[dict]:
    if not m["scope_item_id"]:
        return []
    others = db.q("SELECT * FROM measurements WHERE scope_item_id=? AND id<>? AND status='approved'", (m["scope_item_id"], m["id"]))
    out = []
    for o in others:
        if o["page_id"] != m["page_id"]:
            pg = db.get("pages", o["page_id"]) if o["page_id"] else None
            out.append({"id": o["id"], "message": f"Scope item already has approved quantity #{o['id']} from "
                                                     f"{'sheet ' + pg['sheet_number'] if pg else 'a manual entry'} (different view)."})
        elif o["calibration_id"] != m["calibration_id"]:
            out.append({"id": o["id"], "message": f"Scope item already has approved quantity #{o['id']} measured in another viewport of this sheet."})
        elif m["tool"] == "polygon" and o["tool"] == "polygon" and geometry.polygons_overlap_ratio(m["points"], o["points"]) > 0.3:
            out.append({"id": o["id"], "message": f"Overlaps approved polygon #{o['id']} on the same sheet."})
        elif m["tool"] in ("line", "polyline") and o["tool"] in ("line", "polyline") and _lines_overlap(m["points"], o["points"]):
            out.append({"id": o["id"], "message": f"Traces the same wall run as approved #{o['id']}."})
    return out


def _lines_overlap(a, b, tol=3.0) -> bool:
    if len(a) < 2 or len(b) < 2:
        return False
    close = 0
    for p in a:
        if any(geometry.dist(p, q) < tol for q in b):
            close += 1
    return close >= 2


# ------------------------------------------------------------- suggestions

def _room_tags_on_page(page: dict, rooms: dict) -> list[dict]:
    lines = page["lines"] or []
    tags = []
    for ln in lines:
        t = norm(ln["text"])
        if t in rooms:
            above = [l2 for l2 in lines if 0 < ln["bbox"][1] - l2["bbox"][3] < 14 and abs(l2["bbox"][0] - ln["bbox"][0]) < 40
                     and re.match(r"^[A-Z][A-Z /&]{2,}$", norm(l2["text"]))]
            if above:
                b = ln["bbox"]
                tags.append({"number": t, "point": [(b[0] + b[2]) / 2, (b[1] + b[3]) / 2], "bbox": b})
    return tags


def suggest_from_vectors(page_id: int) -> dict:
    """Suggest wall runs and room boundaries from vector linework for rooms tagged on this sheet.
    Suggestions are never approved automatically."""
    p = page_row(page_id)
    if p["is_raster"]:
        raise TakeoffError("This sheet is a scan (no vector linework). Trace quantities manually.")
    if p["superseded_by"] or p["duplicate_of"]:
        raise TakeoffError("This sheet is superseded or a duplicate; use the current sheet.")
    pid = p["project_id"]
    cals = db.q("SELECT * FROM calibrations WHERE page_id=? ORDER BY id", (page_id,))
    if not cals:
        raise TakeoffError("Calibrate the sheet (or viewport) before asking for suggestions.")
    rooms = {r["number"]: r for r in db.q("SELECT * FROM rooms WHERE project_id=?", (pid,))}
    tags = _room_tags_on_page(p, rooms)
    # one tag per room: prefer the most detailed calibrated view (largest scale = smallest ft/pt)
    chosen: dict[str, dict] = {}
    skipped_dupe_views = []
    for t in tags:
        cal = geometry.calibration_for_point(cals, t["point"])
        if not cal:
            continue
        t["cal"] = cal
        if t["number"] in chosen:
            if cal["ft_per_pt"] < chosen[t["number"]]["cal"]["ft_per_pt"]:
                skipped_dupe_views.append(chosen[t["number"]]["number"])
                chosen[t["number"]] = t
            else:
                skipped_dupe_views.append(t["number"])
        else:
            chosen[t["number"]] = t
    db.execute("DELETE FROM measurements WHERE page_id=? AND status='suggested'", (page_id,))
    segs = ingest.vector_segments(p["work_pdf_path"], p["page_index"])
    results = {"created": [], "unreliable": [], "notes": []}
    if skipped_dupe_views:
        results["notes"].append("Rooms shown in more than one view on this sheet were suggested only once (most detailed calibrated view): "
                                + ", ".join(sorted(set(skipped_dupe_views))))
    by_cal: dict[int, list] = {}
    for t in chosen.values():
        by_cal.setdefault(t["cal"]["id"], []).append(t)
    already = {m["scope_item_id"] for m in db.q("SELECT scope_item_id FROM measurements WHERE project_id=? AND status='approved'", (pid,))}
    for cid, ts in by_cal.items():
        cal = next(c for c in cals if c["id"] == cid)
        if geometry.blocking_warnings(cal):
            results["notes"].append(f"Calibration '{cal['name']}' has unresolved warnings; no suggestions made for that view.")
            continue
        found = geometry.suggest_room_polygons(segs, [{"number": t["number"], "point": t["point"]} for t in ts],
                                               cal.get("region"), cal["ft_per_pt"])
        for f in found:
            num = f["number"]
            if not f["reliable"]:
                results["unreliable"].append({"room": num, "reason": f["reason"]})
                continue
            items = db.q("SELECT * FROM scope_items WHERE project_id=? AND room_number=? AND in_scope=1 AND alternate=''", (pid, num))
            for si in items:
                if si["id"] in already:
                    continue
                if si["surface"] == "wall":
                    dirs = {d.strip() for d in (si["elevation"] or "All").split(",")}
                    dirs = {"ALL"} if dirs & {"All", "ALL"} else dirs
                    chains = geometry.wall_chains(f["ring"], dirs)
                    for ch in chains:
                        closed = len(ch) > 2 and ch[0] == ch[-1]
                        data = {"page_id": page_id, "calibration_id": cid, "scope_item_id": si["id"],
                                "tool": "polygon" if closed else "polyline",
                                "points": ch[:-1] if closed else ch, "measure_kind": "wall_area",
                                "notes": "Suggested from vector room boundary (inside face of walls)."
                                         + ("" if closed else " Wall sides assume plan north is up on the sheet - verify.")}
                        if closed:
                            data["deductions"] = _door_deductions(pid, num)
                        m = create_measurement(pid, data)
                        db.update("measurements", m["id"], {"status": "suggested", "origin": "suggested"})
                        results["created"].append(m["id"])
                elif si["surface"] in ("ceiling", "exposed_structure"):
                    m = create_measurement(pid, {"page_id": page_id, "calibration_id": cid, "scope_item_id": si["id"],
                                                 "tool": "polygon", "points": f["ring"], "measure_kind": "ceiling_area",
                                                 "notes": "Suggested from vector room boundary."})
                    db.update("measurements", m["id"], {"status": "suggested", "origin": "suggested"})
                    results["created"].append(m["id"])
    missing = [n for n in rooms if n not in chosen]
    if missing:
        results["notes"].append("No calibrated room tag on this sheet for: " + ", ".join(sorted(missing)))
    return results


def _door_deductions(project_id: int, room: str) -> list[dict]:
    """Opening deductions taken from the door schedule sizes for doors serving this room (explicit source)."""
    out = []
    seen = set()
    for si in db.q("SELECT * FROM scope_items WHERE project_id=? AND room_number=? AND surface IN ('door','frame')", (project_id, room)):
        door = si["elevation"].replace("Door ", "")
        if door in seen or not si["size_note"]:
            continue
        dims = [parse_ft_in(x) for x in re.findall(r"(\d+'\s*-?\s*\d*\"?)", si["size_note"])]
        dims = [d for d in dims if d]
        if len(dims) >= 2:
            seen.add(door)
            src = (si["sources"] or [{}])[0]
            out.append({"label": f"Door {door} opening ({si['size_note']}, {src.get('sheet', 'door schedule')})",
                        "width_ft": dims[0], "height_ft": dims[1], "qty": 1})
    return out


def suggest_from_schedules(project_id: int) -> dict:
    """Door faces and frames counted from the door schedule (explicit quantities, one per scheduled door)."""
    created = []
    for si in db.q("SELECT * FROM scope_items WHERE project_id=? AND surface IN ('door','frame') AND in_scope=1", (project_id,)):
        if db.q1("SELECT 1 FROM measurements WHERE scope_item_id=?", (si["id"],)):
            continue
        src = (si["sources"] or [{}])[0]
        m = create_measurement(project_id, {
            "scope_item_id": si["id"], "tool": "manual", "measure_kind": "count", "quantity": 1, "unit": "EA",
            "basis": "explicit", "basis_note": f"{si['elevation']} listed in door schedule {src.get('sheet', '')} p.{src.get('pdf_page', '')}",
            "source_ref": src,
        })
        if si["surface"] == "door":
            # 1 door x faces_per_unit faces
            db.update("measurements", m["id"], {"quantity": float(m.get("faces_per_unit") or 2), "count": 1,
                                                "notes": "Quantity = 1 door x faces per door (edit faces if only one side is painted)."})
        db.update("measurements", m["id"], {"status": "suggested", "origin": "suggested"})
        created.append(m["id"])
    return {"created": created}


# ------------------------------------------------------------------ whole-room and door/frame takeoff in one step
PART_SURFACE = {"walls": "wall", "ceiling": "ceiling", "base": "trim", "doors": "door", "frames": "frame"}
NEW_SCOPE_KEYS = ("finish_tag", "color_code", "color_name", "sheen", "product", "manufacturer", "finish_coats", "primer", "notes")


def _scope_for(pid: int, part: dict, surface: str, room: dict) -> tuple[int, bool]:
    """Existing scope item id, or create one from part['new'] (manual, confirmed). Returns (id, created)."""
    sid = part.get("scope_item_id")
    if sid:
        si = db.get("scope_items", int(sid))
        if not si or si["project_id"] != pid:
            raise TakeoffError("Scope item not found in this project")
        return si["id"], False
    new = part.get("new") or {}
    vals = {k: new[k] for k in NEW_SCOPE_KEYS if new.get(k) not in (None, "")}
    vals.setdefault("finish_coats", 2)
    label = "Added from the Takeoff tab (whole-room / door tool)"
    sid = db.insert("scope_items", {"project_id": pid, "origin": "manual", "review_status": "confirmed", "sources": [],
                                    "issues": [], "surface": surface, "room_number": room.get("number") or "",
                                    "room_name": room.get("name") or "", "in_scope": 1, **vals})
    db.insert("scope_edits", {"scope_item_id": sid, "field": "*", "old_value": "", "new_value": "created",
                              "reason": label, "edited_at": db.now_iso()})
    return sid, True


def room_takeoff(pid: int, body: dict) -> dict:
    page_id = body.get("page_id")
    if not page_id:
        raise TakeoffError("Pick a sheet first")
    outline = [list(map(float, p)) for p in (body.get("outline") or [])]
    doors = [list(map(float, p)) for p in (body.get("doors") or [])]
    room = {"number": (body.get("room_number") or "").strip(), "name": (body.get("room_name") or "").strip()}
    parts = {k: v for k, v in (body.get("parts") or {}).items() if k in PART_SURFACE and v and v.get("on", True)}
    if not parts:
        raise TakeoffError("Tick at least one item to measure (walls, ceiling, base, doors or frames).")
    if any(k in parts for k in ("walls", "ceiling", "base")) and len(outline) < 3:
        raise TakeoffError("Walls, ceiling and base need the room outline (at least 3 corners).")
    if any(k in parts for k in ("doors", "frames")) and not doors:
        raise TakeoffError("Click at least one door to count doors or frames.")
    dw = float(body.get("door_width_ft") or 3)
    dh = float(body.get("door_height_ft") or 7)
    created, scope_created = [], []
    for part, surface in PART_SURFACE.items():
        if part not in parts:
            continue
        sid, new = _scope_for(pid, parts[part], surface, room)
        if new:
            scope_created.append(sid)
        m = {"page_id": page_id, "scope_item_id": sid}
        if part == "walls":
            m.update(tool="polygon", points=outline, measure_kind="wall_area")
            if body.get("height_ft") not in (None, ""):
                m.update(height_ft=float(body["height_ft"]), height_basis=body.get("height_basis") or "explicit",
                         height_source=(body.get("height_source") or "").strip())
            if doors and body.get("deduct_doors", True):
                m["deductions"] = [{"label": f"Doors ({len(doors)})", "width_ft": dw, "height_ft": dh, "qty": len(doors)}]
        elif part == "ceiling":
            m.update(tool="polygon", points=outline, measure_kind="ceiling_area")
        elif part == "base":
            m.update(tool="polygon", points=outline, measure_kind="length", sf_per_unit=parts[part].get("sf_per_lf") or 0.5)
            if doors and body.get("deduct_doors", True):
                m["notes"] = f"Perimeter includes {len(doors)} door opening(s) of {dw:g} ft; adjust if base stops at doors."
        else:
            m.update(tool="count", points=doors, measure_kind="count")
            if part == "doors":
                m["sf_per_unit"] = round(dw * dh, 2)
        created.append(create_measurement(pid, m)["id"])
    return {"created": created, "scope_created": scope_created,
            "measurements": [db.get("measurements", i) for i in created]}
