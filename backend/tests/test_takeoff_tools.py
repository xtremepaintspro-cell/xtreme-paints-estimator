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
    # an override without a source is not accepted
    bad = {**base, "segment_heights": [{"height_ft": 14, "basis": "explicit", "source": ""}]}
    assert any("Segment 1" in p for p in geometry.compute(bad, cal)["problems"])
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
