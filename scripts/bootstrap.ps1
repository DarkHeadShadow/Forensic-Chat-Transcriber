<#
.SYNOPSIS
    FCT fejlesztői környezet előkészítése a workspace .venv mappájában.

.DESCRIPTION
    Cél:          helyi virtuális Python környezet létrehozása és az
                  fct_engine szerkeszthető telepítése a fejlesztői
                  függőségekkel (pytest, ruff, mypy).
    Felelősség:   kizárólag a repository .venv mappáját hozza létre/módosítja.
    Korlátozások (plan.md 1. és 11. szakasz):
      - Nem telepít globálisan, nem igényel adminisztrátori jogot.
      - Nem módosítja a PowerShell execution policy-t.
      - Hálózati letöltés (pip) CSAK a -AllowNetwork kapcsolóval történik,
        ami a felhasználó kifejezett jóváhagyását jelenti.
      - Külső programot (FFmpeg, Tesseract) nem telepít; azok hiányát a
        `python -m fct_engine doctor` jelenti.

.PARAMETER PythonVersion
    A py launcherrel kiválasztott Python verzió (pl. 3.13). A terv 3.12-t jelöl,
    a fejlesztői gépen 3.13 és 3.14 érhető el; a választás jóváhagyásra vár.

.PARAMETER AllowNetwork
    Engedélyezi a pip letöltést a csomagindexről. Nélküle a szkript csak a
    .venv-et hozza létre, és kiírja, mi maradt el.

.EXAMPLE
    .\scripts\bootstrap.ps1 -PythonVersion 3.13 -AllowNetwork
#>
[CmdletBinding()]
param(
    [string]$PythonVersion = "3.13",
    [switch]$AllowNetwork
)

# Minden hiba azonnal leállítja a szkriptet: félkész környezet ne maradjon
# csendben "sikeresnek" jelölve.
$ErrorActionPreference = "Stop"

# A repository gyökere a szkript helyéből számítva, így bármely
# munkakönyvtárból hívható.
$RepoRoot = Split-Path -Parent $PSScriptRoot
$VenvPython = Join-Path $RepoRoot ".venv\Scripts\python.exe"

# 1. lépés: .venv létrehozása, ha még nincs. Meglévő .venv-et nem írunk felül.
if (-not (Test-Path $VenvPython)) {
    Write-Host "Virtuális környezet létrehozása (.venv, Python $PythonVersion)..."
    & py "-$PythonVersion" -m venv (Join-Path $RepoRoot ".venv")
    if ($LASTEXITCODE -ne 0) {
        throw "A .venv létrehozása nem sikerült (py -$PythonVersion). Ellenőrizd a Python telepítést."
    }
} else {
    Write-Host ".venv már létezik, nem módosítjuk: $VenvPython"
}

# 2. lépés: függőségek telepítése – csak kifejezett hálózati engedéllyel.
if ($AllowNetwork) {
    Write-Host "fct_engine telepítése szerkeszthető módban, fejlesztői függőségekkel..."
    & $VenvPython -m pip install -e "$RepoRoot\src\engine[dev]"
    if ($LASTEXITCODE -ne 0) { throw "A pip telepítés sikertelen." }
} else {
    Write-Warning "A pip telepítés kimaradt (nincs -AllowNetwork). A tesztek ekkor csak unittesttel futnak."
}

# 3. lépés: környezetjelentés; az 5-ös kód hiányzó külső komponenst jelent,
# ami bootstrap szempontból nem hiba, csak tájékoztatás.
$env:PYTHONPATH = Join-Path $RepoRoot "src\engine"
& $VenvPython -m fct_engine doctor
exit 0
