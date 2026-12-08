"""Xtreme Paints Estimator - FastAPI backend."""
from __future__ import annotations

import os
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import ai, analysis, autoquote, db, estimate, exports, geometry, ingest, ocr, pricebook, proposal, sample_package, scope_extract, takeoff
from .classify import GROUP_LABELS

from contextlib import asynccontextmanager


@asynccontextmanager
async def lifespan(_app):
    db.init_db()
    pricebook.load_sample_if_empty()
    yield


app = FastAPI(title="Xtreme Paints Estimator", version="1.0", lifespan=lifespan)

# Optional shared-password gate for putting the app online: XP_BASIC_AUTH="user:password"
_BASIC = os.environ.get("XP_BASIC_AUTH", "")
if _BASIC:
    import base64
    import secrets

    @app.middleware("http")
    async def _basic_auth(request: Request, call_next):
        hdr = request.headers.get("authorization", "")
        ok = False
        if hdr.lower().startswith("basic "):
            try:
                ok = secrets.compare_digest(base64.b64decode(hdr[6:]).decode(), _BASIC)
            except Exception:
                ok = False
        if not ok:
            return Response("Login required", status_code=401, headers={"WWW-Authenticate": 'Basic realm="Xtreme Paints Estimator"'})
        return await call_next(request)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["*"], allow_headers=["*"])

SCOPE_FIELDS = ["building", "level", "room_number", "room_name", "elevation", "surface", "substrate", "prep", "primer",
                "finish_coats", "product", "system_code", "manufacturer", "color_name", "color_code", "sheen", "notes",
                "finish_tag", "alternate", "in_scope", "responsibility", "primer_product_code", "finish_product_code",
                "review_status", "size_note"]


@app.exception_handler(takeoff.TakeoffError)
async def _takeoff_err(_req: Request, exc: takeoff.TakeoffError):
    return JSONResponse(status_code=400, content={"detail": str(exc)})


@app.exception_handler(ValueError)
async def _value_err(_req: Request, exc: ValueError):
    return JSONResponse(status_code=400, content={"detail": str(exc)})


def _404(row, what="Not found"):
    if not row:
        raise HTTPException(404, what)
    return row


# ------------------------------------------------------------------ system
@app.get("/api/health")
def health():
    return {"ok": True, "ocr_available": ocr.available(), "ai_enabled": ai.enabled(), "ai_model": ai.MODEL,
            "groups": GROUP_LABELS}


# ------------------------------------------------------------------ projects
@app.get("/api/projects")
def list_projects():
    return db.q("""SELECT pr.*, (SELECT COUNT(*) FROM documents d WHERE d.project_id=pr.id) AS documents,
                   (SELECT COUNT(*) FROM revisions r WHERE r.project_id=pr.id) AS revisions
                   FROM projects pr ORDER BY pr.id DESC""")


@app.post("/api/projects")
def create_project(body: dict):
    if not (body.get("name") or "").strip():
        raise HTTPException(400, "Project name is required")
    pid = db.insert("projects", {"name": body["name"].strip(), "client": body.get("client", ""), "gc": body.get("gc", ""),
                                 "address": body.get("address", ""), "bid_date": body.get("bid_date", ""),
                                 "created_at": db.now_iso()})
    return db.get("projects", pid)


@app.get("/api/projects/{pid}")
def get_project(pid: int):
    return _404(db.get("projects", pid))


@app.patch("/api/projects/{pid}")
def patch_project(pid: int, body: dict):
    _404(db.get("projects", pid))
    db.update("projects", pid, {k: v for k, v in body.items() if k in ("name", "client", "gc", "address", "bid_date")})
    return db.get("projects", pid)


@app.delete("/api/projects/{pid}")
def delete_project(pid: int):
    db.execute("DELETE FROM projects WHERE id=?", (pid,))
    return {"ok": True}


def process_project(pid: int) -> dict:
    a = analysis.analyze_documents(pid)
    items = pricebook.current_items()
    s = scope_extract.extract(pid, pricebook_match=lambda it: pricebook.auto_match(it, items))
    return {"analysis": a, "scope": s}


@app.post("/api/projects/demo")
def create_demo():
    files = sample_package.build()
    pid = db.insert("projects", {"name": "DEMO - Riverside Medical Office TI", "client": "Riverside Health Partners (fictional)",
                                 "gc": "Summit Ridge Builders (fictional)", "address": "100 Example Way, Anytown",
                                 "bid_date": "2026-10-22", "created_at": db.now_iso(), "is_demo": 1})
    for f in files:
        ingest.ingest_file(pid, f.name, f.read_bytes())
    process_project(pid)
    # sample unit prices so the demo shows a price (your own rates are set in Estimate > Takeoff & unit prices)
    estimate.save_settings(pid, {"unit_rates": {"wall": 1.10, "ceiling": 1.25, "door": 85, "frame": 45, "trim": 1.50,
                                                "exterior_wall": 1.60, "exposed_structure": 1.75, "specialty": 2.50}})
    return db.get("projects", pid)


# ------------------------------------------------------------------ documents
@app.post("/api/projects/{pid}/documents")
async def upload(pid: int, files: list[UploadFile] = File(...)):
    _404(db.get("projects", pid))
    out, errors = [], []
    for f in files:
        try:
            out.append(ingest.ingest_file(pid, f.filename, await f.read()))
        except ValueError as e:
            errors.append(str(e))
    result = process_project(pid)
    return {"ingested": out, "errors": errors, **result}


@app.post("/api/projects/{pid}/reprocess")
def reprocess(pid: int):
    return process_project(pid)


@app.get("/api/projects/{pid}/documents")
def documents(pid: int):
    return db.q("SELECT id, filename, kind, page_count, upload_seq, uploaded_at, sha256 FROM documents WHERE project_id=? ORDER BY upload_seq", (pid,))


@app.get("/api/documents/{did}/original")
def original(did: int):
    d = _404(db.get("documents", did))
    return FileResponse(d["stored_path"], filename=d["filename"])


@app.delete("/api/documents/{did}")
def delete_document(did: int):
    d = _404(db.get("documents", did))
    db.execute("DELETE FROM documents WHERE id=?", (did,))
    process_project(d["project_id"])
    return {"ok": True}


PAGE_LIST_COLS = """p.id, p.document_id, p.page_index, p.pdf_page_number, p.sheet_number, p.title, p.discipline, p.revision,
    p.rev_date, p.doc_types, p.primary_group, p.text_source, p.ocr_confidence, p.width, p.height, p.not_to_scale,
    p.is_raster, p.is_painting, p.superseded_by, p.duplicate_of, p.stated_scales, p.nts_regions, p.manual_fields, d.filename"""


@app.get("/api/projects/{pid}/pages")
def pages(pid: int, group: str = "", painting: bool = False):
    rows = db.q(f"SELECT {PAGE_LIST_COLS} FROM pages p JOIN documents d ON d.id=p.document_id WHERE p.project_id=? ORDER BY d.upload_seq, p.page_index", (pid,))
    if group:
        rows = [r for r in rows if group in (r["doc_types"] or [])]
    if painting:
        rows = [r for r in rows if r["is_painting"]]
    return rows


@app.get("/api/pages/{page_id}")
def page_detail(page_id: int):
    p = _404(db.q1(f"SELECT {PAGE_LIST_COLS}, p.text, p.lines, p.project_id FROM pages p JOIN documents d ON d.id=p.document_id WHERE p.id=?", (page_id,)))
    p["painting_refs"] = db.q("SELECT * FROM painting_refs WHERE page_id=?", (page_id,))
    p["calibrations"] = db.q("SELECT * FROM calibrations WHERE page_id=? ORDER BY id", (page_id,))
    return p


@app.patch("/api/pages/{page_id}")
def patch_page(page_id: int, body: dict):
    """Manual correction of the page index (sheet number, title, revision ...)."""
    p = _404(db.get("pages", page_id))
    allowed = {k: v for k, v in body.items() if k in ("sheet_number", "title", "discipline", "revision", "revision_rank", "rev_date", "doc_types", "primary_group")}
    manual = p["manual_fields"] or {}
    manual.update({k: True for k in allowed})
    if "doc_types" in allowed and allowed["doc_types"] and "primary_group" not in allowed:
        allowed["primary_group"] = allowed["doc_types"][0]
    db.update("pages", page_id, {**allowed, "manual_fields": manual})
    process_project(p["project_id"])
    return page_detail(page_id)


@app.get("/api/pages/{page_id}/render")
def render(page_id: int, zoom: float = 1.5):
    p = takeoff.page_row(page_id)
    return Response(ingest.render_page(p["work_pdf_path"], p["page_index"], zoom), media_type="image/png",
                    headers={"Cache-Control": "max-age=3600"})


@app.get("/api/pages/{page_id}/vectors")
def vectors(page_id: int):
    p = takeoff.page_row(page_id)
    if p["is_raster"]:
        return {"segments": []}
    segs = ingest.vector_segments(p["work_pdf_path"], p["page_index"], min_len=6)
    return {"segments": segs[:20000]}


@app.get("/api/pages/{page_id}/dimensions")
def dimensions_near(page_id: int, x: float, y: float):
    p = _404(db.get("pages", page_id))
    return geometry.nearby_dimensions(p["lines"], (x, y))


@app.post("/api/pages/{page_id}/ocr-region")
def ocr_region(page_id: int, body: dict):
    p = takeoff.page_row(page_id)
    return ingest.ocr_region(p, body["bbox"])


@app.get("/api/projects/{pid}/painting-refs")
def painting_refs(pid: int):
    return db.q("""SELECT r.*, p.sheet_number, p.pdf_page_number, p.superseded_by, p.duplicate_of, d.filename
                   FROM painting_refs r JOIN pages p ON p.id=r.page_id JOIN documents d ON d.id=p.document_id
                   WHERE r.project_id=? ORDER BY d.upload_seq, p.page_index, r.id""", (pid,))


@app.get("/api/projects/{pid}/findings")
def findings(pid: int):
    return db.q("SELECT * FROM findings WHERE project_id=? ORDER BY CASE severity WHEN 'blocker' THEN 0 WHEN 'warning' THEN 1 ELSE 2 END, id", (pid,))


@app.patch("/api/findings/{fid}")
def patch_finding(fid: int, body: dict):
    f = _404(db.get("findings", fid))
    status = body.get("status", f["status"])
    if status in ("resolved", "acknowledged") and not (body.get("resolution") or "").strip():
        raise HTTPException(400, "Record how this was resolved or why it is acknowledged.")
    db.update("findings", fid, {"status": status, "resolution": body.get("resolution", f["resolution"])})
    scope_extract.regenerate_questions(f["project_id"])
    return db.get("findings", fid)


# ------------------------------------------------------------------ scope
@app.get("/api/projects/{pid}/scope")
def scope(pid: int):
    rows = db.q("SELECT * FROM scope_items WHERE project_id=? ORDER BY alternate, CASE WHEN room_number='' THEN 1 ELSE 0 END, room_number, surface, id", (pid,))
    qty = {r["scope_item_id"]: r for r in db.q(
        """SELECT scope_item_id, SUM(CASE WHEN status='approved' THEN quantity END) AS approved_qty, MAX(unit) AS unit,
           SUM(CASE WHEN status<>'approved' THEN 1 ELSE 0 END) AS open_measurements, COUNT(*) AS n
           FROM measurements WHERE project_id=? GROUP BY scope_item_id""", (pid,))}
    for r in rows:
        q = qty.get(r["id"], {})
        r["approved_qty"] = q.get("approved_qty")
        r["qty_unit"] = q.get("unit")
        r["open_measurements"] = q.get("open_measurements", 0)
    return rows


@app.post("/api/projects/{pid}/scope")
def add_scope(pid: int, body: dict):
    vals = {k: body.get(k) for k in SCOPE_FIELDS if k in body}
    if not vals.get("surface"):
        raise HTTPException(400, "Surface is required")
    sid = db.insert("scope_items", {"project_id": pid, "origin": "manual", "review_status": "confirmed",
                                    "sources": [], "issues": [], **vals})
    db.insert("scope_edits", {"scope_item_id": sid, "field": "*", "old_value": "", "new_value": "created",
                              "reason": body.get("reason") or "Added manually", "edited_at": db.now_iso()})
    return db.get("scope_items", sid)


@app.patch("/api/scope/{sid}")
def patch_scope(sid: int, body: dict):
    """Correct fields; a reason is required and every change is logged. Corrected fields are locked so
    re-extraction will not overwrite them."""
    si = _404(db.get("scope_items", sid))
    reason = (body.get("reason") or "").strip()
    changes = {k: v for k, v in (body.get("changes") or {}).items() if k in SCOPE_FIELDS}
    resolve_types = body.get("resolve_issue_types") or []
    if not changes and not resolve_types:
        raise HTTPException(400, "No changes")
    real = {k: v for k, v in changes.items() if str(si.get(k) if si.get(k) is not None else "") != str(v if v is not None else "")}
    if not real and not resolve_types:
        return si
    if resolve_types and not reason:
        raise HTTPException(400, "Record how the issue was resolved.")
    trivial = set(real) <= {"review_status", "primer_product_code", "finish_product_code"}
    if not reason and not trivial:
        raise HTTPException(400, "A reason is required for scope corrections.")
    locked = set(si["locked_fields"] or [])
    for k, v in real.items():
        db.insert("scope_edits", {"scope_item_id": sid, "field": k, "old_value": "" if si.get(k) is None else str(si.get(k)),
                                  "new_value": "" if v is None else str(v), "reason": reason or "(selection)", "edited_at": db.now_iso()})
        if k not in ("review_status",):
            locked.add(k)
    issues = si["issues"] or []
    for iss in issues:
        if iss["type"] in resolve_types:
            if not iss.get("resolved"):
                db.insert("scope_edits", {"scope_item_id": sid, "field": "issue:" + iss["type"], "old_value": iss["message"][:200],
                                          "new_value": "resolved", "reason": reason, "edited_at": db.now_iso()})
            iss["resolved"] = True
            iss["resolution"] = reason
    db.update("scope_items", sid, {**real, "locked_fields": sorted(locked), "issues": issues})
    scope_extract.regenerate_questions(si["project_id"])
    return db.get("scope_items", sid)


@app.delete("/api/scope/{sid}")
def delete_scope(sid: int):
    db.execute("DELETE FROM scope_items WHERE id=?", (sid,))
    return {"ok": True}


@app.get("/api/scope/{sid}/history")
def scope_history(sid: int):
    return db.q("SELECT * FROM scope_edits WHERE scope_item_id=? ORDER BY id DESC", (sid,))


@app.get("/api/projects/{pid}/rooms")
def rooms(pid: int):
    return db.q("SELECT * FROM rooms WHERE project_id=? ORDER BY number", (pid,))


@app.patch("/api/rooms/{rid}")
def patch_room(rid: int, body: dict):
    """Set a verified height (explicit, with source) or an estimator allowance (with reason)."""
    r = _404(db.get("rooms", rid))
    h = body.get("ceiling_height_ft")
    basis = body.get("height_basis")
    src = (body.get("height_source") or "").strip()
    if h is not None and basis not in ("explicit", "allowance"):
        basis = "explicit"
    if h is not None and not src:
        src = "Entered by estimator"
    db.update("rooms", rid, {"ceiling_height_ft": h, "height_basis": basis or "", "height_source": src})
    # push to wall measurements of this room that took their height from the room
    for m in db.q("""SELECT m.id, m.height_basis FROM measurements m JOIN scope_items s ON s.id=m.scope_item_id
                     WHERE s.project_id=? AND s.room_number=? AND m.measure_kind='wall_area'""", (r["project_id"], r["number"])):
        if m["height_basis"] in ("", "explicit", "allowance"):
            db.update("measurements", m["id"], {"height_ft": h, "height_basis": basis or "", "height_source": src})
            takeoff.recompute(m["id"])
    for si in db.q("SELECT * FROM scope_items WHERE project_id=? AND room_number=?", (r["project_id"], r["number"])):
        issues = si["issues"] or []
        changed = False
        for iss in issues:
            if iss["type"] == "missing_height" and not iss.get("resolved") and h is not None:
                iss["resolved"] = True
                iss["resolution"] = f"{'Allowance' if basis == 'allowance' else 'Verified'} height {h} ft: {src}"
                changed = True
        if changed:
            db.update("scope_items", si["id"], {"issues": issues})
    scope_extract.regenerate_questions(r["project_id"])
    return db.get("rooms", rid)


@app.get("/api/projects/{pid}/questions")
def questions(pid: int):
    return db.q("SELECT * FROM questions WHERE project_id=? ORDER BY auto, id", (pid,))


@app.post("/api/projects/{pid}/questions")
def add_question(pid: int, body: dict):
    qid = db.insert("questions", {"project_id": pid, "question": body["question"], "reference": body.get("reference", ""),
                                  "auto": 0, "status": "open", "scope_item_id": body.get("scope_item_id")})
    return db.get("questions", qid)


@app.patch("/api/questions/{qid}")
def patch_question(qid: int, body: dict):
    _404(db.get("questions", qid))
    db.update("questions", qid, {k: v for k, v in body.items() if k in ("question", "reference", "status", "answer")})
    return db.get("questions", qid)


@app.get("/api/projects/{pid}/questions.csv")
def questions_csv(pid: int):
    rows = db.q("SELECT * FROM questions WHERE project_id=? AND status='open' ORDER BY auto DESC, id", (pid,))
    return Response(exports.questions_csv(rows), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="GC_questions_{pid}.csv"'})


@app.post("/api/projects/{pid}/ai/interpret")
def ai_interpret(pid: int, body: dict | None = None):
    if not ai.enabled():
        raise HTTPException(400, "Claude is not configured. Put ANTHROPIC_API_KEY in backend/.env (server side) and restart.")
    try:
        return ai.interpret(pid, (body or {}).get("page_ids"))
    except Exception as e:  # surface API problems to the UI without leaking keys
        raise HTTPException(502, f"Claude request failed: {type(e).__name__}: {str(e)[:300]}")


# ------------------------------------------------------------------ takeoff
@app.get("/api/pages/{page_id}/calibrations")
def calibrations(page_id: int):
    return db.q("SELECT * FROM calibrations WHERE page_id=? ORDER BY id", (page_id,))


@app.post("/api/pages/{page_id}/calibrations")
def add_cal(page_id: int, body: dict):
    return takeoff.add_calibration(page_id, body)


@app.patch("/api/calibrations/{cid}")
def patch_cal(cid: int, body: dict):
    c = _404(db.get("calibrations", cid))
    if "override_reason" in body:
        db.update("calibrations", cid, {"override_reason": body["override_reason"] or ""})
    takeoff.recompute_page(c["page_id"])
    return db.get("calibrations", cid)


@app.delete("/api/calibrations/{cid}")
def del_cal(cid: int):
    takeoff.delete_calibration(cid)
    return {"ok": True}


@app.get("/api/projects/{pid}/measurements")
def measurements(pid: int, page_id: int | None = None):
    sql = """SELECT m.*, p.sheet_number, p.pdf_page_number, s.finish_tag, s.surface, s.room_number, s.alternate
             FROM measurements m LEFT JOIN pages p ON p.id=m.page_id LEFT JOIN scope_items s ON s.id=m.scope_item_id
             WHERE m.project_id=?"""
    args = [pid]
    if page_id:
        sql += " AND m.page_id=?"
        args.append(page_id)
    return db.q(sql + " ORDER BY m.id", args)


@app.post("/api/projects/{pid}/measurements")
def add_measurement(pid: int, body: dict):
    return takeoff.create_measurement(pid, body)


@app.post("/api/projects/{pid}/room-takeoff")
def room_takeoff(pid: int, body: dict):
    """Whole room in one step (walls, ceiling, base from one outline; doors and frames from door clicks)."""
    _404(db.get("projects", pid))
    return takeoff.room_takeoff(pid, body)


@app.patch("/api/measurements/{mid}")
def patch_measurement(mid: int, body: dict):
    return takeoff.update_measurement(mid, body)


@app.delete("/api/measurements/{mid}")
def delete_measurement(mid: int):
    db.execute("DELETE FROM measurements WHERE id=?", (mid,))
    return {"ok": True}


@app.post("/api/measurements/{mid}/approve")
def approve_measurement(mid: int, body: dict | None = None):
    return takeoff.approve(mid, (body or {}).get("duplicate_ok_reason"))


@app.post("/api/measurements/{mid}/unapprove")
def unapprove_measurement(mid: int):
    return takeoff.unapprove(mid)


# Highlights / markups: colored areas with labels. Notes only - they never change quantities or price.
MARKUP_FIELDS = ("kind", "points", "color", "label", "note")


@app.get("/api/projects/{pid}/markups")
def list_markups(pid: int, page_id: int | None = None):
    if page_id:
        return db.q("SELECT * FROM markups WHERE project_id=? AND page_id=? ORDER BY id", (pid, page_id))
    return db.q("SELECT * FROM markups WHERE project_id=? ORDER BY id", (pid,))


@app.post("/api/projects/{pid}/markups")
def add_markup(pid: int, body: dict):
    _404(db.get("projects", pid))
    pts = body.get("points") or []
    if not body.get("page_id") or len(pts) < 2:
        raise HTTPException(400, "A highlight needs a page and at least two points.")
    vals = {k: body[k] for k in MARKUP_FIELDS if k in body}
    mid = db.insert("markups", {"project_id": pid, "page_id": body["page_id"], "created_at": db.now_iso(), **vals})
    return db.get("markups", mid)


@app.patch("/api/markups/{mid}")
def patch_markup(mid: int, body: dict):
    _404(db.get("markups", mid))
    db.update("markups", mid, {k: body[k] for k in MARKUP_FIELDS if k in body})
    return db.get("markups", mid)


@app.delete("/api/markups/{mid}")
def delete_markup(mid: int):
    db.execute("DELETE FROM markups WHERE id=?", (mid,))
    return {"ok": True}


@app.post("/api/pages/{page_id}/suggest")
def suggest(page_id: int):
    return takeoff.suggest_from_vectors(page_id)


@app.post("/api/projects/{pid}/suggest-schedules")
def suggest_sched(pid: int):
    return takeoff.suggest_from_schedules(pid)


# ------------------------------------------------------------------ price book
@app.get("/api/pricebook")
def get_pricebook(current: bool = False):
    if current:
        return pricebook.current_items()
    return db.q("SELECT * FROM pricebook_items ORDER BY record_type, code, effective_date, package_size")


@app.post("/api/pricebook/import")
async def import_pricebook(file: UploadFile = File(...), mode: str = "merge"):
    text = (await file.read()).decode("utf-8-sig")
    res = pricebook.import_csv(text, mode)
    if res["errors"]:
        raise HTTPException(400, "; ".join(res["errors"][:20]))
    return res


@app.get("/api/pricebook/export.csv")
def export_pricebook():
    return Response(pricebook.export_csv(), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="price_book.csv"'})


@app.get("/api/pricebook/sample.csv")
def sample_pricebook():
    return FileResponse(pricebook.SAMPLE_CSV, filename="sample_price_book.csv", media_type="text/csv")


@app.post("/api/pricebook/items")
def add_pb_item(body: dict):
    """Add a row - e.g. a manual supplier quote (is_quote=1, price_source='Quote #123 from ...')."""
    row, errs = pricebook.validate_row(body, 1)
    if errs:
        raise HTTPException(400, "; ".join(e.replace("Line 1: ", "") for e in errs))
    row["is_quote"] = 1 if body.get("is_quote") else 0
    return db.get("pricebook_items", db.insert("pricebook_items", row))


@app.patch("/api/pricebook/items/{iid}")
def patch_pb_item(iid: int, body: dict):
    ex = _404(db.get("pricebook_items", iid))
    merged = {**ex, **body}
    row, errs = pricebook.validate_row({k: ("" if merged.get(k) is None else merged.get(k)) for k in pricebook.COLUMNS}, 1)
    if errs:
        raise HTTPException(400, "; ".join(e.replace("Line 1: ", "") for e in errs))
    db.update("pricebook_items", iid, row)
    return db.get("pricebook_items", iid)


@app.delete("/api/pricebook/items/{iid}")
def del_pb_item(iid: int):
    db.execute("DELETE FROM pricebook_items WHERE id=?", (iid,))
    return {"ok": True}


# ------------------------------------------------------------------ estimate
@app.get("/api/projects/{pid}/estimate-settings")
def get_settings(pid: int):
    return estimate.get_settings(pid)


@app.get("/api/unit-rates")
def get_unit_rates():
    return estimate.default_unit_rates()


@app.put("/api/unit-rates")
def put_unit_rates(body: dict):
    return estimate.save_default_unit_rates(body)


@app.post("/api/projects/{pid}/approve-ready")
def approve_ready(pid: int):
    """Approve every draft/suggested measurement that has a quantity and no problems (skips possible double counts)."""
    ok, skipped = [], []
    for m in db.q("SELECT * FROM measurements WHERE project_id=? AND status IN ('draft','suggested') ORDER BY id", (pid,)):
        if m["quantity"] is None or (m["problems"] or []):
            skipped.append({"id": m["id"], "label": m["label"], "why": (m["problems"] or ["no quantity yet"])[0]})
            continue
        try:
            takeoff.approve(m["id"])
            ok.append(m["id"])
        except takeoff.TakeoffError as e:
            skipped.append({"id": m["id"], "label": m["label"], "why": str(e)[:200]})
    return {"approved": ok, "skipped": skipped}


@app.get("/api/projects/{pid}/auto-quote")
def get_auto_quote(pid: int):
    return {"quote": autoquote.last(pid), "learned": autoquote.learned_factor(),
            "result": next((h for h in autoquote.history() if h.get("project_id") == pid), None)}


@app.post("/api/projects/{pid}/auto-quote")
def run_auto_quote(pid: int, body: dict | None = None):
    try:
        return autoquote.run(pid, read_plans=bool((body or {}).get("read_plans")))
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/api/projects/{pid}/auto-quote/use-prices")
def auto_quote_use_prices(pid: int):
    """Copy the prices the auto quote used into this project's unit prices (only where the project has none)."""
    s = estimate.get_settings(pid)
    rates, _ = autoquote._rates(s)
    cur = dict(s.get("unit_rates") or {})
    for k, v in rates.items():
        if cur.get(k) in (None, ""):
            cur[k] = v
    return estimate.save_settings(pid, {"unit_rates": cur})


@app.post("/api/projects/{pid}/bid-result")
def bid_result(pid: int, body: dict):
    try:
        fp = body.get("final_price")
        return autoquote.record_result(pid, body.get("outcome", ""), float(fp) if fp not in (None, "") else None)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.put("/api/projects/{pid}/estimate-settings")
def put_settings(pid: int, body: dict):
    return estimate.save_settings(pid, body)


@app.get("/api/projects/{pid}/estimate")
def live_estimate(pid: int):
    return estimate.live_estimate(pid)


def review(pid: int) -> dict:
    meas = db.q("SELECT m.*, s.in_scope FROM measurements m LEFT JOIN scope_items s ON s.id=m.scope_item_id WHERE m.project_id=?", (pid,))
    items = db.q("SELECT * FROM scope_items WHERE project_id=? AND in_scope=1", (pid,))
    approved_items = {m["scope_item_id"] for m in meas if m["status"] == "approved"}
    by_key = {i["extract_key"]: i for i in items}
    no_qty = []
    for i in items:
        if i["id"] in approved_items:
            continue
        if i["alternate"] and any(by_key.get(k, {}).get("id") in approved_items for k in (i["alt_replaces"] or [])):
            continue
        no_qty.append({"id": i["id"], "label": takeoff._label(i)})
    open_issues = [{"id": i["id"], "label": takeoff._label(i), "issue": iss["message"]}
                   for i in items for iss in (i["issues"] or []) if not iss.get("resolved")]
    f = db.q("SELECT * FROM findings WHERE project_id=? AND status='open'", (pid,))
    est = estimate.live_estimate(pid)
    def _seg_allow(m):
        return [sg for sg in (m.get("segments") or []) if sg.get("basis") == "allowance"]
    allowances = [{"id": m["id"], "label": m["label"], "basis": m["basis"],
                   "note": m["basis_note"] or m["height_source"] or "; ".join(f"segment {sg['n']}: {sg['height_ft']} ft - {sg['source']}" for sg in _seg_allow(m))}
                  for m in meas if m["status"] == "approved" and (m["basis"] == "allowance" or m["height_basis"] == "allowance" or _seg_allow(m))]
    totals = {}
    for m in meas:
        if m["status"] == "approved" and m["quantity"] is not None:
            totals[m["unit"]] = round(totals.get(m["unit"], 0) + m["quantity"], 2)
    blockers = []
    blockers += [f"Finding: {x['message']}" for x in f if x["severity"] == "blocker"]
    blockers += [f"No approved quantity: {x['label']}" for x in no_qty]
    blockers += [f"Estimate: {w}" for w in est["warnings"]]
    return {
        "approved_measurements": sum(1 for m in meas if m["status"] == "approved"),
        "unapproved_measurements": [{"id": m["id"], "label": m["label"], "status": m["status"], "problems": m["problems"]}
                                    for m in meas if m["status"] != "approved"],
        "approved_totals": totals, "items_without_quantity": no_qty, "open_item_issues": open_issues,
        "findings": {"blocker": [x for x in f if x["severity"] == "blocker"], "warning": [x for x in f if x["severity"] == "warning"],
                     "info": [x for x in f if x["severity"] == "info"]},
        "allowances": allowances, "estimate_warnings": est["warnings"], "final_price": est["totals"]["final_price"],
        "blockers": blockers,
    }


@app.get("/api/projects/{pid}/review")
def get_review(pid: int):
    return review(pid)


@app.post("/api/projects/{pid}/revisions")
def create_revision(pid: int, body: dict):
    _404(db.get("projects", pid))
    approve = bool(body.get("approve"))
    acks = body.get("acknowledgement") or ""
    rv = review(pid)
    if approve and rv["blockers"] and not acks.strip():
        raise HTTPException(400, f"{len(rv['blockers'])} open items must be acknowledged with a note before approving the bid.")
    inputs = estimate.build_inputs(pid)
    inputs["open_questions"] = [{"question": q["question"], "reference": q["reference"]} for q in
                                db.q("SELECT * FROM questions WHERE project_id=? AND status='open' ORDER BY id", (pid,))]
    results = estimate.compute(inputs)
    results["inputs_hash"] = estimate.inputs_hash(inputs)
    results["review_at_save"] = {"blockers": rv["blockers"], "allowances": rv["allowances"]}
    n = (db.q1("SELECT COALESCE(MAX(number),0)+1 AS n FROM revisions WHERE project_id=?", (pid,)))["n"]
    rid = db.insert("revisions", {"project_id": pid, "number": n, "label": body.get("label") or ("Approved bid" if approve else "Draft"),
                                  "approved": 1 if approve else 0,
                                  "acknowledgements": [{"note": acks, "blockers": rv["blockers"]}] if approve and rv["blockers"] else [],
                                  "inputs": inputs, "results": results, "created_at": db.now_iso()})
    return _rev_summary(db.get("revisions", rid))


def _rev_summary(r):
    return {"id": r["id"], "number": r["number"], "label": r["label"], "approved": r["approved"], "created_at": r["created_at"],
            "final_price": r["results"]["totals"]["final_price"], "inputs_hash": r["results"].get("inputs_hash"),
            "acknowledgements": r["acknowledgements"]}


@app.get("/api/projects/{pid}/revisions")
def list_revisions(pid: int):
    return [_rev_summary(r) for r in db.q("SELECT * FROM revisions WHERE project_id=? ORDER BY number DESC", (pid,))]


@app.get("/api/revisions/{rid}")
def get_revision(rid: int):
    return _404(db.get("revisions", rid))


@app.get("/api/revisions/{rid}/internal.csv")
def rev_internal(rid: int):
    r = _404(db.get("revisions", rid))
    return Response(exports.internal_csv(r), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="internal_estimate_rev{r["number"]}.csv"'})


@app.get("/api/revisions/{rid}/materials.csv")
def rev_materials(rid: int):
    r = _404(db.get("revisions", rid))
    return Response(exports.materials_csv(r), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="material_order_rev{r["number"]}.csv"'})


@app.get("/api/revisions/{rid}/proposal.pdf")
def rev_proposal(rid: int, include_questions: bool = True):
    r = _404(db.get("revisions", rid))
    qs = r["inputs"].get("open_questions", []) if include_questions else []
    return Response(exports.proposal_pdf(r, qs), media_type="application/pdf",
                    headers={"Content-Disposition": f'inline; filename="proposal_rev{r["number"]}.pdf"'})


# ------------------------------------------------------------------ proposal content
@app.get("/api/company")
def get_company():
    return proposal.get_company()


@app.put("/api/company")
def put_company(body: dict):
    return proposal.save_company(body)


@app.post("/api/company/logo")
async def upload_logo(file: UploadFile = File(...)):
    raw = await file.read()
    if len(raw) > 8 * 1024 * 1024:
        raise HTTPException(400, "Logo file is larger than 8 MB.")
    try:
        return proposal.save_logo(raw)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.delete("/api/company/logo")
def delete_logo():
    return proposal.clear_logo()


@app.get("/api/company/logo-current")
def logo_current():
    p = proposal.logo_path(proposal.get_company().get("logo") or "")
    if not p:
        raise HTTPException(404, "No logo")
    return FileResponse(p, media_type="image/png", headers={"Cache-Control": "no-cache"})


@app.get("/api/company/logo/{name}")
def logo_file(name: str):
    p = proposal.logo_path(name)
    if not p:
        raise HTTPException(404, "No logo")
    return FileResponse(p, media_type="image/png")


@app.get("/api/proposal-template")
def get_template():
    return {"template": proposal.get_template(), "defaults": proposal.DEFAULT_TEMPLATE}


@app.put("/api/proposal-template")
def put_template(body: dict):
    try:
        return proposal.save_template(body)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/api/proposal-template/reset")
def reset_template():
    return proposal.reset_template()


@app.get("/api/projects/{pid}/proposal")
def get_project_proposal(pid: int):
    _404(db.get("projects", pid))
    s = estimate.get_settings(pid)
    r = proposal.resolve(s)
    return {"project": proposal.get_project(s), "resolved": r, "template": proposal.get_template(),
            "checklist": proposal.checklist(r, s)}


@app.put("/api/projects/{pid}/proposal")
def put_project_proposal(pid: int, body: dict):
    _404(db.get("projects", pid))
    try:
        estimate.save_settings(pid, {"proposal": proposal.clean_project(body)})
    except ValueError as e:
        raise HTTPException(400, str(e))
    return get_project_proposal(pid)


@app.get("/api/projects/{pid}/proposal-preview.pdf")
def proposal_preview(pid: int):
    """Unsaved preview from the live estimate, watermarked. Sent proposals come from saved revisions."""
    _404(db.get("projects", pid))
    inputs = estimate.build_inputs(pid)
    qs = [{"question": q["question"], "reference": q["reference"]} for q in
          db.q("SELECT * FROM questions WHERE project_id=? AND status='open' ORDER BY id", (pid,))]
    rev = {"number": 0, "created_at": db.now_iso(), "inputs": inputs, "results": estimate.compute(inputs)}
    return Response(exports.proposal_pdf(rev, qs, preview=True), media_type="application/pdf",
                    headers={"Content-Disposition": 'inline; filename="proposal_preview.pdf"'})


# ------------------------------------------------------------------ frontend (production build)
DIST = Path(os.environ.get("XP_FRONTEND_DIST", db.BASE_DIR.parent / "frontend" / "dist"))
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str):
        if path.startswith("api/") or path == "api":
            raise HTTPException(404, "Not found")
        root = DIST.resolve()
        f = (DIST / path).resolve()
        if path and f.is_file() and (f == root or root in f.parents):
            return FileResponse(f)
        return FileResponse(DIST / "index.html")
