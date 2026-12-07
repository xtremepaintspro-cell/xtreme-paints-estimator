"""Hand-checked estimate math."""
import copy
from decimal import Decimal

import pytest

from app import estimate

PB = [
    {"record_type": "material", "code": "PRIM", "description": "Primer", "manufacturer": "M", "category": "primer",
     "package_size": 5, "package_price": 100.0, "coverage_sf_per_gal": 400, "price_source": "t", "effective_date": "2026-01-01", "is_quote": 0},
    {"record_type": "material", "code": "PRIM", "description": "Primer", "manufacturer": "M", "category": "primer",
     "package_size": 1, "package_price": 25.0, "coverage_sf_per_gal": 400, "price_source": "t", "effective_date": "2026-01-01", "is_quote": 0},
    {"record_type": "material", "code": "FIN", "description": "Finish", "manufacturer": "M", "category": "finish",
     "package_size": 5, "package_price": 150.0, "coverage_sf_per_gal": 350, "price_source": "t", "effective_date": "2026-01-01", "is_quote": 0},
    {"record_type": "material", "code": "FIN", "description": "Finish", "manufacturer": "M", "category": "finish",
     "package_size": 1, "package_price": 35.0, "coverage_sf_per_gal": 350, "price_source": "t", "effective_date": "2026-01-01", "is_quote": 0},
    {"record_type": "material", "code": "EPX", "description": "Epoxy", "manufacturer": "M", "category": "specialty",
     "package_size": 1, "package_price": 80.0, "coverage_sf_per_gal": 300, "price_source": "t", "effective_date": "2026-01-01", "is_quote": 0},
    {"record_type": "sundry", "code": "TAPE", "description": "Tape", "usage_basis": "sf", "usage_per_package": 400, "package_price": 6.0},
    {"record_type": "labor_rate", "code": "PAINTER", "rate": 50.0},
    {"record_type": "equipment", "code": "LIFT", "description": "Lift", "rate": 200.0},
] + [{"record_type": "production", "activity": a, "surface": "wall", "production_rate": r, "crew_size": 1}
     for a, r in (("prep", 500), ("protect", 1000), ("prime", 250), ("finish", 200), ("cleanup", 2000))]


def line(mid, q, alt="", key="k1", replaces=None, primer_code="PRIM", finish_code="FIN"):
    return {"measurement_id": mid, "scope_item_id": mid, "label": f"L{mid}", "quantity": q, "unit": "SF", "basis": "calibrated",
            "basis_note": "", "height_ft": 10, "height_basis": "explicit", "height_source": "", "length_ft": q / 10, "area_sf": None,
            "deductions": [], "sf_per_unit": None, "faces_per_unit": 1, "sheet": "A-101", "pdf_page": 1, "surface": "wall",
            "room_number": "101", "room_name": "X", "elevation": "All", "finish_tag": "PT-1", "alternate": alt,
            "alt_replaces": replaces or [], "extract_key": key, "product": "Finish", "manufacturer": "M", "color_code": "C1",
            "color_name": "White", "sheen": "EG-SHEL", "primer": "1 coat Primer", "finish_coats": 2,
            "primer_code": primer_code, "finish_code": finish_code, "substrate": "Gypsum board"}


def settings(**kw):
    s = copy.deepcopy(estimate.DEFAULT_SETTINGS)
    s["price_method"] = "cost"
    s.update(waste_pct=10, tax_pct=10, tax_applies_to="materials", overhead_pct=10, contingency_pct=5, markup_pct=20,
             target_margin_pct=20, pricing_mode="markup", mobilization=500, travel_trips=2, travel_cost_per_trip=50,
             equipment=[{"code": "LIFT", "days": 2}], night_work=False, allowances=[], overrides=[])
    s.update(kw)
    return s


def run(lines, **kw):
    return estimate.compute({"settings": settings(**kw), "lines": lines, "pricebook": PB})


def test_best_packages_cheapest_combination():
    pk, cost = estimate.best_packages(Decimal("6.1"), [(Decimal(5), Decimal(100)), (Decimal(1), Decimal(25))])
    assert cost == Decimal("150.00")          # 5 + 1 + 1 (150) beats 2x5 (200)
    pk, cost = estimate.best_packages(Decimal("8.5"), [(Decimal(5), Decimal(100)), (Decimal(1), Decimal(25))])
    assert cost == Decimal("200.00")          # 2x5 (200) beats 5 + 4x1 (200, more packages)
    assert pk == [{"size_gal": 5.0, "count": 2, "unit_price": 100.0, "extended": 200.0}]


def test_full_buildup_by_hand():
    r = run([line(1, 1000)])
    # primer: 1000 SF x 1 coat / 400 x 1.10 = 2.75 gal -> 3 x 1 gal = 75.00
    # finish: 1000 x 2 / 350 x 1.10 = 6.2857 gal -> 5 + 2x1 = 220.00
    mats = {m["code"]: m for m in r["materials"]}
    assert mats["PRIM"]["gallons"] == 2.75 and mats["PRIM"]["cost"] == 75.0
    assert mats["FIN"]["gallons"] == 6.29 and mats["FIN"]["cost"] == 220.0
    # sundries: ceil(1000/400)=3 rolls x 6 = 18
    assert r["base"]["sundry_cost"] == 18.0
    # labor hrs: 1000/500 + 1000/1000 + 1000/250 + 2*1000/200 + 1000/2000 = 2+1+4+10+0.5 = 17.5 h x 50 = 875
    assert r["totals"]["labor_hours"] == 17.5 and r["base"]["labor"] == 875.0
    # tax 10% x (295 + 18) = 31.30 ; equipment 2 x 200 = 400 ; mob 500 ; travel 100
    assert r["base"]["tax"] == 31.3
    direct = 295 + 18 + 31.30 + 875 + 400 + 500 + 100
    assert r["totals"]["direct"] == pytest.approx(direct)
    overhead = round(direct * 0.10, 2)
    contingency = round((direct + overhead) * 0.05, 2)
    cost = direct + overhead + contingency
    assert r["totals"]["cost"] == pytest.approx(cost)
    assert r["totals"]["final_price"] == pytest.approx(round(cost * 1.2, 2))
    assert r["totals"]["price_if_margin"] == pytest.approx(round(cost / 0.8, 2))
    assert r["totals"]["gross_margin_pct"] == pytest.approx(16.67, abs=0.01)


def test_markup_and_margin_are_different_options():
    a = run([line(1, 1000)], pricing_mode="markup", markup_pct=25)
    b = run([line(1, 1000)], pricing_mode="margin", target_margin_pct=25)
    assert a["totals"]["cost"] == b["totals"]["cost"]
    assert b["totals"]["final_price"] > a["totals"]["final_price"]
    assert b["totals"]["gross_margin_pct"] == pytest.approx(25.0, abs=0.01)
    assert a["totals"]["markup_on_cost_pct"] == pytest.approx(25.0, abs=0.01)


def test_bid_types():
    std = run([line(1, 1000)])
    mbo = run([line(1, 1000)], bid_type="material_by_owner")
    lab = run([line(1, 1000)], bid_type="labor_only")
    assert mbo["base"]["paint_cost"] == 0 and mbo["base"]["sundry_cost"] == 18.0
    assert lab["base"]["paint_cost"] == 0 and lab["base"]["sundry_cost"] == 0 and lab["base"]["tax"] == 0
    assert mbo["materials"][0]["gallons"] > 0  # order list still produced for the owner
    assert std["totals"]["final_price"] > mbo["totals"]["final_price"] > lab["totals"]["final_price"]


def test_night_premium_and_overrides_with_reason():
    n = run([line(1, 1000)], night_work=True, night_premium_pct=20)
    assert n["base"]["night_premium"] == 175.0
    o = run([line(1, 1000)], overrides=[{"target": "labor_hours:1", "value": 20, "reason": "tight access"},
                                         {"target": "final_price", "value": 5000, "reason": "match budget"},
                                         {"target": "labor_hours:1", "value": 99, "reason": ""}])
    assert o["lines"][0]["labor_hours"] == 20 and o["base"]["labor"] == 1000.0
    assert o["totals"]["final_price"] == 5000.0
    assert any("match budget" in s["label"] for s in o["steps"])


def test_alternate_priced_as_net_add_over_replaced_work():
    base = line(1, 1000, key="base-106")
    alt = line(2, 1000, alt="ALT-1", key="alt-106", replaces=["base-106"], finish_code="EPX")
    r = run([base, alt])
    a = r["alternates"][0]
    assert a["net_price"] == pytest.approx(round(a["add_price"] - a["replaced_price"], 2))
    # alternate lines are not in the base bid
    assert run([base])["totals"]["final_price"] == r["totals"]["final_price"]


def test_missing_price_data_is_reported_not_zeroed_silently():
    r = run([line(1, 1000, finish_code="")])
    assert any("no price-book product" in w for w in r["warnings"])
    bad = line(2, 500)
    bad["finish_coats"] = None
    r = run([bad])
    assert any("finish coats unknown" in w for w in r["warnings"])


def test_allowances_added_after_markup():
    a = run([line(1, 1000)])
    b = run([line(1, 1000)], allowances=[{"description": "Touch-up", "amount": 1000}])
    assert b["totals"]["final_price"] == pytest.approx(a["totals"]["final_price"] + 1000)
