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
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import (CondPageBreak, Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer,
                                Table, TableStyle)

from . import proposal

BRAND = colors.HexColor("#C8102E")
INK = colors.HexColor("#1B1B1F")
GREY = colors.HexColor("#6B6B76")
LIGHT = colors.HexColor("#F3F1EE")
RULE = colors.HexColor("#DDDDDD")
W, H = letter
LM = RM = 48
CW = W - LM - RM

BID_NOTES = {
    "standard": "Labor, materials, equipment and supervision by {company}.",
    "labor_only": "LABOR-ONLY BID: all paint, primer and sundry materials furnished by others.",
    "material_by_owner": "Paint and primer furnished by the Owner; labor, sundries, equipment and supervision by {company}.",
    "material_by_gc": "Paint and primer furnished by the General Contractor; labor, sundries, equipment and supervision by {company}.",
}


def _styles():
    ss = getSampleStyleSheet()
    body = ParagraphStyle("b", parent=ss["Normal"], fontName="Helvetica", fontSize=9.5, leading=13, textColor=INK)
    return {
        "body": body,
        "just": ParagraphStyle("j", parent=body, spaceAfter=6),
        "small": ParagraphStyle("s", parent=body, fontSize=7.5, leading=9.5, textColor=GREY),
        "cell": ParagraphStyle("c", parent=body, fontSize=8.2, leading=10.2),
        "cellb": ParagraphStyle("cb", parent=body, fontSize=8.2, leading=10.2, fontName="Helvetica-Bold"),
        "head": ParagraphStyle("hd", parent=body, fontSize=8.2, leading=10.2, fontName="Helvetica-Bold", textColor=colors.white),
        "right": ParagraphStyle("r", parent=body, alignment=TA_RIGHT),
        "h1": ParagraphStyle("h1", parent=body, fontName="Helvetica-Bold", fontSize=13, leading=17, spaceBefore=14, spaceAfter=6),
        "h3": ParagraphStyle("h3", parent=body, fontName="Helvetica-Bold", fontSize=10, leading=13, spaceBefore=8, spaceAfter=3),
        "term": ParagraphStyle("t", parent=body, fontSize=8.6, leading=11.4, spaceAfter=5),
        "bullet": ParagraphStyle("bl", parent=body, leftIndent=12, bulletIndent=2, spaceAfter=3),
        "cover_t": ParagraphStyle("ct", parent=body, fontName="Helvetica-Bold", fontSize=26, leading=31, textColor=INK),
        "cover_p": ParagraphStyle("cp", parent=body, fontName="Helvetica", fontSize=15, leading=20, textColor=INK),
        "cover_l": ParagraphStyle("cl", parent=body, fontSize=8, leading=10, textColor=GREY, fontName="Helvetica-Bold"),
        "cover_v": ParagraphStyle("cv", parent=body, fontSize=10.5, leading=14),
        "center": ParagraphStyle("cc", parent=body, alignment=TA_CENTER, textColor=GREY, fontSize=8),
    }


def _x(text) -> str:
    """Escape user text for reportlab and keep line breaks."""
    return escape(str(text or "")).replace("\n", "<br/>")


def _is_dark(path) -> bool:
    """True when the logo has a dark background (drawn straight onto the dark cover band)."""
    try:
        from PIL import Image as PILImage
        im = PILImage.open(path).convert("RGBA")
        w, h = im.size
        px = [im.getpixel(p) for p in ((1, 1), (w - 2, 1), (1, h - 2), (w - 2, h - 2))]
        return all(a > 200 and (r + g + b) / 3 < 50 for r, g, b, a in px)
    except Exception:
        return False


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


def _table(data, widths, st, zebra=True, head=True):
    t = Table(data, colWidths=widths, repeatRows=1 if head else 0)
    style = [("VALIGN", (0, 0), (-1, -1), "TOP"), ("LINEBELOW", (0, 0), (-1, -1), 0.25, RULE),
             ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3)]
    if head:
        style += [("BACKGROUND", (0, 0), (-1, 0), INK)]
    if zebra:
        style += [("ROWBACKGROUNDS", (0, 1 if head else 0), (-1, -1), [colors.white, LIGHT])]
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
    logo_dark = _is_dark(logo) if logo else False
    buf = io.BytesIO()

    def wordmark(c, x, y, scale=1.0, dark=False):
        c.setFillColor(BRAND)
        for i in range(3):
            xx = x + i * 9 * scale
            path = c.beginPath()
            path.moveTo(xx, y)
            path.lineTo(xx + 6 * scale, y)
            path.lineTo(xx + 16 * scale, y + 40 * scale)
            path.lineTo(xx + 10 * scale, y + 40 * scale)
            path.close()
            c.drawPath(path, fill=1, stroke=0)
        c.setFillColor(colors.white if dark else INK)
        c.setFont("Helvetica-BoldOblique", 19 * scale)
        c.drawString(x + 36 * scale, y + 16 * scale, co["name"].upper())
        c.setFont("Helvetica", 8 * scale)
        c.setFillColor(colors.white if dark else GREY)
        c.drawString(x + 37 * scale, y + 4 * scale, co.get("tagline") or "")

    def draw_logo(c, x, y, max_w, max_h, dark=False):
        if logo:
            try:
                from reportlab.lib.utils import ImageReader
                ir = ImageReader(str(logo))
                iw, ih = ir.getSize()
                sc = min(max_w / iw, max_h / ih)
                c.drawImage(ir, x, y, iw * sc, ih * sc, mask="auto")
                return
            except Exception:
                pass
        wordmark(c, x, y + max(0, (max_h - 40) / 2), min(1.0, max_h / 40), dark)

    def footer(c, page, total):
        c.saveState()
        if page > 1:
            draw_logo(c, LM, H - 64, 170, 46)
            c.setFillColor(INK)
            c.setFont("Helvetica-Bold", 9)
            c.drawRightString(W - RM, H - 36, sec.get("title") or "Painting Proposal")
            c.setFont("Helvetica", 8)
            c.setFillColor(GREY)
            c.drawRightString(W - RM, H - 48, f"{p['name']}  |  Proposal #{number}")
            c.setFillColor(BRAND)
            c.rect(LM, H - 68, CW, 2, fill=1, stroke=0)
        c.setStrokeColor(RULE)
        c.line(LM, 46, W - RM, 46)
        c.setFont("Helvetica", 7)
        c.setFillColor(GREY)
        contact = "  |  ".join(x for x in (co["name"], co.get("address"), co.get("phone"), co.get("email"),
                                            ("Lic. " + co["license"]) if co.get("license") else "") if x)
        c.drawString(LM, 34, contact[:150])
        c.drawRightString(W - RM, 34, f"Page {page} of {total}")
        if page > 1:
            c.drawString(LM, 23, "Initials:  ________  ________")
        if preview:
            c.setFont("Helvetica-Bold", 60)
            c.setFillColor(colors.Color(0.78, 0.06, 0.18, alpha=0.08))
            c.translate(W / 2, H / 2)
            c.rotate(40)
            c.drawCentredString(0, 0, "PREVIEW - NOT SAVED")
        c.restoreState()

    def cover(c, doc):
        c.saveState()
        c.setFillColor(colors.black if logo_dark else INK)
        c.rect(0, H - 230, W, 230, fill=1, stroke=0)
        c.setFillColor(BRAND)
        c.rect(0, H - 238, W, 8, fill=1, stroke=0)
        if logo and logo_dark:
            draw_logo(c, LM - 6, H - 168, 260, 150)
        elif logo:
            c.setFillColor(colors.white)
            c.roundRect(LM - 8, H - 150, 252, 104, 6, fill=1, stroke=0)
            draw_logo(c, LM, H - 142, 236, 88)
        else:
            wordmark(c, LM, H - 120, 1.5, dark=True)
        c.setFillColor(colors.white)
        c.setFont("Helvetica", 9)
        y = H - 190
        if logo and logo_dark:      # contact block on the right, beside the logo
            c.setFont("Helvetica-Bold", 11)
            c.drawRightString(W - RM, H - 90, co["name"])
            c.setFont("Helvetica", 9)
            yy = H - 106
            for line in (co.get("address"), co.get("phone"), co.get("email"), co.get("website"),
                         ("License / Reg. " + co["license"]) if co.get("license") else ""):
                if line:
                    c.drawRightString(W - RM, yy, line)
                    yy -= 13
            c.restoreState()
            return
        for line in (co.get("address"), "  |  ".join(x for x in (co.get("phone"), co.get("email"), co.get("website")) if x),
                     ("License / Reg. " + co["license"]) if co.get("license") else ""):
            if line:
                c.drawString(LM, y, line)
                y -= 12
        c.restoreState()

    doc = SimpleDocTemplate(buf, pagesize=letter, leftMargin=LM, rightMargin=RM, topMargin=84, bottomMargin=60,
                            title=f"{sec.get('title') or 'Proposal'} - {p['name']}", author=co["name"])
    story = []
    n = [0]

    def H1(title):
        n[0] += 1
        story.append(CondPageBreak(110))
        story.append(Paragraph(f"<font color='#C8102E'>{n[0]}.</font>&nbsp;&nbsp;{_x(title)}", st["h1"]))

    def bullets(items):
        for it in items:
            story.append(Paragraph(_x(f(it)), st["bullet"], bulletText="•"))

    # ---------------------------------------------------------------- cover page
    story.append(Spacer(1, 170))
    story.append(Paragraph(_x(sec.get("title") or "Painting Proposal").upper(), st["cover_l"]))
    story.append(Spacer(1, 4))
    story.append(Paragraph(_x(p["name"]), st["cover_t"]))
    if p.get("address"):
        story.append(Paragraph(_x(p["address"]), st["cover_p"]))
    story.append(Spacer(1, 22))

    to = "<br/>".join(_x(x) for x in (p.get("gc"), ("Attn: " + pr["attention"]) if pr.get("attention") else "",
                                      pr.get("recipient_address"), pr.get("recipient_email"), pr.get("recipient_phone")) if x) or "-"
    by = "<br/>".join(_x(x) for x in (co["name"], co.get("estimator_name") or co.get("signer_name"),
                                      co.get("estimator_email") or co.get("email"), co.get("estimator_phone") or co.get("phone")) if x)
    L = lambda x: Paragraph(_x(x).upper(), st["cover_l"])
    V = lambda x: Paragraph(x, st["cover_v"])
    grid = Table([[L("Prepared for"), V(to), L("Prepared by"), V(by)],
                  [L("Owner / client"), V(_x(p.get("client") or "-")), L("Proposal no."), V(_x(number))]],
                 colWidths=[78, CW / 2 - 78, 78, CW / 2 - 78])
    grid.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                              ("BOTTOMPADDING", (0, 0), (-1, -1), 8), ("TOPPADDING", (0, 0), (-1, -1), 2)]))
    story.append(grid)
    story.append(Spacer(1, 18))
    facts = Table([[Paragraph(x, st["cover_l"]) for x in ("PROPOSAL DATE", "BID DATE", "VALID THROUGH", "BASE BID")],
                   [Paragraph(_x(vals["date"]), st["cover_v"]), Paragraph(_x(p.get("bid_date") or "-"), st["cover_v"]),
                    Paragraph(_x(vals["valid_until"]), st["cover_v"]),
                    Paragraph(f"<b>${t['final_price']:,.2f}</b>", ParagraphStyle("bb", parent=st["cover_v"], fontSize=15, leading=18))]],
                  colWidths=[CW / 4] * 4)
    facts.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), LIGHT), ("LINEABOVE", (0, 0), (-1, 0), 3, BRAND),
                               ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
                               ("LEFTPADDING", (0, 0), (-1, -1), 10)]))
    story.append(facts)
    story.append(Spacer(1, 26))
    toc = ["Cover letter", "Project information", "Pricing summary", "Scope of work"]
    if inc.get("include_systems", True) and res["lines"]:
        toc.append("Paint systems and colors")
    toc += ["Inclusions", "Exclusions", "Qualifications and clarifications", "Schedule", "Payment terms", "Warranty",
            "Insurance and bonds"]
    tm_rows = [r for r in sec.get("tm_rates") or [] if r.get("rate") is not None or r.get("rate_text")]
    if inc.get("include_tm_rates", True) and tm_rows:
        toc.append("Extra work rates")
    toc += ["Terms and conditions", "Acceptance"]
    story.append(Paragraph("CONTENTS", st["cover_l"]))
    story.append(Paragraph("&nbsp;&nbsp;·&nbsp;&nbsp;".join(_x(x) for x in toc), st["small"]))
    story.append(PageBreak())

    # ---------------------------------------------------------------- cover letter
    story.append(Paragraph(_x(vals["date"]), st["body"]))
    story.append(Spacer(1, 10))
    story.append(Paragraph(to, st["body"]))
    story.append(Spacer(1, 12))
    story.append(Paragraph(f"<b>Re: {_x(p['name'])}{(' - ' + _x(p['address'])) if p.get('address') else ''}</b>", st["body"]))
    story.append(Spacer(1, 10))
    for para in f(sec.get("cover_letter") or "").split("\n\n"):
        story.append(Paragraph(_x(para.strip()), st["just"]))
    if pr.get("notes_to_customer"):
        story.append(Paragraph(_x(pr["notes_to_customer"]), st["just"]))
    story.append(Spacer(1, 10))
    story.append(Paragraph("Sincerely,", st["body"]))
    story.append(Spacer(1, 26))
    story.append(Paragraph("<br/>".join(_x(x) for x in (co.get("signer_name") or co.get("estimator_name"), co.get("signer_title"), co["name"]) if x), st["body"]))
    story.append(PageBreak())

    # ---------------------------------------------------------------- 1. project information
    H1("Project information")
    info = [("Project", p["name"]), ("Location", p.get("address") or "-"), ("Owner / client", p.get("client") or "-"),
            ("General contractor", p.get("gc") or "-"), ("Bid date", p.get("bid_date") or "-"), ("Proposal no.", number),
            ("Proposal date", vals["date"]), ("Valid through", vals["valid_until"])]
    if pr.get("start_date"):
        info.append(("Anticipated start", pr["start_date"]))
    if pr.get("duration"):
        info.append(("Estimated duration", pr["duration"]))
    rows = [[Paragraph(f"<b>{_x(a)}</b>", st["cell"]), Paragraph(_x(b), st["cell"]), Paragraph(f"<b>{_x(c)}</b>", st["cell"]), Paragraph(_x(d), st["cell"])]
            for (a, b), (c, d) in zip(info[0::2], info[1::2] + [("", "")] * (len(info) % 2))]
    story.append(_table(rows, [90, CW / 2 - 90, 90, CW / 2 - 90], st, head=False))
    if inp.get("sheets"):
        story.append(Paragraph("Documents reviewed", st["h3"]))
        story.append(Paragraph("This proposal is based on the following sheets (current revisions) and documents. Work "
                               "shown only on documents not listed is not included.", st["small"]))
        sh = ", ".join(f"{x['sheet']} rev {x['revision'] or '0'}{(' (' + x['date'] + ')') if x.get('date') else ''}" for x in inp["sheets"])
        story.append(Paragraph(_x(sh), st["small"]))
    if inp.get("documents"):
        story.append(Paragraph("Files: " + _x(", ".join(d["filename"] for d in inp["documents"])), st["small"]))

    # ---------------------------------------------------------------- 2. pricing
    H1("Pricing summary")
    bid_note = BID_NOTES.get(s.get("bid_type"), BID_NOTES["standard"]).format(company=co["name"])
    tax = {"materials": "Sales tax on materials is included.", "materials_and_equipment": "Sales tax on materials and equipment is included.",
           "none": "Sales tax is not included."}.get(s.get("tax_applies_to"), "")
    price = Table([[Paragraph(f"<b>BASE BID</b><br/>{_x(bid_note)}<br/><font size=8 color='#6B6B76'>{_x(tax)}</font>", st["body"]),
                    Paragraph(f"<font size=20><b>${t['final_price']:,.2f}</b></font>", st["right"])]], colWidths=[CW - 190, 190])
    price.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), LIGHT), ("LINEABOVE", (0, 0), (-1, 0), 3, BRAND),
                               ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 10), ("BOTTOMPADDING", (0, 0), (-1, -1), 10)]))
    story.append(price)
    story.append(Paragraph(f"Amount in words: {_x(_words(t['final_price']))}", st["small"]))
    if res["alternates"]:
        story.append(Paragraph("Alternates", st["h3"]))
        arows = [_hdr(["Alternate", "Description", "Add / (Deduct)"], st)]
        for a in res["alternates"]:
            desc = "; ".join(f"{r[0]} {r[1]}: {r[3]} {r[4]}".strip() for r in _scope_rows(res, a["alternate"]))
            amt = a["net_price"]
            arows.append([Paragraph(_x(a["alternate"]), st["cellb"]), Paragraph(_x(desc or a.get("description") or ""), st["cell"]),
                          Paragraph(f"<b>{'ADD' if amt >= 0 else 'DEDUCT'} ${abs(amt):,.2f}</b>", st["cell"])])
        story.append(_table(arows, [70, CW - 180, 110], st))
        story.append(Paragraph("Alternates are priced individually and are not included in the base bid unless accepted in writing.", st["small"]))
    allow_lines = [l for l in res["lines"] if l["basis"] == "allowance" or l.get("height_basis") == "allowance"]
    if res["allowances"] or allow_lines:
        story.append(Paragraph("Allowances", st["h3"]))
        for a in res["allowances"]:
            story.append(Paragraph(f"{_x(a['description'])}: <b>${a['amount']:,.2f}</b> (included in the base bid; unused amounts credited)", st["bullet"], bulletText="•"))
        for l in allow_lines:
            story.append(Paragraph(_x(f"{l['label']}: quantity carried as an allowance; adjusted at the unit prices when confirmed."), st["bullet"], bulletText="•"))
    ups = [u for u in sec.get("unit_prices") or [] if u.get("rate") is not None or u.get("rate_text")]
    if inc.get("include_unit_prices", True) and ups:
        story.append(Paragraph("Unit prices (add or deduct)", st["h3"]))
        rows = [_hdr(["Description", "Unit", "Price"], st)] + [
            [Paragraph(_x(u["description"]), st["cell"]), Paragraph(_x(u.get("unit") or ""), st["cell"]),
             Paragraph(_x(u.get("rate_text") or f"${u['rate']:,.2f}"), st["cell"])] for u in ups]
        story.append(_table(rows, [CW - 200, 80, 120], st))

    # ---------------------------------------------------------------- 3. scope
    H1("Scope of work")
    if sec.get("scope_summary"):
        story.append(Paragraph(_x(f(sec["scope_summary"])), st["just"]))
    rows = _scope_rows(res)
    if rows:
        data = [_hdr(["Area", "Surface", "Tag", "System", "Color", "Sheen"], st)] + [[Paragraph(_x(c), st["cell"]) for c in r] for r in rows]
        story.append(_table(data, [80, 78, 34, CW - 80 - 78 - 34 - 92 - 66, 92, 66], st))
    else:
        story.append(Paragraph("No priced scope lines in this revision.", st["small"]))

    if inc.get("include_systems", True) and res["lines"]:
        H1("Paint systems and colors")
        story.append(Paragraph("Products are as specified or an approved equal of the same quality. Colors shown are from the "
                               "documents; colors listed as TBD require selection before mobilization.", st["small"]))
        story.append(Spacer(1, 4))
        data = [_hdr(["Tag", "Surfaces", "Product", "System", "Color", "Sheen"], st)] + [[Paragraph(_x(c), st["cell"]) for c in r] for r in _systems(res)]
        story.append(_table(data, [50, 80, 112, CW - 50 - 80 - 112 - 92 - 66, 92, 66], st))

    H1("Inclusions")
    bullets(s.get("inclusions") or ["As listed in the scope of work."])
    H1("Exclusions")
    bullets(s.get("exclusions") or ["Anything not specifically listed in the scope of work."])
    H1("Qualifications and clarifications")
    quals = list(s.get("qualifications") or [])
    bullets(quals or ["Price based on the documents listed in this proposal."])
    if questions:
        story.append(Paragraph("Open clarifications submitted with this bid. Answers that differ from the documents "
                               "as we have read them may change the price.", st["h3"]))
        for q in questions:
            story.append(Paragraph(_x(q["question"]) + (f" <font color='#6B6B76'>[{_x(q['reference'])}]</font>" if q.get("reference") else ""),
                                   st["bullet"], bulletText="•"))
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
    if inc.get("include_tm_rates", True) and tm_rows:
        H1("Extra work rates")
        story.append(Paragraph("Authorized extra work not priced as a lump sum is billed at the following rates.", st["small"]))
        story.append(Spacer(1, 4))
        rows = [_hdr(["Description", "Unit", "Rate"], st)] + [
            [Paragraph(_x(r["description"]), st["cell"]), Paragraph(_x(r.get("unit") or ""), st["cell"]),
             Paragraph(_x(r.get("rate_text") or f"${r['rate']:,.2f}"), st["cell"])] for r in tm_rows]
        story.append(_table(rows, [CW - 200, 80, 120], st))

    H1("Terms and conditions")
    for i, term in enumerate(sec.get("terms") or [], 1):
        story.append(Paragraph(f"<b>{n[0]}.{i}&nbsp;&nbsp;{_x(term.get('title'))}.</b> {_x(f(term.get('text') or ''))}", st["term"]))

    # ---------------------------------------------------------------- acceptance
    story.append(PageBreak())
    n[0] += 1
    story.append(Paragraph(f"<font color='#C8102E'>{n[0]}.</font>&nbsp;&nbsp;Acceptance", st["h1"]))
    story.append(Paragraph(_x(f(sec.get("acceptance_text") or "")), st["just"]))
    sel = [[Paragraph("<b>Base bid</b>", st["cell"]), Paragraph(f"${t['final_price']:,.2f}", st["cell"]), Paragraph("Accepted  [   ]", st["cell"])]]
    for a in res["alternates"]:
        amt = a["net_price"]
        sel.append([Paragraph(f"<b>{_x(a['alternate'])}</b>", st["cell"]), Paragraph(f"{'Add' if amt >= 0 else 'Deduct'} ${abs(amt):,.2f}", st["cell"]),
                    Paragraph("Accepted  [   ]", st["cell"])])
    sel.append([Paragraph("<b>Total contract amount</b>", st["cell"]), Paragraph("$ ______________________", st["cell"]), Paragraph("", st["cell"])])
    story.append(_table(sel, [CW - 260, 140, 120], st, zebra=False, head=False))
    story.append(Spacer(1, 22))

    def block(title, org, name="", ttl=""):
        lines = [Paragraph(f"<b>{_x(title)}</b>", st["body"]), Paragraph(_x(org or ""), st["body"]), Spacer(1, 26)]
        for label, val in (("Signature", ""), ("Printed name", name), ("Title", ttl), ("Date", "")):
            lines.append(Paragraph(f"{label}: " + (f"<u>{_x(val)}</u>" if val else "_" * 34), st["body"]))
            lines.append(Spacer(1, 10))
        return lines
    sig = Table([[block("Contractor", co["name"], co.get("signer_name"), co.get("signer_title")),
                  block("Accepted by (Customer)", p.get("gc") or "")]], colWidths=[CW / 2, CW / 2])
    sig.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
    story.append(KeepTogether([sig]))
    story.append(Spacer(1, 16))
    story.append(Paragraph(f"Please sign, initial each page and return this proposal. Prices valid through {_x(vals['valid_until'])}.", st["center"]))

    doc.build(story, onFirstPage=cover, onLaterPages=lambda c, d: None,
              canvasmaker=lambda *a, **k: _Numbered(*a, footer=footer, **k))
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
