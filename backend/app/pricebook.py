"""Price book: CSV import/export, manual supplier quotes, product matching."""
from __future__ import annotations

import csv
import io
import re
from pathlib import Path

from . import db

COLUMNS = ["record_type", "code", "description", "manufacturer", "category", "unit", "package_size", "package_price",
           "coverage_sf_per_gal", "compatible_substrates", "usage_basis", "usage_per_package", "activity", "surface",
           "production_rate", "production_unit", "crew_size", "rate", "price_source", "effective_date", "notes"]
NUMERIC = {"package_size", "package_price", "coverage_sf_per_gal", "usage_per_package", "production_rate", "crew_size", "rate"}
RECORD_TYPES = {"material", "sundry", "labor_rate", "production", "equipment"}
SAMPLE_CSV = Path(__file__).resolve().parent.parent / "sample_data" / "sample_price_book.csv"


def _num(v):
    if v is None:
        return None
    v = str(v).strip().replace("$", "").replace(",", "")
    if v == "":
        return None
    return float(v)


def validate_row(row: dict, line: int) -> tuple[dict | None, list[str]]:
    errs = []
    r = {k: ("" if row.get(k) is None else str(row.get(k))).strip() for k in COLUMNS}
    rt = r["record_type"].lower()
    if rt not in RECORD_TYPES:
        return None, [f"Line {line}: record_type must be one of {sorted(RECORD_TYPES)}"]
    r["record_type"] = rt
    if not r["code"]:
        errs.append(f"Line {line}: code is required")
    out = {}
    for k in COLUMNS:
        if k in NUMERIC:
            try:
                out[k] = _num(r[k])
            except ValueError:
                errs.append(f"Line {line}: {k} '{r[k]}' is not a number")
                out[k] = None
        else:
            out[k] = r[k]
    need = {"material": ["package_size", "package_price", "coverage_sf_per_gal"], "sundry": ["package_price", "usage_per_package"],
            "labor_rate": ["rate"], "production": ["production_rate"], "equipment": ["rate"]}[rt]
    for k in need:
        if out.get(k) in (None, 0):
            errs.append(f"Line {line}: {rt} rows need {k}")
    if rt == "production" and (not out["activity"] or not out["surface"]):
        errs.append(f"Line {line}: production rows need activity and surface")
    if out.get("crew_size") is None:
        out["crew_size"] = 1
    if not out["effective_date"]:
        errs.append(f"Line {line}: effective_date is required (price history)")
    return (out if not errs else None), errs


def import_csv(text: str, mode: str = "merge") -> dict:
    reader = csv.DictReader(io.StringIO(text))
    missing = [c for c in ("record_type", "code") if c not in (reader.fieldnames or [])]
    if missing:
        return {"imported": 0, "errors": [f"CSV is missing columns: {missing}. Expected: {', '.join(COLUMNS)}"]}
    rows, errors = [], []
    for i, row in enumerate(reader, start=2):
        if not any((v or "").strip() for v in row.values()):
            continue
        r, errs = validate_row(row, i)
        errors += errs
        if r:
            rows.append(r)
    if errors:
        return {"imported": 0, "errors": errors}
    if mode == "replace":
        db.execute("DELETE FROM pricebook_items")
    n = 0
    for r in rows:
        # same code + package size + type + activity/surface + effective date = same row -> update
        ex = db.q1("""SELECT id FROM pricebook_items WHERE record_type=? AND code=? AND IFNULL(package_size,-1)=IFNULL(?,-1)
                      AND activity=? AND surface=? AND effective_date=?""",
                   (r["record_type"], r["code"], r["package_size"], r["activity"], r["surface"], r["effective_date"]))
        if ex:
            db.update("pricebook_items", ex["id"], r)
        else:
            db.insert("pricebook_items", r)
        n += 1
    return {"imported": n, "errors": []}


def export_csv() -> str:
    out = io.StringIO()
    w = csv.DictWriter(out, fieldnames=COLUMNS + ["is_quote"])
    w.writeheader()
    for r in db.q("SELECT * FROM pricebook_items ORDER BY record_type, code, package_size"):
        w.writerow({k: ("" if r.get(k) is None else r.get(k)) for k in COLUMNS + ["is_quote"]})
    return out.getvalue()


def load_sample_if_empty() -> None:
    if not db.q1("SELECT 1 FROM pricebook_items") and SAMPLE_CSV.exists():
        import_csv(SAMPLE_CSV.read_text(encoding="utf-8"))


def current_items() -> list[dict]:
    """Latest effective row per (type, code, package, activity, surface). Supplier quotes win over catalog
    rows with the same or older date."""
    rows = db.q("SELECT * FROM pricebook_items ORDER BY effective_date, is_quote, id")
    latest: dict[tuple, dict] = {}
    for r in rows:
        k = (r["record_type"], r["code"], r["package_size"], r["activity"], r["surface"])
        latest[k] = r
    return list(latest.values())


STOP = {"INTERIOR", "LATEX", "ACRYLIC", "COAT", "COATS", "1", "2", "OF", "THE", "AND", "-", "WATERBORNE", "WATER", "BASED"}


def _toks(s: str) -> set[str]:
    s = (s or "").upper().replace("EGGSHELL", "EG-SHEL").replace("SEMI GLOSS", "SEMI-GLOSS")
    toks = set(re.findall(r"[A-Z0-9][A-Z0-9\-]*", s))
    return {t for t in toks if t not in STOP}


def match_product(text: str, categories: tuple[str, ...], items: list[dict] | None = None) -> str:
    """Best price-book material for a product description; '' when nothing matches well enough."""
    want = _toks(text)
    if not want:
        return ""
    items = items if items is not None else current_items()
    best, score = "", 0.0
    for it in items:
        if it["record_type"] != "material" or it["category"] not in categories:
            continue
        have = _toks(it["description"] + " " + it["code"])
        hit = len(want & have) / len(want)
        if hit > score:
            best, score = it["code"], hit
    return best if score >= 0.6 else ""


def auto_match(it: dict, items: list[dict] | None = None) -> None:
    """Fill primer/finish price-book codes on a scope item dict when they are empty."""
    if not it.get("in_scope", 1) or not it.get("finish_tag"):
        return
    items = items if items is not None else current_items()
    if not it.get("finish_product_code") and it.get("product"):
        it["finish_product_code"] = match_product(f"{it['product']} {it.get('sheen', '')}", ("finish", "specialty"), items)
    primer = it.get("primer") or ""
    if not it.get("primer_product_code") and primer and not primer.lower().startswith("none"):
        it["primer_product_code"] = match_product(re.sub(r"^\d+\s+coats?\s+", "", primer, flags=re.I), ("primer", "block_filler"), items)
