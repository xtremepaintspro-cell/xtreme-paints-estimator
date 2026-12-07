"""Full commercial proposal PDF, built from a saved revision (or an unsaved preview).

Customer-facing only: scope, systems, price, alternates, allowances, unit prices, terms. Never rates, hours, markup
or profit. All wording comes from the revision's frozen proposal snapshot (company + template + project overrides).
"""
from __future__ import annotations

import io
from collections import OrderedDict
from datetime import date
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_RIGHT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import (CondPageBreak, Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer,
                                Table, TableStyle)

from . import proposal

INK = colors.HexColor("#111111")
GREY = colors.HexColor("#555555")
SHADE = colors.HexColor("#EDEDED")
RULE = colors.HexColor("#9A9A9A")
HAIR = colors.HexColor("#CFCFCF")
W, H = letter
LM = RM = 54
CW = W - LM - RM

BID_NOTES = {
    "standard": "Labor, materials, equipment and supervision by {company}.",
    "labor_only": "LABOR-ONLY BID: all paint, primer and sundry materials furnished by others.",
    "material_by_owner": "Paint and primer furnished by the Owner; labor, sundries, equipment and supervision by {company}.",
    "material_by_gc": "Paint and primer furnished by the General Contractor; labor, sundries, equipment and supervision by {company}.",
}


def _styles():
    ss = getSampleStyleSheet()
    body = ParagraphStyle("b", parent=ss["Normal"], fontName="Times-Roman", fontSize=10.5, leading=13.6, textColor=INK)
    sans = ParagraphStyle("sn", parent=body, fontName="Helvetica", fontSize=8.6, leading=10.8)
    return {
        "body": body,
        "just": ParagraphStyle("j", parent=body, alignment=TA_JUSTIFY, spaceAfter=7),
        "small": ParagraphStyle("s", parent=body, fontSize=8.8, leading=11, textColor=GREY),
        "cell": ParagraphStyle("c", parent=sans),
        "cellb": ParagraphStyle("cb", parent=sans, fontName="Helvetica-Bold"),
        "head": ParagraphStyle("hd", parent=sans, fontName="Helvetica-Bold", fontSize=8, leading=10),
        "right": ParagraphStyle("r", parent=body, alignment=TA_RIGHT),
        "part": ParagraphStyle("pt", parent=body, fontName="Helvetica-Bold", fontSize=12, leading=15, alignment=TA_CENTER,
                               spaceBefore=4, spaceAfter=2),
        "partsub": ParagraphStyle("ps", parent=body, fontName="Helvetica", fontSize=8.5, leading=11, alignment=TA_CENTER,
                                  textColor=GREY, spaceAfter=10),
        "title": ParagraphStyle("tt", parent=body, fontName="Helvetica-Bold", fontSize=14, leading=18, alignment=TA_CENTER,
                                spaceAfter=2),
        "h1": ParagraphStyle("h1", parent=body, fontName="Helvetica-Bold", fontSize=10.5, leading=14, spaceBefore=12,
                             spaceAfter=5),
        "h3": ParagraphStyle("h3", parent=body, fontName="Helvetica-Bold", fontSize=9.5, leading=12.5, spaceBefore=8, spaceAfter=3),
        "term": ParagraphStyle("t", parent=body, fontSize=9.6, leading=12.4, alignment=TA_JUSTIFY, spaceAfter=6),
        "bullet": ParagraphStyle("bl", parent=body, leftIndent=26, bulletIndent=0, spaceAfter=3, alignment=TA_JUSTIFY),
        "center": ParagraphStyle("cc", parent=body, alignment=TA_CENTER, textColor=GREY, fontSize=8.5),
    }


def _x(text) -> str:
    """Escape user text for reportlab and keep line breaks."""
    return escape(str(text or "")).replace("\n", "<br/>")


class _Numbered(rl_canvas.Canvas):
    """Two-pass canvas so the footer can say 'Page X of Y'."""

    def __init__(self, *a, footer=None, **k):
        super().__init__(*a, **k)
        self._pages = []
        self._footer = footer

    def showPage(self):
        self._pages.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        n = len(self._pages)
        for st in self._pages:
            self.__dict__.update(st)
            if self._footer:
                self._footer(self, self._pageNumber, n)
            super().showPage()
        super().save()


def _scope_rows(res: dict, alternate: str = "") -> list[list[str]]:
    seen = {}
    for l in res["lines"]:
        if (l.get("alternate") or "") != alternate:
            continue
        area = f"{l['room_number']} {(l.get('room_name') or '').title()}".strip() if l.get("room_number") else (l.get("elevation") or "General")
        surf = l["surface"].replace("_", " ").title()
        surface = surf + ("" if surf.endswith("s") else "s")
        if l["surface"] in ("door", "frame") and l.get("elevation"):
            surface = f"{l['surface'].title()}s ({l['elevation']})"
        system = []
        if l.get("primer") and not l["primer"].lower().startswith("none"):
            system.append(l["primer"])
        coats = l.get("coats") or l.get("finish_coats")
        if coats:
            system.append(f"{coats} finish coat{'s' if coats != 1 else ''} {l.get('product') or ''}".strip())
        color = " ".join(x for x in (l.get("color_code"), l.get("color_name")) if x)
        seen[(area, surface, l.get("finish_tag") or "")] = [area, surface, l.get("finish_tag") or "", "; ".join(system),
                                                             color, (l.get("sheen") or "").title()]
    return sorted(seen.values(), key=lambda r: (r[0], r[1]))


def _systems(res: dict) -> list[list[str]]:
    """Paint systems by finish tag (base bid and alternates)."""
    g: "OrderedDict[tuple, dict]" = OrderedDict()
    for l in sorted(res["lines"], key=lambda l: (l.get("alternate") or "", l.get("finish_tag") or "zz", l["surface"])):
        key = (l.get("finish_tag") or "", l.get("alternate") or "", l.get("product") or "", l.get("color_code") or "", l.get("sheen") or "")
        e = g.setdefault(key, {"l": l, "surfaces": set()})
        e["surfaces"].add(l["surface"].replace("_", " "))
    rows = []
    for (tag, alt, *_), e in g.items():
        l = e["l"]
        prod = " ".join(x for x in (l.get("manufacturer"), l.get("product")) if x) or "As specified"
        coats = l.get("coats") or l.get("finish_coats")
        system = "; ".join(x for x in (
            l.get("primer") if l.get("primer") and not l["primer"].lower().startswith("none") else "",
            f"{coats} finish coat{'s' if coats != 1 else ''}" if coats else "") if x)
        color = " ".join(x for x in (l.get("color_code"), l.get("color_name")) if x) or "By owner / TBD"
        rows.append([(tag or "-") + (f" ({alt})" if alt else ""), ", ".join(sorted(e["surfaces"])), prod, system or "-",
                     color, (l.get("sheen") or "-").title()])
    return rows


def _table(data, widths, st, head=True, box=False):
    """Plain ruled table: light grey header band, hairlines between rows."""
    t = Table(data, colWidths=widths, repeatRows=1 if head else 0)
    style = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.4, HAIR),
             ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
             ("LEFTPADDING", (0, 0), (-1, -1), 4), ("RIGHTPADDING", (0, 0), (-1, -1), 4)]
    if head:
        style += [("BACKGROUND", (0, 0), (-1, 0), SHADE), ("LINEABOVE", (0, 0), (-1, 0), 0.8, INK),
                  ("LINEBELOW", (0, 0), (-1, 0), 0.8, INK)]
    if box:
        style += [("BOX", (0, 0), (-1, -1), 0.8, INK)]
    t.setStyle(TableStyle(style))
    return t


def _hdr(cols, st):
    return [Paragraph(_x(c), st["head"]) for c in cols]


def build(rev: dict, questions: list[dict] | None = None, preview: bool = False) -> bytes:
    res, inp = rev["results"], rev["inputs"]
    s = inp["settings"]
    p = inp["project"]
    prop = inp.get("proposal") or proposal.resolve(s)   # revisions saved before this feature
    co, sec, pr, inc = prop["company"], prop["sections"], prop["project"], prop.get("include", {})
    if not co.get("name"):
        co["name"] = "Xtreme Paints LLC"
    t = res["totals"]
    created = (pr.get("proposal_date") or rev["created_at"][:10])
    vals = proposal.placeholders({"project": p, "settings": s, "date": created}, prop, t["final_price"])
    f = lambda text: proposal.fill(text or "", vals)
    st = _styles()
    number = f"{p['id']}-{rev['number']}" if not preview else f"{p['id']}-PREVIEW"
    logo = proposal.logo_path(co.get("logo") or "")
    title = sec.get("title") or "Painting Proposal"
    buf = io.BytesIO()

    def draw_logo(c, x, y, max_w, max_h):
        if logo:
            try:
                from reportlab.lib.utils import ImageReader
                ir = ImageReader(str(logo))
                iw, ih = ir.getSize()
                sc = min(max_w / iw, max_h / ih)
                c.drawImage(ir, x, y + (max_h - ih * sc) / 2, iw * sc, ih * sc, mask="auto")
                return
            except Exception:
                pass
        c.setFillColor(INK)
        c.setFont("Helvetica-Bold", 15)
        c.drawString(x, y + max_h / 2, co["name"].upper())

    def letterhead(c, doc):
        c.saveState()
        draw_logo(c, LM, H - 98, 170, 62)
        c.setFillColor(INK)
        c.setFont("Helvetica-Bold", 12)
        c.drawRightString(W - RM, H - 48, co["name"])
        c.setFont("Helvetica", 8.2)
        c.setFillColor(GREY)
        y = H - 61
        for line in (co.get("tagline"), co.get("address"),
                     "  |  ".join(x for x in (co.get("phone"), co.get("email")) if x), co.get("website"),
                     ("License No. " + co["license"]) if co.get("license") else ""):
            if line:
                c.drawRightString(W - RM, y, line)
                y -= 10.5
        c.setStrokeColor(INK)
        c.setLineWidth(1.2)
        c.line(LM, H - 106, W - RM, H - 106)
        c.setLineWidth(0.4)
        c.line(LM, H - 109, W - RM, H - 109)
        c.restoreState()

    def page_frame(c, page, total):
        c.saveState()
        if page > 1:
            c.setFont("Helvetica", 7.8)
            c.setFillColor(GREY)
            c.drawString(LM, H - 40, f"{co['name']}  |  Proposal No. {number}")
            c.drawRightString(W - RM, H - 40, p["name"][:70])
            c.setStrokeColor(RULE)
            c.setLineWidth(0.5)
            c.line(LM, H - 45, W - RM, H - 45)
        c.setStrokeColor(RULE)
        c.setLineWidth(0.5)
        c.line(LM, 50, W - RM, 50)
        c.setFont("Helvetica", 7.5)
        c.setFillColor(GREY)
        c.drawString(LM, 38, "Initials:   Contractor ________     Subcontractor ________")
        c.drawRightString(W - RM, 38, f"Page {page} of {total}")
        if preview:
            c.setFont("Helvetica-Bold", 60)
            c.setFillColor(colors.Color(0, 0, 0, alpha=0.06))
            c.translate(W / 2, H / 2)
            c.rotate(40)
            c.drawCentredString(0, 0, "PREVIEW - NOT SAVED")
        c.restoreState()

    doc = SimpleDocTemplate(buf, pagesize=letter, leftMargin=LM, rightMargin=RM, topMargin=62, bottomMargin=66,
                            title=f"{title} - {p['name']}", author=co["name"])
    story = []
    n = [0]

    def H1(text):
        n[0] += 1
        story.append(CondPageBreak(90))
        story.append(Paragraph(f"{n[0]}.&nbsp;&nbsp;{_x(text)}", st["h1"]))

    def bullets(items):
        for i, it in enumerate(items, 1):
            story.append(Paragraph(_x(f(it)), st["bullet"], bulletText=f"{n[0]}.{i}"))

    def part(letter_, name, sub):
        story.append(Paragraph(f"PART {letter_} &mdash; {_x(name)}", st["part"]))
        story.append(Paragraph(_x(sub), st["partsub"]))

    cell = lambda x, b=False: Paragraph(_x(x), st["cellb" if b else "cell"])

    # ---------------------------------------------------------------- page 1: letter and bid summary
    story.append(Spacer(1, 48))
    story.append(Paragraph(_x(title).upper(), st["title"]))
    story.append(Paragraph(f"Proposal No. {_x(number)}", st["partsub"]))
    to = "<br/>".join(_x(x) for x in (p.get("gc"), ("Attn: " + pr["attention"]) if pr.get("attention") else "",
                                      pr.get("recipient_address"), pr.get("recipient_email"), pr.get("recipient_phone")) if x) or "-"
    L = lambda x: Paragraph(f"<b>{_x(x)}</b>", st["cell"])
    V = lambda x: Paragraph(x, st["cell"])
    info = Table([[L("To"), V(to), L("Proposal date"), V(_x(vals["date"]))],
                  [L("Project"), V(_x(p["name"])), L("Bid date"), V(_x(p.get("bid_date") or "-"))],
                  [L("Location"), V(_x(p.get("address") or "-")), L("Valid through"), V(_x(vals["valid_until"]))],
                  [L("Owner"), V(_x(p.get("client") or "-")), L("Estimator"),
                   V("<br/>".join(_x(x) for x in (co.get("estimator_name") or co.get("signer_name"),
                                                 co.get("estimator_phone") or co.get("phone"),
                                                 co.get("estimator_email") or co.get("email")) if x) or "-")]],
                 colWidths=[62, CW / 2 - 62, 78, CW / 2 - 78])
    info.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("BOX", (0, 0), (-1, -1), 0.8, INK),
                              ("LINEBELOW", (0, 0), (-1, -2), 0.4, HAIR), ("LINEBEFORE", (2, 0), (2, -1), 0.4, HAIR),
                              ("BACKGROUND", (0, 0), (0, -1), SHADE), ("BACKGROUND", (2, 0), (2, -1), SHADE),
                              ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    story.append(info)
    story.append(Spacer(1, 14))
    for para in f(sec.get("cover_letter") or "").split("\n\n"):
        story.append(Paragraph(_x(para.strip()), st["just"]))
    if pr.get("notes_to_customer"):
        story.append(Paragraph(_x(pr["notes_to_customer"]), st["just"]))
    story.append(Spacer(1, 4))

    bid_note = BID_NOTES.get(s.get("bid_type"), BID_NOTES["standard"]).format(company=co["name"])
    tax = {"materials": "Sales tax on materials is included.", "materials_and_equipment": "Sales tax on materials and equipment is included.",
           "none": "Sales tax is not included."}.get(s.get("tax_applies_to"), "")
    summ = [[Paragraph("<b>BASE BID</b>", st["cell"]), Paragraph(f"<b>${t['final_price']:,.2f}</b>",
                                                                  ParagraphStyle("bb", parent=st["cell"], fontSize=11, leading=13, alignment=TA_RIGHT))],
            [Paragraph(_x(_words(t["final_price"])), st["cell"]), ""],
            [Paragraph(_x(" ".join(x for x in (bid_note, tax) if x)), st["cell"]), ""]]
    for a in res["alternates"]:
        amt = a["net_price"]
        summ.append([cell(f"Alternate {a['alternate']} (not included in base bid)"),
                     Paragraph(f"{'Add' if amt >= 0 else 'Deduct'} ${abs(amt):,.2f}", ParagraphStyle("ra", parent=st["cell"], alignment=TA_RIGHT))])
    sm = Table(summ, colWidths=[CW - 150, 150])
    sm.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.8, INK), ("BACKGROUND", (0, 0), (-1, 0), SHADE),
                            ("LINEBELOW", (0, 0), (-1, 0), 0.8, INK), ("LINEBELOW", (0, 2), (-1, -2), 0.4, HAIR),
                            ("SPAN", (0, 1), (-1, 1)), ("SPAN", (0, 2), (-1, 2)), ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                            ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]))
    story.append(KeepTogether([sm]))
    story.append(Spacer(1, 14))
    story.append(Paragraph("Respectfully submitted,", st["body"]))
    story.append(Spacer(1, 24))
    story.append(Paragraph("<br/>".join(_x(x) for x in (co.get("signer_name") or co.get("estimator_name"), co.get("signer_title"), co["name"]) if x), st["body"]))
    story.append(PageBreak())

    # ---------------------------------------------------------------- PART A
    part("A", "PROPOSAL", "Scope of work, pricing, inclusions, exclusions and qualifications")
    H1("Contract documents")
    story.append(Paragraph("This proposal is based on the following documents. Work shown only on documents not listed, "
                           "or on later revisions, is not included.", st["just"]))
    if inp.get("sheets"):
        rows = [_hdr(["Sheet", "Revision", "Date"], st)] + [
            [cell(x["sheet"]), cell(x.get("revision") or "0"), cell(x.get("date") or "-")] for x in inp["sheets"]]
        story.append(_table(rows, [CW - 200, 90, 110], st))
    if inp.get("documents"):
        story.append(Paragraph("Files: " + _x(", ".join(d["filename"] for d in inp["documents"])), st["small"]))

    H1("Pricing")
    rows = [_hdr(["Item", "Description", "Amount"], st),
            [cell("Base bid", True), cell(bid_note), Paragraph(f"<b>${t['final_price']:,.2f}</b>", st["cell"])]]
    for a in res["alternates"]:
        desc = "; ".join(f"{r[0]} {r[1]}: {r[3]} {r[4]}".strip() for r in _scope_rows(res, a["alternate"]))
        amt = a["net_price"]
        rows.append([cell(f"Alternate {a['alternate']}", True), cell(desc or a.get("description") or ""),
                     cell(f"{'ADD' if amt >= 0 else 'DEDUCT'} ${abs(amt):,.2f}")])
    story.append(_table(rows, [90, CW - 200, 110], st))
    if res["alternates"]:
        story.append(Paragraph("Alternates are priced individually and are included in the Contract Sum only when accepted "
                               "in writing (see Part C).", st["small"]))
    allow_lines = [l for l in res["lines"] if l["basis"] == "allowance" or l.get("height_basis") == "allowance"]
    if res["allowances"] or allow_lines:
        story.append(Paragraph("Allowances", st["h3"]))
        for a in res["allowances"]:
            story.append(Paragraph(f"{_x(a['description'])}: <b>${a['amount']:,.2f}</b>, included in the base bid; unused "
                                   "amounts will be credited.", st["bullet"], bulletText="-"))
        for l in allow_lines:
            story.append(Paragraph(_x(f"{l['label']}: quantity carried as an allowance; adjusted at the unit prices when confirmed."),
                                   st["bullet"], bulletText="-"))
    ups = [u for u in sec.get("unit_prices") or [] if u.get("rate") is not None or u.get("rate_text")]
    if inc.get("include_unit_prices", True) and ups:
        story.append(Paragraph("Unit prices (add or deduct)", st["h3"]))
        rows = [_hdr(["Description", "Unit", "Price"], st)] + [
            [cell(u["description"]), cell(u.get("unit") or ""), cell(u.get("rate_text") or f"${u['rate']:,.2f}")] for u in ups]
        story.append(_table(rows, [CW - 200, 80, 120], st))

    H1("Scope of work")
    if sec.get("scope_summary"):
        story.append(Paragraph(_x(f(sec["scope_summary"])), st["just"]))
    rows = _scope_rows(res)
    if rows:
        data = [_hdr(["Area", "Surface", "Tag", "System", "Color", "Sheen"], st)] + [[cell(c) for c in r] for r in rows]
        story.append(_table(data, [84, 80, 34, CW - 84 - 80 - 34 - 92 - 60, 92, 60], st))
    else:
        story.append(Paragraph("No priced scope lines in this revision.", st["small"]))

    if inc.get("include_systems", True) and res["lines"]:
        H1("Paint systems and colors")
        story.append(Paragraph("Products are as specified or an approved equal of the same quality. Colors are as shown in "
                               "the documents; colors listed as TBD require selection before mobilization.", st["just"]))
        data = [_hdr(["Tag", "Surfaces", "Product", "System", "Color", "Sheen"], st)] + [[cell(c) for c in r] for r in _systems(res)]
        story.append(_table(data, [50, 80, 112, CW - 50 - 80 - 112 - 92 - 60, 92, 60], st))

    H1("Inclusions")
    bullets(s.get("inclusions") or ["As listed in the scope of work."])
    H1("Exclusions")
    bullets(s.get("exclusions") or ["Anything not specifically listed in the scope of work."])
    H1("Qualifications and clarifications")
    bullets(list(s.get("qualifications") or []) or ["Price based on the documents listed in this proposal."])
    if questions:
        story.append(Paragraph("Open clarifications submitted with this bid. Answers that differ from the documents as we "
                               "have read them may change the price.", st["h3"]))
        for q in questions:
            story.append(Paragraph(_x(q["question"]) + (f" <font color='#555555'>[{_x(q['reference'])}]</font>" if q.get("reference") else ""),
                                   st["bullet"], bulletText="-"))
    H1("Schedule")
    if pr.get("start_date") or pr.get("duration"):
        story.append(Paragraph(_x(" ".join(x for x in (f"Anticipated start: {pr['start_date']}." if pr.get("start_date") else "",
                                                       f"Estimated duration: {pr['duration']}." if pr.get("duration") else "") if x)), st["just"]))
    bullets(sec.get("schedule") or [])
    H1("Payment terms")
    bullets(sec.get("payment_terms") or [])
    H1("Warranty")
    story.append(Paragraph(_x(f(sec.get("warranty") or "")), st["just"]))
    H1("Insurance and bonds")
    bullets(sec.get("insurance") or [])
    tm_rows = [r for r in sec.get("tm_rates") or [] if r.get("rate") is not None or r.get("rate_text")]
    if inc.get("include_tm_rates", True) and tm_rows:
        H1("Extra work rates")
        story.append(Paragraph("Authorized extra work not priced as a lump sum or by unit price is billed at the following rates.", st["just"]))
        rows = [_hdr(["Description", "Unit", "Rate"], st)] + [
            [cell(r["description"]), cell(r.get("unit") or ""), cell(r.get("rate_text") or f"${r['rate']:,.2f}")] for r in tm_rows]
        story.append(_table(rows, [CW - 200, 80, 120], st))

    # ---------------------------------------------------------------- PART B
    terms = sec.get("terms") or []
    if terms:
        story.append(PageBreak())
        part("B", "TERMS AND CONDITIONS", "Terms and conditions of the subcontract agreement")
        for i, term in enumerate(terms, 1):
            paras = [x.strip() for x in f(term.get("text") or "").split("\n\n") if x.strip()] or [""]
            head = f"<b>Article {i}. {_x(term.get('title'))}.</b>&nbsp; "
            story.append(Paragraph(head + _x(paras[0]), st["term"]))
            for extra in paras[1:]:
                story.append(Paragraph(_x(extra), st["term"]))

    # ---------------------------------------------------------------- PART C
    story.append(CondPageBreak(470))
    story.append(Spacer(1, 18))
    part("C", "ACCEPTANCE", "Acceptance and signatures")
    story.append(Paragraph(_x(f(sec.get("acceptance_text") or "")), st["just"]))
    story.append(Spacer(1, 4))
    sel = [_hdr(["Item", "Amount", "Accepted"], st),
           [cell("Base bid", True), cell(f"${t['final_price']:,.2f}"), cell("Included")]]
    for a in res["alternates"]:
        amt = a["net_price"]
        sel.append([cell(f"Alternate {a['alternate']}", True), cell(f"{'Add' if amt >= 0 else 'Deduct'} ${abs(amt):,.2f}"),
                    cell("[   ] Yes     [   ] No")])
    sel.append([cell("Total Contract Sum", True), cell("$ ______________________"), cell("")])
    story.append(_table(sel, [CW - 270, 150, 120], st, box=True))
    story.append(Spacer(1, 26))

    def block(title_, org, name="", ttl=""):
        lines = [Paragraph(f"<b>{_x(title_)}</b>", st["body"]), Paragraph(_x(org or "_" * 34), st["body"]), Spacer(1, 28)]
        for label, val in (("By (signature)", ""), ("Printed name", name), ("Title", ttl), ("Date", "")):
            lines.append(Paragraph(f"{label}: " + (f"<u>{_x(val)}</u>" if val else "_" * 30), st["body"]))
            lines.append(Spacer(1, 12))
        return lines
    sig = Table([[block("CONTRACTOR", p.get("gc") or ""), block("SUBCONTRACTOR", co["name"], co.get("signer_name"), co.get("signer_title"))]],
                colWidths=[CW / 2, CW / 2])
    sig.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    story.append(KeepTogether([sig]))
    story.append(Spacer(1, 14))
    story.append(Paragraph(f"Please sign, initial each page and return all pages. Prices valid through {_x(vals['valid_until'])}.", st["center"]))

    doc.build(story, onFirstPage=letterhead, onLaterPages=lambda c, d: None,
              canvasmaker=lambda *a, **k: _Numbered(*a, footer=page_frame, **k))
    return buf.getvalue()


_ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
_TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()


def _words(amount: float) -> str:
    dollars = int(round(amount * 100)) // 100
    cents = int(round(amount * 100)) % 100

    def w(n):
        if n < 20:
            return _ONES[n]
        if n < 100:
            return _TENS[n // 10] + ("-" + _ONES[n % 10] if n % 10 else "")
        if n < 1000:
            return _ONES[n // 100] + " hundred" + (" " + w(n % 100) if n % 100 else "")
        for div, name in ((1_000_000_000, "billion"), (1_000_000, "million"), (1000, "thousand")):
            if n >= div:
                return w(n // div) + f" {name}" + (" " + w(n % div) if n % div else "")
        return str(n)
    return (w(dollars) + " dollars and " + f"{cents:02d}/100").capitalize()


__all__ = ["build", "date"]
