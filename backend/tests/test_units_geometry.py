import pytest

from app import geometry
from app.units import fmt_ft_in, parse_ft_in, parse_scale


def test_parse_feet_inches():
    assert parse_ft_in("9'-0\"") == 9.0
    assert parse_ft_in("12'-6\"") == 12.5
    assert parse_ft_in("22' - 11\"") == pytest.approx(22 + 11 / 12)
    assert parse_ft_in("3'-0\" X 7'-0\"") == 3.0
    assert parse_ft_in("CLG HT") is None
    assert fmt_ft_in(22 + 11 / 12) == "22'-11\""


def test_parse_scale_points_per_foot():
    s = parse_scale("SCALE: 1/8\" = 1'-0\"")[0]
    assert s["ft_per_pt"] == pytest.approx(1 / 9)          # 1/8 in = 9 pt per foot
    assert parse_scale("1/4\"=1'-0\"")[0]["ft_per_pt"] == pytest.approx(1 / 18)
    assert parse_scale("1\" = 20'")[0]["ft_per_pt"] == pytest.approx(20 / 72)


def test_polygon_math():
    sq = [[0, 0], [10, 0], [10, 10], [0, 10]]
    assert geometry.polygon_area(sq) == 100
    assert geometry.polygon_perimeter(sq) == 40
    # irregular elevation (stepped parapet) 80x18 + 20x6 = 1560
    pts = [[0, 0], [80, 0], [80, 18], [50, 18], [50, 24], [30, 24], [30, 18], [0, 18]]
    assert geometry.polygon_area(pts) == 1560


def test_calibration_and_check_dimension():
    page = {"stated_scales": [{"text": "1/8\" = 1'-0\"", "ft_per_pt": 1 / 9, "bbox": [0, 400, 50, 410]}], "nts_regions": []}
    c = geometry.calibrate([0, 0], [720, 0], 80, page, [0, 0], [0, 450], 50)
    assert c["ft_per_pt"] == pytest.approx(1 / 9)
    assert c["check_error_pct"] == 0
    assert c["stated_scale_error_pct"] == 0
    assert not geometry.blocking_warnings(c)


def test_distorted_scan_is_flagged():
    page = {"stated_scales": [], "nts_regions": [], "is_raster": 1}
    # horizontal says 9 pt/ft but the vertical dimension is stretched 5%
    c = geometry.calibrate([0, 0], [720, 0], 80, page, [0, 0], [0, 472.5], 50)
    assert c["check_error_pct"] == pytest.approx(5.0)
    assert [w["code"] for w in geometry.blocking_warnings(c)] == ["distortion"]
    # without a second dimension a scan is still warned about
    c2 = geometry.calibrate([0, 0], [720, 0], 80, page)
    assert any(w["code"] == "raster_unverified" for w in c2["warnings"])


def test_not_to_scale_view_blocks_measuring():
    page = {"stated_scales": [{"text": "1/8\" = 1'-0\"", "ft_per_pt": 1 / 9, "bbox": [0, 700, 60, 710]}],
            "nts_regions": [{"text": "SCALE: NOT TO SCALE", "bbox": [990, 275, 1100, 285]}]}
    c = geometry.calibrate([1000, 120], [1060, 120], 2.0, page)
    assert any(w["code"] == "nts" for w in geometry.blocking_warnings(c))


def test_measurement_never_invents_height_or_scale():
    m = {"tool": "polyline", "measure_kind": "wall_area", "points": [[0, 0], [90, 0]], "height_ft": None, "deductions": []}
    res = geometry.compute(m, None)
    assert res["quantity"] is None and any("calibration" in p.lower() for p in res["problems"])
    res = geometry.compute(m, {"ft_per_pt": 1 / 9, "warnings": []})
    assert res["length_ft"] == 10 and res["quantity"] is None
    assert any("height" in p.lower() for p in res["problems"])
    m["height_ft"] = 9
    m["deductions"] = [{"label": "door", "width_ft": 3, "height_ft": 7, "qty": 1}]
    assert geometry.compute(m, {"ft_per_pt": 1 / 9, "warnings": []})["quantity"] == 69.0


def test_multiple_scales_pick_viewport_calibration():
    cals = [{"id": 1, "region": None, "ft_per_pt": 1 / 9}, {"id": 2, "region": [800, 0, 1200, 600], "ft_per_pt": 1 / 18}]
    assert geometry.calibration_for_point(cals, [900, 100])["id"] == 2
    assert geometry.calibration_for_point(cals, [100, 100])["id"] == 1
