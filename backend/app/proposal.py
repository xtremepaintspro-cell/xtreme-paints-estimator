"""Proposal content: company profile, company-wide proposal template, per-project overrides.

Everything the customer proposal prints that is not a number lives here. The company profile and the template are
company-wide (app_settings table); a project can override any template section and adds its own recipient details.
build_inputs() resolves all of it into the revision snapshot, so a saved proposal never changes when the template does.
"""
from __future__ import annotations

import copy
import hashlib
import io
import re
from datetime import date, timedelta
from pathlib import Path

from . import db

DEFAULT_COMPANY = {
    "name": "Xtreme Paints LLC", "tagline": "Commercial Painting Contractor", "address": "", "phone": "", "email": "",
    "website": "", "license": "", "logo": "default",
    "signer_name": "", "signer_title": "", "estimator_name": "", "estimator_phone": "", "estimator_email": "",
}

STATE_FALLBACK = "the state in which the Project is located"

DEFAULT_TEMPLATE = {
    "title": "Painting & Coatings Proposal",
    "governing_state": "",
    "cover_letter": (
        "Dear {attention_or_team},\n\n"
        "Thank you for the opportunity to bid the painting and coatings work for {project}. {company} is pleased to "
        "submit this proposal for a base bid of {base_bid}, based on the documents listed in this proposal.\n\n"
        "The following pages describe our scope of work by area, the paint systems and colors we have carried, "
        "alternates, inclusions, exclusions and the qualifications our price is based on, together with our payment "
        "terms, warranty and contract terms.\n\n"
        "This proposal is valid for {valid_days} days, through {valid_until}. Please contact us with any questions or "
        "to schedule a scope review. We look forward to working with you."
    ),
    "scope_summary": (
        "Furnish labor, supervision, equipment and (unless noted otherwise) materials to prepare and paint the surfaces "
        "listed in the Scope of Work below, in accordance with the documents listed, the paint manufacturer's written "
        "instructions and the qualifications of this proposal. Only the surfaces and areas listed are included."
    ),
    "schedule": [
        "Pricing assumes work during normal working hours, Monday through Friday, in continuous and uninterrupted "
        "work areas, performed in a reasonable sequence agreed with the General Contractor.",
        "We require at least ten (10) working days' notice before mobilization.",
        "Work areas must be enclosed, clean, dry, lit, and within the paint manufacturer's temperature and humidity "
        "limits before we start.",
        "Out-of-sequence work, phasing beyond that shown in the documents, or additional mobilizations requested by "
        "others are extra work.",
    ],
    "payment_terms": [
        "Progress billing monthly, based on the percentage of work completed and materials stored, against a schedule "
        "of values submitted with our first invoice.",
        "Payment is due within thirty (30) days of invoice date.",
        "Retainage, if any, shall not exceed five percent (5%) and shall be released within thirty (30) days after "
        "completion of our work.",
        "Approved change orders are billed in full with the next progress invoice.",
        "Past-due balances accrue interest at 1.5% per month or the maximum rate allowed by law, whichever is less.",
    ],
    "warranty": (
        "{company} warrants its workmanship for one (1) year from substantial completion of our work. During that "
        "period we will repair, at no charge, peeling, blistering or other coating failures caused by defective "
        "workmanship. This warranty does not cover damage by others, abuse, normal wear, structural or substrate "
        "movement, moisture or water intrusion, failure of the substrate or of existing coatings, efflorescence, "
        "color fading or chalking, or owner- or GC-furnished materials. Manufacturer material warranties are passed "
        "through to the Owner. This warranty is in lieu of all other warranties, expressed or implied."
    ),
    "insurance": [
        "{company} carries Commercial General Liability, Automobile Liability and Workers' Compensation insurance. "
        "Certificates of insurance are available on request.",
        "Additional insured status can be provided on our insurer's standard endorsement forms. Special coverages, "
        "higher limits, waivers or project-specific policies are extra cost unless stated.",
        "Performance and payment bonds are not included. If bonds are required, add the bond premium to the contract amount.",
    ],
    "unit_prices": [],
    "tm_rates": [
        {"description": "Painter, regular time", "unit": "hour", "rate": None},
        {"description": "Painter, overtime / weekends", "unit": "hour", "rate": None},
        {"description": "Foreman / supervisor", "unit": "hour", "rate": None},
        {"description": "Materials and sundries", "unit": "", "rate_text": "Cost plus 15%"},
        {"description": "Equipment and lifts", "unit": "", "rate_text": "Cost plus 15%"},
    ],
    "terms": [
        {"title": "Acceptance", "text": "This proposal becomes an agreement when signed by both parties, or when "
         "{company} is directed to begin the work. If a subcontract or purchase order is issued, this proposal, "
         "including its scope, exclusions, qualifications and these terms, is incorporated into it by reference."},
        {"title": "Price validity", "text": "Prices are valid for {valid_days} days from the proposal date. If the work "
         "starts more than six (6) months after the bid date, or material prices rise by more than five percent (5%) "
         "before installation, the contract amount will be adjusted for the documented increase."},
        {"title": "Changes and extra work", "text": "No extra work will be performed without a written change order or "
         "written direction from an authorized representative. Extra work is priced by agreed lump sum or at the time "
         "and material rates in this proposal. Deleted work is credited at our cost for that work."},
        {"title": "Surface conditions", "text": "Surfaces will be accepted for painting as delivered by other trades. "
         "Patching, taping, caulking or repair beyond minor filling of nail holes and hairline cracks is by others. "
         "{company} is not responsible for coating failure caused by defective, wet or incompatible substrates or "
         "existing coatings. Moisture testing, if required, is by others."},
        {"title": "Site access and services", "text": "The General Contractor will provide access to work areas, a "
         "secure storage area for materials, temporary power, water, lighting, heating/ventilation, sanitary "
         "facilities and a debris container. Lifts require suitable, cleared and level surfaces."},
        {"title": "Schedule and delays", "text": "{company} is not liable for delays caused by others or by events "
         "beyond its control, including weather, material shortages, labor disputes and acts of authorities. "
         "Acceleration, overtime or resequencing requested by others will be paid as extra work."},
        {"title": "Colors and samples", "text": "Color selections are required before mobilization. One (1) drawdown or "
         "sample per color is included. Color changes after work has started, accent colors and deep-base colors "
         "requiring additional coats are extra work."},
        {"title": "Materials furnished by others", "text": "When paint or primer is furnished by others, {company} is not "
         "responsible for its quality, quantity, coverage, color or delivery, and delays caused by it are extra."},
        {"title": "Protection and damage by others", "text": "Once an area is painted, protection of the finished work "
         "is by others. Repair of damage caused by other trades or occupants is extra work."},
        {"title": "Touch-up and punch list", "text": "One (1) punch-list and touch-up trip at substantial completion is "
         "included. Additional trips, and touch-up of damage by others, are extra work."},
        {"title": "Hazardous materials", "text": "Testing, handling, abatement or disposal of lead, asbestos, mold, PCBs "
         "or other hazardous materials is excluded. If such materials are encountered, {company} may stop work in the "
         "affected area until the condition is resolved by others, with an extension of time."},
        {"title": "Backcharges", "text": "No backcharge will be accepted unless {company} receives written notice and a "
         "reasonable opportunity (not less than 48 hours) to correct the condition."},
        {"title": "Payment and right to stop work", "text": "Payment is not conditioned on the Owner's payment to the "
         "General Contractor except as allowed by law. If an undisputed amount is unpaid for more than fifteen (15) "
         "days past due, {company} may stop work after seven (7) days' written notice, with costs of demobilization "
         "and remobilization added to the contract. {company} reserves all lien and payment bond rights."},
        {"title": "Indemnity", "text": "Each party indemnifies the other to the extent of its own negligence or that of "
         "persons for whom it is responsible, and only to the extent permitted by law."},
        {"title": "Limitation of liability", "text": "Neither party is liable to the other for indirect, incidental or "
         "consequential damages, including loss of use or lost profits. {company}'s total liability is limited to the "
         "amount of this contract."},
        {"title": "Safety", "text": "{company} will follow applicable OSHA regulations and the General Contractor's site "
         "safety plan, provided to us before mobilization."},
        {"title": "Disputes and governing law", "text": "The parties will first try to resolve disputes by good-faith "
         "negotiation and then by mediation. This agreement is governed by the laws of {state}. The prevailing party in "
         "any proceeding is entitled to reasonable attorneys' fees and costs."},
        {"title": "Entire agreement", "text": "This proposal, including all sections and these terms, is the entire "
         "agreement between the parties for this work and may be changed only in writing signed by both parties."},
    ],
    "acceptance_text": (
        "The undersigned accepts this proposal, including the scope of work, exclusions, qualifications, payment terms "
        "and contract terms, and authorizes {company} to perform the work for the base bid plus any alternates "
        "selected below."
    ),
}

# per-project only (who the proposal goes to, timing)
PROJECT_FIELDS = ["attention", "recipient_address", "recipient_email", "recipient_phone", "start_date", "duration",
                  "proposal_date", "notes_to_customer"]
TEXT_KEYS = ["title", "governing_state", "cover_letter", "scope_summary", "warranty", "acceptance_text"]
LIST_KEYS = ["schedule", "payment_terms", "insurance"]
TABLE_KEYS = ["unit_prices", "tm_rates", "terms"]
TEMPLATE_KEYS = TEXT_KEYS + LIST_KEYS + TABLE_KEYS


def _get(key: str, default: dict) -> dict:
    row = db.q1("SELECT data FROM app_settings WHERE key=?", (key,))
    out = copy.deepcopy(default)
    if row and isinstance(row["data"], dict):
        out.update({k: v for k, v in row["data"].items() if k in default})
    return out


def _put(key: str, data: dict) -> None:
    import json
    if db.q1("SELECT 1 FROM app_settings WHERE key=?", (key,)):
        db.execute("UPDATE app_settings SET data=? WHERE key=?", (json.dumps(data), key))
    else:
        db.execute("INSERT INTO app_settings (key, data) VALUES (?,?)", (key, json.dumps(data)))


def get_company() -> dict:
    return _get("company", DEFAULT_COMPANY)


def save_company(data: dict) -> dict:
    c = get_company()
    for k, v in data.items():
        if k in DEFAULT_COMPANY and k != "logo":
            c[k] = (v or "").strip() if isinstance(v, str) else v
    _put("company", c)
    return c


def save_logo(raw: bytes) -> dict:
    """Store an uploaded logo as PNG under a content hash (immutable, so saved revisions keep their logo)."""
    from PIL import Image
    try:
        im = Image.open(io.BytesIO(raw))
        im.load()
    except Exception:
        raise ValueError("That file is not an image. Upload a PNG or JPG logo.")
    im = im.convert("RGBA")
    if max(im.size) > 1600:
        im.thumbnail((1600, 1600))
    out = io.BytesIO()
    im.save(out, "PNG")
    data = out.getvalue()
    name = hashlib.sha256(data).hexdigest()[:20] + ".png"
    d = db.FILES_DIR / "logos"
    d.mkdir(parents=True, exist_ok=True)
    (d / name).write_bytes(data)
    c = get_company()
    c["logo"] = name
    _put("company", c)
    return c


def clear_logo() -> dict:
    c = get_company()
    c["logo"] = ""
    _put("company", c)
    return c


DEFAULT_LOGO = Path(__file__).resolve().parent / "assets" / "logo_default.png"


def logo_path(name: str):
    if name == "default":
        return DEFAULT_LOGO if DEFAULT_LOGO.exists() else None
    if not name or not re.fullmatch(r"[0-9a-f]{20}\.png", name):
        return None
    p = db.FILES_DIR / "logos" / name
    return p if p.exists() else None


def get_template() -> dict:
    return _get("proposal_template", DEFAULT_TEMPLATE)


def _clean_section(k: str, v):
    if k in TEXT_KEYS:
        return (v or "").strip() if isinstance(v, str) else ""
    if k in LIST_KEYS:
        return [x.strip() for x in (v or []) if isinstance(x, str) and x.strip()]
    if k == "terms":
        return [{"title": (t.get("title") or "").strip(), "text": (t.get("text") or "").strip()}
                for t in (v or []) if isinstance(t, dict) and ((t.get("title") or "").strip() or (t.get("text") or "").strip())]
    rows = []
    for r in v or []:
        if not isinstance(r, dict) or not (r.get("description") or "").strip():
            continue
        rate = r.get("rate")
        try:
            rate = None if rate in (None, "") else round(float(rate), 2)
        except (TypeError, ValueError):
            raise ValueError(f"Rate for '{r.get('description')}' must be a number (or use the text column).")
        rows.append({"description": r["description"].strip(), "unit": (r.get("unit") or "").strip(), "rate": rate,
                     "rate_text": (r.get("rate_text") or "").strip()})
    return rows


def save_template(data: dict) -> dict:
    t = get_template()
    for k, v in data.items():
        if k in TEMPLATE_KEYS:
            t[k] = _clean_section(k, v)
    _put("proposal_template", t)
    return t


def reset_template() -> dict:
    _put("proposal_template", copy.deepcopy(DEFAULT_TEMPLATE))
    return get_template()


# ------------------------------------------------------------------ per project

def get_project(settings: dict) -> dict:
    """Project overrides live in estimate settings under 'proposal': {fields..., overrides: {section: value}}."""
    p = settings.get("proposal") or {}
    out = {k: p.get(k, "") or "" for k in PROJECT_FIELDS}
    out["overrides"] = {k: v for k, v in (p.get("overrides") or {}).items() if k in TEMPLATE_KEYS}
    out["include_unit_prices"] = p.get("include_unit_prices", True)
    out["include_tm_rates"] = p.get("include_tm_rates", True)
    out["include_systems"] = p.get("include_systems", True)
    return out


def clean_project(data: dict) -> dict:
    out = {k: (data.get(k) or "").strip() for k in PROJECT_FIELDS}
    out["overrides"] = {k: _clean_section(k, v) for k, v in (data.get("overrides") or {}).items() if k in TEMPLATE_KEYS}
    for k in ("include_unit_prices", "include_tm_rates", "include_systems"):
        out[k] = bool(data.get(k, True))
    return out


def resolve(settings: dict) -> dict:
    """Company + template + project overrides -> what the proposal prints. Stored in the revision snapshot."""
    t = get_template()
    pp = get_project(settings)
    sections = {k: copy.deepcopy(pp["overrides"].get(k, t[k])) for k in TEMPLATE_KEYS}
    company = get_company()
    # older projects kept company details in estimate settings: use them where the company profile is blank
    legacy = settings.get("company") or {}
    for k in ("phone", "email", "license", "address", "tagline"):
        if not company.get(k) and legacy.get(k):
            company[k] = legacy[k]
    return {"company": company, "sections": sections, "project": {k: pp[k] for k in PROJECT_FIELDS},
            "include": {k: pp[k] for k in ("include_unit_prices", "include_tm_rates", "include_systems")},
            "overridden": sorted(pp["overrides"].keys())}


class _Safe(dict):
    def __missing__(self, k):
        return "{" + k + "}"


def fill(text: str, values: dict) -> str:
    try:
        return text.format_map(_Safe(values))
    except (ValueError, IndexError):
        return text


def placeholders(rev_like: dict, prop: dict, final_price: float) -> dict:
    p = rev_like["project"]
    co = prop["company"]
    pr = prop["project"]
    s = rev_like["settings"]
    days = int(s.get("proposal_valid_days") or 30)
    try:
        d0 = date.fromisoformat(pr.get("proposal_date") or rev_like.get("date") or date.today().isoformat())
    except ValueError:
        d0 = date.today()
    state = (prop["sections"].get("governing_state") or "").strip()
    return {
        "company": co.get("name") or "Xtreme Paints LLC", "project": p.get("name") or "", "location": p.get("address") or "",
        "owner": p.get("client") or "", "recipient": p.get("gc") or "", "attention": pr.get("attention") or "",
        "attention_or_team": pr.get("attention") or (f"{p['gc']} team" if p.get("gc") else "Estimating Team"),
        "base_bid": f"${final_price:,.2f}", "valid_days": str(days), "valid_until": (d0 + timedelta(days=days)).strftime("%B %d, %Y"),
        "bid_date": p.get("bid_date") or "", "date": d0.strftime("%B %d, %Y"),
        "state": f"the State of {state}" if state and not state.lower().startswith("the ") else (state or STATE_FALLBACK),
    }


def checklist(prop: dict, settings: dict) -> list[dict]:
    """Things to fix before sending. Never blocks; shown on the Proposal tab."""
    co, sec, pr = prop["company"], prop["sections"], prop["project"]
    out = []

    def add(level, msg):
        out.append({"level": level, "message": msg})
    if not co.get("logo"):
        add("info", "No logo uploaded: the proposal uses a text wordmark.")
    for k, label in (("phone", "phone"), ("email", "email"), ("address", "address"), ("license", "license / registration number")):
        if not co.get(k):
            add("warning", f"Company {label} is blank.")
    if not co.get("signer_name"):
        add("warning", "Company signer (name and title for the signature block) is blank.")
    if not pr.get("attention"):
        add("info", "No 'Attention' contact: the cover letter is addressed to the GC's estimating team.")
    if prop["include"].get("include_tm_rates") and any(r.get("rate") is None and not r.get("rate_text") for r in sec["tm_rates"]):
        add("warning", "Some time-and-material rates have no rate: those rows are left off the proposal.")
    if not (sec.get("governing_state") or "").strip():
        add("info", "Governing state not set: terms say 'the state in which the Project is located'.")
    if not settings.get("inclusions"):
        add("warning", "No inclusions listed (Estimate > Settings).")
    return out
