// =============================================================================
// FCT.UI – felhasználói beállítások (%APPDATA%\FCT\settings.json).
//
// Tartalom:   az utoljára megnyitott ügy mappája (újranyitás), nyelv, téma,
//             ablakméret, az AI-javaslatok kapcsolója (M10; alapból ki). Chat tartalom és ügyadat NEM kerül ide.
// Hibatűrés:  sérült vagy hiányzó fájl esetén alapértékek (a program indul).
// =============================================================================

using System.IO;
using System.Text.Json;

namespace FCT.UI.Services;

/// <summary>A felület beállításai.</summary>
public sealed class AppSettings
{
    /// <summary>Az utoljára megnyitott ügy.</summary>
    public string? LastCase { get; set; }

    /// <summary>Nyelv (hu / en).</summary>
    public string? Language { get; set; }

    /// <summary>Téma (dark / light).</summary>
    public string? Theme { get; set; }

    /// <summary>Az opcionális AI-javaslatok (M10) bekapcsolva; hiányzó érték = kikapcsolva.</summary>
    public bool? AiEnabled { get; set; }

    /// <summary>A beállításfájl útvonala (felülírható az FCT_SETTINGS_DIR változóval, pl. teszthez).</summary>
    public static string FilePath =>
        Path.Combine(Environment.GetEnvironmentVariable("FCT_SETTINGS_DIR") ??
                     Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "FCT"),
            "settings.json");

    /// <summary>Betöltés (hiba esetén alapértékek).</summary>
    /// <returns>A beállítások.</returns>
    public static AppSettings Load()
    {
        try
        {
            return File.Exists(FilePath)
                ? JsonSerializer.Deserialize<AppSettings>(File.ReadAllText(FilePath)) ?? new AppSettings()
                : new AppSettings();
        }
        catch (Exception ex) when (ex is IOException or JsonException or UnauthorizedAccessException)
        {
            return new AppSettings();
        }
    }

    /// <summary>Mentés (hiba esetén csendben kihagyva – a beállítás nem kritikus adat).</summary>
    public void Save()
    {
        try
        {
            Directory.CreateDirectory(Path.GetDirectoryName(FilePath)!);
            File.WriteAllText(FilePath, JsonSerializer.Serialize(this));
        }
        catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
        {
            // A beállítás mentése nem akadályozhatja a kilépést.
        }
    }
}
