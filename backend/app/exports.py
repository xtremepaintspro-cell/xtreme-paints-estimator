"""Exports: internal takeoff/cost CSV, material order list, branded customer proposal PDF.
All exports read a saved revision (frozen inputs + results), never live data."""
from __future__ import annotations

import csv
import io
from datetime import date

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import (KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle)

BRAND = colors.HexColor("#C8102E")
INK = colors.HexColor("#1B1B1F")
GREY = colors.HexColor("#6B6B76")
LIGHT = colors.HexColor("#F3F1EE")


def _pk(pk):
    return " + ".join(f"{p['count']} x {p['size_gal']:g} gal" for p in pk) or "-"


def internal_csv(rev: dict) -> str:
    res, inp = rev["results"], rev["inputs"]
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["XTREME PAINTS ESTIMATOR - INTERNAL ESTIMATE (CONFIDENTIAL)"])
    w.writerow(["Project", inp["project"]["name"], "Revision", rev["number"], rev["label"], "Approved" if rev["approved"] else "Draft", rev["created_at"]])
    w.writerow([])
    w.writerow(["TAKEOFF AND COST BY LINE"])
    w.writerow(["measurement_id", "description", "room", "surface", "finish_tag", "alternate", "sheet", "pdf_page", "basis",
                "basis_note", "length_ft", "area_sf", "height_ft", "height_basis", "height_source", "segment_heights", "deductions_sf", "quantity",
                "unit", "material_sf", "primer_coats", "finish_coats", "primer_gal", "finish_gal", "hrs_prep", "hrs_protect",
                "hrs_prime", "hrs_finish", "hrs_cleanup", "labor_hours", "labor_override_reason", "labor_cost", "material_cost_allocated"])
    for l in res["lines"]:
        ded = sum((d.get("width_ft") or 0) * (d.get("height_ft") or 0) * (d.get("qty") or 0) for d in (l.get("deductions") or []))
        w.writerow([l["measurement_id"], l["label"], l["room_number"], l["surface"], l["finish_tag"], l["alternate"], l["sheet"],
                    l["pdf_page"], l["basis"], l["basis_note"], l["length_ft"], l["area_sf"], l["height_ft"], l["height_basis"],
                    l["height_source"], "; ".join(f"seg {sg['n']}: {sg['length_ft']} LF x {sg['height_ft']} ft ({sg['basis']}: {sg['source']})" for sg in (l.get("segments") or [])),
                    round(ded, 2), l["quantity"], l["unit"], l["material_sf"], l["primer_coats"], l["coats"],
                    l["primer_gal"], l["finish_gal"], *[l["hours"].get(a, 0) for a in ("prep", "protect", "prime", "finish", "cleanup")],
                    l["labor_hours"], (l.get("override") or {}).get("reason", ""), l["labor_cost"], l.get("material_cost", 0)])
    w.writerow([])
    w.writerow(["MATERIALS (BASE BID)"])
    w.writerow(["code", "description", "kind", "color_code", "color_name", "sheen", "gallons_needed", "packages", "purchased_gal", "cost", "included", "price_source", "effective_date"])
    for g in res["materials"]:
        w.writerow([g["code"], g["description"], g["kind"], g["color_code"], g["color_name"], g["sheen"], g["gallons"], _pk(g["packages"]),
                    g["purchased_gal"], g["cost"], "yes" if g["included"] else "no (by others)", g["price_source"], g["effective_date"]])
    w.writerow([])
    w.writerow(["SUNDRIES"])
    w.writerow(["code", "description", "basis", "basis_qty", "per_package", "packages", "unit_price", "extended", "included"])
    for s in res["sundries"]:
        w.writerow([s["code"], s["description"], s["basis"], s["basis_qty"], s["per_package"], s["packages"], s["unit_price"], s["extended"], s["included"]])
    w.writerow([])
    w.writerow(["EQUIPMENT"])
    w.writerow(["code", "description", "days", "rate", "extended"])
    for e in res["equipment"]:
        w.writerow([e["code"], e["description"], e["days"], e["rate"], e["extended"]])
    w.writerow([])
    w.writerow(["PRICE BUILD-UP"])
    for s in res["steps"]:
        w.writerow([s["label"], s["amount"]])
    t = res["totals"]
    w.writerow(["Price if markup mode", t["price_if_markup"]])
    w.writerow(["Price if target-margin mode", t["price_if_margin"]])
    w.writerow([])
    w.writerow(["ALTERNATES"])
    w.writerow(["alternate", "calculation", "net_price"])
    for a in res["alternates"]:
        w.writerow([a["alternate"], a["calc"], a["net_price"]])
    w.writerow([])
    w.writerow(["MANUAL OVERRIDES"])
    for o in res["overrides_applied"]:
        w.writerow([o["target"], o["value"], o["reason"]])
    w.writerow([])
    w.writerow(["SETTINGS"])
    for k, v in inp["settings"].items():
        if k not in ("inclusions", "exclusions", "qualifications", "company"):
            w.writerow([k, v])
    w.writerow([])
    w.writerow(["WARNINGS"])
    for x in res["warnings"]:
        w.writerow([x])
    return out.getvalue()


def materials_csv(rev: dict) -> str:
    res = rev["results"]
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["bid_part", "manufacturer", "product_code", "product", "kind", "color_code", "color_name", "sheen",
                "gallons_needed_incl_waste", "order", "purchased_gal", "est_cost", "supplied_by", "price_source", "effective_date"])
    by = {"standard": "Xtreme Paints", "labor_only": "Others (labor-only bid)", "material_by_owner": "Owner",
          "material_by_gc": "General contractor"}[rev["inputs"]["settings"]["bid_type"]]
    groups = [("BASE", res["materials"])] + [(a["alternate"], a["detail"]["order"]) for a in res["alternates"]]
    for part, mats in groups:
        for g in sorted(mats, key=lambda g: (g["manufacturer"], g["description"], g["color_code"] or g["color_name"])):
            w.writerow([part, g["manufacturer"], g["code"], g["description"], g["kind"], g["color_code"], g["color_name"], g["sheen"],
                        g["gallons"], _pk(g["packages"]), g["purchased_gal"], g["cost"], by, g["price_source"], g["effective_date"]])
    w.writerow([])
    w.writerow(["bid_part", "sundry_code", "description", "packages", "est_cost"])
    for s in res["sundries"]:
        w.writerow(["BASE", s["code"], s["description"], s["packages"], s["extended"]])
    return out.getvalue()


def _scope_rows(res: dict, alternate: str = "") -> list[list[str]]:
    """Customer-facing scope: area, surfaces, system, color - no quantities or rates."""
    seen = {}
    for l in res["lines"]:
        if (l["alternate"] or "") != alternate:
            continue
        area = f"{l['room_number']} {l['room_name'].title()}".strip() if l["room_number"] else (l["elevation"] or "General")
        surface = l["surface"].replace("_", " ").title() + ("s" if not l["surface"].endswith("s") else "")
        if l["surface"] in ("door", "frame") and l["elevation"]:
            surface = f"{l['surface'].title()} ({l['elevation']})"
        system = []
        if l["primer"] and not l["primer"].lower().startswith("none"):
            system.append(l["primer"])
        if l["coats"]:
            system.append(f"{l['coats']} finish coat{'s' if l['coats'] != 1 else ''} {l['product']}")
        color = " ".join(x for x in (l["color_code"], l["color_name"]) if x)
        key = (area, surface, l["finish_tag"])
        seen[key] = [area, surface, l["finish_tag"], "; ".join(system), color, l["sheen"].title()]
    return sorted(seen.values(), key=lambda r: (r[0], r[1]))


def proposal_pdf(rev: dict, questions: list[dict] | None = None, preview: bool = False) -> bytes:
    from . import proposal_doc
    return proposal_doc.build(rev, questions, preview=preview)


def questions_csv(rows: list[dict]) -> str:
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["#", "question", "reference", "status", "answer"])
    for i, q in enumerate(rows, 1):
        w.writerow([i, q["question"], q["reference"], q["status"], q["answer"]])
    return out.getvalue()


__all__ = ["internal_csv", "materials_csv", "proposal_pdf", "questions_csv", "date", "inch"]
