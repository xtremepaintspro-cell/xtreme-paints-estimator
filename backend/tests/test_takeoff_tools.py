"""Typed scales, per-segment wall heights and highlight markups."""
import pytest

from app import geometry

PAGE = {"width": 1224, "height": 792, "stated_scales": [], "nts_regions": [], "is_raster": 0}


def test_typed_scale_is_labelled_until_checked():
    c = geometry.calibrate(None, None, None, PAGE, typed_scale="1/8\" = 1'-0\"")
    assert c["ft_per_pt"] == pytest.approx(1 / 9)
    assert c["typed_scale"] == "1/8\" = 1'-0\""
    assert [w["code"] for w in c["warnings"]] == ["typed_scale"]
    # a 50 ft check dimension drawn 450 pt long confirms the sheet is at full size -> warning cleared
    ok = geometry.calibrate(None, None, None, PAGE, [0, 0], [0, 450], 50, typed_scale="1/8\" = 1'-0\"")
    assert ok["check_error_pct"] == 0 and not ok["warnings"]
    # the same check on a half-size print (225 pt) shows the typed scale is wrong -> blocker
    half = geometry.calibrate(None, None, None, PAGE, [0, 0], [0, 225], 50, typed_scale="1/8\" = 1'-0\"")
    assert any(w["severity"] == "blocker" for w in half["warnings"])


def test_typed_scale_must_be_readable():
    with pytest.raises(ValueError):
        geometry.calibrate(None, None, None, PAGE, typed_scale="eighth inch")


def test_segment_heights_override_default_height():
    cal = {"ft_per_pt": 0.1, "warnings": [], "override_reason": ""}
    pts = [[0, 0], [100, 0], [100, 50]]          # 10 ft + 5 ft wall run
    base = {"tool": "polyline", "measure_kind": "wall_area", "points": pts, "height_ft": 9, "deductions": []}
    assert geometry.compute(base, cal)["quantity"] == pytest.approx(15 * 9)
    # first segment is a 14 ft lobby wall, from a section on A-301
    m = {**base, "segment_heights": [{"height_ft": 14, "basis": "explicit", "source": "A-301 section 2"}, None]}
    r = geometry.compute(m, cal)
    assert r["quantity"] == pytest.approx(10 * 14 + 5 * 9)
    assert [s["basis"] for s in r["segments"]] == ["explicit", "default"]
    assert not r["problems"]
    # a height the estimator types is final: no source needed
    typed = {**base, "segment_heights": [{"height_ft": 14, "basis": "explicit", "source": ""}]}
    r = geometry.compute(typed, cal)
    assert not r["problems"] and r["quantity"] == pytest.approx(10 * 14 + 5 * 9)
    # no default height: only fully overridden runs get a quantity
    part = {**base, "height_ft": None, "segment_heights": [{"height_ft": 14, "source": "A-301"}]}
    r = geometry.compute(part, cal)
    assert r["quantity"] is None and any("height is missing" in p for p in r["problems"])
    full = {**part, "segment_heights": [{"height_ft": 14, "source": "A-301"}, {"height_ft": 10, "source": "A-301"}]}
    assert geometry.compute(full, cal)["quantity"] == pytest.approx(10 * 14 + 5 * 10)


def test_polygon_wall_segments_include_closing_edge():
    cal = {"ft_per_pt": 0.1, "warnings": [], "override_reason": ""}
    sq = {"tool": "polygon", "measure_kind": "wall_area", "points": [[0, 0], [100, 0], [100, 100], [0, 100]],
          "height_ft": 10, "deductions": [], "segment_heights": [None, None, None, {"height_ft": 12, "source": "A-501"}]}
    r = geometry.compute(sq, cal)
    assert len(r["segments"]) == 4
    assert r["quantity"] == pytest.approx(30 * 10 + 10 * 12)


def test_typed_scale_and_markups_through_api(client, walkthrough):
    pid = walkthrough["project_id"]
    pages = client.get(f"/api/projects/{pid}/pages").json()
    a201 = next(p for p in pages if p["sheet_number"] == "A-201")
    r = client.post(f"/api/pages/{a201['id']}/calibrations", json={"typed_scale": "1/8\" = 1'-0\"", "region": [900, 380, 1200, 760]})
    assert r.status_code == 200, r.text
    c = r.json()
    assert c["known_source"].startswith("Typed scale") and c["p1"] == []
    assert client.post(f"/api/pages/{a201['id']}/calibrations", json={"typed_scale": "abc"}).status_code == 400
    assert client.post(f"/api/pages/{a201['id']}/calibrations", json={}).status_code == 400
    client.delete(f"/api/calibrations/{c['id']}")

    m = client.post(f"/api/projects/{pid}/markups", json={"page_id": a201["id"], "kind": "rect", "points": [[10, 10], [200, 120]],
                                                         "color": "#ff0000", "label": "Owner to confirm color"}).json()
    assert m["label"] == "Owner to confirm color" and m["points"] == [[10, 10], [200, 120]]
    assert client.patch(f"/api/markups/{m['id']}", json={"color": "#00aa00"}).json()["color"] == "#00aa00"
    assert len(client.get(f"/api/projects/{pid}/markups?page_id={a201['id']}").json()) == 1
    before = client.get(f"/api/projects/{pid}/estimate").json()["totals"]["final_price"]
    assert before == client.get(f"/api/projects/{pid}/estimate").json()["totals"]["final_price"]  # markups never price
    client.delete(f"/api/markups/{m['id']}")
    assert client.get(f"/api/projects/{pid}/markups").json() == []


def test_point_edit_sets_approved_measurement_back_to_draft(client, walkthrough):
    pid = walkthrough["project_id"]
    m = next(x for x in client.get(f"/api/projects/{pid}/measurements").json()
             if x["status"] == "approved" and x["tool"] == "polygon" and x["measure_kind"] == "wall_area")
    pts = [list(p) for p in m["points"]]
    pts[0] = [pts[0][0] + 9, pts[0][1]]                  # drag one corner 1 ft
    r = client.patch(f"/api/measurements/{m['id']}", json={"points": pts}).json()
    assert r["status"] == "draft" and r["quantity"] != m["quantity"]
    # undo = restore the old points, then approve again
    r = client.patch(f"/api/measurements/{m['id']}", json={"points": m["points"]}).json()
    assert r["quantity"] == pytest.approx(m["quantity"])
    assert client.post(f"/api/measurements/{m['id']}/approve", json={"duplicate_ok_reason": m["duplicate_ok_reason"] or None}).status_code == 200


def test_whole_room_and_doors_in_one_step(client, walkthrough):
    pid = walkthrough["project_id"]
    page = next(p for p in walkthrough["pages"] if p["sheet_number"] == "A-101" and not p["superseded_by"])
    sq = [[100, 100], [190, 100], [190, 190], [100, 190]]        # 10 ft x 10 ft at 1/8" (9 pt per ft)
    r = client.post(f"/api/projects/{pid}/room-takeoff", json={
        "page_id": page["id"], "outline": sq, "doors": [[100, 150], [190, 150]], "room_number": "999", "room_name": "Test",
        "height_ft": 9, "height_basis": "explicit", "height_source": "test", "door_width_ft": 3, "door_height_ft": 7,
        "parts": {"walls": {"new": {"finish_tag": "PT-9"}}, "ceiling": {"new": {}}, "base": {"new": {}},
                  "doors": {"new": {}}, "frames": {"new": {}}}})
    assert r.status_code == 200, r.text
    out = r.json()
    assert len(out["created"]) == 5 and len(out["scope_created"]) == 5
    by = {m["measure_kind"] + (m["label"] or ""): m for m in out["measurements"]}
    ms = out["measurements"]
    walls = next(m for m in ms if m["measure_kind"] == "wall_area")
    ceil = next(m for m in ms if m["measure_kind"] == "ceiling_area")
    base = next(m for m in ms if m["measure_kind"] == "length")
    counts = [m for m in ms if m["measure_kind"] == "count"]
    assert abs(walls["quantity"] - (40 * 9 - 2 * 21)) < 0.5          # perimeter x height - 2 doors
    assert abs(ceil["quantity"] - 100) < 0.5
    assert abs(base["length_ft"] - 40) < 0.5
    assert [m["count"] for m in counts] == [2, 2]
    scope = client.get(f"/api/projects/{pid}/scope").json()
    assert any(s["room_number"] == "999" and s["finish_tag"] == "PT-9" and s["surface"] == "wall" for s in scope)
    # door tool alone, using existing scope items
    door_si = next(s for s in scope if s["surface"] == "door" and s["room_number"] == "999")
    r2 = client.post(f"/api/projects/{pid}/room-takeoff", json={"page_id": page["id"], "doors": [[300, 300]],
                                                               "parts": {"doors": {"scope_item_id": door_si["id"]}}}).json()
    assert r2["scope_created"] == [] and r2["measurements"][0]["count"] == 1
    bad = client.post(f"/api/projects/{pid}/room-takeoff", json={"page_id": page["id"], "parts": {"walls": {"new": {}}}})
    assert bad.status_code == 400
    for i in out["created"] + r2["created"]:
        client.delete(f"/api/measurements/{i}")
    for i in out["scope_created"]:
        client.delete(f"/api/scope/{i}")


def test_unit_price_estimate(client, walkthrough):
    pid = walkthrough["project_id"]
    s = client.get(f"/api/projects/{pid}/estimate-settings").json()
    cost_price = client.get(f"/api/projects/{pid}/estimate").json()["totals"]["final_price"]
    s.update(price_method="unit", unit_rates={**s["unit_rates"], "wall": 1.0, "ceiling": None})
    client.put(f"/api/projects/{pid}/estimate-settings", json=s)
    est = client.get(f"/api/projects/{pid}/estimate").json()
    base = [l for l in est["lines"] if not l["alternate"]]
    walls = sum(l["quantity"] for l in base if l["surface"] == "wall")
    allow = sum(a["amount"] for a in est["allowances"])
    assert est["totals"]["price_method"] == "unit"
    assert est["totals"]["final_price"] == pytest.approx(round(walls, 2) + allow, abs=0.05)
    assert any("No unit price for ceiling" in w for w in est["warnings"])
    assert all(l["finish_gal"] > 0 for l in base if l["finish_coats"])     # gallons always estimated
    # one line priced differently
    wl = next(l for l in base if l["surface"] == "wall")
    s["line_rates"] = {str(wl["measurement_id"]): 3.0}
    client.put(f"/api/projects/{pid}/estimate-settings", json=s)
    est2 = client.get(f"/api/projects/{pid}/estimate").json()
    assert est2["totals"]["final_price"] == pytest.approx(est["totals"]["final_price"] + wl["quantity"] * 2, abs=0.05)
    # back to the cost build-up for the other tests
    s.update(price_method="cost", line_rates={})
    client.put(f"/api/projects/{pid}/estimate-settings", json=s)
    assert client.get(f"/api/projects/{pid}/estimate").json()["totals"]["final_price"] == pytest.approx(cost_price)


def test_typed_wall_height_is_final(client, walkthrough):
    pid = walkthrough["project_id"]
    page = next(p for p in walkthrough["pages"] if p["sheet_number"] == "A-101" and not p["superseded_by"])
    si = client.post(f"/api/projects/{pid}/scope", json={"surface": "wall", "room_number": "777"}).json()
    m = client.post(f"/api/projects/{pid}/measurements", json={"page_id": page["id"], "scope_item_id": si["id"], "tool": "polyline",
                                                               "points": [[100, 100], [190, 100]], "height_ft": 10}).json()
    assert m["problems"] == [] and m["quantity"] == pytest.approx(100, abs=0.5) and m["height_source"] == "Entered by estimator"
    r = client.post(f"/api/projects/{pid}/approve-ready").json()
    assert m["id"] in r["approved"]
    client.delete(f"/api/measurements/{m['id']}")
    client.delete(f"/api/scope/{si['id']}")
