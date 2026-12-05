# Xtreme Paints Estimator

Bid-document reader, paint scope builder, visual takeoff and pricing tool for Xtreme Paints LLC.
React/TypeScript front end, Python/FastAPI back end, SQLite database. Runs on one Windows PC and is used in the browser.

The app never guesses a scale, dimension, wall height, quantity or finish. Every number is either read from a cited
document, measured from a calibrated sheet, or entered by you as a labelled **allowance** with a reason.

---

## 1. Windows setup (one time)

Install these first:

| Tool | Where | Notes |
|---|---|---|
| Python 3.11 or newer (64-bit) | https://www.python.org/downloads/windows/ | Tick **Add python.exe to PATH**. The `py` launcher is installed with it. |
| Node.js 20 LTS or newer | https://nodejs.org/ | Needed to build the web interface. |
| Tesseract OCR (optional but recommended) | https://github.com/UB-Mannheim/tesseract/wiki | Reads scanned pages. Keep the default folder `C:\Program Files\Tesseract-OCR`. Without it, scanned pages have no text. |

Then open **PowerShell** in the project folder and run:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup_windows.ps1
```

This creates `backend\.venv`, installs the Python packages, builds the web interface (`frontend\dist`), creates
`backend\.env` and runs the test suite (30 tests).

### Manual setup (same steps, if you prefer)

```powershell
py -3 -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
cd frontend
npm install
npm run build
cd ..
copy backend\.env.example backend\.env
```

## 2. Run

Double-click `scripts\run_windows.bat`, or in PowerShell:

```powershell
backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

Open **http://127.0.0.1:8000**. Click **Load demo project (sample bid package)** to see the whole workflow on sample
drawings. Data is stored in `backend\data` (database + original uploaded files). Back up that folder.

### Optional: Claude assistance

Put your key in `backend\.env` (this file stays on the server; the browser never receives it):

```
ANTHROPIC_API_KEY=sk-ant-...
```

Restart the app. **Paint Scope → Interpret with Claude** then reads schedules, notes, specs and elevation callouts and
proposes scope items and GC questions. Every proposal is marked *needs review* and carries a verbatim quote that is
checked against the page text. Claude never supplies quantities, scales or prices. Everything else works without a key.

### Scripted demo + exports

```powershell
backend\.venv\Scripts\python.exe scripts\run_demo.py
```

This drives the API through the full workflow and writes `demo_output\customer_proposal.pdf`,
`internal_estimate.csv`, `material_order.csv` and `gc_questions.csv`.

### Tests

```powershell
cd backend
.venv\Scripts\python.exe -m pytest -q
```

### Developer mode (hot reload)

`scripts\dev_windows.bat` runs the API with auto-reload on :8000 and Vite on http://localhost:5173.

---

## 3. Workflow

1. **Documents**: drop PDFs, PNG or JPG files. Originals are kept. Each page is indexed with sheet number, title,
   discipline, revision, date and document types (one page can have several), grouped into floor plans, exterior
   elevations, RCPs, finish schedules, door/frame schedules, details, specs, addenda and other trades.
   - Scanned pages and image files go through Tesseract OCR. Use **OCR region…** to re-read part of a page.
   - Revised sheets mark older ones as **superseded**. Identical copies are marked **duplicate**. Sheets in the
     drawing index or spec references that are missing from the package are flagged. Same-revision conflicts are
     flagged too.
   - **Painting info** lists every painting reference (notes, Div 09 specs, schedules, legends, alternates, addenda,
     specialty coatings, "by others") with a link to the exact spot on the sheet.
2. **Paint Scope**: rooms from the finish schedule are linked to finish tags, the paint legend, Div 09 systems and
   preparation, door/frame schedules and exterior elevations. Each item lists surface, substrate, prep, primer, coats,
   product, manufacturer, color, sheen and source links. Conflicts (for example plan note vs schedule), *color by
   owner*, missing heights and unclear responsibility appear as issues, and GC questions are generated from them
   (**Export open questions (CSV)**). Every correction needs a reason, is logged in History, and is locked against
   re-extraction.
3. **Takeoff**: zoom (wheel) and pan (drag). **Viewport** draws a box around one view so a sheet can have several
   scales. **Calibrate**: click both ends of a printed dimension (nearby dimension strings are suggested), then
   optionally a second "check" dimension. Distortion over 2% or an NTS view blocks the calibration until you override
   it with a reason. Tools: line, polyline, polygon, count, snap to linework. **Suggest from linework** proposes room
   outlines and wall runs. **Count doors & frames from schedules** adds explicit counts. Wall area = traced length ×
   verified room height − openings. Approval is refused for superseded sheets, missing heights, unlinked items and
   likely double counts (the same room measured on two views) unless you give a reason.
4. **Estimate**: price book (CSV import/export, supplier quotes with effective dates and price history), primer and
   finish gallons separately with waste, rounding to 1/5-gallon packages, sundries, labor hours by activity
   (prep, protection, prime, finish, cleanup) from production rates, lifts and equipment, mobilization, travel, night
   premium, overhead, contingency, tax, markup **or** target margin (both shown), bid types (standard, labor only,
   paint by owner/GC), alternates as net add/deduct, allowances, and overrides with reasons. All arithmetic is
   deterministic `Decimal` code, and each step is shown.
5. **Proposal**: a review checklist (items without quantities, unapproved measurements, conflicts, open issues,
   allowances). Approving with open items requires a written acknowledgement. Each saved revision freezes its inputs
   (quantities, scope, price book rows, settings). Exports always come from a saved revision: the branded customer
   proposal PDF (scope, inclusions, exclusions, alternates, allowances, price; no rates, hours or profit), the material
   order CSV by product and color, and the internal estimate CSV.

## 4. Price book CSV

Sample: `backend\sample_data\sample_price_book.csv` (also **Estimate → Price book → Sample CSV**). The prices are
**sample data**. Replace them with your supplier pricing and labor rates.

Columns: `record_type, code, description, manufacturer, category, unit, package_size, package_price,
coverage_sf_per_gal, compatible_substrates, usage_basis, usage_per_package, activity, surface, production_rate,
production_unit, crew_size, rate, price_source, effective_date, notes`

| record_type | required | example |
|---|---|---|
| material | package_size (gal), package_price, coverage_sf_per_gal, category (primer, finish, block_filler, specialty) | `material,SW-PM200-EGS,ProMar 200 Eg-Shel,...,finish,gal,5,170.00,350,...` |
| sundry | package_price, usage_basis (sf or lf), usage_per_package | masking tape, plastic, caulk |
| labor_rate | rate ($/hr, loaded) | `labor_rate,PAINTER,...,68.50` |
| production | activity (prep/protect/prime/finish/cleanup), surface, production_rate, production_unit (sf_per_hr, lf_per_hr, ea_per_hr), crew_size | `production,...,finish,wall,175,sf_per_hr,1` |
| equipment | rate ($/day) | `equipment,LIFT-SCISSOR-19,...,185` |

Every row needs `effective_date`. Importing a row with the same code, package size and date updates that row. A
newer date adds history, and the newest row is used. Rows added as supplier quotes take priority over catalog rows
with the same date.

## 5. Project layout

```
backend/app/        FastAPI app: ingest (PyMuPDF + OCR), classify, analysis (revisions, duplicates, missing docs),
                    scope_extract, tables, geometry/takeoff, pricebook, estimate (pricing engine), exports, ai (Claude)
backend/tests/      pytest suite (estimate math, conflicts, missing heights, duplicates/revisions, OCR, full pipeline)
backend/sample_data sample price book + generated sample bid package
frontend/src/       React UI (Documents, Paint Scope, Takeoff, Estimate, Proposal)
scripts/            Windows setup/run scripts, scripted demo
docs/               screenshots, CAPABILITIES.md (what still needs work)
```
