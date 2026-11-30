// =============================================================================
// FCT.UI – a nézetmodell felületi szolgáltatásainak WPF megvalósítása.
//
// Lokalizáció: a szövegek a Strings/hu.xaml és Strings/en.xaml szótárban
//             vannak; nyelvváltáskor a 2. indexű szótár cserélődik, így a
//             DynamicResource kötések azonnal frissülnek.
// Téma:       a Themes/Dark.xaml és Themes/Light.xaml (1. index) cseréje.
// Párbeszédek: rendszer fájl-/mappaválasztó, üzenetablak, kötegelt előnézet.
// =============================================================================

using System.IO;
using System.Globalization;
using System.Windows;
using FCT.Core.ViewModels;
using FCT.UI.Views;
using Microsoft.Win32;

namespace FCT.UI.Services;

/// <summary>WPF felületi szolgáltatások.</summary>
public sealed class WpfUiServices : IUiServices
{
    /// <summary>A téma szótárának indexe az alkalmazás-erőforrásokban.</summary>
    public const int ThemeIndex = 1;

    /// <summary>A nyelvi szótár indexe az alkalmazás-erőforrásokban.</summary>
    public const int StringsIndex = 2;

    /// <summary>A párbeszédek tulajdonos ablaka.</summary>
    public Window? Owner { get; set; }

    /// <summary>Az aktuális nyelv.</summary>
    public string Language { get; private set; } = "hu";

    /// <summary>Az aktuális téma.</summary>
    public string Theme { get; private set; } = "dark";

    /// <inheritdoc />
    public string T(string key, params object[] args)
    {
        var text = Application.Current?.TryFindResource(key) as string ?? key;
        return args.Length == 0 ? text : string.Format(CultureInfo.CurrentCulture, text, args);
    }

    /// <inheritdoc />
    public string? PickFolder(string title)
    {
        var dialog = new OpenFolderDialog { Title = title, Multiselect = false };
        return dialog.ShowDialog(Owner) == true ? dialog.FolderName : null;
    }

    /// <inheritdoc />
    public string? PickFile(string title, string filter)
    {
        var dialog = new OpenFileDialog { Title = title, Filter = filter, CheckFileExists = true };
        return dialog.ShowDialog(Owner) == true ? dialog.FileName : null;
    }

    /// <inheritdoc />
    public string? SaveFile(string title, string filter, string defaultName, string? initialDirectory)
    {
        // Felülírási kérdés nincs: az export létező fájlt amúgy sem ír felül.
        var dialog = new SaveFileDialog
        {
            Title = title, Filter = filter, FileName = defaultName, OverwritePrompt = false,
            InitialDirectory = initialDirectory is not null && Directory.Exists(initialDirectory) ? initialDirectory : "",
        };
        return dialog.ShowDialog(Owner) == true ? dialog.FileName : null;
    }

    /// <inheritdoc />
    public bool Confirm(string title, string message) =>
        Show(message, title, MessageBoxButton.YesNo, MessageBoxImage.Question) == MessageBoxResult.Yes;

    /// <inheritdoc />
    public void ShowError(string title, string message) =>
        Show(message, title, MessageBoxButton.OK, MessageBoxImage.Warning);

    /// <inheritdoc />
    public bool ConfirmBatch(string title, IReadOnlyList<string> lines)
    {
        var window = new BatchPreviewWindow(title, lines) { Owner = Owner };
        return window.ShowDialog() == true;
    }

    /// <inheritdoc />
    public void SetLanguage(string language)
    {
        Language = language is "en" ? "en" : "hu";
        Replace(StringsIndex, $"Strings/{Language}.xaml");
        var culture = CultureInfo.GetCultureInfo(Language == "en" ? "en-GB" : "hu-HU");
        CultureInfo.CurrentCulture = culture;
        CultureInfo.CurrentUICulture = culture;
    }

    /// <inheritdoc />
    public void SetTheme(string theme)
    {
        Theme = theme is "light" ? "light" : "dark";
        Replace(ThemeIndex, Theme == "light" ? "Themes/Light.xaml" : "Themes/Dark.xaml");
    }

    private static void Replace(int index, string source)
    {
        // Teljes (assembly-hez kötött) pack URI: bármely folyamatból helyesen
        // oldódik fel (a relatív URI a belépési assembly-hez kötődne – M8 hiba).
        var dictionaries = Application.Current.Resources.MergedDictionaries;
        dictionaries[index] = new ResourceDictionary { Source = ComponentUri(source) };
    }

    /// <summary>Az FCT erőforrásainak teljes pack URI-ja.</summary>
    /// <param name="path">Relatív út az FCT.UI projekten belül (pl. <c>Strings/hu.xaml</c>).</param>
    /// <returns>A <c>pack://application:,,,/FCT;component/…</c> URI.</returns>
    public static Uri ComponentUri(string path) =>
        new($"pack://application:,,,/FCT;component/{path}", UriKind.Absolute);

    /// <summary>
    /// Az alkalmazás-erőforrások (közös stílus, téma, nyelv) betöltése egy tetszőleges
    /// <see cref="Application"/>-be – az FCT.exe-n kívül is (pl. tesztben), az indítási
    /// folyamat (indítókép, worker) nélkül.
    /// </summary>
    /// <param name="app">A cél alkalmazás.</param>
    /// <param name="theme">Téma (dark / light).</param>
    /// <param name="language">Nyelv (hu / en).</param>
    public static void LoadResources(Application app, string theme = "dark", string language = "hu")
    {
        var merged = app.Resources.MergedDictionaries;
        merged.Clear();
        merged.Add(new ResourceDictionary { Source = ComponentUri("Themes/Common.xaml") });
        merged.Add(new ResourceDictionary { Source = ComponentUri(theme == "light" ? "Themes/Light.xaml" : "Themes/Dark.xaml") });
        merged.Add(new ResourceDictionary { Source = ComponentUri($"Strings/{(language == "en" ? "en" : "hu")}.xaml") });
    }

    private MessageBoxResult Show(string message, string title, MessageBoxButton buttons, MessageBoxImage image) =>
        Owner is not null
            ? MessageBox.Show(Owner, message, title, buttons, image)
            : MessageBox.Show(message, title, buttons, image);
}
