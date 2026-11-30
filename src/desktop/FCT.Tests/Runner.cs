// =============================================================================
// FCT.Tests – minimális tesztfuttató (külső csomag nélkül).
//
// Miért saját futtató: a desktop megoldás nem használ NuGet csomagot (nincs
// hálózati letöltés – NuGet.config), így xUnit/MSTest sem érhető el.
// Működés:    a [Test] attribútumú statikus metódusokat sorban futtatja
//             (aszinkron is lehet), a kihagyást (SkipException) külön jelzi,
//             hogy ne tűnjön sikernek. Szűrés: első argumentum = névrészlet.
// Kilépés:    0 = nincs hibás teszt; 1 = van hibás teszt.
// =============================================================================

using System.Diagnostics;
using System.Reflection;

namespace FCT.Tests;

/// <summary>Tesztmetódus jelölése.</summary>
[AttributeUsage(AttributeTargets.Method)]
public sealed class TestAttribute : Attribute
{
}

/// <summary>Indokolt kihagyás (pl. hiányzó külső eszköz).</summary>
/// <param name="reason">Az ok.</param>
public sealed class SkipException(string reason) : Exception(reason);

/// <summary>Sikertelen állítás.</summary>
/// <param name="message">Az eltérés leírása.</param>
public sealed class AssertException(string message) : Exception(message);

/// <summary>Egyszerű állítások.</summary>
public static class Assert
{
    /// <summary>Igaz feltétel.</summary>
    /// <param name="condition">A feltétel.</param>
    /// <param name="message">Hibaüzenet.</param>
    public static void True(bool condition, string message = "a feltétel hamis")
    {
        if (!condition)
        {
            throw new AssertException(message);
        }
    }

    /// <summary>Egyenlőség.</summary>
    /// <typeparam name="T">Típus.</typeparam>
    /// <param name="expected">Elvárt.</param>
    /// <param name="actual">Kapott.</param>
    /// <param name="message">Kiegészítő leírás.</param>
    public static void Equal<T>(T expected, T actual, string message = "")
    {
        if (!EqualityComparer<T>.Default.Equals(expected, actual))
        {
            throw new AssertException($"elvárt: «{expected}», kapott: «{actual}» {message}");
        }
    }

    /// <summary>Adott típusú kivétel (aszinkron).</summary>
    /// <typeparam name="TException">A kivétel típusa.</typeparam>
    /// <param name="action">A művelet.</param>
    /// <returns>A kivétel.</returns>
    public static async Task<TException> ThrowsAsync<TException>(Func<Task> action) where TException : Exception
    {
        try
        {
            await action();
        }
        catch (TException ex)
        {
            return ex;
        }
        catch (Exception ex)
        {
            throw new AssertException($"{typeof(TException).Name} helyett {ex.GetType().Name}: {ex.Message}");
        }
        throw new AssertException($"{typeof(TException).Name} kivétel nem keletkezett");
    }
}

/// <summary>A futtató belépési pontja.</summary>
public static class Program
{
    /// <summary>Az összes teszt futtatása (STA szálon, a UI Automation és a WPF miatt).</summary>
    /// <param name="args">Opcionális névszűrő.</param>
    /// <returns>Kilépési kód.</returns>
    [STAThread]
    public static int Main(string[] args)
    {
        Console.OutputEncoding = System.Text.Encoding.UTF8;
        var filter = args.FirstOrDefault();
        var tests = typeof(Program).Assembly.GetTypes()
            .SelectMany(t => t.GetMethods(BindingFlags.Public | BindingFlags.Static))
            .Where(m => m.GetCustomAttribute<TestAttribute>() is not null)
            .Where(m => filter is null || $"{m.DeclaringType!.Name}.{m.Name}".Contains(filter, StringComparison.OrdinalIgnoreCase))
            .OrderBy(m => m.DeclaringType!.Name).ThenBy(m => m.Name)
            .ToList();
        int passed = 0, failed = 0, skipped = 0;
        foreach (var test in tests)
        {
            var name = $"{test.DeclaringType!.Name}.{test.Name}";
            var watch = Stopwatch.StartNew();
            try
            {
                var result = test.Invoke(null, null);
                if (result is Task task)
                {
                    task.GetAwaiter().GetResult();
                }
                passed++;
                Console.WriteLine($"PASS  {name} ({watch.ElapsedMilliseconds} ms)");
            }
            catch (Exception ex)
            {
                var inner = ex is TargetInvocationException { InnerException: { } i } ? i : ex;
                if (inner is SkipException skip)
                {
                    skipped++;
                    Console.WriteLine($"SKIP  {name}: {skip.Message}");
                }
                else
                {
                    failed++;
                    Console.WriteLine($"FAIL  {name}: {inner.GetType().Name}: {inner.Message}");
                    Console.WriteLine(inner.StackTrace);
                }
            }
        }
        Console.WriteLine($"Összesen: {tests.Count} · sikeres: {passed} · hibás: {failed} · kihagyva: {skipped}");
        return failed == 0 ? 0 : 1;
    }
}
