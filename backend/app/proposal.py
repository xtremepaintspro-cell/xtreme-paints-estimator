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
    "governing_state": "Florida",
    "cover_letter": (
        "Dear {attention_or_team},\n\n"
        "{company} is pleased to submit our proposal for the painting and coatings work on {project}, for a base bid "
        "of {base_bid}, based on the contract documents listed in this proposal.\n\n"
        "Part A of this proposal defines our scope of work by area, the paint systems carried, alternates, inclusions, "
        "exclusions and the qualifications our price is based on. Part B sets out the terms and conditions under which "
        "we will perform the work. Part C is the acceptance and signature page.\n\n"
        "This proposal is valid for {valid_days} days, through {valid_until}. We would welcome a scope review meeting "
        "before award. Thank you for the opportunity to bid this project."
    ),
    "scope_summary": (
        "Furnish labor, supervision, equipment and (unless noted otherwise) materials to prepare and paint the surfaces "
        "listed in the Scope of Work below, in accordance with the contract documents listed, the paint manufacturer's "
        "written instructions and the qualifications of this proposal. Only the surfaces and areas listed are included."
    ),
    "schedule": [
        "Pricing assumes work during normal working hours, Monday through Friday, in continuous and uninterrupted "
        "work areas, performed in a reasonable sequence agreed with the Contractor.",
        "We require at least ten (10) working days' notice before mobilization.",
        "Work areas must be enclosed, clean, dry, lit, and within the paint manufacturer's temperature and humidity "
        "limits before we start.",
        "Out-of-sequence work, phasing beyond that shown in the documents, or additional mobilizations requested by "
        "others are extra work.",
    ],
    "payment_terms": [
        "Progress billing monthly, based on the percentage of work completed and materials stored, against a schedule "
        "of values submitted with our first invoice.",
        "Payment is due within thirty (30) days of invoice date, or within ten (10) days after the Contractor receives "
        "payment for our work, whichever is earlier.",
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
        "color fading or chalking, or owner- or Contractor-furnished materials. Manufacturer material warranties are "
        "passed through to the Owner. This warranty is in lieu of all other warranties, expressed or implied."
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
        {"title": "Parties and contract documents", "text":
         "In these terms, \"Subcontractor\" means {company}; \"Contractor\" means the party accepting this proposal; "
         "\"Owner\" means the owner of the Project; and \"Work\" means the work described in Part A of this proposal.\n\n"
         "The agreement between Contractor and Subcontractor consists of (a) this proposal, including Part A (scope, "
         "inclusions, exclusions and qualifications), these terms and the acceptance page, (b) the drawings and "
         "specifications listed in this proposal, to the extent they describe the Work, and (c) written change orders "
         "issued after acceptance. If Contractor issues a subcontract, purchase order or other form, this proposal is "
         "incorporated into it. Where any provision of that form, or of the prime contract flowed down to "
         "Subcontractor, conflicts with the scope, exclusions, qualifications, price or payment terms of this proposal, "
         "this proposal governs unless the parties expressly agree otherwise in a writing signed by both that refers to "
         "the provision being changed."},
        {"title": "Scope of the Work", "text":
         "Subcontractor will furnish the labor, supervision, equipment and (unless the bid is labor-only) materials "
         "needed to perform the Work. Work not described in Part A, or shown only on documents not listed, is not "
         "included. Subcontractor is entitled to rely on the accuracy of the drawings, specifications and information "
         "furnished by Contractor and Owner, and is not responsible for the design or for the selection of products "
         "where these are specified by others."},
        {"title": "Contract sum", "text":
         "Contractor will pay Subcontractor the base bid stated in this proposal, plus any alternates accepted on the "
         "acceptance page, plus or minus approved changes (the \"Contract Sum\"). Prices are valid for {valid_days} "
         "days from the proposal date. If the Work starts more than six (6) months after the bid date, or the price of "
         "a specified material rises by more than five percent (5%) between the bid date and its purchase for reasons "
         "beyond Subcontractor's control, the Contract Sum will be adjusted by the documented increase."},
        {"title": "Schedule and coordination", "text":
         "Contractor will provide a construction schedule before Subcontractor mobilizes and will give reasonable "
         "advance notice of any revision. Subcontractor will perform the Work in the sequence and at the times "
         "reasonably required by that schedule, provided the work areas are ready as stated in Article 8. Durations in "
         "this proposal assume continuous access to complete work areas; interruptions, stacking of trades, phasing or "
         "additional mobilizations not shown in the bid documents entitle Subcontractor to an equitable adjustment of "
         "time and the Contract Sum."},
        {"title": "Progress payments", "text":
         "Subcontractor will submit a schedule of values with its first application for payment and will invoice "
         "monthly for Work performed and materials suitably stored. Contractor will pay each undisputed application "
         "within the time stated in the Payment Terms of this proposal and in no event later than the time required by "
         "applicable prompt payment law (for private projects in Florida, Sections 715.12 and 713.346, Florida "
         "Statutes; for public projects, the applicable public prompt payment act). Owner's payment to Contractor is "
         "not a condition precedent to payment to Subcontractor, and Contractor's obligation to pay is not contingent "
         "on Contractor receiving payment, except where the law of {state} expressly permits such a condition and it "
         "has been separately agreed in writing. If Contractor disputes any part of an application, it will pay the "
         "undisputed amount and notify Subcontractor in writing of the amount disputed and the reasons within ten (10) "
         "days of receipt. Unpaid amounts bear interest as stated in the Payment Terms."},
        {"title": "Retainage and final payment", "text":
         "Retainage, if any, will not exceed the percentage stated in the Payment Terms and will not exceed the "
         "percentage retained by Owner from Contractor for the Work. Retainage for the Work will be released when "
         "Subcontractor's Work is complete, whether or not the Project is complete, within the time stated in the "
         "Payment Terms or required by applicable law, whichever is earlier. Final payment is due upon completion of "
         "the Work and the punch list described in Article 10 and submission of customary closeout documents "
         "(warranty, product data and lien releases conditioned on payment). Release of retainage will not be "
         "delayed for punch-list or warranty items of other trades."},
        {"title": "Changes in the Work", "text":
         "Contractor may order changes in the Work by written change order or written construction change directive "
         "signed by an authorized representative. Subcontractor is not required to perform, and will not be paid for, "
         "extra work without such written authorization, except in an emergency affecting safety. Changes are priced "
         "by agreed lump sum, by the unit prices in this proposal, or, if neither applies, at the time-and-material "
         "rates in this proposal. Deleted work is credited at Subcontractor's estimated cost of that work. If a change "
         "affects the time needed for the Work, the schedule will be adjusted. Subcontractor will give written notice "
         "within ten (10) working days after it becomes aware of an event that it believes entitles it to additional "
         "time or money, describing the event and, as soon as practicable, its estimated cost and time impact."},
        {"title": "Surface readiness and acceptance of substrates", "text":
         "Consistent with PCA Industry Standard P4 (Responsibilities for Inspection and Acceptance of Surfaces), "
         "Contractor is responsible for delivering substrates that are ready to receive the specified coatings: "
         "complete, clean, dry, structurally sound, free of contaminants, within the moisture, pH and temperature "
         "limits of the coating manufacturer, and finished by other trades to the level of finish specified (for "
         "gypsum board, to the GA-214 level specified). Patching, taping, skim-coating, caulking or repair beyond the "
         "surface preparation described in Part A is by others. Subcontractor will notify Contractor of visible "
         "conditions it observes that would adversely affect the Work. Commencement of painting in an area is "
         "acceptance of the substrate in that area only as to conditions reasonably visible at that time; "
         "Subcontractor is not responsible for coating failure caused by latent substrate defects, moisture, "
         "incompatible or failing existing coatings, or work of others."},
        {"title": "Standard of workmanship and inspection", "text":
         "The Work will be performed in a good and workmanlike manner, in accordance with the coating manufacturer's "
         "written instructions and, where specified, the applicable MPI and SSPC standards. A completed surface will "
         "be judged by the definition of a properly painted surface in PCA Industry Standard P1: uniform in "
         "appearance, color, texture, hiding and sheen, and free of runs, sags, holidays, misses and spatter caused by "
         "Subcontractor's forces, when viewed without magnification at a distance of 39 inches or more under normal "
         "lighting conditions and from a normal viewing position. Critical lighting, raking light, artificial light "
         "held close to the surface and mil-thickness testing are not the basis of acceptance unless specified in the "
         "listed documents. Third-party inspection, if required, is the responsibility of the party requiring it and "
         "will be performed at agreed stages of the Work (PCA Industry Standard P2)."},
        {"title": "Benchmark samples, colors and punch list", "text":
         "Before production work, Subcontractor will provide one (1) benchmark sample or drawdown per color and system "
         "if requested, which, once approved in writing, establishes the standard of acceptance for that system (PCA "
         "Industry Standard P5). Contractor will furnish final color selections before mobilization; color changes "
         "after work has started, and deep or accent colors needing extra coats, are extra work. Subcontractor will "
         "perform one (1) punch-list and touch-up trip per area at substantial completion. Touch-up will be performed "
         "to blend, as nearly as practicable, with the surrounding finish; touch-up that is visible only under the "
         "conditions excluded in Article 9 is acceptable. Additional trips, and repair of damage by others, are extra "
         "work."},
        {"title": "Site, access and services", "text":
         "Contractor will provide, at no cost to Subcontractor: safe and unobstructed access to the work areas; a "
         "secure, weather-tight storage area for materials and equipment near the work; temporary power, water, "
         "lighting, ventilation and climate control adequate for the coating manufacturer's requirements; sanitary "
         "facilities; and a dumpster for Subcontractor's debris. Lift and scaffold areas must be cleared, compacted and "
         "level. Subcontractor will keep its work areas reasonably clean and remove its own debris to the dumpster "
         "provided."},
        {"title": "Protection of work and damage by others", "text":
         "Subcontractor will protect adjacent finished surfaces from its own operations. Once an area is painted, "
         "protection of the finished Work is the responsibility of Contractor. Repair of damage caused by Owner, "
         "Contractor, other trades or occupants is extra work. Long-term care of coated surfaces after turnover is the "
         "Owner's responsibility (PCA Industry Standard P8)."},
        {"title": "Materials furnished by others", "text":
         "Where coatings or sundries are furnished by Owner or Contractor, Subcontractor is not responsible for their "
         "quality, suitability, quantity, coverage, color or timely delivery, and delays or additional work caused by "
         "them are extra work."},
        {"title": "Safety and hazardous materials", "text":
         "Subcontractor will comply with applicable OSHA regulations and with Contractor's written site safety plan, "
         "provided before mobilization. The Work does not include identifying, testing, handling, removing, abating or "
         "disposing of lead-based paint, asbestos, mold, PCBs or other hazardous materials not brought to the site by "
         "Subcontractor. If such materials are encountered, Subcontractor may stop work in the affected area until the "
         "condition is resolved by others, with an equitable adjustment of time and the Contract Sum."},
        {"title": "Insurance", "text":
         "Subcontractor will maintain the insurance described in the Insurance and Bonds section of this proposal and "
         "will furnish certificates on request. Requirements for higher limits, special endorsements, project-specific "
         "policies, waivers of subrogation beyond those available on Subcontractor's existing policies, or bonds are "
         "extra cost unless included in the Contract Sum. Contractor will maintain, or cause Owner to maintain, "
         "builder's risk insurance covering the Work in place and stored materials."},
        {"title": "Indemnification", "text":
         "To the fullest extent permitted by law, Subcontractor will indemnify and hold harmless Contractor and Owner "
         "from claims, damages, losses and expenses for bodily injury or property damage, but only to the extent "
         "caused by the negligence, recklessness or intentional wrongful misconduct of Subcontractor or persons for "
         "whom Subcontractor is legally responsible. Subcontractor has no obligation to indemnify any party for that "
         "party's own negligence or the negligence of others. Contractor will indemnify Subcontractor on the same "
         "basis for claims to the extent caused by Contractor, Owner or their other subcontractors. This Article is "
         "intended to comply with applicable anti-indemnity law, including, for projects in Florida, Section 725.06, "
         "Florida Statutes, and will be limited and construed so that it is enforceable."},
        {"title": "Warranty", "text":
         "Subcontractor's warranty is stated in the Warranty section of this proposal. It is Subcontractor's only "
         "warranty and is in lieu of all other warranties, express or implied, including implied warranties of "
         "merchantability and fitness for a particular purpose. Warranty claims must be made in writing within the "
         "warranty period and Subcontractor must be given reasonable access to inspect and correct."},
        {"title": "Delays", "text":
         "Subcontractor is not liable for delay caused by Owner, Contractor, other trades, changes in the Work, "
         "unavailable work areas, weather, fire, flood, epidemics, labor disputes, material shortages or price "
         "volatility, acts of governmental authorities, or other causes beyond its reasonable control. In those cases "
         "the time for performance will be extended for the period of the delay, and Subcontractor will be compensated "
         "for additional costs caused by delays for which Owner or Contractor is responsible. Acceleration, overtime or "
         "resequencing requested by others is extra work. Liquidated damages are not accepted unless stated in Part A, "
         "and then only to the extent Subcontractor caused the delay."},
        {"title": "Suspension for non-payment", "text":
         "If any undisputed amount is not paid within seven (7) days after it is due, Subcontractor may, after giving "
         "seven (7) days' written notice, suspend the Work until payment is received, without liability for resulting "
         "delay. The schedule will be extended and the Contract Sum increased by the reasonable costs of shutdown, "
         "delay and remobilization. Suspension under this Article is not a breach by Subcontractor."},
        {"title": "Default and termination", "text":
         "If either party materially fails to perform and does not begin to cure within seven (7) days after written "
         "notice describing the failure, and diligently complete the cure, the other party may terminate this "
         "agreement for cause by further written notice. Contractor may also terminate for its convenience, or upon "
         "termination of the prime contract, by written notice; in that case Contractor will pay Subcontractor for "
         "Work performed and materials ordered or stored, approved changes, and reasonable demobilization costs and "
         "other costs incurred because of the termination. Retainage is due with that payment."},
        {"title": "Backcharges", "text":
         "No backcharge or claim against Subcontractor for cleanup, damage or corrective work will be accepted unless "
         "Contractor gives written notice describing the condition and allows Subcontractor at least forty-eight (48) "
         "hours to correct it (except in an emergency), and then only for the reasonable, documented cost of the "
         "correction."},
        {"title": "Lien and bond rights", "text":
         "Nothing in this agreement waives Subcontractor's rights under construction lien or payment bond laws, "
         "including, for projects in Florida, Part I of Chapter 713, Florida Statutes, or under Section 255.05, "
         "Florida Statutes, for public projects. Subcontractor may serve notices to owner and other statutory notices "
         "to preserve those rights; such notices are routine and are not a sign of a dispute. Lien waivers and "
         "releases given by Subcontractor will be in the statutory form where one is required, conditioned on receipt "
         "of the payment covered, and limited to the amount actually paid."},
        {"title": "Limitation of liability", "text":
         "Neither party is liable to the other for indirect, incidental, special or consequential damages, including "
         "loss of use, loss of business or lost profits, arising out of this agreement. Except for its obligations "
         "under Article 16 (Indemnification) to the extent covered by its insurance, Subcontractor's total liability "
         "arising out of the Work is limited to the Contract Sum."},
        {"title": "Dispute resolution and governing law", "text":
         "The parties will first try to resolve any dispute through good-faith negotiation between representatives with "
         "authority to settle it, and then by mediation before a mutually acceptable mediator, with the mediator's fee "
         "shared equally, before starting litigation or arbitration. This agreement is governed by the laws of {state}. "
         "Venue for any proceeding is the county in which the Project is located. The prevailing party in any "
         "proceeding to enforce this agreement is entitled to recover its reasonable attorneys' fees and costs, "
         "including on appeal. Subcontractor will continue the Work during a dispute provided undisputed payments are "
         "made when due."},
        {"title": "General provisions", "text":
         "Neither party may assign this agreement without the other's written consent, except that Subcontractor may "
         "assign payments due to it. Notices must be in writing and delivered by hand, by courier, or by email with "
         "confirmation of receipt, to the addresses on this proposal. If any provision is found unenforceable, it will "
         "be enforced to the maximum extent permitted and the remaining provisions remain in effect. A waiver of any "
         "provision on one occasion is not a waiver on any other occasion. This agreement may be signed in "
         "counterparts and by electronic signature, each of which is an original. This proposal, including Parts A, B "
         "and C and any documents expressly incorporated, is the entire agreement between the parties for the Work and "
         "supersedes prior negotiations; it may be amended only in a writing signed by both parties."},
    ],
    "acceptance_text": (
        "By signing below, Contractor accepts this proposal, including the scope of work, inclusions, exclusions, "
        "qualifications, payment terms and the terms and conditions in Part B, and authorizes {company} to perform the "
        "Work for the base bid plus the alternates marked as accepted below. Each signatory represents that they are "
        "authorized to bind the party for which they sign."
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


# Earlier built-in wording. A saved section still equal to it was never edited by the company, so it follows the
# current default (an edited section is kept as the company wrote it).
_OLD_DEFAULTS = Path(__file__).resolve().parent / "assets" / "template_v1.json"


def get_template() -> dict:
    t = _get("proposal_template", DEFAULT_TEMPLATE)
    try:
        import json
        old = json.loads(_OLD_DEFAULTS.read_text())
    except (OSError, ValueError):
        return t
    for k, v in old.items():
        if k in t and t[k] == v and v != DEFAULT_TEMPLATE[k]:
            t[k] = copy.deepcopy(DEFAULT_TEMPLATE[k])
    return t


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
