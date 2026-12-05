# One-time setup. Run from the project folder in PowerShell:
#   powershell -ExecutionPolicy Bypass -File scripts\setup_windows.ps1
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root

function Need($cmd, $hint) { if (-not (Get-Command $cmd -ErrorAction SilentlyContinue)) { Write-Host "MISSING: $cmd - $hint" -ForegroundColor Red; exit 1 } }
Need py   "Install Python 3.11+ from https://www.python.org/downloads/windows/ (tick 'Add python.exe to PATH')"
Need node "Install Node.js 20 LTS or newer from https://nodejs.org/"
Need npm  "Comes with Node.js"

$tess = @("$env:ProgramFiles\Tesseract-OCR\tesseract.exe", "${env:ProgramFiles(x86)}\Tesseract-OCR\tesseract.exe", "$env:LOCALAPPDATA\Programs\Tesseract-OCR\tesseract.exe") | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $tess -and -not (Get-Command tesseract -ErrorAction SilentlyContinue)) {
  Write-Host "WARNING: Tesseract OCR not found. Scanned pages will not be read until you install it:" -ForegroundColor Yellow
  Write-Host "         https://github.com/UB-Mannheim/tesseract/wiki  (default install folder is fine)" -ForegroundColor Yellow
} else { Write-Host "Tesseract found: $tess" }

Write-Host "Creating Python virtual environment in backend\.venv ..."
py -3 -m venv backend\.venv
& backend\.venv\Scripts\python.exe -m pip install --upgrade pip
& backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt

Write-Host "Installing and building the web interface ..."
Push-Location frontend
npm install
npm run build
Pop-Location

if (-not (Test-Path backend\.env)) { Copy-Item backend\.env.example backend\.env; Write-Host "Created backend\.env (add ANTHROPIC_API_KEY there if you want Claude assistance)." }

Write-Host "Running tests ..."
Push-Location backend
& .venv\Scripts\python.exe -m pytest -q
Pop-Location
Write-Host "`nSetup complete. Start the app with:  scripts\run_windows.bat" -ForegroundColor Green
