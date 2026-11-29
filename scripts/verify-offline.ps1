<#
.SYNOPSIS
    FCT offline-működés ellenőrzése – HELYFOGLALÓ (M8).

.DESCRIPTION
    Cél (plan.md 8. és 9. szakasz, M8): igazolni, hogy a telepített csomag
    internetkapcsolat nélkül teljes funkcionalitással fut; nincs telemetria,
    automatikus modellletöltés vagy felhő-OCR; a wheelhouse és a modellek
    hash-e egyezik a lockfile-lal.

    Állapot: M0-ban még nincs ellenőrizhető csomag, ezért a szkript
    szándékosan NEM jelez sikert. A 4-es kilépési kód (feldolgozóhiba) azt
    jelzi, hogy az ellenőrzés nem történt meg – így CI-ban sem tűnhet
    tévesen teljesítettnek.
#>
[CmdletBinding()]
param()

Write-Warning "Az offline ellenőrzés még nincs implementálva (tervezett mérföldkő: M8)."
exit 4
