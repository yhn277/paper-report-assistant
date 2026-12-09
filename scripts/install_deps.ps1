# ---------------------------------------------------------------------------
# install_deps.ps1 - install missing dependencies on Windows (PowerShell 5.1+)
#
#   .\install_deps.ps1                 # install missing core pip packages only
#   .\install_deps.ps1 -WithOptional   # also try python-docx / cairosvg
#   .\install_deps.ps1 -Conda          # use conda to get poppler
#   .\install_deps.ps1 -DryRun         # print commands without running them
#   $env:PRA_PYTHON="C:\path\python.exe"; .\install_deps.ps1
#
# NOTE: this file is intentionally ASCII-only. PowerShell 5.1 misreads UTF-8
# files that have no BOM, which garbles non-ASCII output; the Python side
# (env_check.py / resolve_paths.py) prints the localized text instead.
# ---------------------------------------------------------------------------
param(
    [switch]$WithOptional,
    [switch]$Conda,
    [switch]$DryRun
)

$ErrorActionPreference = "Continue"
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path
$SkillRoot = Split-Path -Parent $Here

$CorePkgs = @("python-pptx", "pymupdf", "Pillow", "matplotlib", "numpy", "PyYAML", "markdown", "openpyxl")
$OptPkgs  = @("python-docx", "cairosvg")

# --- locate python ---------------------------------------------------------
$Py = $env:PRA_PYTHON
if (-not $Py) {
    foreach ($c in @("python", "python3", "py")) {
        $cmd = Get-Command $c -ErrorAction SilentlyContinue
        if ($cmd) { $Py = $cmd.Source; break }
    }
}
if (-not $Py) {
    Write-Host "X Python not found. Install Python >= 3.10 or set PRA_PYTHON." -ForegroundColor Red
    exit 2
}

function Invoke-Step {
    param([string]$Exe, [string[]]$Arguments)
    $line = "$Exe $($Arguments -join ' ')"
    if ($DryRun) { Write-Host "  [dry-run] $line"; return 0 }
    Write-Host "  > $line"
    & $Exe @Arguments
    return $LASTEXITCODE
}

Write-Host "Interpreter: $Py"
& $Py -c "import sys;print('version :',sys.version.split()[0]);print('path    :',sys.executable)"

# --- 1) python packages ----------------------------------------------------
Write-Host ""
Write-Host "== 1) Python packages =="
$json = & $Py (Join-Path $Here "env_check.py") --json 2>$null | Out-String
$missing = @()
try {
    $data = $json | ConvertFrom-Json
    foreach ($p in $data.packages) {
        if ($p.tag -ne "OK") { $missing += $p.name }
    }
} catch {
    Write-Host "  ! could not parse env_check output, installing core set anyway"
    $missing = $CorePkgs
}

$coreMissing = @($missing | Where-Object { $CorePkgs -contains $_ })
if ($coreMissing.Count -eq 0) {
    Write-Host "  OK core packages complete"
} else {
    Write-Host "  missing: $($coreMissing -join ' ')"
    $pipArgs = @("-m", "pip", "install", "--upgrade") + $coreMissing
    Invoke-Step -Exe $Py -Arguments $pipArgs | Out-Null
}

if ($WithOptional) {
    $optMissing = @($missing | Where-Object { $OptPkgs -contains $_ })
    if ($optMissing.Count -gt 0) {
        Write-Host "  optional missing: $($optMissing -join ' ') (failure is not fatal)"
        $optArgs = @("-m", "pip", "install") + $optMissing
        $code = Invoke-Step -Exe $Py -Arguments $optArgs
        if ($code -ne 0) { Write-Host "  ! optional install failed, skipped" -ForegroundColor Yellow }
    } else {
        Write-Host "  OK optional packages complete"
    }
}

# --- 2) system binaries ----------------------------------------------------
Write-Host ""
Write-Host "== 2) System binaries =="

$pdftotext = Get-Command pdftotext -ErrorAction SilentlyContinue
if ($pdftotext) {
    Write-Host "  OK poppler: $($pdftotext.Source)"
} else {
    Write-Host "  X poppler (pdftotext/pdftoppm/pdfimages) missing"
    if ($Conda) {
        Invoke-Step -Exe "conda" -Arguments @("install", "-y", "-c", "conda-forge", "poppler") | Out-Null
    } else {
        Write-Host "     conda : conda install -y -c conda-forge poppler"
        Write-Host "     winget: winget install oschwartz10612.Poppler   (then add bin to PATH)"
    }
}

$sofficeCandidates = @(
    "C:\Program Files\LibreOffice\program\soffice.com",
    "C:\Program Files\LibreOffice\program\soffice.exe",
    "C:\Program Files (x86)\LibreOffice\program\soffice.exe"
)
$soffice = (Get-Command soffice -ErrorAction SilentlyContinue).Source
if (-not $soffice) { $soffice = $sofficeCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1 }
if ($soffice) {
    $onPath = ($null -ne (Get-Command soffice -ErrorAction SilentlyContinue))
    if ($onPath) { Write-Host "  OK LibreOffice: $soffice" }
    else { Write-Host "  OK LibreOffice (not on PATH, use absolute path): $soffice" -ForegroundColor Yellow }
} else {
    Write-Host "  ! LibreOffice missing. Rendered self-check will be skipped (degraded, not blocking)."
    Write-Host "     winget install --id TheDocumentFoundation.LibreOffice"
}

$chrome = @(
    "C:\Program Files\Google\Chrome\Application\chrome.exe",
    "C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    "C:\Program Files\Microsoft\Edge\Application\msedge.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1
if ($chrome) { Write-Host "  OK SVG rasterizer: $chrome" }
else { Write-Host "  ! No Chrome/Edge. Icons will fail unless cairosvg is installed (-WithOptional)." -ForegroundColor Yellow }

# --- 3) paths and assets ---------------------------------------------------
Write-Host ""
Write-Host "== 3) Paths and assets =="
& $Py (Join-Path $Here "resolve_paths.py")
if ($LASTEXITCODE -ne 0) {
    Write-Host "  ! some sub-skills were not resolved (see above)" -ForegroundColor Yellow
}

# --- 4) re-check -----------------------------------------------------------
Write-Host ""
Write-Host "== 4) Re-check =="
& $Py (Join-Path $Here "env_check.py")
$code = $LASTEXITCODE
Write-Host ""
switch ($code) {
    0 { Write-Host "OK environment complete." }
    1 { Write-Host "OK main pipelines runnable; degraded items must be listed in the delivery notes." }
    2 { Write-Host "X blocking items remain; fix them before running the skill." }
}
exit $code
