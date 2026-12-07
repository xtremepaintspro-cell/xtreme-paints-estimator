"""Scripted end-to-end demonstration that drives the real HTTP API:

upload -> sort/index -> paint scope -> resolve a finish conflict -> calibrate -> measure/approve -> price -> export.

Used by scripts/run_demo.py (prints each step) and by the test-suite. Works without an API key.
"""
from __future__ import annotations

from pathlib import Path

from . import sample_package

# Known geometry of the generated sample sheets (PDF points), see sample_package.py
A101_DIM_80 = ([70, 65], [790, 65])           # "80'-0"" overall dimension, 1/8" plan
A101_DIM_50 = ([40, 95], [40, 545])           # "50'-0"" check dimension
ENL_DIM_W = ([880, 533.5], [1088.5, 533.5])   # "11'-7"" enlarged restroom plan, 1/4"
ENL_DIM_H = ([1114.5, 95], [1114.5, 507.5])   # "22'-11""
A201_DIM_80 = ([90, 352], [810, 352])         # north elevation 80'-0"
A201_DIM_18 = ([847, 168], [847, 330])        # 18'-0" parapet check


def E(x, y, gy=330):
    return [90 + 9 * x, gy - 9 * y]


def run(client, out_dir: Path | None = None, log=print) -> dict:
    def ok(r):
        if r.status_code >= 400:
            raise AssertionError(f"{r.request.method} {r.request.url} -> {r.status_code}: {r.text[:500]}")
        return r.json() if "json" in r.headers.get("content-type", "") else r

    summary: dict = {}
    # 1. Upload ------------------------------------------------------------------------------------------
    log("STEP 1  Create project and upload the sample bid package (2 PDFs + 1 scanned PNG)")
    proj = ok(client.post("/api/projects", json={"name": "Walkthrough - Riverside Medical Office TI", "gc": "Summit Ridge Builders (fictional)",
                                                 "client": "Riverside Health Partners (fictional)", "address": "100 Example Way", "bid_date": "2026-10-22"}))
    pid = proj["id"]
    files = sample_package.build()
    up = ok(client.post(f"/api/projects/{pid}/documents",
                        files=[("files", (f.name, f.read_bytes(), "application/pdf" if f.suffix == ".pdf" else "image/png")) for f in files]))
    pages = ok(client.get(f"/api/projects/{pid}/pages"))
    log(f"        {len(up['ingested'])} files, {len(pages)} pages indexed:")
    for p in pages:
        flags = []
        if p["superseded_by"]:
            flags.append("SUPERSEDED")
        if p["duplicate_of"]:
            flags.append("DUPLICATE")
        if p["text_source"] != "vector":
            flags.append(f"OCR {p['ocr_confidence']}%")
        log(f"          {p['filename'][:34]:34} p{p['pdf_page_number']}  {p['sheet_number']:10} {p['title'][:28]:28} rev {p['revision']:5} {','.join(p['doc_types'])} {' '.join(flags)}")
    findings = ok(client.get(f"/api/projects/{pid}/findings"))
    log(f"        {len(findings)} document findings before estimating:")
    for f in findings:
        log(f"          [{f['severity']}] {f['message'][:150]}")
    summary["project_id"] = pid
    summary["pages"] = pages
    summary["findings"] = findings

    # 2. Paint scope ---------------------------------------------------------------------------------------
    log("STEP 2  Paint scope and color schedule (cross-referenced from schedule, legend, spec, notes, addendum)")
    scope = ok(client.get(f"/api/projects/{pid}/scope"))
    for s in scope:
        if s["in_scope"]:
            iss = "; ".join(i["type"] for i in s["issues"] if not i.get("resolved"))
            log(f"          {s['room_number'] or s['elevation']:16} {s['surface']:18} {s['finish_tag']:6} {s['alternate']:6} {s['color_code']:8} {s['color_name'][:18]:18} {s['sheen']:10} coats={s['finish_coats']}  {('ISSUES: ' + iss) if iss else ''}")
    # Link room 104 to its finish code: the GC answered "schedule governs, PT-2"
    r104 = next(s for s in scope if s["extract_key"] == "room:104:wall:PT-2")
    log("        Room 104: schedule says PT-2, plan note says PT-1 -> record GC answer, keep PT-2, resolve the conflict")
    ok(client.patch(f"/api/scope/{r104['id']}", json={"changes": {"finish_tag": "PT-2", "review_status": "confirmed"},
                                                      "reason": "GC RFI #3 response 10/20: finish schedule governs, Room 104 walls PT-2",
                                                      "resolve_issue_types": ["conflict"]}))
    conflict = next(f for f in ok(client.get(f"/api/projects/{pid}/findings")) if f["fingerprint"] == "s:conflict:104:wall")
    ok(client.patch(f"/api/findings/{conflict['id']}", json={"status": "resolved", "resolution": "GC RFI #3: schedule governs (PT-2)."}))
    qcsv = client.get(f"/api/projects/{pid}/questions.csv").text
    log(f"        GC question list exported ({qcsv.count(chr(10)) - 1} open questions)")
    summary["questions_csv"] = qcsv

    # 3. Calibrate -----------------------------------------------------------------------------------------
    log("STEP 3  Calibrate sheets from known dimensions (two scales on A-101) and verify with a second dimension")
    a101 = next(p for p in pages if p["sheet_number"] == "A-101" and not p["superseded_by"])
    c1 = ok(client.post(f"/api/pages/{a101['id']}/calibrations", json={
        "name": "1/8in floor plan", "region": [30, 40, 860, 600], "p1": A101_DIM_80[0], "p2": A101_DIM_80[1], "known_length_ft": 80,
        "known_source": "A-101 overall dimension 80'-0\"", "check_p1": A101_DIM_50[0], "check_p2": A101_DIM_50[1], "check_known_ft": 50}))
    c2 = ok(client.post(f"/api/pages/{a101['id']}/calibrations", json={
        "name": "1/4in enlarged restroom", "region": [860, 40, 1150, 600], "p1": ENL_DIM_W[0], "p2": ENL_DIM_W[1],
        "known_length_ft": 11 + 7 / 12, "known_source": "11'-7\"", "check_p1": ENL_DIM_H[0], "check_p2": ENL_DIM_H[1], "check_known_ft": 22 + 11 / 12}))
    for c in (c1, c2):
        log(f"          {c['name']}: {1 / c['ft_per_pt']:.3f} pt/ft, check error {c['check_error_pct']}%, vs stated scale {c['stated_scale_error_pct']}%  warnings={[w['code'] for w in c['warnings']]}")
    summary["calibrations"] = [c1, c2]

    # 4. Measure & approve ---------------------------------------------------------------------------------
    log("STEP 4  Vector suggestions (room boundaries / wall runs), then review and approve quantities")
    sug = ok(client.post(f"/api/pages/{a101['id']}/suggest"))
    log(f"        {len(sug['created'])} suggested measurements; notes: {sug['notes']}")
    ok(client.post(f"/api/projects/{pid}/suggest-schedules"))
    meas = ok(client.get(f"/api/projects/{pid}/measurements"))
    rejected = []
    for m in meas:
        r = client.post(f"/api/measurements/{m['id']}/approve", json={})
        if r.status_code >= 400:
            rejected.append((m, r.json()["detail"]))
    for m, why in rejected:
        log(f"          NOT approved #{m['id']} {m['label']}: {why[:140]}")
    # Room 103 has no height anywhere in the documents -> estimator allowance, clearly labelled
    rooms = ok(client.get(f"/api/projects/{pid}/rooms"))
    r103 = next(r for r in rooms if r["number"] == "103")
    ok(client.patch(f"/api/rooms/{r103['id']}", json={"ceiling_height_ft": 9.0, "height_basis": "allowance",
                                                     "height_source": "ESTIMATOR ALLOWANCE: 9'-0\" to match office 102 pending Addendum 2 (RFI)"}))
    for m, _ in rejected:
        ok(client.post(f"/api/measurements/{m['id']}/approve", json={}))
    log("        Room 103 wall height set as an estimator allowance (9'-0\", labelled) -> approved")

    # Double counting guard: try to also count restroom 106 walls on the 1/8" plan
    si106 = next(s for s in scope if s["extract_key"] == "room:106:wall:PT-1")
    ring = [[70 + 9 * x, 95 + 9 * y] for x, y in ((40 + 5 / 12, 26 + 5 / 12), (52, 26 + 5 / 12), (52, 50 - 8 / 12), (40 + 5 / 12, 50 - 8 / 12))]
    dup = ok(client.post(f"/api/projects/{pid}/measurements", json={"page_id": a101["id"], "scope_item_id": si106["id"], "tool": "polygon", "points": ring}))
    r = client.post(f"/api/measurements/{dup['id']}/approve", json={})
    log(f"        Duplicate-view guard: approving Room 106 walls again from the 1/8\" plan -> HTTP {r.status_code}: {r.json().get('detail', '')[:110]}")
    summary["duplicate_rejected"] = r.status_code == 400
    ok(client.delete(f"/api/measurements/{dup['id']}"))

    # Exterior elevations: irregular north face polygon with opening deductions; south face rectangle
    a201 = next(p for p in pages if p["sheet_number"] == "A-201")
    ok(client.post(f"/api/pages/{a201['id']}/calibrations", json={
        "name": "Elevations 1/8in", "p1": A201_DIM_80[0], "p2": A201_DIM_80[1], "known_length_ft": 80, "known_source": "80'-0\"",
        "check_p1": A201_DIM_18[0], "check_p2": A201_DIM_18[1], "check_known_ft": 18, "region": [40, 60, 900, 760]}))
    north = next(s for s in scope if s["extract_key"] == "ext:NORTH:EXT-1")
    south = next(s for s in scope if s["extract_key"] == "ext:SOUTH:EXT-1")
    outline = [E(*p) for p in ((0, 0), (80, 0), (80, 18), (50, 18), (50, 24), (30, 24), (30, 18), (0, 18))]
    mn = ok(client.post(f"/api/projects/{pid}/measurements", json={
        "page_id": a201["id"], "scope_item_id": north["id"], "tool": "polygon", "points": outline, "measure_kind": "area",
        "deductions": [{"label": "Storefront windows 8'x6' (A-201, not painted)", "width_ft": 8, "height_ft": 6, "qty": 3},
                       {"label": "Storefront entry 6'x8'", "width_ft": 6, "height_ft": 8, "qty": 1}]}))
    south_pts = [E(0, 0, 610), E(80, 0, 610), E(80, 18, 610), E(0, 18, 610)]
    ms = ok(client.post(f"/api/projects/{pid}/measurements", json={
        "page_id": a201["id"], "scope_item_id": south["id"], "tool": "polygon", "points": south_pts, "measure_kind": "area",
        "deductions": [{"label": "HM doors 3'x7' (painted separately)", "width_ft": 3, "height_ft": 7, "qty": 2}]}))
    for m in (mn, ms):
        ok(client.post(f"/api/measurements/{m['id']}/approve", json={}))
    log(f"        North elevation (irregular parapet): gross {mn['area_sf']} SF - openings = {mn['quantity']} SF; south: {ms['quantity']} SF")
    summary["north_sf"] = mn["quantity"]
    rv = ok(client.get(f"/api/projects/{pid}/review"))
    log(f"        Approved totals: {rv['approved_totals']}; items still without quantity: {[x['label'] for x in rv['items_without_quantity']]}")

    # 5. Price -------------------------------------------------------------------------------------------
    log("STEP 5  Price materials and labor (sample price book, supplier quote, markup vs target margin)")
    est0 = ok(client.get(f"/api/projects/{pid}/estimate"))
    ok(client.post("/api/pricebook/items", json={
        "record_type": "material", "code": "SW-PM200-EGS", "description": "ProMar 200 Zero VOC Interior Latex Eg-Shel",
        "manufacturer": "Sherwin-Williams", "category": "finish", "unit": "gal", "package_size": 5, "package_price": 179.00,
        "coverage_sf_per_gal": 350, "price_source": "Supplier quote Q-1042 (manual)", "effective_date": "2026-11-15", "is_quote": True}))
    est1 = ok(client.get(f"/api/projects/{pid}/estimate"))
    log(f"        Live price ${est0['totals']['final_price']:,.2f} -> ${est1['totals']['final_price']:,.2f} after supplier quote (recalculated)")
    settings = ok(client.get(f"/api/projects/{pid}/estimate-settings"))
    settings["price_method"] = "cost"   # the walkthrough checks the full labor + material build-up
    settings["allowances"] = [{"description": "Touch-up after other trades (owner-directed)", "amount": 1500}]
    ok(client.put(f"/api/projects/{pid}/estimate-settings", json=settings))
    est = ok(client.get(f"/api/projects/{pid}/estimate"))
    for s in est["steps"]:
        log(f"          {s['amount']:>12,.2f}  {s['label']}")
    log(f"          price if markup mode ${est['totals']['price_if_markup']:,.2f} | if target-margin mode ${est['totals']['price_if_margin']:,.2f}")
    for a in est["alternates"]:
        log(f"          {a['calc']}")
    summary["estimate"] = est

    # 6. Review, approve, export ---------------------------------------------------------------------------
    log("STEP 6  Review blockers, approve the bid revision, export")
    rv = ok(client.get(f"/api/projects/{pid}/review"))
    log(f"        {len(rv['blockers'])} items need acknowledgement before approval:")
    for b in rv["blockers"]:
        log(f"          - {b[:140]}")
    r = client.post(f"/api/projects/{pid}/revisions", json={"approve": True, "label": "Bid"})
    log(f"        Approve without acknowledgement -> HTTP {r.status_code}")
    rev = ok(client.post(f"/api/projects/{pid}/revisions", json={
        "approve": True, "label": "Bid - 10/22",
        "acknowledgement": "Missing specs requested by RFI; exterior system per A-201 notes; open items listed as proposal qualifications."}))
    log(f"        Revision {rev['number']} approved: ${rev['final_price']:,.2f} (inputs hash {rev['inputs_hash']})")
    internal = client.get(f"/api/revisions/{rev['id']}/internal.csv").text
    materials = client.get(f"/api/revisions/{rev['id']}/materials.csv").text
    pdf = client.get(f"/api/revisions/{rev['id']}/proposal.pdf").content
    if out_dir:
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "internal_estimate.csv").write_text(internal, encoding="utf-8")
        (out_dir / "material_order.csv").write_text(materials, encoding="utf-8")
        (out_dir / "customer_proposal.pdf").write_bytes(pdf)
        (out_dir / "gc_questions.csv").write_text(qcsv, encoding="utf-8")
        log(f"        Exports written to {out_dir}")
    # price-book edits after approval do not change the saved revision
    pb = ok(client.get("/api/pricebook"))
    labor = next(x for x in pb if x["record_type"] == "labor_rate" and x["code"] == "PAINTER")
    ok(client.patch(f"/api/pricebook/items/{labor['id']}", json={"rate": 90.0}))
    live = ok(client.get(f"/api/projects/{pid}/estimate"))
    again = ok(client.get(f"/api/revisions/{rev['id']}"))
    log(f"        Labor rate edited after approval: live estimate ${live['totals']['final_price']:,.2f}; saved revision still "
        f"${again['results']['totals']['final_price']:,.2f}")
    ok(client.patch(f"/api/pricebook/items/{labor['id']}", json={"rate": labor["rate"]}))
    summary.update(project_id=pid, revision=rev, internal_csv=internal, materials_csv=materials, proposal_pdf=pdf,
                   live_after_edit=live["totals"]["final_price"], revision_after_edit=again["results"]["totals"]["final_price"])
    return summary
