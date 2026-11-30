// =============================================================================
// FCT.Core – a nézetmodellek által igényelt felületi szolgáltatások.
//
// Cél:        A párbeszédablakok, a lokalizált szövegek és a téma/nyelv
//             váltása mögé interfész, hogy a nézetmodellek WPF nélkül is
//             tesztelhetők legyenek (a tesztek saját megvalósítást adnak).
// =============================================================================

namespace FCT.Core.ViewModels;

/// <summary>Felületi szolgáltatások (párbeszédek, lokalizáció, téma).</summary>
public interface IUiServices
{
    /// <summary>Lokalizált szöveg kulcs alapján, opcionális formázási paraméterekkel.</summary>
    /// <param name="key">A szövegkulcs (pl. <c>Str.Status.verified</c>).</param>
    /// <param name="args">Formázási paraméterek.</param>
    /// <returns>A szöveg az aktuális nyelven (hiányzó kulcsnál maga a kulcs).</returns>
    string T(string key, params object[] args);

    /// <summary>Mappa kiválasztása.</summary>
    /// <param name="title">Cím.</param>
    /// <returns>A mappa, vagy null (megszakítva).</returns>
    string? PickFolder(string title);

    /// <summary>Megnyitandó fájl kiválasztása.</summary>
    /// <param name="title">Cím.</param>
    /// <param name="filter">Szűrő (WPF formátum).</param>
    /// <returns>A fájl, vagy null.</returns>
    string? PickFile(string title, string filter);

    /// <summary>Mentési hely kiválasztása (létező fájlt az export amúgy sem ír felül).</summary>
    /// <param name="title">Cím.</param>
    /// <param name="filter">Szűrő.</param>
    /// <param name="defaultName">Alapértelmezett név.</param>
    /// <param name="initialDirectory">Kezdő mappa.</param>
    /// <returns>Az útvonal, vagy null.</returns>
    string? SaveFile(string title, string filter, string defaultName, string? initialDirectory);

    /// <summary>Megerősítés kérése.</summary>
    /// <param name="title">Cím.</param>
    /// <param name="message">Kérdés.</param>
    /// <returns>Igaz, ha a felhasználó megerősítette.</returns>
    bool Confirm(string title, string message);

    /// <summary>Hibaüzenet megjelenítése.</summary>
    /// <param name="title">Cím.</param>
    /// <param name="message">Üzenet.</param>
    void ShowError(string title, string message);

    /// <summary>Kötegelt művelet előnézete; csak kifejezett jóváhagyással fut le.</summary>
    /// <param name="title">Cím.</param>
    /// <param name="lines">Az érintett rekordok leírása.</param>
    /// <returns>Igaz, ha a felhasználó jóváhagyta.</returns>
    bool ConfirmBatch(string title, IReadOnlyList<string> lines);

    /// <summary>A felület nyelvének váltása (hu / en).</summary>
    /// <param name="language">Nyelvkód.</param>
    void SetLanguage(string language);

    /// <summary>A téma váltása (dark / light).</summary>
    /// <param name="theme">Témanév.</param>
    void SetTheme(string theme);
}
