"""Bid package ingestion: keep originals, build a page-level index, OCR only where needed."""
from __future__ import annotations

import hashlib
import io
import re
from pathlib import Path

import pymupdf
from PIL import Image

from . import classify, db, ocr
from .textutil import group_lines, norm
from .units import is_nts, parse_scale, NTS_RE

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp"}
OCR_DPI = 300


def _safe_name(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name)[:120] or "file"


def ingest_file(project_id: int, filename: str, data: bytes) -> dict:
    ext = Path(filename).suffix.lower()
    if ext != ".pdf" and ext not in IMAGE_EXT:
        raise ValueError(f"Unsupported file type: {filename}. Upload PDF, PNG or JPG.")
    sha = hashlib.sha256(data).hexdigest()
    existing = db.q1("SELECT id FROM documents WHERE project_id=? AND sha256=?", (project_id, sha))
    seq_row = db.q1("SELECT COALESCE(MAX(upload_seq),0)+1 AS n FROM documents WHERE project_id=?", (project_id,))
    seq = seq_row["n"]
    folder = db.FILES_DIR / str(project_id)
    folder.mkdir(parents=True, exist_ok=True)
    stored = folder / f"{seq:03d}_{_safe_name(filename)}"
    stored.write_bytes(data)  # original kept byte-for-byte

    if ext == ".pdf":
        work_pdf = stored
        kind = "pdf"
    else:
        kind = "image"
        img_doc = pymupdf.open(stream=data, filetype=ext.lstrip("."))
        pdf_bytes = img_doc.convert_to_pdf()
        work_pdf = folder / f"{seq:03d}_{_safe_name(Path(filename).stem)}__work.pdf"
        work_pdf.write_bytes(pdf_bytes)

    doc = pymupdf.open(str(work_pdf))
    doc_id = db.insert("documents", {
        "project_id": project_id, "filename": filename, "stored_path": str(stored), "work_pdf_path": str(work_pdf),
        "sha256": sha, "kind": kind, "page_count": doc.page_count, "upload_seq": seq, "uploaded_at": db.now_iso(),
    })
    page_ids = []
    for i, page in enumerate(doc):
        info = extract_page(page, image_bytes=data if kind == "image" else None)
        page_ids.append(_store_page(project_id, doc_id, i, info))
    doc.close()
    if existing:
        db.insert("findings", {
            "project_id": project_id, "kind": "duplicate", "severity": "warning",
            "message": f"File '{filename}' is byte-identical to a file already uploaded (document #{existing['id']}).",
            "refs": [], "fingerprint": f"dupfile:{sha}",
        })
    return {"document_id": doc_id, "pages": page_ids}


def _rot_box(page, b):
    if page.rotation == 0:
        return [round(b[0], 2), round(b[1], 2), round(b[2], 2), round(b[3], 2)]
    r = pymupdf.Rect(b) * page.rotation_matrix
    return [round(r.x0, 2), round(r.y0, 2), round(r.x1, 2), round(r.y1, 2)]


def extract_page(page, image_bytes: bytes | None = None) -> dict:
    rect = page.rect  # rotated (display) rect
    words = [_rot_box(page, w[:4]) + [w[4], 100.0] for w in page.get_text("words")]
    lines = []
    for b in page.get_text("dict")["blocks"]:
        for ln in b.get("lines", []):
            spans = ln.get("spans", [])
            txt = "".join(s["text"] for s in spans).strip()
            if not txt:
                continue
            lines.append({"text": txt, "bbox": _rot_box(page, ln["bbox"]), "size": round(max(s["size"] for s in spans), 2)})
    text_source = "vector" if words else "none"
    ocr_conf = None
    notes = []

    img_infos = page.get_image_info()
    page_area = rect.width * rect.height
    img_area = sum(max(0, (i["bbox"][2] - i["bbox"][0]) * (i["bbox"][3] - i["bbox"][1])) for i in img_infos)
    is_raster = image_bytes is not None or (len(words) < 15 and img_area > 0.5 * page_area)

    if is_raster:
        if ocr.available():
            if image_bytes is not None:
                img = Image.open(io.BytesIO(image_bytes))
                sx, sy = rect.width / img.width, rect.height / img.height
                o_words, ocr_conf = ocr.ocr_image(img, sx, sy)
            else:
                pix = page.get_pixmap(dpi=OCR_DPI)
                img = Image.open(io.BytesIO(pix.tobytes("png")))
                o_words, ocr_conf = ocr.ocr_image(img, rect.width / pix.width, rect.height / pix.height)
            words = o_words or []
            lines = group_lines(words)
            text_source = "ocr"
        else:
            notes.append("ocr_unavailable")
            text_source = "none"
    elif img_infos:
        # Mixed page: a scanned region pasted into a vector sheet. OCR image areas with no vector text.
        for info in img_infos:
            bx = pymupdf.Rect(info["bbox"])
            if bx.width * bx.height < 0.08 * page_area:
                continue
            inside = [w for w in words if bx.contains(pymupdf.Point((w[0] + w[2]) / 2, (w[1] + w[3]) / 2))]
            if len(inside) >= 5:
                continue
            if not ocr.available():
                notes.append("ocr_unavailable")
                continue
            pix = page.get_pixmap(dpi=OCR_DPI, clip=bx)
            img = Image.open(io.BytesIO(pix.tobytes("png")))
            o_words, conf = ocr.ocr_image(img, bx.width / pix.width, bx.height / pix.height, offset=(bx.x0, bx.y0))
            if o_words:
                words += o_words
                lines += group_lines(o_words)
                ocr_conf = conf
                text_source = "mixed"

    text = "\n".join(ln["text"] for ln in lines)
    sheet = classify.detect_sheet_number(lines, rect.width, rect.height, text)
    title = classify.detect_title(lines, sheet, text)
    discipline = classify.discipline_for(sheet)
    rev, rev_rank = classify.detect_revision(lines, text)
    rev_date = classify.detect_date(lines, text)
    types = classify.classify_types(text, sheet, discipline, title, lines)
    group = classify.primary_group(types)
    scales = []
    nts_regions = []
    for ln in lines:
        for s in parse_scale(ln["text"]):
            scales.append({**s, "bbox": ln["bbox"]})
        if NTS_RE.search(norm(ln["text"])):
            nts_regions.append({"text": ln["text"], "bbox": ln["bbox"]})
    hits = classify.painting_hits(lines, group)
    # identity of the page content (for duplicate detection); ignore whitespace
    text_hash = hashlib.sha1(re.sub(r"\s+", "", norm(text)).encode()).hexdigest() if text.strip() else ""
    return {
        "words": words, "lines": lines, "text": text, "text_source": text_source, "ocr_confidence": ocr_conf,
        "width": rect.width, "height": rect.height, "sheet_number": sheet, "title": title,
        "discipline": discipline, "revision": rev, "revision_rank": rev_rank, "rev_date": rev_date,
        "doc_types": types, "primary_group": group, "stated_scales": scales, "nts_regions": nts_regions,
        "not_to_scale": 1 if nts_regions and not scales else 0, "is_raster": 1 if is_raster else 0,
        "painting_hits": hits, "text_hash": text_hash, "notes": notes,
    }


def _store_page(project_id: int, doc_id: int, index: int, info: dict) -> int:
    hits = info.pop("painting_hits")
    notes = info.pop("notes")
    pid = db.insert("pages", {
        "project_id": project_id, "document_id": doc_id, "page_index": index, "pdf_page_number": index + 1,
        "is_painting": 1 if hits else 0, **info,
    })
    for h in hits:
        db.insert("painting_refs", {"project_id": project_id, "page_id": pid, **h})
    if "ocr_unavailable" in notes:
        db.insert("findings", {
            "project_id": project_id, "kind": "ocr", "severity": "warning",
            "message": "Page has no text layer and Tesseract is not installed, so it could not be read. Install Tesseract and re-upload, or review the page manually.",
            "refs": [{"page_id": pid}], "fingerprint": f"ocr-missing:{pid}",
        })
    elif info["text_source"] in ("ocr", "mixed") and (info["ocr_confidence"] or 0) < 70:
        db.insert("findings", {
            "project_id": project_id, "kind": "ocr", "severity": "warning",
            "message": f"Low OCR confidence ({info['ocr_confidence']}%) on this scanned page. Verify extracted values against the image.",
            "refs": [{"page_id": pid}], "fingerprint": f"ocr-low:{pid}",
        })
    return pid


def ocr_region(page_row: dict, bbox: list[float]) -> dict:
    """OCR a user-selected region of any page (e.g. a scanned detail pasted into a vector sheet)."""
    if not ocr.available():
        return {"available": False, "text": "", "words": []}
    doc = pymupdf.open(page_row["work_pdf_path"])
    page = doc[page_row["page_index"]]
    clip = pymupdf.Rect(bbox)
    pix = page.get_pixmap(dpi=OCR_DPI, clip=clip)
    img = Image.open(io.BytesIO(pix.tobytes("png")))
    words, conf = ocr.ocr_image(img, clip.width / pix.width, clip.height / pix.height, offset=(clip.x0, clip.y0), psm=6)
    doc.close()
    lines = group_lines(words or [])
    return {"available": True, "text": "\n".join(ln["text"] for ln in lines), "words": words, "confidence": conf}


def render_page(work_pdf_path: str, page_index: int, zoom: float) -> bytes:
    doc = pymupdf.open(work_pdf_path)
    page = doc[page_index]
    zoom = max(0.25, min(zoom, 4.0))
    pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
    data = pix.tobytes("png")
    doc.close()
    return data


def vector_segments(work_pdf_path: str, page_index: int, min_len: float = 2.0) -> list[list[float]]:
    """Straight line segments from the page's vector drawing (in page points)."""
    doc = pymupdf.open(work_pdf_path)
    page = doc[page_index]
    segs = []
    for d in page.get_drawings():
        for item in d["items"]:
            op = item[0]
            if op == "l":
                p, q = item[1] * page.rotation_matrix, item[2] * page.rotation_matrix
                if abs(p - q) >= min_len:
                    segs.append([round(p.x, 2), round(p.y, 2), round(q.x, 2), round(q.y, 2)])
            elif op == "re":
                r = item[1] * page.rotation_matrix
                pts = [(r.x0, r.y0), (r.x1, r.y0), (r.x1, r.y1), (r.x0, r.y1)]
                for a, b in zip(pts, pts[1:] + pts[:1]):
                    segs.append([round(a[0], 2), round(a[1], 2), round(b[0], 2), round(b[1], 2)])
            elif op == "qu":
                qd = item[1] * page.rotation_matrix
                pts = [qd.ul, qd.ur, qd.lr, qd.ll]
                for a, b in zip(pts, pts[1:] + pts[:1]):
                    segs.append([round(a.x, 2), round(a.y, 2), round(b.x, 2), round(b.y, 2)])
    doc.close()
    return segs
