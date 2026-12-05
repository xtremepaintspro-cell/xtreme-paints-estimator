# Capability status

## Built and verified (tests + scripted demo + browser run)
- Multi-file upload (PDF, PNG, JPG). Originals kept. Images are converted to working PDFs.
- Page index: sheet number, title, discipline, revision, date and document types. Manual correction is saved.
- Text, vector and OCR extraction. Tesseract runs on scanned pages, with grid-line removal for scanned schedules.
  Region OCR is available.
- Revision tracking (superseded sheets), duplicate copies, same-revision conflicts, and missing sheets/specs from the
  drawing index and references.
- Rule-based scope extraction: finish schedule ↔ legend ↔ Div 09 systems and preparation, door/frame schedules,
  exterior elevations, plan notes. Checks for conflicting finishes, missing heights, color by owner, sheen conflicts,
  by others / NIC, alternates ("in lieu of") and shop-primed items.
- Scope editing with reasons and history. Corrected fields are locked against re-extraction, and issue resolutions are
  kept. GC question list and CSV.
- Takeoff: per-sheet and per-viewport calibration, a check dimension, distortion/NTS blockers with override reason,
  comparison against the stated scale, and a warning on raster scans. Line, polyline, polygon and count tools, snap to
  vector endpoints, vector room/wall suggestions, schedule-based door and frame counts, explicit and allowance
  quantities, openings, approval rules, and a duplicate-view guard.
- Pricing engine (deterministic Decimal): package rounding, separate primer and finish, waste, sundries, labor by
  activity, equipment, mobilization, travel, night premium, overhead, contingency, tax, markup vs margin, bid types,
  alternates (net), allowances, overrides with reasons.
- Frozen estimate revisions. Customer PDF, material order CSV and internal CSV are generated from revisions.
- Claude interpretation (optional, key server-side), stored as "needs review" with quote verification.

## Still needs work
1. **Claude integration is untested against the live API** in this build (no key was available). The request and
   response handling is covered by a test with a stubbed response. Try it on a real package and review the first
   results closely.
2. **Rule-based extraction is tuned to common US sheet and schedule layouts** (header-row tables, "PT-1" style tags,
   CSI spec sections). Unusual schedules, such as rotated tables, schedules split across sheets, or matrix-style
   finish legends, will need rules added or Claude assistance. Test it on 3–5 of your real past bids before relying on it.
3. **Room-outline suggestions need closed linework.** Door swings and gaps in walls can stop a room from being found;
   trace those rooms by hand. Wall-side labels (N/E/S/W) assume north is up on the sheet.
4. **Scanned drawings:** OCR quality depends on the scan. Distortion is detected with a check dimension but not
   corrected (no deskew or perspective correction). Measure on vector PDFs when you have them.
5. **No drawing markups are written back to PDFs.** Measurements live in the app and are not exported as annotated sheets.
6. **Single user, no login.** The app is meant for one PC (it listens on 127.0.0.1 only). Multi-user access needs
   authentication and a shared server database before it goes on a network.
7. **Exterior irregular faces** are traced as polygons. Gable or rake areas from sloped roofs, and elevations drawn at
   an angle, are not detected automatically.
8. **Labor productivity factors** (height, cut-in density, occupied space, multi-color walls) are not modelled
   separately. Adjust production rates in the price book or override hours with a reason.
9. **Price book** has no supplier API connections. Prices come from CSV files or manually entered quotes.
10. **Large sets:** tested with small packages. Very large drawing sets (hundreds of sheets) will work but take longer
    to process. There is no background job queue yet.
11. **Proposal template** has a single layout with a text wordmark. Add your logo file and legal terms before sending.
