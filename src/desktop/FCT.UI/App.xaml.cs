// =============================================================================
// FCT.UI – alkalmazás-belépési pont.
//
// Feladat:    Parancssor értelmezése (--case, --lang, --theme), beállítások
//             (utoljára megnyitott ügy – újranyitás), a nézetmodell és a
//             worker-indító összekötése, kezeletlen kivételek naplózása
//             (chat tartalom nélkül).
// Parancssor: FCT.exe [--case <ügymappa>] [--lang hu|en] [--theme dark|light]
// =============================================================================

using System.IO;
using System.Windows;
using System.Windows.Threading;
using FCT.Core.Ipc;
using FCT.Core.ViewModels;
using FCT.UI.Services;

namespace FCT.UI;

/// <summary>Az FCT WPF alkalmazás.</summary>
public partial class App : Application
{
    /// <inheritdoc />
    protected override void OnStartup(StartupEventArgs e)
    {
        // B3: indítókép a jóváhagyott logóval, a főablak megjelenéséig.
        var splash = new SplashScreen(typeof(App).Assembly, "Assets/FCT-logo-600.png");
        splash.Show(autoClose: false, topMost: false);
        base.OnStartup(e);
        DispatcherUnhandledException += OnUnhandled;
        var args = ParseArgs(e.Args);
        var settings = AppSettings.Load();
        var ui = new WpfUiServices();
        ui.SetLanguage(args.GetValueOrDefault("--lang") ?? settings.Language ?? "hu");
        ui.SetTheme(args.GetValueOrDefault("--theme") ?? settings.Theme ?? "dark");
        // Újranyitás: kifejezetten megadott ügy, ennek hiányában az utoljára megnyitott.
        var caseDir = args.GetValueOrDefault("--case") ??
                      (settings.LastCase is { } last && Directory.Exists(last) ? last : null);
        var viewModel = new MainViewModel(ui, async dir =>
            await WorkerClient.StartAsync(WorkerLocator.CreateOptions(Environment.UserName, dir)));
        viewModel.Language = ui.Language;
        viewModel.Theme = ui.Theme;
        // M10: az AI csak a felhasználó kifejezett bekapcsolása után működik.
        viewModel.AiEnabled = settings.AiEnabled ?? false;
        var window = new MainWindow(viewModel, settings);
        ui.Owner = window;
        MainWindow = window;
        window.Show();
        splash.Close(TimeSpan.FromMilliseconds(300));
        window.Initialize(caseDir);
    }

    private static Dictionary<string, string> ParseArgs(string[] args)
    {
        var result = new Dictionary<string, string>();
        for (var i = 0; i + 1 < args.Length; i += 2)
        {
            result[args[i]] = args[i + 1];
        }
        return result;
    }

    private void OnUnhandled(object sender, DispatcherUnhandledExceptionEventArgs e)
    {
        // Diagnosztika chat tartalom nélkül: csak a kivétel típusa és üzenete.
        MessageBox.Show(MainWindow!, $"{e.Exception.GetType().Name}: {e.Exception.Message}",
            "FCT", MessageBoxButton.OK, MessageBoxImage.Error);
        e.Handled = true;
    }
}
