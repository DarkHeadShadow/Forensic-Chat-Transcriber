<#
.SYNOPSIS
    FCT tesztek, lint és típusellenőrzés futtatása a repository gyökeréből.

.DESCRIPTION
    Cél:        egy paranccsal futtatható minőségkapu (plan.md 11. szakasz).
    Működés:
      - A .venv-ben pytest, ruff és mypy fut. Az M1-től a tesztek pytestet
        igényelnek, ezért .venv nélkül a szkript 4-es kóddal leáll (nem
        futtat részleges tesztkészletet sikerként).
      - A desktop (.NET): fordítás figyelmeztetés-mentesen, majd a saját
        tesztfuttató (FCT.Tests.exe), ha az FCT.sln létezik (M7-től).
    Kimenet:    0, ha minden futtatott lépés sikeres; különben az első hibás
                lépés kilépési kódja. A kihagyott lépéseket kiírja – nem
                jelenti sikeresnek azt, ami nem futott (plan.md 1. szakasz).
    Korlátozások: semmit nem telepít, nem használ hálózatot.
#>
[CmdletBinding()]
param()

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
Set-Location $RepoRoot
$VenvPython = Join-Path $RepoRoot ".venv\Scripts\python.exe"
$env:PYTHONPATH = Join-Path $RepoRoot "src\engine"
# A repón belüli Tesseract nyelvi adatmappa (eng, osd, hun), ha létezik és a
# felhasználó nem adott meg sajátot. Csak ennek a folyamatnak a környezetét
# módosítja, rendszer- vagy felhasználói beállítást nem.
$LocalTessdata = Join-Path $RepoRoot "models\tessdata"
if (-not $env:FCT_TESSDATA -and (Test-Path $LocalTessdata)) { $env:FCT_TESSDATA = $LocalTessdata }
$Skipped = @()

<#
.SYNOPSIS
    Lefuttat egy külső parancsot, és hiba esetén a kilépési kóddal leáll.
.PARAMETER Label
    A lépés emberi olvasásra szánt neve.
.PARAMETER Command
    A futtatandó program.
.PARAMETER Arguments
    Az argumentumlista (shell-értelmezés nélkül adódik át).
#>
function Invoke-Step {
    param([string]$Label, [string]$Command, [string[]]$Arguments)
    Write-Host "=== $Label ==="
    & $Command @Arguments
    if ($LASTEXITCODE -ne 0) {
        Write-Host "HIBA: $Label (kilépési kód: $LASTEXITCODE)" -ForegroundColor Red
        exit $LASTEXITCODE
    }
}

# Python ellenőrzések: teljes eszközkészlet, ha telepítve van; különben unittest.
$HasPytest = $false
if (Test-Path $VenvPython) {
    & $VenvPython -c "import pytest" 2>$null
    $HasPytest = ($LASTEXITCODE -eq 0)
}

if (-not $HasPytest) {
    Write-Host "HIBA: a .venv vagy a fejlesztői csomagok hiányoznak. Futtasd: .\scripts\bootstrap.ps1 -AllowNetwork" -ForegroundColor Red
    exit 4
}
# -rs: a kihagyott (skip) tesztek okát is kiírja, hogy ne tűnjenek sikeresnek.
Invoke-Step "pytest" $VenvPython @("-m", "pytest", "-q", "-rs")
Invoke-Step "ruff" $VenvPython @("-m", "ruff", "check", "src/engine", "tests")
Invoke-Step "mypy" $VenvPython @("-m", "mypy", "src/engine/fct_engine")

# .NET ellenőrzések csak a megoldásfájl megléte esetén (M7-től).
$Solution = Join-Path $RepoRoot "src\desktop\FCT.sln"
if (Test-Path $Solution) {
    # Telemetria tiltva (plan.md: nincs telemetria); a NuGet.config minden
    # csomagforrást töröl, így a fordítás hálózat nélkül fut.
    $env:DOTNET_CLI_TELEMETRY_OPTOUT = "1"
    $env:DOTNET_NOLOGO = "1"
    Invoke-Step "dotnet build" "dotnet" @("build", $Solution, "-warnaserror")
    # Saját tesztfuttató (NuGet tesztkeretrendszer nélkül): 0 = minden sikeres.
    # Benne: IPC, valódi worker, nézetmodellek, HU/EN, arculat, UI Automation smoke.
    $DesktopTests = Join-Path $RepoRoot "src\desktop\FCT.Tests\bin\Debug\net10.0-windows\FCT.Tests.exe"
    Invoke-Step "desktop tesztek" $DesktopTests @()
} else {
    $Skipped += "dotnet build/test (FCT.sln még nem létezik – M7)"
}

foreach ($item in $Skipped) { Write-Warning "KIHAGYVA: $item" }
Write-Host "Minden futtatott lépés sikeres."
exit 0
