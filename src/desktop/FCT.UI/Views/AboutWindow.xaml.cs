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
        // A kiadási jelölés (pl. 0.1.0-alpha.1); a fordítási hash nélkül.
        var info = Assembly.GetExecutingAssembly().GetCustomAttribute<AssemblyInformationalVersionAttribute>();
        var version = info?.InformationalVersion.Split('+')[0] ?? Assembly.GetExecutingAssembly().GetName().Version?.ToString();
        VersionText.Text = $"FCT.exe {version} · .NET {Environment.Version}";
    }

    private void OnClose(object sender, RoutedEventArgs e) => Close();
}
