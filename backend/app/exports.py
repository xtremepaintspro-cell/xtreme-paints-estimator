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


def proposal_pdf(rev: dict, questions: list[dict] | None = None) -> bytes:
    res, inp = rev["results"], rev["inputs"]
    s = inp["settings"]
    co = s.get("company", {})
    p = inp["project"]
    buf = io.BytesIO()
    ss = getSampleStyleSheet()
    body = ParagraphStyle("b", parent=ss["Normal"], fontName="Helvetica", fontSize=9, leading=12, textColor=INK)
    small = ParagraphStyle("s", parent=body, fontSize=7.5, leading=9.5, textColor=GREY)
    h2 = ParagraphStyle("h2", parent=body, fontName="Helvetica-Bold", fontSize=11, leading=14, spaceBefore=10, spaceAfter=4, textColor=INK)
    cell = ParagraphStyle("c", parent=body, fontSize=8, leading=10)
    right = ParagraphStyle("r", parent=body, alignment=TA_RIGHT)

    def header_footer(canvas, doc):
        canvas.saveState()
        w, h = letter
        canvas.setFillColor(INK)
        canvas.rect(0, h - 70, w, 70, fill=1, stroke=0)
        canvas.setFillColor(BRAND)
        canvas.rect(0, h - 76, w, 6, fill=1, stroke=0)
        # wordmark: slanted bars + name
        canvas.setFillColor(BRAND)
        for i in range(3):
            x = 40 + i * 9
            path = canvas.beginPath()
            path.moveTo(x, h - 58)
            path.lineTo(x + 6, h - 58)
            path.lineTo(x + 16, h - 16)
            path.lineTo(x + 10, h - 16)
            path.close()
            canvas.drawPath(path, fill=1, stroke=0)
        canvas.setFillColor(colors.white)
        canvas.setFont("Helvetica-BoldOblique", 20)
        canvas.drawString(76, h - 40, (co.get("name") or "Xtreme Paints LLC").upper())
        canvas.setFont("Helvetica", 8.5)
        canvas.drawString(77, h - 54, co.get("tagline") or "Commercial Painting Contractor")
        contact = "  |  ".join(x for x in (co.get("phone"), co.get("email"), co.get("license")) if x)
        canvas.drawRightString(w - 40, h - 40, "PAINTING PROPOSAL")
        if contact:
            canvas.drawRightString(w - 40, h - 54, contact)
        canvas.setFillColor(GREY)
        canvas.setFont("Helvetica", 7)
        canvas.drawString(40, 28, f"{p['name']} - Proposal rev {rev['number']}")
        canvas.drawRightString(w - 40, 28, f"Page {doc.page}")
        canvas.restoreState()

    doc = SimpleDocTemplate(buf, pagesize=letter, leftMargin=40, rightMargin=40, topMargin=96, bottomMargin=48,
                            title=f"Proposal - {p['name']}", author=co.get("name") or "Xtreme Paints LLC")
    st = []
    t = res["totals"]
    created = rev["created_at"][:10]
    info = [
        [Paragraph("<b>Project</b>", body), Paragraph(p["name"], body), Paragraph("<b>Date</b>", body), Paragraph(created, body)],
        [Paragraph("<b>To</b>", body), Paragraph(p.get("gc") or "-", body), Paragraph("<b>Proposal</b>", body), Paragraph(f"#{p['id']}-{rev['number']}", body)],
        [Paragraph("<b>Location</b>", body), Paragraph(p.get("address") or "-", body), Paragraph("<b>Bid date</b>", body), Paragraph(p.get("bid_date") or "-", body)],
        [Paragraph("<b>Owner/Client</b>", body), Paragraph(p.get("client") or "-", body), Paragraph("<b>Valid for</b>", body), Paragraph(f"{s.get('proposal_valid_days', 30)} days", body)],
    ]
    tb = Table(info, colWidths=[70, 230, 60, 172])
    tb.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]))
    st += [tb, Spacer(1, 8)]

    bid_note = {"standard": "Labor, materials and equipment by Xtreme Paints LLC.",
                "labor_only": "LABOR-ONLY BID: all paint, primer and sundry materials furnished by others.",
                "material_by_owner": "Paint and primer furnished by the Owner; labor, sundries and equipment by Xtreme Paints LLC.",
                "material_by_gc": "Paint and primer furnished by the General Contractor; labor, sundries and equipment by Xtreme Paints LLC."}[s["bid_type"]]
    price_tbl = Table([[Paragraph("<b>BASE BID</b><br/>" + bid_note, body), Paragraph(f"<font size=18><b>${t['final_price']:,.2f}</b></font>", right)]],
                      colWidths=[352, 180])
    price_tbl.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), LIGHT), ("LINEABOVE", (0, 0), (-1, 0), 2, BRAND),
                                   ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 8), ("BOTTOMPADDING", (0, 0), (-1, -1), 8)]))
    st += [price_tbl]

    st.append(Paragraph("Scope of work", h2))
    rows = [["Area", "Surface", "Tag", "System", "Color", "Sheen"]] + _scope_rows(res)
    data = [[Paragraph(str(c), cell) for c in r] for r in rows]
    data[0] = [Paragraph(f"<font color='white'><b>{txt}</b></font>", cell) for txt in rows[0]]
    sc = Table(data, colWidths=[84, 88, 34, 176, 92, 58], repeatRows=1)
    sc.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), INK), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                            ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT]), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                            ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#DDDDDD"))]))
    st.append(sc)

    if res["alternates"]:
        st.append(Paragraph("Alternates", h2))
        arows = [[Paragraph("<b>Alternate</b>", cell), Paragraph("<b>Description</b>", cell), Paragraph("<b>Add / (Deduct)</b>", cell)]]
        for a in res["alternates"]:
            desc = "; ".join(f"{r[0]} {r[1]}: {r[2]} {r[3]} {r[4]}" for r in _scope_rows(res, a["alternate"]))
            amt = a["net_price"]
            arows.append([Paragraph(a["alternate"], cell), Paragraph(desc or a["description"], cell),
                          Paragraph(f"{'ADD' if amt >= 0 else 'DEDUCT'} ${abs(amt):,.2f}", cell)])
        at = Table(arows, colWidths=[60, 372, 100])
        at.setStyle(TableStyle([("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#DDDDDD")), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        st.append(at)

    allow_lines = [l for l in res["lines"] if l["basis"] == "allowance" or l.get("height_basis") == "allowance"]
    if res["allowances"] or allow_lines:
        st.append(Paragraph("Allowances", h2))
        for a in res["allowances"]:
            st.append(Paragraph(f"&bull; {a['description']}: <b>${a['amount']:,.2f}</b> (included in base bid)", body))
        for l in allow_lines:
            why = l["basis_note"] if l["basis"] == "allowance" else f"height {l['height_ft']} ft - {l['height_source']}"
            st.append(Paragraph(f"&bull; {l['label']}: quantity carried as an estimator allowance ({why}); subject to adjustment when confirmed.", body))

    def bullets(title, items):
        if items:
            st.append(Paragraph(title, h2))
            for it in items:
                st.append(Paragraph(f"&bull; {it}", body))

    bullets("Inclusions", s.get("inclusions"))
    bullets("Exclusions", s.get("exclusions"))
    quals = list(s.get("qualifications") or [])
    for q in questions or []:
        quals.append("Pending clarification: " + q["question"])
    bullets("Qualifications and clarifications", quals)

    if inp.get("sheets"):
        st.append(Paragraph("Documents reviewed", h2))
        st.append(Paragraph(", ".join(f"{x['sheet']} (rev {x['revision']}{', ' + x['date'] if x['date'] else ''})" for x in inp["sheets"]), small))

    sign = Table([
        [Paragraph("<b>Submitted by</b>", body), Paragraph("<b>Accepted by</b>", body)],
        [Paragraph(co.get("name") or "Xtreme Paints LLC", body), Paragraph(p.get("gc") or "", body)],
        [Paragraph("<br/><br/>Signature ______________________  Date ________", body),
         Paragraph("<br/><br/>Signature ______________________  Date ________", body)],
    ], colWidths=[266, 266])
    st += [Spacer(1, 14), KeepTogether([sign])]
    doc.build(st, onFirstPage=header_footer, onLaterPages=header_footer)
    return buf.getvalue()


def questions_csv(rows: list[dict]) -> str:
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["#", "question", "reference", "status", "answer"])
    for i, q in enumerate(rows, 1):
        w.writerow([i, q["question"], q["reference"], q["status"], q["answer"]])
    return out.getvalue()


__all__ = ["internal_csv", "materials_csv", "proposal_pdf", "questions_csv", "date", "inch"]
