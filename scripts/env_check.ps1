# ---------------------------------------------------------------------------
# env_check.ps1 - Windows entry point for env_check.py
#   usage: .\env_check.ps1 [-Json] [-Branch report|ppt]
#   exit : 0 ready / 1 degraded / 2 blocking
# ASCII-only on purpose (PowerShell 5.1 mishandles BOM-less UTF-8).
# ---------------------------------------------------------------------------
param(
    [switch]$Json,
    [ValidateSet("report", "ppt", "all")]
    [string]$Branch = "all"
)
$Here = Split-Path -Parent $MyInvocation.MyCommand.Path

$Py = $env:PRA_PYTHON
if (-not $Py) {
    foreach ($c in @("python", "python3", "py")) {
        $cmd = Get-Command $c -ErrorAction SilentlyContinue
        if ($cmd) { $Py = $cmd.Source; break }
    }
}
if (-not $Py) { Write-Host "Python >= 3.10 not found (set PRA_PYTHON)"; exit 2 }

$pyArgs = @((Join-Path $Here "env_check.py"), "--branch", $Branch)
if ($Json) { $pyArgs += "--json" }
& $Py @pyArgs
exit $LASTEXITCODE
