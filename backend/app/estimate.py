"""Deterministic estimating engine. Pure functions over a frozen input snapshot so a saved revision always
reproduces the same numbers, whatever happens to the live price book later.

Money uses Decimal rounded half-up to cents.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import re
from decimal import ROUND_HALF_UP, Decimal

from . import db, pricebook, proposal

D = Decimal
CENT = D("0.01")

DEFAULT_SETTINGS = {
    "bid_type": "standard",            # standard | labor_only | material_by_owner | material_by_gc
    "price_method": "unit",            # unit: quantity x your unit price ($/SF, $/EA, $/LF) | cost: labor + material build-up
    "unit_rates": {k: None for k in ("wall", "ceiling", "door", "frame", "trim", "exterior_wall", "exposed_structure", "specialty")},
    "line_rates": {},                  # {measurement_id: rate} overrides the unit rate for one line
    "default_coverage_sf_per_gal": 350.0,   # gallons estimate when no price-book product is selected
    "pricing_mode": "markup",          # markup | margin
    "markup_pct": 20.0,
    "target_margin_pct": 18.0,
    "overhead_pct": 10.0,
    "contingency_pct": 3.0,
    "waste_pct": 10.0,
    "tax_pct": 8.25,
    "tax_applies_to": "materials",     # materials | materials_and_equipment | none
    "labor_rate_code": "PAINTER",
    "night_work": False,
    "night_premium_pct": 15.0,
    "mobilization": 750.0,
    "travel_trips": 0,
    "travel_cost_per_trip": 0.0,
    "equipment": [{"code": "LIFT-SCISSOR-19", "days": 3}],
    "allowances": [],                  # [{description, amount}]
    "overrides": [],                   # [{target: final_price | labor_hours:<measurement_id> | material_package_price:<code>:<size>, value, reason}]
    "inclusions": [
        "Surface preparation, priming and finish coats as listed in the scope below",
        "Masking and protection of adjacent finishes, daily cleanup of painting debris",
        "Touch-up of our work at substantial completion (one mobilization)",
    ],
    "exclusions": [
        "Factory-finished, prefinished or shop-finished items unless listed",
        "Work by other trades, patching of damaged substrates beyond minor fill",
        "Wallcovering, flooring coatings, fireproofing and intumescent coatings unless listed",
        "Night, weekend or overtime work unless listed",
        "Permits, bonds and fees",
    ],
    "qualifications": ["Price based on documents listed and addenda received through the bid date."],
    "proposal_valid_days": 30,
    "proposal": {},                    # per-project proposal fields and section overrides (see proposal.py)
    "company": {"name": "Xtreme Paints LLC", "tagline": "Commercial Painting Contractor", "phone": "", "email": "",
                "license": "", "address": ""},
}

ACTIVITIES = ["prep", "protect", "prime", "finish", "cleanup"]


def money(x) -> Decimal:
    return D(str(x)).quantize(CENT, rounding=ROUND_HALF_UP)


def qty(x, places="0.01") -> Decimal:
    return D(str(x)).quantize(D(places), rounding=ROUND_HALF_UP)


def default_unit_rates() -> dict:
    """Company-wide unit prices: new projects start with these."""
    row = db.q1("SELECT data FROM app_settings WHERE key='unit_rates'")
    out = copy.deepcopy(DEFAULT_SETTINGS["unit_rates"])
    if row and isinstance(row["data"], dict):
        out.update({k: v for k, v in row["data"].items() if k in out})
    return out


def save_default_unit_rates(rates: dict) -> dict:
    cur = default_unit_rates()
    for k, v in (rates or {}).items():
        if k in cur:
            cur[k] = None if v in (None, "") else float(v)
    if db.q1("SELECT 1 FROM app_settings WHERE key='unit_rates'"):
        db.execute("UPDATE app_settings SET data=? WHERE key='unit_rates'", (json.dumps(cur),))
    else:
        db.execute("INSERT INTO app_settings (key, data) VALUES ('unit_rates', ?)", (json.dumps(cur),))
    return cur


def get_settings(project_id: int) -> dict:
    row = db.q1("SELECT data FROM estimate_settings WHERE project_id=?", (project_id,))
    s = copy.deepcopy(DEFAULT_SETTINGS)
    s["unit_rates"] = default_unit_rates()
    if row:
        s.update(row["data"])
    return s


def save_settings(project_id: int, data: dict) -> dict:
    s = get_settings(project_id)
    for k, v in data.items():
        if k in DEFAULT_SETTINGS:
            s[k] = v
    for o in s.get("overrides", []):
        if not (o.get("reason") or "").strip():
            raise ValueError(f"Override '{o.get('target')}' needs a reason.")
    if db.q1("SELECT 1 FROM estimate_settings WHERE project_id=?", (project_id,)):
        db.execute("UPDATE estimate_settings SET data=? WHERE project_id=?", (json.dumps(s), project_id))
    else:
        db.execute("INSERT INTO estimate_settings (project_id, data) VALUES (?,?)", (project_id, json.dumps(s)))
    return s


# ------------------------------------------------------------------ inputs snapshot

def build_inputs(project_id: int, statuses: tuple = ("approved",)) -> dict:
    proj = db.get("projects", project_id)
    settings = get_settings(project_id)
    items = {s["id"]: s for s in db.q("SELECT * FROM scope_items WHERE project_id=?", (project_id,))}
    by_key = {s["extract_key"]: s for s in items.values() if s["extract_key"]}
    meas = db.q("""SELECT m.*, p.sheet_number, p.pdf_page_number FROM measurements m LEFT JOIN pages p ON p.id=m.page_id
                   WHERE m.project_id=? AND m.status IN (%s) ORDER BY m.id""" % ",".join("?" * len(statuses)),
                (project_id, *statuses))
    lines = []
    measured_items = set()
    for m in meas:
        si = items.get(m["scope_item_id"])
        if not si or not si["in_scope"]:
            continue
        measured_items.add(si["id"])
        lines.append(_line(m, si, inherited=False))
    # alternates "in lieu of" a base item inherit that item's approved quantities when not measured themselves
    for si in items.values():
        if si["alternate"] and si["in_scope"] and si["id"] not in measured_items:
            for key in si["alt_replaces"] or []:
                base = by_key.get(key)
                if not base:
                    continue
                for m in meas:
                    if m["scope_item_id"] == base["id"]:
                        lines.append(_line(m, si, inherited=True))
    return {
        "project": {"id": proj["id"], "name": proj["name"], "client": proj["client"], "gc": proj["gc"],
                    "address": proj["address"], "bid_date": proj["bid_date"]},
        "settings": settings,
        "proposal": proposal.resolve(settings),
        "lines": lines,
        "pricebook": pricebook.current_items(),
        "documents": [{"filename": d["filename"], "uploaded_at": d["uploaded_at"]} for d in
                      db.q("SELECT filename, uploaded_at FROM documents WHERE project_id=? ORDER BY upload_seq", (project_id,))],
        "sheets": [{"sheet": p["sheet_number"], "title": p["title"], "revision": p["revision"], "date": p["rev_date"]} for p in
                   db.q("SELECT sheet_number, title, revision, rev_date FROM pages WHERE project_id=? AND superseded_by IS NULL AND duplicate_of IS NULL AND sheet_number<>'' ORDER BY sheet_number", (project_id,))],
    }


def _line(m: dict, si: dict, inherited: bool) -> dict:
    return {
        "measurement_id": m["id"], "scope_item_id": si["id"], "inherited_from_base": inherited,
        "label": m["label"] if not inherited else f"{m['label']} -> {si['alternate']} {si['finish_tag']}",
        "quantity": m["quantity"], "unit": m["unit"], "basis": m["basis"], "basis_note": m["basis_note"],
        "height_ft": m["height_ft"], "height_basis": m["height_basis"], "height_source": m["height_source"],
        "segments": [sg for sg in (m.get("segments") or []) if sg.get("basis") != "default"],
        "length_ft": m["length_ft"], "area_sf": m["area_sf"], "deductions": m["deductions"],
        "sf_per_unit": m["sf_per_unit"], "faces_per_unit": m["faces_per_unit"],
        "sheet": m.get("sheet_number") or "", "pdf_page": m.get("pdf_page_number"),
        "surface": si["surface"], "room_number": si["room_number"], "room_name": si["room_name"],
        "elevation": si["elevation"], "finish_tag": si["finish_tag"], "alternate": si["alternate"],
        "alt_replaces": si["alt_replaces"] or [], "extract_key": si["extract_key"],
        "product": si["product"], "manufacturer": si["manufacturer"], "color_code": si["color_code"],
        "color_name": si["color_name"], "sheen": si["sheen"], "primer": si["primer"], "finish_coats": si["finish_coats"],
        "primer_code": si["primer_product_code"], "finish_code": si["finish_product_code"], "substrate": si["substrate"],
    }


def inputs_hash(inputs: dict) -> str:
    return hashlib.sha256(json.dumps(inputs, sort_keys=True, default=str).encode()).hexdigest()[:16]


# ------------------------------------------------------------------ calculation

def best_packages(gallons: Decimal, packages: list[tuple[Decimal, Decimal]]) -> tuple[list[dict], Decimal]:
    """Cheapest combination of package sizes covering `gallons` (ties -> fewer packages).
    packages: [(size_gal, price)]. Returns ([{size, count, price, extended}], total_cost)."""
    if gallons <= 0 or not packages:
        return [], D("0")
    pk = sorted(packages, key=lambda x: -x[0])
    best = None

    def rec(i, remaining, chosen):
        nonlocal best
        if remaining <= 0:
            cost = sum(c * p for (s, p), c in zip(pk, chosen + [0] * (len(pk) - len(chosen))))
            n = sum(chosen)
            if best is None or (cost, n) < (best[0], best[1]):
                best = (cost, n, chosen + [0] * (len(pk) - len(chosen)))
            return
        if i == len(pk):
            return
        size, price = pk[i]
        max_n = int(math.ceil(remaining / size))
        if i == len(pk) - 1:
            rec(i + 1, remaining - max_n * size, chosen + [max_n])
            return
        for n in range(max_n, -1, -1):
            rec(i + 1, remaining - n * size, chosen + [n])

    rec(0, gallons, [])
    out = []
    for (size, price), n in zip(pk, best[2]):
        if n:
            out.append({"size_gal": float(size), "count": n, "unit_price": float(price), "extended": float(money(price * n))})
    return out, money(best[0])


def _primer_coats(primer: str) -> int:
    if not primer or primer.lower().startswith("none"):
        return 0
    m = re.match(r"\s*(\d+)", primer)
    return int(m.group(1)) if m else 1


def compute(inputs: dict) -> dict:
    s = inputs["settings"]
    pb = inputs["pricebook"]
    warnings: list[str] = []
    overrides = {o["target"]: o for o in s.get("overrides", []) if (o.get("reason") or "").strip()}

    mats: dict[str, dict] = {}
    for r in pb:
        if r["record_type"] == "material":
            m = mats.setdefault(r["code"], {"code": r["code"], "description": r["description"], "manufacturer": r["manufacturer"],
                                            "coverage": r["coverage_sf_per_gal"], "packages": [], "source": r["price_source"],
                                            "effective_date": r["effective_date"], "is_quote": r["is_quote"]})
            price = r["package_price"]
            ov = overrides.get(f"material_package_price:{r['code']}:{r['package_size']:g}")
            if ov:
                price = float(ov["value"])
            m["packages"].append((D(str(r["package_size"])), D(str(price))))
    prod = {(r["activity"], r["surface"]): r for r in pb if r["record_type"] == "production"}
    labor_rates = {r["code"]: r for r in pb if r["record_type"] == "labor_rate"}
    sundries = [r for r in pb if r["record_type"] == "sundry"]
    equip = {r["code"]: r for r in pb if r["record_type"] == "equipment"}

    rate_row = labor_rates.get(s["labor_rate_code"])
    if not rate_row:
        warnings.append(f"Labor rate '{s['labor_rate_code']}' is not in the price book - labor priced at $0.")
    labor_rate = D(str(rate_row["rate"])) if rate_row else D("0")
    waste = D(str(s["waste_pct"])) / 100
    bid_type = s["bid_type"]
    paint_by_us = bid_type == "standard"
    sundries_by_us = bid_type != "labor_only"

    # ---------------- per line quantities, gallons, hours
    calc_lines = []
    for ln in inputs["lines"]:
        q = D(str(ln["quantity"] or 0))
        unit = ln["unit"]
        if unit == "SF":
            sf = q
        else:
            sf = q * D(str(ln["sf_per_unit"] or 0))
            if not ln["sf_per_unit"]:
                warnings.append(f"{ln['label']}: no SF conversion for {unit}; material not calculated.")
        coats = ln["finish_coats"]
        if coats is None:
            warnings.append(f"{ln['label']}: number of finish coats unknown - finish material and labor not calculated.")
            coats = 0
        pcoats = _primer_coats(ln["primer"])
        cl = {**ln, "material_sf": float(qty(sf)), "coats": coats, "primer_coats": pcoats,
              "primer_gal": 0.0, "finish_gal": 0.0, "hours": {}, "warnings": []}
        for kind, code, n in (("primer", ln["primer_code"], pcoats), ("finish", ln["finish_code"], coats)):
            if n == 0:
                continue
            mat = mats.get(code or "")
            if not mat:
                cov = D(str(s.get("default_coverage_sf_per_gal") or 350))
                cl[f"{kind}_gal"] = float(qty(sf * n / cov * (1 + waste), "0.001"))
                cl["gal_estimated"] = True       # typical coverage, no product picked: quantity only, not priced
                if s.get("price_method") == "cost":
                    msg = f"{ln['label']}: no price-book product selected for {kind} ({ln['primer'] if kind == 'primer' else ln['product']})."
                    cl["warnings"].append(msg)
                    warnings.append(msg)
                continue
            gal = sf * n / D(str(mat["coverage"])) * (1 + waste)
            cl[f"{kind}_gal"] = float(qty(gal, "0.001"))
        hours = D("0")
        steps = [("prep", 1), ("protect", 1), ("prime", pcoats), ("finish", coats), ("cleanup", 1)]
        for act, n in steps:
            if n == 0:
                continue
            r = prod.get((act, ln["surface"]))
            if not r:
                if act in ("prep", "prime", "finish") and s.get("price_method") == "cost":
                    msg = f"{ln['label']}: no production rate for {act} on {ln['surface']}."
                    cl["warnings"].append(msg)
                    warnings.append(msg)
                continue
            h = q * n / D(str(r["production_rate"])) * D(str(r["crew_size"] or 1))
            cl["hours"][act] = float(qty(h))
            hours += qty(h)
        ov = overrides.get(f"labor_hours:{ln['measurement_id']}")
        cl["computed_hours"] = float(hours)
        if ov:
            hours = qty(D(str(ov["value"])))
            cl["override"] = {"labor_hours": float(hours), "reason": ov["reason"]}
        cl["labor_hours"] = float(hours)
        calc_lines.append(cl)

    def price_subset(lines: list[dict], fixed: bool) -> dict:
        # materials grouped by product + color + sheen for ordering and package rounding
        groups: dict[tuple, dict] = {}
        for cl in lines:
            for kind in ("primer", "finish"):
                gal = cl[f"{kind}_gal"]
                code = cl[f"{kind}_code"]
                if not gal or code not in mats or cl.get("gal_estimated") and code not in mats:
                    continue
                if kind == "primer":
                    key = (code, "", "")
                else:
                    key = (code, cl["color_code"] or cl["color_name"], cl["sheen"])
                g = groups.setdefault(key, {"code": code, "description": mats[code]["description"],
                                            "manufacturer": mats[code]["manufacturer"], "kind": kind,
                                            "color_code": cl["color_code"] if kind == "finish" else "",
                                            "color_name": cl["color_name"] if kind == "finish" else "",
                                            "sheen": cl["sheen"] if kind == "finish" else "", "gallons": D("0"),
                                            "lines": [], "price_source": mats[code]["source"],
                                            "effective_date": mats[code]["effective_date"]})
                g["gallons"] += D(str(gal))
                g["lines"].append(cl["measurement_id"])
        order = []
        paint_cost = D("0")
        for key, g in sorted(groups.items(), key=lambda kv: (kv[1]["kind"] != "primer", kv[0])):
            pk, cost = best_packages(g["gallons"], mats[g["code"]]["packages"])
            purchased = sum(D(str(p["size_gal"])) * p["count"] for p in pk)
            g.update(gallons=float(qty(g["gallons"], "0.01")), packages=pk, purchased_gal=float(purchased),
                     cost=float(cost), included=paint_by_us)
            order.append(g)
            if paint_by_us:
                paint_cost += cost
        # sundries
        basis = {"sf": sum(D(str(cl["material_sf"])) for cl in lines),
                 "lf": sum(D(str(cl["quantity"] or 0)) for cl in lines if cl["unit"] == "LF"),
                 "ea": sum(D(str(cl["quantity"] or 0)) for cl in lines if cl["unit"] == "EA")}
        sund = []
        sund_cost = D("0")
        for r in sundries:
            b = basis.get(r["usage_basis"], D("0"))
            if b <= 0:
                continue
            n = int(math.ceil(b / D(str(r["usage_per_package"]))))
            ext = money(D(str(r["package_price"])) * n)
            sund.append({"code": r["code"], "description": r["description"], "basis": r["usage_basis"],
                         "basis_qty": float(qty(b)), "per_package": r["usage_per_package"], "packages": n,
                         "unit_price": r["package_price"], "extended": float(ext), "included": sundries_by_us})
            if sundries_by_us:
                sund_cost += ext
        # labor
        hours = sum(D(str(cl["labor_hours"])) for cl in lines)
        labor = money(hours * labor_rate)
        night = money(labor * D(str(s["night_premium_pct"])) / 100) if s.get("night_work") else D("0")
        # equipment / fixed
        eq_rows = []
        eq_cost = D("0")
        mob = travel = D("0")
        if fixed:
            for e in s.get("equipment", []):
                r = equip.get(e.get("code"))
                rate = D(str(e["rate"])) if e.get("rate") not in (None, "") else (D(str(r["rate"])) if r else None)
                if rate is None:
                    warnings.append(f"Equipment '{e.get('code')}' has no rate.")
                    continue
                ext = money(rate * D(str(e.get("days") or 0)))
                eq_rows.append({"code": e.get("code"), "description": r["description"] if r else e.get("description", ""),
                                "days": e.get("days"), "rate": float(rate), "extended": float(ext)})
                eq_cost += ext
            mob = money(s.get("mobilization") or 0)
            travel = money(D(str(s.get("travel_trips") or 0)) * D(str(s.get("travel_cost_per_trip") or 0)))
        tax_base = D("0")
        if s["tax_applies_to"] in ("materials", "materials_and_equipment"):
            tax_base = paint_cost + sund_cost
            if s["tax_applies_to"] == "materials_and_equipment":
                tax_base += eq_cost
        tax = money(tax_base * D(str(s["tax_pct"])) / 100)
        direct = paint_cost + sund_cost + tax + labor + night + eq_cost + mob + travel
        overhead = money(direct * D(str(s["overhead_pct"])) / 100)
        contingency = money((direct + overhead) * D(str(s["contingency_pct"])) / 100)
        cost = direct + overhead + contingency
        markup = D(str(s["markup_pct"])) / 100
        margin = D(str(s["target_margin_pct"])) / 100
        price_markup = money(cost * (1 + markup))
        price_margin = money(cost / (1 - margin)) if margin < 1 else D("0")
        price = price_markup if s["pricing_mode"] == "markup" else price_margin
        return {"order": order, "sundries": sund, "equipment": eq_rows, "hours": float(hours),
                "paint_cost": float(paint_cost), "sundry_cost": float(sund_cost), "tax_base": float(tax_base),
                "tax": float(tax), "labor": float(labor), "night_premium": float(night), "equipment_cost": float(eq_cost),
                "mobilization": float(mob), "travel": float(travel), "direct": float(direct), "overhead": float(overhead),
                "contingency": float(contingency), "cost": float(cost), "price_markup": float(price_markup),
                "price_margin": float(price_margin), "price": float(price)}

    base_lines = [cl for cl in calc_lines if not cl["alternate"]]
    base = price_subset(base_lines, fixed=True)

    # allocate material cost to lines for the internal breakdown
    for cl in calc_lines:
        cl["material_cost"] = 0.0
    for g in base["order"]:
        per_gal = D(str(g["cost"])) / D(str(g["gallons"])) if g["gallons"] else D("0")
        for cl in base_lines:
            if cl["measurement_id"] in g["lines"] and g["included"]:
                gal = cl["primer_gal"] if g["kind"] == "primer" else cl["finish_gal"]
                cl["material_cost"] = float(money(D(str(cl["material_cost"])) + D(str(gal)) * per_gal))
    for cl in calc_lines:
        cl["labor_cost"] = float(money(D(str(cl["labor_hours"])) * labor_rate))

    # alternates: price the alternate lines, minus the base lines they replace ("in lieu of")
    alts = []
    for alt in sorted({cl["alternate"] for cl in calc_lines if cl["alternate"]}):
        a_lines = [cl for cl in calc_lines if cl["alternate"] == alt]
        replaced_keys = {k for cl in a_lines for k in cl["alt_replaces"]}
        r_lines = [cl for cl in base_lines if cl["extract_key"] in replaced_keys]
        add = price_subset(a_lines, fixed=False)
        ded = price_subset(r_lines, fixed=False) if r_lines else None
        net = money(D(str(add["price"])) - (D(str(ded["price"])) if ded else D("0")))
        alts.append({"alternate": alt, "description": "; ".join(sorted({f"{cl['label']}" for cl in a_lines})),
                     "add_price": add["price"], "replaced_price": ded["price"] if ded else 0.0, "net_price": float(net),
                     "detail": add, "replaced_detail": ded,
                     "calc": f"{alt} = price of alternate work ${add['price']:,.2f}" + (f" - price of base work it replaces ${ded['price']:,.2f}" if ded else "") + f" = ${float(net):,.2f}"})

    # ---------------- unit pricing: quantity x your price per SF / EA / LF
    unit_mode = s.get("price_method", "unit") == "unit"
    rates = s.get("unit_rates") or {}
    line_rates = {str(k): v for k, v in (s.get("line_rates") or {}).items() if v not in (None, "")}
    missing_rates = set()
    for cl in calc_lines:
        r = line_rates.get(str(cl["measurement_id"]))
        src = "line"
        if r is None:
            r, src = rates.get(cl["surface"]), "surface"
        cl["unit_rate"] = float(r) if r not in (None, "") else None
        cl["unit_rate_source"] = src if cl["unit_rate"] is not None else ""
        cl["unit_total"] = float(money(D(str(cl["quantity"] or 0)) * D(str(cl["unit_rate"])))) if cl["unit_rate"] is not None else 0.0
        if cl["unit_rate"] is None:
            missing_rates.add(f"{cl['surface'].replace('_', ' ')} ({cl['unit']})")
    unit_base = sum(D(str(cl["unit_total"])) for cl in base_lines)
    if unit_mode:
        for m in sorted(missing_rates):
            warnings.append(f"No unit price for {m}: enter it in Estimate > Takeoff & unit prices.")
        by = {cl["measurement_id"]: cl for cl in calc_lines}
        for a in alts:
            a_lines = [cl for cl in calc_lines if cl["alternate"] == a["alternate"]]
            keys = {k for cl in a_lines for k in cl["alt_replaces"]}
            add_u = sum(D(str(cl["unit_total"])) for cl in a_lines)
            ded_u = sum(D(str(cl["unit_total"])) for cl in base_lines if cl["extract_key"] in keys)
            a.update(add_price=float(add_u), replaced_price=float(ded_u), net_price=float(money(add_u - ded_u)),
                     calc=f"{a['alternate']} = alternate work at unit prices ${float(add_u):,.2f}" +
                          (f" - base work it replaces ${float(ded_u):,.2f}" if ded_u else "") + f" = ${float(add_u - ded_u):,.2f}")
        base["price"] = float(money(unit_base))

    allowances = [{"description": a.get("description", ""), "amount": float(money(a.get("amount") or 0))} for a in s.get("allowances", [])]
    allow_total = sum(D(str(a["amount"])) for a in allowances)
    subtotal = D(str(base["price"])) + allow_total
    final = subtotal
    final_override = overrides.get("final_price")
    if final_override:
        final = money(D(str(final_override["value"])))
    profit = D(str(base["price"])) - D(str(base["cost"]))
    eff_margin = (profit / D(str(base["price"])) * 100) if base["price"] else D("0")
    eff_markup = (profit / D(str(base["cost"])) * 100) if base["cost"] else D("0")

    unit_steps = []
    if unit_mode:
        groups: dict[tuple, list] = {}
        for cl in base_lines:
            groups.setdefault((cl["surface"], cl["unit"], cl["unit_rate"]), []).append(cl)
        for (surf, unit, rate), cls in sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][1], kv[0][2] or 0)):
            q = sum(D(str(c["quantity"] or 0)) for c in cls)
            tot = sum(D(str(c["unit_total"])) for c in cls)
            rate_txt = f"${rate:,.2f}/{unit}" if rate is not None else "NO PRICE"
            unit_steps.append((f"{surf.replace('_', ' ').title()}: {float(q):,.0f} {unit} x {rate_txt} ({len(cls)} line{'s' if len(cls) != 1 else ''})", float(tot)))
        unit_steps.append(("= Unit-price subtotal", float(unit_base)))
    steps = unit_steps if unit_mode else []
    steps += [] if unit_mode else [
        ("Paint materials (primer + finish, rounded to packages)" + ("" if paint_by_us else f" - EXCLUDED: {bid_type.replace('_', ' ')}"), base["paint_cost"]),
        ("Sundries / consumables" + ("" if sundries_by_us else " - EXCLUDED: labor only"), base["sundry_cost"]),
        (f"Sales tax {s['tax_pct']}% on ${base['tax_base']:,.2f} ({s['tax_applies_to'].replace('_', ' ')})", base["tax"]),
        (f"Labor {base['hours']:,.2f} hr x ${float(labor_rate):,.2f}/hr ({s['labor_rate_code']})", base["labor"]),
        (f"Night-work premium {s['night_premium_pct']}% of labor" if s.get("night_work") else "Night-work premium (not applied)", base["night_premium"]),
        ("Equipment / lifts", base["equipment_cost"]),
        ("Mobilization", base["mobilization"]),
        (f"Travel {s.get('travel_trips', 0)} trips x ${float(s.get('travel_cost_per_trip') or 0):,.2f}", base["travel"]),
        ("= Direct cost", base["direct"]),
        (f"Overhead {s['overhead_pct']}% x direct cost", base["overhead"]),
        (f"Contingency {s['contingency_pct']}% x (direct + overhead)", base["contingency"]),
        ("= Total cost", base["cost"]),
    ]
    if unit_mode:
        pass
    elif s["pricing_mode"] == "markup":
        steps.append((f"Price = cost x (1 + {s['markup_pct']}% markup)", base["price_markup"]))
    else:
        steps.append((f"Price = cost / (1 - {s['target_margin_pct']}% target gross margin)", base["price_margin"]))
    if not unit_mode:
        steps.append((f"Profit (price - cost); gross margin {float(eff_margin):.2f}%, markup on cost {float(eff_markup):.2f}%", float(money(profit))))
    for a in allowances:
        steps.append((f"Allowance: {a['description']}", a["amount"]))
    if final_override:
        steps.append((f"Manual final price override (was ${float(subtotal):,.2f}) - reason: {final_override['reason']}", float(final)))
    steps.append(("= BASE BID", float(final)))

    return {
        "lines": calc_lines, "materials": base["order"], "sundries": base["sundries"], "equipment": base["equipment"],
        "base": base, "alternates": alts, "allowances": allowances,
        "totals": {"direct": base["direct"], "cost": base["cost"], "price_before_allowances": base["price"],
                   "allowances": float(allow_total), "final_price": float(final), "profit": float(money(profit)),
                   "gross_margin_pct": float(qty(eff_margin)), "markup_on_cost_pct": float(qty(eff_markup)),
                   "price_if_markup": base["price_markup"], "price_if_margin": base["price_margin"],
                   "labor_hours": base["hours"], "pricing_mode": s["pricing_mode"], "bid_type": bid_type,
                   "price_method": "unit" if unit_mode else "cost", "unit_subtotal": float(money(unit_base)),
                   "gallons": float(qty(sum(D(str(cl["primer_gal"])) + D(str(cl["finish_gal"])) for cl in base_lines), "0.1"))},
        "steps": [{"label": l, "amount": float(money(a))} for l, a in steps],
        "warnings": sorted(set(warnings)),
        "overrides_applied": [o for o in s.get("overrides", []) if (o.get("reason") or "").strip()],
    }


def live_estimate(project_id: int) -> dict:
    inputs = build_inputs(project_id)
    res = compute(inputs)
    res["inputs_hash"] = inputs_hash(inputs)
    return res
