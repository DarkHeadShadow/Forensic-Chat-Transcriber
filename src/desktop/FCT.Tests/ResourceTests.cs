// =============================================================================
// FCT.Tests – HU/EN szótárak és arculat (plan.md 7.; docs/BRANDING.md B1–B5).
//
// Ellenőrzött követelmények:
//   - a magyar és az angol szótár kulcsai azonosak, egyik érték sem üres, és
//     a felület (XAML) és a nézetmodell minden használt kulcsa létezik;
//   - a pipeline minden review-jelzésének van felirata;
//   - a két téma ugyanazokat a kulcsokat adja; a sötét téma a jóváhagyott
//     palettát használja;
//   - B1: az ikon és a logó az assets mappából linkelve (másolat nélkül), és
//     az arculati fájlok a jóváhagyott SHA256SUMS-szal egyeznek.
// =============================================================================

using System.Security.Cryptography;
using System.Text.RegularExpressions;
using System.Xml.Linq;

namespace FCT.Tests;

/// <summary>Erőforrás- és arculati tesztek.</summary>
public static partial class ResourceTests
{
    private static readonly XNamespace X = "http://schemas.microsoft.com/winfx/2006/xaml";

    private static string Ui(params string[] parts) => Path.Combine([Env.RepoRoot, "src", "desktop", "FCT.UI", .. parts]);

    private static Dictionary<string, string> Keys(string file) =>
        XDocument.Load(file).Root!.Elements()
            .ToDictionary(e => (string)e.Attribute(X + "Key")!, e => e.Value);

    /// <summary>HU/EN: azonos kulcsok, nem üres értékek, eltérő fordítás.</summary>
    [Test]
    public static void LanguagesHaveSameKeys()
    {
        var hu = Keys(Ui("Strings", "hu.xaml"));
        var en = Keys(Ui("Strings", "en.xaml"));
        var missing = hu.Keys.Except(en.Keys).Concat(en.Keys.Except(hu.Keys)).ToList();
        Assert.True(missing.Count == 0, "eltérő kulcsok: " + string.Join(", ", missing));
        Assert.True(hu.Values.Concat(en.Values).All(v => v.Trim().Length > 0), "üres szöveg");
        var same = hu.Where(p => en[p.Key] == p.Value && !p.Key.StartsWith("Str.Lang.") && p.Key != "Str.AppName"
                                 && !p.Value.Contains('{') && p.Value.Length > 3).Select(p => p.Key).ToList();
        Assert.True(same.Count <= 3, "lefordítatlan(nak tűnő) szövegek: " + string.Join(", ", same));
    }

    /// <summary>Minden használt szövegkulcs létezik (XAML és nézetmodell).</summary>
    [Test]
    public static void AllUsedKeysExist()
    {
        var hu = Keys(Ui("Strings", "hu.xaml"));
        var used = new HashSet<string>();
        foreach (var xaml in Directory.EnumerateFiles(Ui(), "*.xaml", SearchOption.AllDirectories)
                     .Where(f => !f.Contains($"{Path.DirectorySeparatorChar}obj{Path.DirectorySeparatorChar}")))
        {
            foreach (Match m in DynamicKey().Matches(File.ReadAllText(xaml)))
            {
                used.Add(m.Groups[1].Value);
            }
        }
        var core = Path.Combine(Env.RepoRoot, "src", "desktop", "FCT.Core");
        foreach (var cs in Directory.EnumerateFiles(core, "*.cs", SearchOption.AllDirectories))
        {
            foreach (Match m in LiteralKey().Matches(File.ReadAllText(cs)))
            {
                used.Add(m.Groups[1].Value);
            }
        }
        // Előtaggal képzett kulcsok: státusz, irány, változat, feladatlépés.
        foreach (var s in new[] { "all", "unreviewed", "needs_review", "verified", "corrected", "unreadable", "excluded" })
        {
            used.Add("Str.Status." + s);
        }
        foreach (var s in new[] { "all", "incoming", "outgoing", "unknown" })
        {
            used.Add("Str.Direction." + s);
        }
        foreach (var s in new[] { "current", "approved", "raw", "comparison" })
        {
            used.Add("Str.Variant." + s);
        }
        foreach (var s in new[] { "frames", "layout", "ocr", "reconstruct" })
        {
            used.Add("Str.Job." + s);
        }
        var missing = used.Where(k => !hu.ContainsKey(k) && !k.EndsWith('.')).OrderBy(k => k).ToList();
        Assert.True(missing.Count == 0, "hiányzó kulcsok: " + string.Join(", ", missing));
    }

    /// <summary>A pipeline minden review-jelzésének van felirata.</summary>
    [Test]
    public static void AllPipelineFlagsHaveLabels()
    {
        var hu = Keys(Ui("Strings", "hu.xaml"));
        // A Python oldal jelzései (reconstruction/pipeline.py és align.py, review/carryover.py).
        var flags = new[]
        {
            "ambiguous_alignment", "partial_only", "partial_merge_unverified", "direction_unknown",
            "time_order_conflict", "low_confidence", "uncertain_words", "pictographs", "empty", "engine_error",
            "review_conflict", "review_structural_conflict", "carried_manual",
        };
        var engine = Path.Combine(Env.RepoRoot, "src", "engine", "fct_engine");
        var source = File.ReadAllText(Path.Combine(engine, "reconstruction", "pipeline.py")) +
                     File.ReadAllText(Path.Combine(engine, "reconstruction", "align.py")) +
                     File.ReadAllText(Path.Combine(engine, "review", "carryover.py"));
        foreach (var flag in flags)
        {
            Assert.True(source.Contains($"\"{flag}\"") || flag is "low_confidence" or "uncertain_words" or "pictographs"
                        or "empty" or "engine_error", $"a(z) {flag} jelzés már nincs a motorban");
            Assert.True(hu.ContainsKey("Str.Flag." + flag), $"hiányzó felirat: {flag}");
        }
    }

    /// <summary>Témák: azonos kulcsok; a sötét téma a jóváhagyott palettát használja (B5).</summary>
    [Test]
    public static void ThemesUseApprovedPalette()
    {
        var dark = XDocument.Load(Ui("Themes", "Dark.xaml")).Root!.Elements()
            .ToDictionary(e => (string)e.Attribute(X + "Key")!, e => (string)e.Attribute("Color")!);
        var light = XDocument.Load(Ui("Themes", "Light.xaml")).Root!.Elements()
            .ToDictionary(e => (string)e.Attribute(X + "Key")!, e => (string)e.Attribute("Color")!);
        Assert.True(dark.Keys.ToHashSet().SetEquals(light.Keys), "a témák kulcsai eltérnek");
        var approved = new Dictionary<string, string>
        {
            ["Fct.Brush.Background"] = "#031426", ["Fct.Brush.Panel"] = "#082B4D", ["Fct.Brush.Accent"] = "#0078D4",
            ["Fct.Brush.Highlight"] = "#00D9FF", ["Fct.Brush.Secondary"] = "#B8E8FF", ["Fct.Brush.Text"] = "#F2F7FC",
            ["Fct.Brush.Status.Verified"] = "#22C55E", ["Fct.Brush.Status.NeedsReview"] = "#F59E0B",
            ["Fct.Brush.Status.Error"] = "#EF4444",
        };
        foreach (var (key, color) in approved)
        {
            Assert.Equal(color, dark[key], key);
        }
        foreach (var key in new[] { "Fct.Brush.Status.Verified", "Fct.Brush.Status.NeedsReview", "Fct.Brush.Status.Error" })
        {
            Assert.Equal(approved[key], light[key], key);
        }
    }

    /// <summary>B1: ikon és logó linkelve az assets mappából; az arculati fájlok változatlanok.</summary>
    [Test]
    public static void BrandingAssetsLinkedAndUnchanged()
    {
        var project = File.ReadAllText(Ui("FCT.UI.csproj"));
        Assert.True(project.Contains(@"<ApplicationIcon>..\..\..\assets\icons\FCT.ico</ApplicationIcon>"), "ApplicationIcon");
        Assert.True(project.Contains(@"Include=""..\..\..\assets\logos\FCT-logo-600.png"" Link="), "a logó linkelve");
        Assert.True(!Directory.Exists(Ui("Assets")), "nincs másolt arculati fájl a projektben");
        var assets = Path.Combine(Env.RepoRoot, "assets");
        foreach (var line in File.ReadAllLines(Path.Combine(assets, "SHA256SUMS")))
        {
            var parts = line.Split(' ', 2, StringSplitOptions.RemoveEmptyEntries);
            var file = Path.Combine(assets, parts[1].TrimStart('*').Replace("./", "").Replace('/', Path.DirectorySeparatorChar));
            var hash = Convert.ToHexStringLower(SHA256.HashData(File.ReadAllBytes(file)));
            Assert.Equal(parts[0], hash, file);
        }
        var manifest = File.ReadAllText(Ui("app.manifest"));
        Assert.True(manifest.Contains("PerMonitorV2") && manifest.Contains("asInvoker"), "DPI és jogosultság");
    }

    [GeneratedRegex(@"DynamicResource\s+(Str\.[A-Za-z0-9_.]+)")]
    private static partial Regex DynamicKey();

    [GeneratedRegex("\"(Str\\.[A-Za-z0-9_.]+)\"")]
    private static partial Regex LiteralKey();
}
