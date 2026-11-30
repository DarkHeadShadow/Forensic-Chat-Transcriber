// =============================================================================
// FCT.UI – kötegelt előnézet: az érintett rekordok listája és kifejezett
// jóváhagyás (DialogResult = true csak a „Jóváhagyom” gombra).
// =============================================================================

using System.Windows;

namespace FCT.UI.Views;

/// <summary>Kötegelt művelet előnézete.</summary>
public partial class BatchPreviewWindow : Window
{
    /// <summary>Létrehozza az ablakot.</summary>
    /// <param name="title">Cím.</param>
    /// <param name="lines">Az érintett rekordok leírása.</param>
    public BatchPreviewWindow(string title, IReadOnlyList<string> lines)
    {
        InitializeComponent();
        Title = title;
        Lines.ItemsSource = lines;
    }

    private void OnConfirm(object sender, RoutedEventArgs e) => DialogResult = true;
}
