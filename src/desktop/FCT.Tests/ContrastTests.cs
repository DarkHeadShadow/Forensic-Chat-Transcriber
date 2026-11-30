// =============================================================================
// FCT.Tests – olvashatóság: szöveg–háttér kontraszt mindkét témában.
//
// Háttér:     felhasználói visszajelzés (M7): a legördülő részeken világos
//             mezőben világos betű nem olvasható. Gyökérok: egy implicit
//             TextBlock-stílus a téma (sötét témában világos) szövegszínét
//             kényszerítette a Windows saját, világos alapú vezérlőire is.
// Ellenőrzött követelmények:
//   - minden szöveg–háttér színpár legalább 4,5:1 kontrasztú (WCAG 2.1 AA,
//     normál szöveg), mindkét témában – a rendszer világos vezérlőháttereivel
//     (legördülő lista, menü, fül) együtt;
//   - a felületen ténylegesen: a legördülő lista elemei és a menüpontok
//     szövege sötét, és nincs implicit TextBlock-stílus.
// =============================================================================

using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Xml.Linq;

namespace FCT.Tests;

/// <summary>Kontraszt- és olvashatósági tesztek.</summary>
public static class ContrastTests
{
    private static readonly XNamespace X = "http://schemas.microsoft.com/winfx/2006/xaml";

    /// <summary>A Windows saját vezérlőinek (Aero2) jellemző világos háttérszínei.</summary>
    private static readonly string[] SystemLightBackgrounds = ["#FFFFFF", "#F0F0F0", "#E5F1FB", "#DADADA", "#E0EEF9"];

    /// <summary>(szöveg, háttér) párok a felületen.</summary>
    private static readonly (string Text, string Background)[] Pairs =
    [
        ("Fct.Brush.Text", "Fct.Brush.Background"), ("Fct.Brush.Text", "Fct.Brush.Panel"),
        ("Fct.Brush.Text", "Fct.Brush.Input"), ("Fct.Brush.Text", "Fct.Brush.BubbleIn"),
        ("Fct.Brush.Text", "Fct.Brush.BubbleOut"), ("Fct.Brush.Text", "Fct.Brush.HoverBackground"),
        ("Fct.Brush.TextMuted", "Fct.Brush.Background"), ("Fct.Brush.TextMuted", "Fct.Brush.Panel"),
        ("Fct.Brush.TextMuted", "Fct.Brush.BubbleIn"), ("Fct.Brush.TextMuted", "Fct.Brush.BubbleOut"),
        ("Fct.Brush.Secondary", "Fct.Brush.Background"), ("Fct.Brush.Secondary", "Fct.Brush.Panel"),
        ("Fct.Brush.AccentText", "Fct.Brush.BubbleIn"), ("Fct.Brush.AccentText", "Fct.Brush.BubbleOut"),
        ("Fct.Brush.AccentText", "Fct.Brush.Panel"), ("Fct.Brush.AccentText", "Fct.Brush.Background"),
        ("Fct.Brush.WarnText", "Fct.Brush.BubbleIn"), ("Fct.Brush.WarnText", "Fct.Brush.BubbleOut"),
        ("Fct.Brush.WarnText", "Fct.Brush.Panel"), ("Fct.Brush.ErrorText", "Fct.Brush.Background"),
        ("Fct.Brush.ErrorText", "Fct.Brush.Panel"),
        ("Fct.Brush.BadgeText", "Fct.Brush.Status.Verified"), ("Fct.Brush.BadgeText", "Fct.Brush.Status.NeedsReview"),
        ("Fct.Brush.BadgeText", "Fct.Brush.Status.Error"),
        ("Fct.Brush.SelectedText", "Fct.Brush.SelectedBackground"),
    ];

    /// <summary>Minden szöveg–háttér pár legalább 4,5:1 mindkét témában.</summary>
    [Test]
    public static void ThemesMeetContrastMinimum()
    {
        var failures = new List<string>();
        foreach (var theme in new[] { "Dark", "Light" })
        {
            var path = Path.Combine(Env.RepoRoot, "src", "desktop", "FCT.UI", "Themes", theme + ".xaml");
            var colors = XDocument.Load(path).Root!.Elements()
                .ToDictionary(e => (string)e.Attribute(X + "Key")!, e => (string)e.Attribute("Color")!);
            foreach (var (text, background) in Pairs)
            {
                Check(failures, $"{theme}: {text} / {background}", colors[text], colors[background]);
            }
            // A rendszer világos vezérlőin (legördülő lista, menü, fül) a vezérlőszöveg.
            foreach (var system in SystemLightBackgrounds)
            {
                Check(failures, $"{theme}: ControlText / rendszer {system}", colors["Fct.Brush.ControlText"], system);
            }
        }
        Assert.True(failures.Count == 0, "gyenge kontraszt: " + string.Join("; ", failures));
    }

    /// <summary>A felületen ténylegesen sötét a legördülő lista és a menü szövege (sötét témában is).</summary>
    [Test]
    public static void SystemControlsUseDarkTextInDarkTheme()
    {
        EnsureApplication();
        var resources = Application.Current.Resources.MergedDictionaries;
        // Az alkalmazás saját szótáraiban nincs implicit TextBlock-stílus (a rendszertémát nem nézzük).
        Assert.True(!resources.Any(d => d.Contains(typeof(TextBlock))), "nincs implicit TextBlock-stílus");
        var window = new Window { Style = (Style)Application.Current.FindResource("Fct.Window"), Left = -10000, Width = 300, Height = 200 };
        var combo = new ComboBox { ItemsSource = new[] { "első", "második" }, SelectedIndex = 0 };
        var menu = new Menu();
        var menuItem = new MenuItem { Header = "Ügy" };
        menu.Items.Add(menuItem);
        var tabText = new TextBlock { Text = "Nagyítás" };
        var tabs = new TabControl();
        var tab = new TabItem { Header = "Pontos képkocka", Content = tabText };
        tabs.Items.Add(tab);
        var panel = new StackPanel();
        panel.Children.Add(menu);
        panel.Children.Add(combo);
        panel.Children.Add(tabs);
        window.Content = panel;
        try
        {
            window.Show();
            combo.IsDropDownOpen = true;
            combo.UpdateLayout();
            var item = (ComboBoxItem)combo.ItemContainerGenerator.ContainerFromIndex(1);
            item.ApplyTemplate();
            var text = FindChild<TextBlock>(item);
            Assert.True(text is not null, "a legördülő elem szövege megtalálható");
            var dark = ((SolidColorBrush)Application.Current.FindResource("Fct.Brush.ControlText")).Color;
            Assert.Equal(dark, ((SolidColorBrush)text!.Foreground).Color, "legördülő elem szövegszíne");
            Assert.Equal(dark, ((SolidColorBrush)combo.Foreground).Color, "legördülő lista szövegszíne");
            Assert.Equal(dark, ((SolidColorBrush)menuItem.Foreground).Color, "menüpont szövegszíne");
            // A fül fejléce sötét (világos rendszer-háttéren), a fül TARTALMA viszont a téma szövegszínét örökli.
            var themeText = ((SolidColorBrush)Application.Current.FindResource("Fct.Brush.Text")).Color;
            Assert.Equal(themeText, ((SolidColorBrush)tabText.Foreground).Color, "fül tartalmának szövegszíne");
            tab.ApplyTemplate();
            var header = FindChild<TextBlock>(tab);
            Assert.True(header is not null && ((SolidColorBrush)header.Foreground).Color == dark, "fül fejlécének szövegszíne");
            Assert.True(resources.Count == 3, "téma + nyelv + közös stílus");
        }
        finally
        {
            combo.IsDropDownOpen = false;
            window.Close();
        }
    }

    private static void Check(List<string> failures, string label, string foreground, string background)
    {
        var ratio = Ratio(foreground, background);
        if (ratio < 4.5)
        {
            failures.Add($"{label} = {ratio:0.00}");
        }
    }

    /// <summary>WCAG 2.1 kontrasztarány két #RRGGBB szín közt.</summary>
    /// <param name="a">Első szín.</param>
    /// <param name="b">Második szín.</param>
    /// <returns>Az arány (1–21).</returns>
    public static double Ratio(string a, string b)
    {
        static double Luminance(string hex)
        {
            static double Channel(int v)
            {
                var c = v / 255.0;
                return c <= 0.03928 ? c / 12.92 : Math.Pow((c + 0.055) / 1.055, 2.4);
            }

            var value = Convert.ToInt32(hex.TrimStart('#')[^6..], 16);
            return 0.2126 * Channel(value >> 16 & 0xFF) + 0.7152 * Channel(value >> 8 & 0xFF) + 0.0722 * Channel(value & 0xFF);
        }

        var (l1, l2) = (Luminance(a), Luminance(b));
        return (Math.Max(l1, l2) + 0.05) / (Math.Min(l1, l2) + 0.05);
    }

    private static T? FindChild<T>(DependencyObject parent) where T : DependencyObject
    {
        for (var i = 0; i < VisualTreeHelper.GetChildrenCount(parent); i++)
        {
            var child = VisualTreeHelper.GetChild(parent, i);
            if (child is T found)
            {
                return found;
            }
            if (FindChild<T>(child) is { } deeper)
            {
                return deeper;
            }
        }
        return null;
    }

    private static void EnsureApplication()
    {
        // Üres Application a FCT erőforrásaival – NEM az FCT App, mert annak
        // indítása (indítókép, worker, beállítások) a tesztben nem kívánatos.
        if (Application.Current is null)
        {
            var app = new Application { ShutdownMode = ShutdownMode.OnExplicitShutdown };
            UI.Services.WpfUiServices.LoadResources(app);
        }
    }
}
