"""End-to-end: sample package through upload, indexing, scope, takeoff, pricing and export."""
import io

import pymupdf
import pytest
from PIL import Image


def by_sheet(pages, sheet, current=True):
    return [p for p in pages if p["sheet_number"] == sheet and (not current or (not p["superseded_by"] and not p["duplicate_of"]))]


def test_page_index(walkthrough):
    pages = walkthrough["pages"]
    assert len(pages) == 10
    sheets = {p["sheet_number"] for p in pages}
    assert {"G-001", "A-101", "A-201", "A-601", "A-602", "09 91 23", "S-101", "ADD-01"} <= sheets
    a602 = by_sheet(pages, "A-602")[0]
    assert a602["text_source"] == "ocr" and a602["doc_types"] == ["door_frame_schedules"]
    assert by_sheet(pages, "09 91 23")[0]["doc_types"] == ["specifications"]
    assert by_sheet(pages, "S-101")[0]["doc_types"] == ["other_trades"]
    assert by_sheet(pages, "ADD-01")[0]["doc_types"] == ["addenda"]
    # one file holds several document types; original PDF page numbers are preserved
    bidset = [p for p in pages if p["filename"].startswith("01_")]
    assert [p["pdf_page_number"] for p in bidset] == [1, 2, 3, 4, 5, 6]
    assert len({p["primary_group"] for p in bidset}) >= 5


def test_revised_and_duplicate_sheets(walkthrough):
    pages = walkthrough["pages"]
    a101 = by_sheet(pages, "A-101", current=False)
    old = next(p for p in a101 if p["revision"] == "0")
    new = next(p for p in a101 if p["revision"] == "1")
    assert old["superseded_by"] == new["id"] and not new["superseded_by"]
    a601 = by_sheet(pages, "A-601", current=False)
    assert sum(1 for p in a601 if p["duplicate_of"]) == 1


def test_missing_documents_and_conflicts_flagged(walkthrough):
    msgs = [f["message"] for f in walkthrough["findings"]]
    for needle in ("A-701", "09 91 13", "09 96 00"):
        assert any(needle in m for m in msgs), needle
    assert any(f["kind"] == "conflict" and "room 104" in f["message"] for f in walkthrough["findings"])
    assert any("Sheen conflict for PT-2" in m for m in msgs)
    assert any("Unclear responsibility" in m for m in msgs)
    assert any("Door 104B" in m for m in msgs)  # added by addendum plan, missing from door schedule


def test_scope_cross_reference(client, walkthrough):
    pid = walkthrough["project_id"]
    scope = {s["extract_key"]: s for s in client.get(f"/api/projects/{pid}/scope").json()}
    s = scope["room:101:wall:PT-1"]
    assert (s["color_code"], s["color_name"], s["sheen"], s["finish_coats"], s["manufacturer"]) == ("SW 7006", "Extra White", "EG-SHEL", 2, "Sherwin-Williams")
    assert "Primer" in s["primer"] and s["substrate"] == "Gypsum board"
    assert {src["sheet"] for src in s["sources"]} >= {"A-601", "09 91 23"}
    assert all(src.get("pdf_page") for src in s["sources"])
    assert scope["room:101:wall:PT-3"]["color_name"] == "COLOR BY OWNER"
    assert any(i["type"] == "color_by_owner" for i in scope["room:101:wall:PT-3"]["issues"])
    assert any(i["type"] == "missing_height" for i in scope["room:103:wall:PT-1"]["issues"])
    # OCR fallback: items from the scanned door schedule
    assert scope["door:107:door:PT-2"]["sheen"] == "SEMI-GLOSS"
    assert scope["door:102:door:excluded"]["in_scope"] == 0
    # specialty coatings and alternates
    alt = scope["alt-1:room:106:wall:PT-1"]
    assert alt["alternate"] == "ALT-1" and alt["finish_tag"] == "EP-1" and "Epoxy" in alt["product"]
    assert scope["room:107:exposed:PT-4"]["responsibility"].startswith("UNCLEAR")
    assert scope["ext:NORTH:EXT-1"]["primer"] == "1 coat Block Filler"


def test_correction_requires_reason_and_is_logged(client, walkthrough):
    pid = walkthrough["project_id"]
    s = next(x for x in client.get(f"/api/projects/{pid}/scope").json() if x["extract_key"] == "room:102:wall:PT-1")
    r = client.patch(f"/api/scope/{s['id']}", json={"changes": {"color_name": "Pure White"}})
    assert r.status_code == 400
    r = client.patch(f"/api/scope/{s['id']}", json={"changes": {"notes": "Owner wants 2 coats min"}, "reason": "Owner meeting 10/18"})
    assert r.status_code == 200 and "notes" in r.json()["locked_fields"]
    hist = client.get(f"/api/scope/{s['id']}/history").json()
    assert hist[0]["reason"] == "Owner meeting 10/18"
    # re-extraction keeps the correction
    client.post(f"/api/projects/{pid}/reprocess")
    again = client.get(f"/api/projects/{pid}/scope").json()
    assert next(x for x in again if x["id"] == s["id"])["notes"] == "Owner wants 2 coats min"


def test_gc_questions_export(walkthrough):
    csv = walkthrough["questions_csv"]
    assert "COLOR BY OWNER" in csv and "Room 103" in csv and "09 96 00" in csv


def test_takeoff_rules(client, walkthrough):
    pid = walkthrough["project_id"]
    assert walkthrough["calibrations"][0]["check_error_pct"] == 0
    assert walkthrough["duplicate_rejected"]
    assert walkthrough["north_sf"] == 1560 - 3 * 48 - 48
    pages = walkthrough["pages"]
    old = next(p for p in by_sheet(pages, "A-101", current=False) if p["superseded_by"])
    scope = client.get(f"/api/projects/{pid}/scope").json()
    si = next(s for s in scope if s["extract_key"] == "room:102:wall:PT-1")
    r = client.post(f"/api/projects/{pid}/measurements", json={"page_id": old["id"], "scope_item_id": si["id"], "tool": "polyline", "points": [[0, 0], [10, 0]]})
    assert r.status_code == 400 and "superseded" in r.json()["detail"]
    # suggestions never come pre-approved; allowance height is labelled
    meas = client.get(f"/api/projects/{pid}/measurements").json()
    m103 = next(m for m in meas if m["label"].startswith("103") and m["measure_kind"] == "wall_area")
    assert m103["height_basis"] == "allowance" and "ALLOWANCE" in m103["height_source"]
    # NTS detail cannot be calibrated silently
    a201 = by_sheet(pages, "A-201")[0]
    c = client.post(f"/api/pages/{a201['id']}/calibrations", json={"p1": [1000, 120], "p2": [1060, 120], "known_length_ft": 2}).json()
    assert any(w["code"] == "nts" for w in c["warnings"])
    client.delete(f"/api/calibrations/{c['id']}")


def test_estimate_and_revision_snapshot(walkthrough):
    est = walkthrough["estimate"]
    assert est["totals"]["final_price"] > 0 and not est["warnings"]
    assert est["alternates"][0]["alternate"] == "ALT-1"
    assert walkthrough["revision"]["approved"] == 1
    # editing the price book after approval does not change the saved bid
    assert walkthrough["revision_after_edit"] == walkthrough["revision"]["final_price"]
    assert walkthrough["live_after_edit"] != walkthrough["revision"]["final_price"]


def test_exports(walkthrough):
    internal = walkthrough["internal_csv"]
    assert "PRICE BUILD-UP" in internal and "Profit" in internal and "PAINTER" in internal
    mats = walkthrough["materials_csv"]
    assert "SW 7674" in mats and "ALT-1" in mats and "x 5 gal" in mats
    pdf = walkthrough["proposal_pdf"]
    assert pdf[:4] == b"%PDF"
    text = "".join(p.get_text() for p in pymupdf.open(stream=pdf, filetype="pdf"))
    for needle in ("XTREME PAINTS LLC", "BASE BID", "Scope of work", "Alternates", "ALT-1", "Allowances", "Inclusions", "Exclusions"):
        assert needle in text, needle
    text = text.replace("lost profits", "")   # contract term (limitation of liability), not a cost figure
    for needle in ("Terms and conditions", "Payment terms", "Warranty", "Acceptance", "Page 1 of"):
        assert needle in text, needle
    for secret in ("Profit", "profit", "markup", "Overhead", "68.50", "PAINTER"):
        assert secret not in text, secret


def _scan_pdf_bytes():
    from app import sample_package
    tmp = pymupdf.open()
    sample_package.door_schedule_page(tmp)
    png = sample_package.scanned_image(tmp[0], dpi=200)
    out = pymupdf.open()
    page = out.new_page(width=1224, height=792)
    page.insert_image(page.rect, stream=png)
    return out.tobytes()


def test_ocr_fallback_for_scanned_pdf_page(client):
    pid = client.post("/api/projects", json={"name": "OCR test"}).json()["id"]
    r = client.post(f"/api/projects/{pid}/documents", files=[("files", ("scan.pdf", _scan_pdf_bytes(), "application/pdf"))])
    assert r.status_code == 200
    p = client.get(f"/api/projects/{pid}/pages").json()[0]
    assert p["text_source"] == "ocr" and p["sheet_number"] == "A-602" and p["ocr_confidence"] > 70
    keys = {s["extract_key"] for s in client.get(f"/api/projects/{pid}/scope").json()}
    assert "door:107:frame:PT-2" in keys


def test_without_tesseract_page_is_flagged(client, monkeypatch):
    monkeypatch.setenv("XP_DISABLE_OCR", "1")
    pid = client.post("/api/projects", json={"name": "No OCR"}).json()["id"]
    client.post(f"/api/projects/{pid}/documents", files=[("files", ("scan.pdf", _scan_pdf_bytes(), "application/pdf"))])
    p = client.get(f"/api/projects/{pid}/pages").json()[0]
    assert p["text_source"] == "none"
    assert any(f["kind"] == "ocr" for f in client.get(f"/api/projects/{pid}/findings").json())


def test_upload_rejects_unsupported(client):
    pid = client.post("/api/projects", json={"name": "bad"}).json()["id"]
    r = client.post(f"/api/projects/{pid}/documents", files=[("files", ("notes.docx", b"xx", "application/octet-stream"))])
    assert r.json()["errors"]


def test_price_book_csv_validation(client):
    bad = "record_type,code,description\nmaterial,X,Thing\n"
    r = client.post("/api/pricebook/import", files={"file": ("pb.csv", bad.encode(), "text/csv")})
    assert r.status_code == 400 and "package_price" in r.json()["detail"]
    good = client.get("/api/pricebook/sample.csv").content
    r = client.post("/api/pricebook/import", files={"file": ("pb.csv", good, "text/csv")})
    assert r.status_code == 200 and r.json()["imported"] > 40


def test_ai_interpretation_is_review_only(client, walkthrough, monkeypatch):
    from app import ai
    pid = walkthrough["project_id"]
    r = client.post(f"/api/projects/{pid}/ai/interpret", json={})
    if not ai.enabled():
        assert r.status_code == 400  # no key -> clear message, no crash
    page = next(p for p in walkthrough["pages"] if p["sheet_number"] == "A-201")

    def fake(content):
        assert any(c["type"] == "text" and "page_id" in c["text"] for c in content)
        return {"items": [{"page_id": page["id"], "quote": "EXT-1 ELASTOMERIC COATING ON CMU", "room_number": "", "room_name": "",
                           "elevation": "North elevation", "surface": "exterior_wall", "substrate": "CMU", "prep": "", "primer": "",
                           "finish_coats": None, "product": "Elastomeric", "manufacturer": "", "color_name": "", "color_code": "",
                           "sheen": "", "finish_tag": "EXT-1", "alternate": "", "notes": ""},
                          {"page_id": page["id"], "quote": "made-up text", "room_number": "", "room_name": "", "elevation": "x",
                           "surface": "trim", "substrate": "", "prep": "", "primer": "", "finish_coats": None, "product": "",
                           "manufacturer": "", "color_name": "", "color_code": "", "sheen": "", "finish_tag": "", "alternate": "", "notes": ""}],
                "issues": []}
    out = ai.interpret(pid, [page["id"]], caller=fake)
    assert out["items"] == 2
    items = [s for s in client.get(f"/api/projects/{pid}/scope").json() if s["origin"] == "ai"]
    assert all(s["review_status"] == "needs review" for s in items)
    verified = next(s for s in items if s["finish_tag"] == "EXT-1")
    assert verified["sources"][0]["bbox"] and not verified["issues"]
    assert any(i["type"] == "unverified_quote" for i in next(s for s in items if s["surface"] == "trim")["issues"])
