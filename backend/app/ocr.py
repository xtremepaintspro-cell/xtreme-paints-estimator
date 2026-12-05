"""Tesseract OCR wrapper. Works without Tesseract installed (returns None and the caller records a finding)."""
from __future__ import annotations

import os
import shutil
from functools import lru_cache
from pathlib import Path

from PIL import Image

WINDOWS_DEFAULTS = [
    r"C:\Program Files\Tesseract-OCR\tesseract.exe",
    r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
]


@lru_cache(maxsize=1)
def tesseract_cmd() -> str | None:
    env = os.environ.get("TESSERACT_CMD")
    if env and Path(env).exists():
        return env
    found = shutil.which("tesseract")
    if found:
        return found
    for p in WINDOWS_DEFAULTS:
        if Path(p).exists():
            return p
    return None


def available() -> bool:
    if os.environ.get("XP_DISABLE_OCR") == "1":
        return False
    return tesseract_cmd() is not None


def ocr_image(img: Image.Image, scale_x: float, scale_y: float, offset=(0.0, 0.0), psm: int = 11, clean: bool = True):
    """OCR a PIL image. Returns (words, mean_confidence) with word boxes mapped into page points.

    words: [[x0, y0, x1, y1, text, conf], ...]
    """
    if not available():
        return None, None
    import pytesseract

    pytesseract.pytesseract.tesseract_cmd = tesseract_cmd()
    if clean:
        img = remove_rule_lines(img)
    elif img.mode not in ("L", "RGB"):
        img = img.convert("RGB")
    data = pytesseract.image_to_data(img, config=f"--psm {psm}", output_type=pytesseract.Output.DICT)
    words = []
    confs = []
    ox, oy = offset
    for i, text in enumerate(data["text"]):
        text = (text or "").strip()
        try:
            conf = float(data["conf"][i])
        except (TypeError, ValueError):
            conf = -1
        if not text or conf < 0:
            continue
        x, y, w, h = data["left"][i], data["top"][i], data["width"][i], data["height"][i]
        words.append([
            round(ox + x * scale_x, 2), round(oy + y * scale_y, 2),
            round(ox + (x + w) * scale_x, 2), round(oy + (y + h) * scale_y, 2),
            text, round(conf, 1),
        ])
        confs.append(conf)
    mean = round(sum(confs) / len(confs), 1) if confs else 0.0
    return words, mean


def remove_rule_lines(img: Image.Image, min_run_px: int = 60) -> Image.Image:
    """Whiten long horizontal/vertical dark runs (table grid lines, borders) so Tesseract reads cell text
    instead of merging rows through the grid. Works on slightly skewed scans because skew only shifts a
    line by one pixel every ~100 px."""
    import numpy as np

    g = np.asarray(img.convert("L"), dtype=np.uint8)
    dark = g < 140

    def long_runs(mask: "np.ndarray", length: int) -> "np.ndarray":
        h, w = mask.shape
        if w <= length:
            return np.zeros_like(mask)
        c = np.concatenate([np.zeros((h, 1), dtype=np.int32), np.cumsum(mask, axis=1, dtype=np.int32)], axis=1)
        full = (c[:, length:] - c[:, :-length]) == length          # window starting at i fully dark
        starts = full.astype(np.int32)
        cs = np.concatenate([np.zeros((h, 1), dtype=np.int32), np.cumsum(starts, axis=1)], axis=1)
        idx = np.arange(w)
        lo = np.clip(idx - length + 1, 0, starts.shape[1])
        hi = np.clip(idx + 1, 0, starts.shape[1])
        covered = (cs[:, hi] - cs[:, lo]) > 0
        return covered

    horiz = long_runs(dark, min_run_px)
    vert = long_runs(dark.T, min_run_px).T
    lines = horiz | vert
    # grow by one pixel to remove anti-aliased edges
    grown = lines.copy()
    grown[1:, :] |= lines[:-1, :]
    grown[:-1, :] |= lines[1:, :]
    grown[:, 1:] |= lines[:, :-1]
    grown[:, :-1] |= lines[:, 1:]
    out = g.copy()
    out[grown] = 255
    return Image.fromarray(out)
