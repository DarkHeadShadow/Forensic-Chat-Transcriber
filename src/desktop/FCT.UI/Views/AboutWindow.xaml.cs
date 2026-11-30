// =============================================================================
// FCT.UI – Névjegy ablak kódja: a verziószám kiírása az assembly-ből.
// =============================================================================

using System.Reflection;
using System.Windows;

namespace FCT.UI.Views;

/// <summary>Névjegy ablak a jóváhagyott logóval.</summary>
public partial class AboutWindow : Window
{
    /// <summary>Létrehozza az ablakot.</summary>
    public AboutWindow()
    {
        InitializeComponent();
        var version = Assembly.GetExecutingAssembly().GetName().Version;
        VersionText.Text = $"FCT.exe {version} · .NET {Environment.Version}";
    }

    private void OnClose(object sender, RoutedEventArgs e) => Close();
}
