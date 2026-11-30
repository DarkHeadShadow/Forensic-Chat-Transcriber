// =============================================================================
// FCT.Core – a Python worker megkeresése és indítási beállításai.
//
// Sorrend:    1. FCT_PYTHON környezeti változó (értelmező) + FCT_ENGINE_ROOT
//                (a repository / telepítési gyökér).
//             2. Fejlesztői elrendezés: az alkalmazás mappájától felfelé az
//                első olyan mappa, amelyben .venv\Scripts\python.exe és
//                src\engine\fct_engine is van.
// Korlát:     A telepítőcsomag (M8) saját, rögzített elrendezést kap; addig a
//             fejlesztői elrendezés a támogatott.
// =============================================================================

namespace FCT.Core.Ipc;

/// <summary>A worker (Python értelmező és motor) helyének meghatározása.</summary>
public static class WorkerLocator
{
    /// <summary>A Python értelmező útvonalát felülíró környezeti változó.</summary>
    public const string PythonEnv = "FCT_PYTHON";

    /// <summary>A motor gyökérmappáját felülíró környezeti változó.</summary>
    public const string RootEnv = "FCT_ENGINE_ROOT";

    /// <summary>Megkeresi a motor gyökerét és az értelmezőt.</summary>
    /// <param name="startDirectory">A keresés kiinduló mappája (alapértelmezés: az alkalmazás mappája).</param>
    /// <returns>(gyökér, értelmező) vagy null, ha nem található.</returns>
    public static (string Root, string Python)? Locate(string? startDirectory = null)
    {
        var python = Environment.GetEnvironmentVariable(PythonEnv);
        var root = Environment.GetEnvironmentVariable(RootEnv);
        if (!string.IsNullOrWhiteSpace(python) && File.Exists(python))
        {
            return (root is { Length: > 0 } && Directory.Exists(root) ? root : Path.GetDirectoryName(python)!, python);
        }
        var dir = new DirectoryInfo(startDirectory ?? AppContext.BaseDirectory);
        while (dir is not null)
        {
            var candidate = Path.Combine(dir.FullName, ".venv", "Scripts", "python.exe");
            if (File.Exists(candidate) && Directory.Exists(Path.Combine(dir.FullName, "src", "engine", "fct_engine")))
            {
                return (dir.FullName, candidate);
            }
            dir = dir.Parent;
        }
        return null;
    }

    /// <summary>A worker indítási beállításai.</summary>
    /// <param name="examiner">Vizsgálóazonosító (az audit szereplője).</param>
    /// <param name="caseDirectory">Induláskor megnyitandó ügy (opcionális).</param>
    /// <param name="startDirectory">A keresés kiinduló mappája.</param>
    /// <returns>A beállítások.</returns>
    /// <exception cref="WorkerCrashedException">Ha a worker nem található.</exception>
    public static WorkerOptions CreateOptions(string examiner, string? caseDirectory = null, string? startDirectory = null)
    {
        var located = Locate(startDirectory) ?? throw new WorkerCrashedException(
            "A feldolgozómotor (Python worker) nem található. Állítsa be az FCT_PYTHON és az FCT_ENGINE_ROOT változót.",
            null);
        var args = new List<string> { "-m", "fct_engine", "worker", "--examiner", examiner, "--heartbeat", "2" };
        if (!string.IsNullOrWhiteSpace(caseDirectory))
        {
            args.Add("--case-dir");
            args.Add(caseDirectory);
        }
        var env = new Dictionary<string, string>();
        // A helyi nyelvi adatok (ha a környezet nem adja meg): repository models\tessdata.
        var tessdata = Path.Combine(located.Root, "models", "tessdata");
        if (Environment.GetEnvironmentVariable("FCT_TESSDATA") is null && Directory.Exists(tessdata))
        {
            env["FCT_TESSDATA"] = tessdata;
        }
        return new WorkerOptions(located.Python, args, located.Root, env, TimeSpan.FromSeconds(20));
    }
}
