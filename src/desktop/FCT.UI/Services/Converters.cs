// =============================================================================
// FCT.UI – XAML értékátalakítók.
//
// PathToImage: képfájl betöltése CSAK OLVASÁSRA, a fájl zárolása nélkül
//              (OnLoad gyorsítótár, fagyasztott bitkép) – a forrásképkocka és a
//              kivágás így nem módosítható és nem marad nyitva.
// Index:       int[] elem (a befoglaló x, y, szélesség, magasság).
// NullToVisibility / NotNullToVisibility: láthatóság null érték szerint.
// =============================================================================

using System.IO;
using System.Globalization;
using System.Windows;
using System.Windows.Data;
using System.Windows.Media.Imaging;

namespace FCT.UI.Services;

/// <summary>Fájlútvonal → bitkép (zárolás nélkül, csak olvasva).</summary>
public sealed class PathToImageConverter : IValueConverter
{
    /// <inheritdoc />
    public object? Convert(object? value, Type targetType, object? parameter, CultureInfo culture)
    {
        if (value is not string path || !File.Exists(path))
        {
            return null;
        }
        using var stream = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read);
        var image = new BitmapImage();
        image.BeginInit();
        image.CacheOption = BitmapCacheOption.OnLoad;
        image.StreamSource = stream;
        image.EndInit();
        image.Freeze();
        return image;
    }

    /// <inheritdoc />
    public object ConvertBack(object? value, Type targetType, object? parameter, CultureInfo culture) =>
        throw new NotSupportedException();
}

/// <summary>Egész tömb adott indexű eleme (a paraméter az index).</summary>
public sealed class IndexConverter : IValueConverter
{
    /// <inheritdoc />
    public object Convert(object? value, Type targetType, object? parameter, CultureInfo culture)
    {
        var index = int.Parse((string)parameter!, CultureInfo.InvariantCulture);
        return value is int[] array && index < array.Length ? (double)array[index] : 0.0;
    }

    /// <inheritdoc />
    public object ConvertBack(object? value, Type targetType, object? parameter, CultureInfo culture) =>
        throw new NotSupportedException();
}

/// <summary>Null → Collapsed, egyébként Visible.</summary>
public sealed class NullToVisibilityConverter : IValueConverter
{
    /// <inheritdoc />
    public object Convert(object? value, Type targetType, object? parameter, CultureInfo culture) =>
        value is null || value is string { Length: 0 } ? Visibility.Collapsed : Visibility.Visible;

    /// <inheritdoc />
    public object ConvertBack(object? value, Type targetType, object? parameter, CultureInfo culture) =>
        throw new NotSupportedException();
}

/// <summary>Igaz → Collapsed, hamis → Visible (a beépített fordítottja).</summary>
public sealed class InverseBoolToVisibilityConverter : IValueConverter
{
    /// <inheritdoc />
    public object Convert(object? value, Type targetType, object? parameter, CultureInfo culture) =>
        value is true ? Visibility.Collapsed : Visibility.Visible;

    /// <inheritdoc />
    public object ConvertBack(object? value, Type targetType, object? parameter, CultureInfo culture) =>
        throw new NotSupportedException();
}
