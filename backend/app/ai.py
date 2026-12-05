"""Optional Claude-assisted interpretation of schedules, notes, specs and visual callouts.

The API key stays on the server (environment variable or backend/.env). Claude only proposes scope items and
questions; every proposal is stored as 'needs review', must quote its source, and never carries a quantity,
scale or dimension. Deterministic code does all measuring and pricing.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re

from . import db, ingest
from .textutil import norm

MODEL = os.environ.get("XP_CLAUDE_MODEL", "claude-opus-5-5")
MAX_PAGES = int(os.environ.get("XP_AI_MAX_PAGES", "12"))
MAX_IMAGES = int(os.environ.get("XP_AI_MAX_IMAGES", "4"))

SURFACES = ["wall", "ceiling", "door", "frame", "trim", "exposed_structure", "exterior_wall", "specialty"]
_s = {"type": "string"}
SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["items", "issues"],
    "properties": {
        "items": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["page_id", "quote", "room_number", "room_name", "elevation", "surface", "substrate", "prep",
                         "primer", "finish_coats", "product", "manufacturer", "color_name", "color_code", "sheen",
                         "finish_tag", "alternate", "notes"],
            "properties": {
                "page_id": {"type": "integer"}, "quote": _s, "room_number": _s, "room_name": _s, "elevation": _s,
                "surface": {"type": "string", "enum": SURFACES}, "substrate": _s, "prep": _s, "primer": _s,
                "finish_coats": {"type": ["integer", "null"]}, "product": _s, "manufacturer": _s, "color_name": _s,
                "color_code": _s, "sheen": _s, "finish_tag": _s, "alternate": _s, "notes": _s}}},
        "issues": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["page_id", "quote", "kind", "message", "question"],
            "properties": {"page_id": {"type": "integer"}, "quote": _s,
                           "kind": {"type": "string", "enum": ["conflict", "missing_info", "unclear_responsibility", "missing_document", "other"]},
                           "message": _s, "question": _s}}},
    },
}

SYSTEM = """You are a senior commercial painting estimator reading a general contractor's bid documents.
Extract only painting and coating scope (Division 09 painting, high-performance and specialty coatings, finish
schedules, door/frame finishes, exterior elevations, alternates and addenda).

Rules:
- Use only what the documents say. Leave a field as an empty string (or null for finish_coats) when it is not stated.
  Never invent colors, products, sheens, coats, dimensions, heights, scales or quantities.
- Every item and issue must include page_id and a short verbatim quote copied exactly from that page's text, so a
  person can find the source.
- If documents disagree, add an issue of kind "conflict" describing both sides, and write a clear question for the GC.
- Flag "color by owner", missing information, unclear responsibility (by others / NIC), and referenced documents that
  are not provided.
- Later revisions and addenda govern earlier sheets; say so in notes when they change something."""


def _load_env_file() -> None:
    path = db.BASE_DIR / ".env"
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_env_file()


def enabled() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"))


def _pages_for(project_id: int, page_ids: list[int] | None) -> list[dict]:
    rows = db.q("""SELECT p.*, d.work_pdf_path, d.filename FROM pages p JOIN documents d ON d.id=p.document_id
                   WHERE p.project_id=? AND p.superseded_by IS NULL AND p.duplicate_of IS NULL ORDER BY d.upload_seq, p.page_index""",
                (project_id,))
    if page_ids:
        rows = [r for r in rows if r["id"] in page_ids]
    else:
        rows = [r for r in rows if r["is_painting"]]
    return rows[:MAX_PAGES]


def build_request(pages: list[dict]) -> list[dict]:
    content: list[dict] = []
    images = 0
    for p in pages:
        if (p["is_raster"] or "exterior_elevations" in (p["doc_types"] or [])) and images < MAX_IMAGES:
            png = ingest.render_page(p["work_pdf_path"], p["page_index"], 1.4)
            content.append({"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                                        "data": base64.b64encode(png).decode()}})
            images += 1
        content.append({"type": "text", "text": (
            f"=== page_id {p['id']} | sheet {p['sheet_number'] or '?'} | {p['title']} | rev {p['revision']} {p['rev_date']} | "
            f"file {p['filename']} p.{p['pdf_page_number']} | text from {p['text_source']} ===\n{p['text']}\n")})
    content.append({"type": "text", "text": "Extract the painting scope items and issues from the pages above."})
    return content


def call_claude(content: list[dict]) -> dict:
    import anthropic

    client = anthropic.Anthropic()
    with client.beta.messages.stream(
        model=MODEL,
        max_tokens=64000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        thinking={"type": "adaptive"},
        output_config={"effort": "high", "format": {"type": "json_schema", "schema": SCHEMA}},
        system=SYSTEM,
        messages=[{"role": "user", "content": content}],
    ) as stream:
        msg = stream.get_final_message()
    if msg.stop_reason == "refusal":
        raise RuntimeError("Claude declined this request.")
    if msg.stop_reason == "max_tokens":
        raise RuntimeError("Claude's answer was cut off (too many pages). Select fewer pages and retry.")
    text = next((b.text for b in msg.content if b.type == "text"), "")
    return json.loads(text)


def _locate(page: dict, quote: str):
    """Find the quote in the page's lines; returns bbox or None (unverified)."""
    qn = norm(quote)
    if not qn:
        return None, False
    for ln in page["lines"] or []:
        ln_n = norm(ln["text"])
        if qn in ln_n or (len(ln_n) > 8 and ln_n in qn):
            return ln["bbox"], True
    return None, qn[:40] in norm(page["text"])


def interpret(project_id: int, page_ids: list[int] | None = None, caller=call_claude) -> dict:
    pages = _pages_for(project_id, page_ids)
    if not pages:
        return {"items": 0, "issues": 0, "message": "No painting-related pages to interpret."}
    data = caller(build_request(pages))
    by_id = {p["id"]: p for p in pages}
    n_items = n_issues = 0
    for it in data.get("items", []):
        p = by_id.get(it.get("page_id"))
        if not p:
            continue
        bbox, verified = _locate(p, it.get("quote", ""))
        src = {"page_id": p["id"], "sheet": p["sheet_number"], "pdf_page": p["pdf_page_number"], "file": p["filename"],
               "snippet": it.get("quote", "")[:240], "bbox": bbox}
        issues = [] if verified else [{"type": "unverified_quote", "message": "AI quote could not be found verbatim on the cited page - verify.", "question": ""}]
        key = "ai:" + hashlib.sha1(json.dumps([it.get(k) for k in ("room_number", "elevation", "surface", "finish_tag", "alternate")]).encode()).hexdigest()[:12]
        vals = {k: it.get(k) for k in ("room_number", "room_name", "elevation", "surface", "substrate", "prep", "primer", "finish_coats",
                                         "product", "manufacturer", "color_name", "color_code", "sheen", "finish_tag", "alternate", "notes")}
        vals["notes"] = ("AI-proposed. " + (vals["notes"] or "")).strip()
        existing = db.q1("SELECT id FROM scope_items WHERE project_id=? AND extract_key=?", (project_id, key))
        if existing:
            db.update("scope_items", existing["id"], {**vals, "sources": [src], "issues": issues})
        else:
            db.insert("scope_items", {"project_id": project_id, "origin": "ai", "review_status": "needs review",
                                      "extract_key": key, "sources": [src], "issues": issues, **vals})
        n_items += 1
    for iss in data.get("issues", []):
        p = by_id.get(iss.get("page_id"))
        bbox, _ = _locate(p, iss.get("quote", "")) if p else (None, False)
        kind = {"conflict": "conflict", "missing_document": "missing_document"}.get(iss.get("kind"), "unresolved")
        fp = "ai:" + hashlib.sha1((iss.get("message", "") + str(iss.get("page_id"))).encode()).hexdigest()[:12]
        if not db.q1("SELECT 1 FROM findings WHERE project_id=? AND fingerprint=?", (project_id, fp)):
            db.insert("findings", {"project_id": project_id, "kind": kind, "severity": "warning",
                                   "message": "AI: " + iss.get("message", ""), "fingerprint": fp,
                                   "refs": [{"page_id": iss.get("page_id"), "bbox": bbox, "snippet": iss.get("quote", "")}]})
        if iss.get("question"):
            db.insert("questions", {"project_id": project_id, "question": iss["question"], "auto": 0, "status": "open",
                                    "reference": f"{p['sheet_number']} p.{p['pdf_page_number']}" if p else "", "fingerprint": fp})
        n_issues += 1
    return {"items": n_items, "issues": n_issues, "pages": len(pages), "model": MODEL}


__all__ = ["enabled", "interpret", "SCHEMA", "re"]
