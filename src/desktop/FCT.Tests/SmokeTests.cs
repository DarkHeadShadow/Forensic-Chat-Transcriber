// =============================================================================
// FCT.Tests – valódi Windows smoke teszt UI Automationnel (plan.md M7 elfogadás).
//
// Ellenőrzött követelmények: a valódi FCT.exe a valódi workerrel, egy
// valódi (szintetikus videóból feldolgozott) ügyön:
//   - indul, a jóváhagyott logó a fejlécben látható;
//   - üzenet kiválasztása → a pontos képkocka a forrás-befoglalóval („forrásra
//     ugrás”), előző/következő képkocka;
//   - a munkaváltozat szerkesztése (magyar ékezetekkel), mentetlen-jelzés,
//     mentés indokkal, majd külön jóváhagyás;
//   - nyelvváltás (HU → EN) a felületen;
//   - kilépés, majd ÚJRANYITÁS a beállításokból (--case nélkül): a javítás
//     megmaradt;
//   - az audit lánc ép (CLI verify).
// Előfeltételek: .venv, ffmpeg, Tesseract (a fixture-hez); hiányukban SKIP.
// Egy váratlan párbeszédablak (hibaüzenet) azonnali hibát okoz a szövegével.
// =============================================================================

using System.Diagnostics;
using System.Text.Json.Nodes;
using System.Windows.Automation;

namespace FCT.Tests;

/// <summary>A grafikus felület smoke tesztje.</summary>
public static class SmokeTests
{
    private const string Edit = " ZÖLDŰRHAJÓ-GUI";

    /// <summary>Teljes munkafolyamat a valódi FCT.exe-vel, újranyitással.</summary>
    [Test]
    public static void GuiReviewJumpReopen()
    {
        var (caseDir, _) = Env.ProcessedCase();
        if (!File.Exists(Env.FctExe))
        {
            throw new AssertException("FCT.exe nincs lefordítva a tesztek mellé");
        }
        var settingsDir = Env.TempDir("settings");
        string edited;

        // ---- 1. indítás az ügy megadásával ----------------------------------
        using (var app = Launch(settingsDir, "--case", caseDir, "--lang", "hu"))
        {
            Step("indítás");
            var window = WaitWindow(app);
            Assert.True(Find(window, "HeaderLogo") is not null, "a fejléc logója látható");
            var list = Find(window, "MessageList")!;
            var first = WaitFor(() => list.FindFirst(TreeScope.Children,
                new PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.ListItem)), app, "üzenetlista");
            ((SelectionItemPattern)first.GetCurrentPattern(SelectionItemPattern.Pattern)).Select();

            var working = WaitFor(() => Find(window, "WorkingText"), app, "szerkesztő");
            var original = WaitFor(() => Value(working) is { Length: > 0 } v ? v : null, app, "munkaváltozat szövege");
            Assert.True(Value(Find(window, "OcrText")!).Length > 0, "a nyers OCR látható");

            Step("forrásra ugrás");
            // Forrásra ugrás: a pontos képkocka a befoglalóval.
            Invoke(window, "JumpToSourceButton");
            var label = WaitFor(() => Find(window, "FrameLabel")?.Current.Name is { } n && n.Contains('#') ? n : null,
                app, "képkocka-felirat");
            // A befoglaló (Shape) nem UIA-elem; a mellette megjelenő szöveges
            // forráscímke a megjelenítés bizonyítéka.
            var overlay = WaitFor(() => Find(window, "OverlayLabel"), app, "forrás-befoglaló címke");
            Assert.True(overlay.Current.Name.Contains('×') && !overlay.Current.IsOffscreen, "a forrás-befoglaló látható");
            Assert.True(!Find(window, "FrameImage")!.Current.BoundingRectangle.IsEmpty, "a képkocka megjelent");
            Invoke(window, "NextFrameButton");
            WaitFor(() => Find(window, "FrameLabel")!.Current.Name != label ? "ok" : null, app, "következő képkocka");
            Invoke(window, "JumpToSourceButton");
            WaitFor(() => Find(window, "FrameLabel")!.Current.Name == label ? "ok" : null, app, "vissza a forrásra");

            Step("szerkesztés, mentés, jóváhagyás");
            // Szerkesztés → mentetlen jelzés → mentés → jóváhagyás.
            edited = original + Edit;
            SetValue(working, edited);
            WaitFor(() => Find(window, "UnsavedIndicator"), app, "mentetlen-jelzés");
            SetValue(Find(window, "ReasonText")!, "smoke teszt: javítás a kivágás alapján");
            Invoke(window, "SaveButton");
            WaitFor(() => Find(window, "StatusText")?.Current.Name.StartsWith("Mentve", StringComparison.Ordinal) == true
                ? "ok" : null, app, "mentés visszajelzése");
            Invoke(window, "ApproveButton");
            WaitFor(() => Find(window, "StatusText")?.Current.Name == "Rögzítve." ? "ok" : null, app, "jóváhagyás");
            Assert.Equal(edited, Value(Find(window, "WorkingText")!));

            Step("nyelvváltás");
            // Nyelvváltás a menüből: a feliratok angolra váltanak.
            var languageMenu = Find(window, "LanguageMenu")!;
            ((ExpandCollapsePattern)languageMenu.GetCurrentPattern(ExpandCollapsePattern.Pattern)).Expand();
            // A lenyíló menü külön felső szintű ablak – ott keressük.
            var english = WaitFor(() => TopLevel(app).Select(w => Find(w, "LangEn")).FirstOrDefault(e => e is not null),
                app, "angol menüpont");
            ((InvokePattern)english.GetCurrentPattern(InvokePattern.Pattern)).Invoke();
            WaitFor(() => Find(window, "SaveButton")?.Current.Name == "Save" ? "ok" : null, app, "angol felirat");

            Close(window, app);
        }

        Step("újranyitás");
        // ---- 2. újranyitás a beállításokból (--case nélkül) ------------------
        using (var app = Launch(settingsDir))
        {
            var window = WaitWindow(app);
            var list = Find(window, "MessageList")!;
            var first = WaitFor(() => list.FindFirst(TreeScope.Children,
                new PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.ListItem)), app, "újranyitott lista");
            ((SelectionItemPattern)first.GetCurrentPattern(SelectionItemPattern.Pattern)).Select();
            var working = WaitFor(() => Find(window, "WorkingText"), app, "szerkesztő");
            WaitFor(() => Value(working) == edited ? "ok" : null, app, "a javítás megmaradt");
            Assert.Equal("Save", Find(window, "SaveButton")!.Current.Name); // a nyelv is megmaradt
            Close(window, app);
        }

        Step("audit");
        // ---- 3. az audit lánc ép ---------------------------------------------
        var output = Env.RunPython(["-m", "fct_engine", "verify", "--case-dir", caseDir, "--json"], out var code);
        Assert.Equal(0, code, output);
        Assert.True(JsonNode.Parse(output)!["audit_chain"]!["ok"]!.GetValue<bool>(), "audit lánc");
    }

    /// <summary>A tesztben indított alkalmazás; hiba esetén is leáll (Dispose → Kill).</summary>
    private sealed class App(Process process) : IDisposable
    {
        public Process Process { get; } = process;

        public int Id => Process.Id;

        public bool HasExited => Process.HasExited;

        public int ExitCode => Process.ExitCode;

        public bool WaitForExit(int ms) => Process.WaitForExit(ms);

        public void Kill() => Process.Kill(entireProcessTree: true);

        public void Dispose()
        {
            if (!Process.HasExited)
            {
                Process.Kill(entireProcessTree: true);
                Process.WaitForExit(10_000);
            }
            Process.Dispose();
        }
    }

    private static App Launch(string settingsDir, params string[] args)
    {
        var info = new ProcessStartInfo(Env.FctExe) { UseShellExecute = false };
        foreach (var a in args)
        {
            info.ArgumentList.Add(a);
        }
        info.Environment["FCT_SETTINGS_DIR"] = settingsDir;
        return new App(Process.Start(info)!);
    }

    private static AutomationElement WaitWindow(App app) =>
        WaitFor(() => AutomationElement.RootElement.FindFirst(TreeScope.Children, new AndCondition(
            new PropertyCondition(AutomationElement.ProcessIdProperty, app.Id),
            new PropertyCondition(AutomationElement.AutomationIdProperty, "MainWindow"))), app, "főablak", 90);

    private static AutomationElement? Find(AutomationElement root, string id) =>
        root.FindFirst(TreeScope.Descendants, new PropertyCondition(AutomationElement.AutomationIdProperty, id));

    private static string Value(AutomationElement element) =>
        ((ValuePattern)element.GetCurrentPattern(ValuePattern.Pattern)).Current.Value;

    private static void SetValue(AutomationElement element, string value) =>
        ((ValuePattern)element.GetCurrentPattern(ValuePattern.Pattern)).SetValue(value);

    private static void Invoke(AutomationElement window, string id)
    {
        var element = Find(window, id) ?? throw new AssertException($"nincs ilyen elem: {id}");
        var deadline = DateTime.UtcNow.AddSeconds(30);
        while (!element.Current.IsEnabled && DateTime.UtcNow < deadline)
        {
            Thread.Sleep(100);
        }
        Assert.True(element.Current.IsEnabled, $"{id} nem engedélyezett");
        ((InvokePattern)element.GetCurrentPattern(InvokePattern.Pattern)).Invoke();
    }

    private static void Close(AutomationElement window, App app)
    {
        ((WindowPattern)window.GetCurrentPattern(WindowPattern.Pattern)).Close();
        if (!app.WaitForExit(60_000))
        {
            FailOnDialog(app);
            app.Kill();
            throw new AssertException("az alkalmazás nem lépett ki");
        }
        Assert.Equal(0, app.ExitCode, "kilépési kód");
    }

    private static T WaitFor<T>(Func<T?> probe, App app, string what, int seconds = 60) where T : class
    {
        var deadline = DateTime.UtcNow.AddSeconds(seconds);
        while (DateTime.UtcNow < deadline)
        {
            if (app.HasExited)
            {
                throw new AssertException($"az alkalmazás kilépett ({app.ExitCode}) – várt: {what}");
            }
            FailOnDialog(app);
            try
            {
                if (probe() is { } value)
                {
                    return value;
                }
            }
            catch (ElementNotAvailableException)
            {
                // Az elem közben újraépült – újrapróbálkozás.
            }
            Thread.Sleep(150);
        }
        throw new AssertException($"időtúllépés: {what}");
    }

    private static void FailOnDialog(App app)
    {
        // Váratlan üzenetablak (pl. hiba) → a teszt a szövegével bukik. Csak a
        // folyamat saját felső szintű ablakait nézzük (a teljes asztali fa
        // bejárása nagyon lassú lenne).
        foreach (var dialog in TopLevel(app).Where(w => w.Current.ClassName == "#32770"))
        {
            var texts = dialog.FindAll(TreeScope.Descendants,
                new PropertyCondition(AutomationElement.ControlTypeProperty, ControlType.Text));
            var message = string.Join(" | ", texts.Cast<AutomationElement>().Select(t => t.Current.Name));
            throw new AssertException($"váratlan párbeszédablak: {dialog.Current.Name}: {message}");
        }
    }

    private static IEnumerable<AutomationElement> TopLevel(App app) =>
        AutomationElement.RootElement.FindAll(TreeScope.Children,
            new PropertyCondition(AutomationElement.ProcessIdProperty, app.Id)).Cast<AutomationElement>();

    private static void Step(string text) => Console.WriteLine($"      · {DateTime.Now:HH:mm:ss} {text}");
}
