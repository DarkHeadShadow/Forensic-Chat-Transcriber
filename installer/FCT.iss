; =============================================================================
; FCT – Inno Setup telepítő (ADR 0005). Lefordítva és a fejlesztői gépen kipróbálva
; (2026-12-01); tiszta VM-ben és offline NINCS kipróbálva (kézi lépés). Szükséges: Inno Setup 6.1 vagy újabb (beépített letöltőoldal).
;
; Amit a telepítő tesz:
;   - a dist\FCT-<verzió> csomag másolása (rendszergazdai jog nélkül, felhasználói
;     mappába), a LICENSE megjelenítése;
;   - OPCIONÁLISAN (alapból kikapcsolt feladat), a felhasználó kifejezett
;     kérésére: a külön telepítendő komponensek (ffmpeg/ffprobe, és PyAV, ha
;     a csomag nélküle épült)
;     letöltése a components.json-ban rögzített forrásból, a rögzített SHA-256
;     lenyomat ellenőrzésével. Eltérő lenyomatnál a letöltés hibát ad, és a
;     komponens NEM kerül telepítésre. Más hálózati forgalom nincs.
;   - offline út: a komponensek kihagyhatók; a felhasználó saját ffmpeg-et és
;     PyAV-ot is megadhat (docs/COMPONENTS.md).
;
; A lenyomatok és URL-ek egyezését a tests/unit/test_components.py ellenőrzi a
; components.json-nal; változtatásukhoz mindkettőt frissíteni kell.
; =============================================================================

#define AppVersion "0.1.0a2"

; Ha a csomag PyAV-val épült (build_alpha.py --with-pyav), a telepítő csak az ffmpeg-et tölti le.
#ifexist "..\dist\FCT-" + AppVersion + "\site\av\__init__.py"
  #define HasPyav
  #define ComponentsText "ffmpeg és ffprobe letöltése (videófeldolgozáshoz; kb. 115 MB, SHA-256 ellenőrzéssel; GPL-es program)"
#else
  #define ComponentsText "Videófeldolgozási komponensek letöltése (PyAV, ffmpeg; kb. 140 MB, a components.json szerinti SHA-256 ellenőrzéssel; GPL-es részeket tartalmaznak, lásd NOTICE)"
#endif

#define PyavUrl "https://files.pythonhosted.org/packages/32/5a/743a83666ded197df8b9957e2800bef9a39d52b23be2ca211bbd14b5fb22/av-19.0.2-cp312-abi3-win_amd64.whl"
#define PyavSha256 "3ce5a1d7b916d13c16ac58f1756f0fee4af2d53f02bc1403e18550b50d375a22"
#define FfmpegUrl "https://www.gyan.dev/ffmpeg/builds/packages/ffmpeg-9.0.2-essentials_build.zip"
#define FfmpegSha256 "60f467265b1e312373dbcd92200c2618a74850f98d3d078e94296bb3fa2047ba"

[Setup]
AppName=FCT – Forensic Chat Transcriber
AppVersion={#AppVersion}
DefaultDirName={autopf}\FCT
DefaultGroupName=FCT
; Rendszergazdai jog nélkül, a felhasználó saját mappájába telepít.
PrivilegesRequired=lowest
LicenseFile=..\LICENSE
InfoBeforeFile=..\licenses\BINARY-DISTRIBUTION.txt
SetupIconFile=..\assets\icons\FCT.ico
OutputDir=..\dist
OutputBaseFilename=FCT-{#AppVersion}-setup
Compression=lzma2
SolidCompression=yes
ArchitecturesInstallIn64BitMode=x64compatible

[Files]
Source: "..\dist\FCT-{#AppVersion}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{group}\FCT"; Filename: "{app}\FCT.cmd"; IconFilename: "{app}\assets\icons\FCT.ico"

[UninstallDelete]
; A letöltött komponenseket és a futás közben keletkezett (gyorsítótár) fájlokat
; nem a telepítő másolta, ezért az eltávolító nem ismeri őket; itt kifejezetten töröljük.
; Csak a program mappái: az ügyadat a felhasználó által választott helyen van,
; ide soha nem kerül.
Type: filesandordirs; Name: "{app}\engine"
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\site"
Type: filesandordirs; Name: "{app}\tools"

[Tasks]
; Alapból kikapcsolt: a letöltés csak kifejezett kérésre történik.
Name: "components"; Description: "{#ComponentsText}"; Flags: unchecked

[Code]
var
  DownloadPage: TDownloadWizardPage;

function OnDownloadProgress(const Url, FileName: String; const Progress, ProgressMax: Int64): Boolean;
begin
  { A letöltés megszakítható; a lenyomat-ellenőrzés a letöltőoldalé. }
  Result := True;
end;

{ ---- Külső előfeltételek ellenőrzése (nem blokkoló figyelmeztetés) ------------ }

{ Igaz, ha található a .NET 10 Desktop Runtime (a szokásos helyen vagy a DOTNET_ROOT szerint). }
function HasDesktopRuntime10: Boolean;
var
  Root: String;
  Found: TFindRec;
begin
  Result := False;
  Root := GetEnv('DOTNET_ROOT');
  if Root = '' then
    Root := ExpandConstant('{commonpf64}\dotnet');
  if FindFirst(Root + '\shared\Microsoft.WindowsDesktop.App\10.*', Found) then
  begin
    Result := True;
    FindClose(Found);
  end;
end;

{ Igaz, ha a Tesseract elérhető (FCT_TESSERACT, a szokásos hely vagy a PATH). }
function HasTesseract: Boolean;
begin
  Result := FileExists(GetEnv('FCT_TESSERACT'))
    or FileExists(ExpandConstant('{commonpf64}\Tesseract-OCR\tesseract.exe'))
    or (FileSearch('tesseract.exe', GetEnv('PATH')) <> '');
end;

{ Igaz, ha az ffprobe elérhető (FCT_FFPROBE vagy a PATH). }
function HasFfprobe: Boolean;
begin
  Result := FileExists(GetEnv('FCT_FFPROBE')) or (FileSearch('ffprobe.exe', GetEnv('PATH')) <> '');
end;

{ A hiányzó előfeltételek szöveges listája (üres, ha mind megvan). A „components”
  feladat az ffprobe-ot pótolja, ezért kiválasztva az ffprobe nem hiányzik. }
function MissingPrerequisites: String;
begin
  Result := '';
  if not HasDesktopRuntime10 then
    Result := Result + #13#10 + '  - .NET 10 Desktop Runtime (grafikus felület): https://dotnet.microsoft.com/download/dotnet/10.0';
  if not HasTesseract then
    Result := Result + #13#10 + '  - Tesseract OCR, magyar és angol nyelvi adatokkal (szövegfelismerés): https://github.com/UB-Mannheim/tesseract/wiki';
  if (not HasFfprobe) and (not WizardIsTaskSelected('components')) then
    Result := Result + #13#10 + '  - ffprobe (az FFmpeg része; a komponens-letöltés is telepíti)';
end;

{ A telepítés megkezdése előtt figyelmeztet; a felhasználó dönthet a folytatásról. }
function NextButtonClick(CurPageID: Integer): Boolean;
var
  Missing: String;
begin
  Result := True;
  if CurPageID = wpReady then
  begin
    Missing := MissingPrerequisites;
    if Missing <> '' then
      Result := SuppressibleMsgBox('A következő előfeltételek nem találhatók ezen a gépen, ezek nélkül az FCT nem működik teljesen:'
        + Missing + #13#10#13#10 + 'A telepítés folytatható, de az előfeltételeket pótolni kell az FCT használatához. Folytatja?',
        mbConfirmation, MB_YESNO, IDYES) = IDYES;
  end;
end;

procedure InitializeWizard;
begin
  DownloadPage := CreateDownloadPage(SetupMessage(msgWizardPreparing),
    SetupMessage(msgPreparingDesc), @OnDownloadProgress);
end;

{ PowerShell-parancs futtatása (shell nélkül, felhasználói jog). A PSModulePath-ot a saját
  modulmappára állítja: PowerShell 7-ből indított telepítő különben annak modulútvonalát
  örökli, és a beépített parancsok (Expand-Archive) nem töltődnek be. Hiba esetén hamis. }
function RunPowerShell(const Command: String): Boolean;
var
  Code: Integer;
begin
  Result := Exec('powershell.exe',
    '-NoProfile -NonInteractive -Command "$ErrorActionPreference = ''Stop''; $env:PSModulePath = $PSHOME + ''\Modules''; ' + Command + '"',
    '', SW_HIDE, ewWaitUntilTerminated, Code) and (Code = 0);
end;

{ PowerShell Expand-Archive rögzített argumentumokkal. }
function Unzip(const Zip, Dest: String): Boolean;
begin
  Result := RunPowerShell('Expand-Archive -LiteralPath ''' + Zip +
    ''' -DestinationPath ''' + Dest + ''' -Force');
end;

procedure InstallComponents;
var
#ifndef HasPyav
  Wheel: String;
#endif
  Bundle, Extracted, Target: String;
begin
  DownloadPage.Clear;
  { A harmadik paraméter a kötelező SHA-256: eltérésnél a letöltés hibával áll le. }
#ifndef HasPyav
  DownloadPage.Add('{#PyavUrl}', 'av.zip', '{#PyavSha256}');
#endif
  DownloadPage.Add('{#FfmpegUrl}', 'ffmpeg.zip', '{#FfmpegSha256}');
  DownloadPage.Show;
  try
    try
      DownloadPage.Download;
    except
      SuppressibleMsgBox('A komponensek letöltése vagy ellenőrzése nem sikerült, ezért nem kerültek telepítésre. '
        + 'Az FCT komponensek nélkül is használható (új videó feldolgozásához kellenek); lásd docs/COMPONENTS.md. '
        + 'Hiba: ' + GetExceptionMessage, mbError, MB_OK, IDOK);
      Exit;
    end;
  finally
    DownloadPage.Hide;
  end;
  { A PyAV kerékcsomag zip: a site mappába kicsomagolva a PYTHONPATH része. }
#ifndef HasPyav
  Wheel := ExpandConstant('{tmp}\av.zip');
  if not Unzip(Wheel, ExpandConstant('{app}\site')) then
    SuppressibleMsgBox('A PyAV kicsomagolása nem sikerült.', mbError, MB_OK, IDOK);
#endif
  Bundle := ExpandConstant('{tmp}\ffmpeg.zip');
  Extracted := ExpandConstant('{tmp}\ffmpeg-extracted');
  Target := ExpandConstant('{app}\tools\ffmpeg');
  ForceDirectories(Target);
  { A zip egy verziózott almappát tartalmaz; abból csak az ffmpeg és az ffprobe kell. }
  if Unzip(Bundle, Extracted) then
    RunPowerShell('Get-ChildItem -LiteralPath ''' + Extracted +
      ''' -Recurse -File | Where-Object { $_.Name -in ''ffmpeg.exe'', ''ffprobe.exe'' } | Copy-Item -Destination ''' +
      Target + ''' -Force');
  { A sikert a célfájlok megléte dönti el, így egyik lépés sem hibázhat csendben. }
  if not (FileExists(Target + '\ffmpeg.exe') and FileExists(Target + '\ffprobe.exe')) then
    SuppressibleMsgBox('Az ffmpeg kicsomagolása nem sikerült, ezért videó feldolgozása egyelőre nem lehetséges; lásd docs/COMPONENTS.md.',
      mbError, MB_OK, IDOK);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  { Csendes telepítésnél nincs párbeszéd: a hiányzó előfeltételek a telepítési naplóba kerülnek. }
  if (CurStep = ssInstall) and (MissingPrerequisites <> '') then
    Log('Hiányzó előfeltételek:' + MissingPrerequisites);
  if (CurStep = ssPostInstall) and WizardIsTaskSelected('components') then
    InstallComponents;
end;
