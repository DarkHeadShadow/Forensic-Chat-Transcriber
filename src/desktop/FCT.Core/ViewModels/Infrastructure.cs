// =============================================================================
// FCT.Core – MVVM alapelemek (külső csomag nélkül).
//
// Cél:        Értesítő alaposztály, szinkron és aszinkron parancs. Az
//             aszinkron parancs futás közben nem indítható újra (kettős
//             kattintás ne küldjön kétszer review műveletet), és a kivételt
//             a megadott hibakezelőnek adja (a felület nem omlik össze).
// Korlát:     A CanExecuteChanged eseményt a nézetmodell kézzel váltja ki
//             (RaiseCanExecuteChanged), mert WPF CommandManager itt nincs.
// =============================================================================

using System.ComponentModel;
using System.Runtime.CompilerServices;
using System.Windows.Input;

namespace FCT.Core.ViewModels;

/// <summary>INotifyPropertyChanged alaposztály.</summary>
public abstract class ObservableObject : INotifyPropertyChanged
{
    /// <inheritdoc />
    public event PropertyChangedEventHandler? PropertyChanged;

    /// <summary>Értéket állít, és változás esetén értesít.</summary>
    /// <typeparam name="T">A tulajdonság típusa.</typeparam>
    /// <param name="field">A háttérmező.</param>
    /// <param name="value">Az új érték.</param>
    /// <param name="name">A tulajdonság neve (automatikus).</param>
    /// <returns>Igaz, ha az érték változott.</returns>
    protected bool Set<T>(ref T field, T value, [CallerMemberName] string? name = null)
    {
        if (EqualityComparer<T>.Default.Equals(field, value))
        {
            return false;
        }
        field = value;
        OnPropertyChanged(name);
        return true;
    }

    /// <summary>Értesítés egy (számított) tulajdonság változásáról.</summary>
    /// <param name="name">A tulajdonság neve; null = minden tulajdonság.</param>
    protected void OnPropertyChanged([CallerMemberName] string? name = null) =>
        PropertyChanged?.Invoke(this, new PropertyChangedEventArgs(name));
}

/// <summary>Szinkron parancs.</summary>
/// <param name="execute">A végrehajtás.</param>
/// <param name="canExecute">Végrehajtható-e (opcionális).</param>
public sealed class RelayCommand(Action<object?> execute, Func<object?, bool>? canExecute = null) : ICommand
{
    /// <inheritdoc />
    public event EventHandler? CanExecuteChanged;

    /// <inheritdoc />
    public bool CanExecute(object? parameter) => canExecute?.Invoke(parameter) ?? true;

    /// <inheritdoc />
    public void Execute(object? parameter) => execute(parameter);

    /// <summary>A végrehajthatóság újraértékelése.</summary>
    public void RaiseCanExecuteChanged() => CanExecuteChanged?.Invoke(this, EventArgs.Empty);
}

/// <summary>Aszinkron parancs, futás közbeni újraindítás nélkül.</summary>
public sealed class AsyncCommand : ICommand
{
    private readonly Func<object?, Task> _execute;
    private readonly Func<object?, bool>? _canExecute;
    private readonly Action<Exception> _onError;
    private bool _running;

    /// <summary>Létrehozza a parancsot.</summary>
    /// <param name="execute">A végrehajtás.</param>
    /// <param name="onError">Hibakezelő (a kivétel nem jut a felületi szálra kezeletlenül).</param>
    /// <param name="canExecute">Végrehajtható-e.</param>
    public AsyncCommand(Func<object?, Task> execute, Action<Exception> onError, Func<object?, bool>? canExecute = null)
    {
        _execute = execute;
        _onError = onError;
        _canExecute = canExecute;
    }

    /// <inheritdoc />
    public event EventHandler? CanExecuteChanged;

    /// <inheritdoc />
    public bool CanExecute(object? parameter) => !_running && (_canExecute?.Invoke(parameter) ?? true);

    /// <inheritdoc />
    public async void Execute(object? parameter)
    {
        // async void csak itt, a parancs határán: a kivételt elkapjuk és jelentjük.
        await ExecuteAsync(parameter);
    }

    /// <summary>Végrehajtás bevárható formában (tesztekhez).</summary>
    /// <param name="parameter">A paraméter.</param>
    /// <returns>A futás.</returns>
    public async Task ExecuteAsync(object? parameter)
    {
        if (!CanExecute(parameter))
        {
            return;
        }
        _running = true;
        RaiseCanExecuteChanged();
        try
        {
            await _execute(parameter);
        }
        catch (Exception ex)
        {
            _onError(ex);
        }
        finally
        {
            _running = false;
            RaiseCanExecuteChanged();
        }
    }

    /// <summary>A végrehajthatóság újraértékelése.</summary>
    public void RaiseCanExecuteChanged() => CanExecuteChanged?.Invoke(this, EventArgs.Empty);
}
