// =============================================================================
// FCT.Core – IPC protokoll: üzenetboríték és hibatípusok.
//
// Cél:        A C# GUI és a Python worker közti JSON Lines üzenetek
//             (contracts/ipc.schema.json, docs/adr/0001-ipc.md) előállítása
//             és szigorú értelmezése.
// Szabályok:  - Soronként pontosan egy JSON objektum, UTF-8 (BOM nélkül).
//             - schema_version pontos egyezés; eltérés esetén a kliens leállítja
//               a workert (nincs „legjobb igyekezet” értelmezés).
//             - A boríték kulcsai: schema_version, request_id, job_id, type,
//               payload – más kulcs nem fogadható el.
// =============================================================================

using System.Text.Json;
using System.Text.Json.Nodes;

namespace FCT.Core.Ipc;

/// <summary>Az IPC protokoll állandói és az üzenetek (de)szerializálása.</summary>
public static class IpcProtocol
{
    /// <summary>A támogatott protokollverzió (contracts/ipc.schema.json).</summary>
    public const int SchemaVersion = 1;

    /// <summary>A boríték kötelező és egyben egyetlen megengedett kulcsai.</summary>
    private static readonly HashSet<string> EnvelopeKeys =
        ["schema_version", "request_id", "job_id", "type", "payload"];

    /// <summary>Az elfogadott üzenettípusok.</summary>
    public static readonly IReadOnlySet<string> MessageTypes = new HashSet<string>
    {
        "start", "cancel", "progress", "result", "error", "heartbeat",
        "review_update", "review_approve", "review_add", "review_merge", "review_split",
        "review_reorder", "review_exclude", "review_revert", "review_history",
    };

    /// <summary>Kimenő üzenet egy sorban (sorvég nélkül).</summary>
    /// <param name="requestId">A kérés azonosítója.</param>
    /// <param name="type">Az üzenettípus.</param>
    /// <param name="payload">A tartalom.</param>
    /// <param name="jobId">A háttérfeladat azonosítója, ha van.</param>
    /// <param name="schemaVersion">A protokollverzió (tesztben felülírható a verzióhiba szimulálásához).</param>
    /// <returns>A JSON szöveg.</returns>
    public static string Serialize(string requestId, string type, JsonObject payload,
        string? jobId = null, int schemaVersion = SchemaVersion)
    {
        var envelope = new JsonObject
        {
            ["schema_version"] = schemaVersion,
            ["request_id"] = requestId,
            ["job_id"] = jobId,
            ["type"] = type,
            ["payload"] = payload,
        };
        return envelope.ToJsonString(new JsonSerializerOptions
        {
            // Az ékezetes betűk ne \u escape-ként menjenek át (olvashatóság).
            Encoder = System.Text.Encodings.Web.JavaScriptEncoder.UnsafeRelaxedJsonEscaping,
        });
    }

    /// <summary>Beérkező sor értelmezése és ellenőrzése.</summary>
    /// <param name="line">A worker által küldött sor.</param>
    /// <returns>Az ellenőrzött üzenet.</returns>
    /// <exception cref="IpcProtocolException">Hibás JSON, boríték vagy eltérő verzió.</exception>
    public static IpcMessage Parse(string line)
    {
        JsonElement root;
        try
        {
            using var document = JsonDocument.Parse(line);
            root = document.RootElement.Clone();
        }
        catch (JsonException ex)
        {
            throw new IpcProtocolException("ipc_invalid_message", $"Hibás JSON a workertől: {ex.Message}", fatal: false);
        }
        if (root.ValueKind != JsonValueKind.Object)
        {
            throw new IpcProtocolException("ipc_invalid_message", "Az üzenet nem JSON objektum.", fatal: false);
        }
        if (!root.TryGetProperty("schema_version", out var version) ||
            version.ValueKind != JsonValueKind.Number || !version.TryGetInt32(out var v) || v != SchemaVersion)
        {
            throw new IpcProtocolException("ipc_schema_mismatch",
                "A worker eltérő protokollverziót használ; a kapcsolat lezárva.", fatal: true);
        }
        var keys = root.EnumerateObject().Select(p => p.Name).ToHashSet();
        if (!keys.SetEquals(EnvelopeKeys))
        {
            throw new IpcProtocolException("ipc_invalid_message", "A boríték kulcsai nem megfelelők.", fatal: false);
        }
        var type = root.GetProperty("type").GetString() ?? "";
        if (!MessageTypes.Contains(type))
        {
            throw new IpcProtocolException("ipc_invalid_message", $"Ismeretlen üzenettípus: {type}", fatal: false);
        }
        var payload = root.GetProperty("payload");
        if (payload.ValueKind != JsonValueKind.Object)
        {
            throw new IpcProtocolException("ipc_invalid_message", "A payload nem objektum.", fatal: false);
        }
        var jobElement = root.GetProperty("job_id");
        return new IpcMessage(
            root.GetProperty("request_id").GetString() ?? "",
            jobElement.ValueKind == JsonValueKind.String ? jobElement.GetString() : null,
            type,
            payload);
    }
}

/// <summary>Egy értelmezett, ellenőrzött IPC üzenet.</summary>
/// <param name="RequestId">A kérés azonosítója (spontán üzenetnél üres).</param>
/// <param name="JobId">A háttérfeladat azonosítója, ha van.</param>
/// <param name="Type">Az üzenettípus.</param>
/// <param name="Payload">A tartalom.</param>
public sealed record IpcMessage(string RequestId, string? JobId, string Type, JsonElement Payload);

/// <summary>Protokollhiba (hibás üzenet vagy verzióütközés).</summary>
public sealed class IpcProtocolException : Exception
{
    /// <summary>Létrehozza a hibát.</summary>
    /// <param name="code">Gépi hibakód.</param>
    /// <param name="message">Magyar leírás.</param>
    /// <param name="fatal">Igaz, ha a kapcsolatot le kell zárni.</param>
    public IpcProtocolException(string code, string message, bool fatal) : base(message)
    {
        Code = code;
        Fatal = fatal;
    }

    /// <summary>Gépi hibakód (pl. <c>ipc_schema_mismatch</c>).</summary>
    public string Code { get; }

    /// <summary>Igaz, ha a munkamenet nem folytatható.</summary>
    public bool Fatal { get; }
}

/// <summary>A worker által visszaadott, strukturált (üzleti) hiba.</summary>
public sealed class IpcErrorException : Exception
{
    /// <summary>Létrehozza a hibát a worker <c>error</c> üzenetéből.</summary>
    /// <param name="code">Gépi hibakód (pl. <c>stale_revision</c>).</param>
    /// <param name="message">Magyar leírás.</param>
    /// <param name="details">Kiegészítő adatok.</param>
    /// <param name="exitCode">A CLI-vel egyező kilépési kód.</param>
    public IpcErrorException(string code, string message, JsonElement details, int exitCode) : base(message)
    {
        Code = code;
        Details = details;
        ExitCode = exitCode;
    }

    /// <summary>Gépi hibakód.</summary>
    public string Code { get; }

    /// <summary>Kiegészítő adatok (JSON objektum).</summary>
    public JsonElement Details { get; }

    /// <summary>A CLI szerződés szerinti kilépési kód.</summary>
    public int ExitCode { get; }
}

/// <summary>A worker folyamat váratlanul kilépett vagy nem válaszol.</summary>
public sealed class WorkerCrashedException : Exception
{
    /// <summary>Létrehozza a hibát.</summary>
    /// <param name="message">Magyar leírás.</param>
    /// <param name="exitCode">A folyamat kilépési kódja, ha ismert.</param>
    public WorkerCrashedException(string message, int? exitCode) : base(message) => ExitCode = exitCode;

    /// <summary>A worker kilépési kódja (null, ha nem lépett ki, csak nem válaszolt).</summary>
    public int? ExitCode { get; }
}
