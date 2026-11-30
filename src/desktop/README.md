# Desktop (C# WPF) – M7

Projektek (`FCT.sln`):

| Projekt | Tartalom |
| --- | --- |
| `FCT.Core` (net10.0) | IPC kliens a Python workerhez, adatmodellek, MVVM nézetmodellek (WPF nélkül, tesztelhetők). |
| `FCT.UI` (net10.0-windows, WPF) | `FCT.exe`: nézetek, téma (sötét/világos), HU/EN szövegek, arculat (B1–B6). |
| `FCT.Tests` | Saját tesztfuttató; IPC, valódi worker, nézetmodellek, erőforrások, kontraszt, DPI, UI Automation smoke. |

- **NuGet csomag nincs.** A `NuGet.config` minden forrást töröl, így a fordítás hálózat nélkül fut.
- A tervezett `FCT.Data` (közvetlen SQLite olvasás) elmaradt: NuGet csomagot igényelne, és minden adat elérhető IPC-n.

Fordítás és teszt (a repository gyökeréből):

```powershell
$env:DOTNET_CLI_TELEMETRY_OPTOUT = "1"
dotnet build src\desktop\FCT.sln
src\desktop\FCT.Tests\bin\Debug\net10.0-windows\FCT.Tests.exe
```

Leírás: [docs/DESKTOP.md](../../docs/DESKTOP.md); arculat: [docs/BRANDING.md](../../docs/BRANDING.md).
