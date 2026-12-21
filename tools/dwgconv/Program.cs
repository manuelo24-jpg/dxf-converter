using System.Reflection;
using System.Text.Json;
using System.Text.Json.Serialization;
using ACadSharp;
using ACadSharp.Entities;
using ACadSharp.IO;
using ACadSharp.Objects;
using ACadSharp.Tables;

var options = new JsonSerializerOptions
{
    PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower,
    WriteIndented = false,
};

var acadSharpVersion = typeof(CadDocument).Assembly
    .GetCustomAttribute<AssemblyInformationalVersionAttribute>()?.InformationalVersion
    ?? typeof(CadDocument).Assembly.GetName().Version?.ToString()
    ?? "unknown";

try
{
    var parsed = ParseArgs(args);
    if (!File.Exists(parsed.InputPath))
    {
        return WriteResult(
            new ConversionOutput(false, null, parsed.TargetVersionCode, acadSharpVersion, [], $"Archivo de entrada no encontrado: {parsed.InputPath}"),
            options,
            1
        );
    }

    if (!Enum.TryParse<ACadVersion>(parsed.TargetVersionCode, ignoreCase: true, out var targetVersion))
    {
        return WriteResult(
            new ConversionOutput(false, null, parsed.TargetVersionCode, acadSharpVersion, [], $"Versión ACadSharp no reconocida: {parsed.TargetVersionCode}"),
            options,
            1
        );
    }

    var warnings = new List<string>();
    void OnNotification(object? sender, NotificationEventArgs e)
    {
        if (e.NotificationType == NotificationType.None)
        {
            return;
        }
        if (!string.IsNullOrWhiteSpace(e.Message))
        {
            warnings.Add($"[{e.NotificationType}] {e.Message}");
        }
    }

    var inputExt = Path.GetExtension(parsed.InputPath).ToLowerInvariant();
    CadDocument doc;

    if (inputExt == ".dwg")
    {
        using var reader = new DwgReader(parsed.InputPath);
        reader.OnNotification += OnNotification;
        doc = reader.Read();
    }
    else if (inputExt == ".dxf")
    {
        using var reader = new DxfReader(parsed.InputPath);
        reader.OnNotification += OnNotification;
        doc = reader.Read();
    }
    else
    {
        return WriteResult(
            new ConversionOutput(false, null, parsed.TargetVersionCode, acadSharpVersion, [], $"Extensión de entrada no soportada: {inputExt}"),
            options,
            1
        );
    }

    var sourceVersion = doc.Header.Version.ToString();
    doc.Header.Version = targetVersion;

    var outputDir = Path.GetDirectoryName(parsed.OutputPath);
    if (!string.IsNullOrEmpty(outputDir))
    {
        Directory.CreateDirectory(outputDir);
    }

    var targetFormat = parsed.TargetFormat.ToLowerInvariant();
    if (targetFormat == "dwg")
    {
        if (targetVersion >= ACadVersion.AC1018)
        {
            var acisError = CheckUnsupportedAcisForDwg(doc, targetVersion);
            if (acisError is not null)
            {
                return WriteResult(
                    new ConversionOutput(false, sourceVersion, targetVersion.ToString(), acadSharpVersion, DeduplicateWarnings(warnings), acisError),
                    options,
                    1
                );
            }
        }
        EnsureValidHeaderReferencesForDwg(doc, warnings);
        RemoveOrphanSeqendEntities(doc);
        using var writer = new DwgWriter(parsed.OutputPath, doc);
        writer.OnNotification += OnNotification;
        writer.Write();
    }
    else if (targetFormat == "dxf")
    {
        using var writer = new DxfWriter(parsed.OutputPath, doc, false);
        writer.OnNotification += OnNotification;
        writer.Write();
    }
    else
    {
        return WriteResult(
            new ConversionOutput(false, sourceVersion, targetVersion.ToString(), acadSharpVersion, DeduplicateWarnings(warnings), $"Formato de salida no soportado: {parsed.TargetFormat}"),
            options,
            1
        );
    }

    return WriteResult(
        new ConversionOutput(true, sourceVersion, targetVersion.ToString(), acadSharpVersion, DeduplicateWarnings(warnings), null),
        options,
        0
    );
}
catch (Exception ex)
{
    return WriteResult(
        new ConversionOutput(false, null, null, acadSharpVersion, [], ex.Message),
        options,
        1
    );
}

static string? CheckUnsupportedAcisForDwg(CadDocument doc, ACadVersion targetVersion)
{
    var acisNames = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
    {
        "REGION",
        "3DSOLID",
        "BODY",
        "SURFACE",
        "PLANESURFACE",
        "EXTRUDEDSURFACE",
        "LOFTEDSURFACE",
        "REVOLVEDSURFACE",
        "SWEPTSURFACE",
    };

    var counts = new SortedDictionary<string, int>(StringComparer.OrdinalIgnoreCase);
    foreach (var entity in doc.Entities)
    {
        var objName = entity.ObjectName?.ToUpperInvariant() ?? string.Empty;
        if (acisNames.Contains(objName))
        {
            counts[objName] = counts.TryGetValue(objName, out var c) ? c + 1 : 1;
        }
    }

    if (counts.Count == 0)
    {
        return null;
    }

    var summary = string.Join(", ", counts.Select(kv => $"{kv.Key} ({kv.Value})"));
    if (counts.ContainsKey("REGION") && counts.Count == 1)
    {
        return $"El plano contiene entidades ACIS ({summary}) que ACadSharp no puede escribir de forma válida en DWG >= 2004 ({targetVersion}). Usa --version 2000 (AC1015) o activa --explode-regions para descomponerlas a contornos 2D.";
    }

    return $"El plano contiene entidades ACIS 3D ({summary}) que ACadSharp no puede escribir de forma válida en DWG >= 2004 ({targetVersion}). Usa --version 2000 (AC1015).";
}

static void EnsureValidHeaderReferencesForDwg(CadDocument doc, List<string> warnings)
{
    if (!doc.TextStyles.Contains(TextStyle.DefaultName))
    {
        doc.TextStyles.Add(TextStyle.Default);
    }

    if (!doc.DimensionStyles.Contains(DimensionStyle.DefaultName))
    {
        doc.DimensionStyles.Add(DimensionStyle.Default);
    }

    if (!doc.MLineStyles.ContainsKey(MLineStyle.DefaultName))
    {
        doc.MLineStyles.Add(MLineStyle.Default);
    }

    var currentDimStyle = doc.Header.CurrentDimensionStyleName;
    if (!string.IsNullOrEmpty(currentDimStyle) && !doc.DimensionStyles.Contains(currentDimStyle))
    {
        var fallback = doc.DimensionStyles.FirstOrDefault();
        if (fallback is not null)
        {
            doc.Header.CurrentDimensionStyleName = fallback.Name;
            warnings.Add(
                $"[Warning] Estilo de cota de cabecera '{currentDimStyle}' no existe en DIMSTYLE; ajustado a '{fallback.Name}' para compatibilidad DWG."
            );
        }
    }

    var currentTextStyle = doc.Header.CurrentTextStyleName;
    if (!string.IsNullOrEmpty(currentTextStyle) && !doc.TextStyles.Contains(currentTextStyle))
    {
        var fallback = doc.TextStyles.FirstOrDefault();
        if (fallback is not null)
        {
            doc.Header.CurrentTextStyleName = fallback.Name;
            warnings.Add(
                $"[Warning] Estilo de texto de cabecera '{currentTextStyle}' no existe en STYLE; ajustado a '{fallback.Name}' para compatibilidad DWG."
            );
        }
    }

    var currentLineType = doc.Header.CurrentLineTypeName;
    if (!string.IsNullOrEmpty(currentLineType) && !doc.LineTypes.Contains(currentLineType))
    {
        var fallback = doc.LineTypes.FirstOrDefault();
        if (fallback is not null)
        {
            doc.Header.CurrentLineTypeName = fallback.Name;
            warnings.Add(
                $"[Warning] Tipo de línea de cabecera '{currentLineType}' no existe en LTYPE; ajustado a '{fallback.Name}' para compatibilidad DWG."
            );
        }
    }

    var currentLayer = doc.Header.CurrentLayerName;
    if (!string.IsNullOrEmpty(currentLayer) && !doc.Layers.Contains(currentLayer))
    {
        var fallback = doc.Layers.FirstOrDefault();
        if (fallback is not null)
        {
            doc.Header.CurrentLayerName = fallback.Name;
            warnings.Add(
                $"[Warning] Capa de cabecera '{currentLayer}' no existe en LAYER; ajustada a '{fallback.Name}' para compatibilidad DWG."
            );
        }
    }
}

static void RemoveOrphanSeqendEntities(CadDocument doc)
{
    foreach (var block in doc.BlockRecords)
    {
        var orphans = block.Entities.OfType<Seqend>().ToList();
        foreach (var seqend in orphans)
        {
            block.Entities.Remove(seqend);
        }
    }
}

static List<string> DeduplicateWarnings(List<string> rawWarnings)
{
    var counts = new Dictionary<string, int>(StringComparer.Ordinal);
    var order = new List<string>();

    foreach (var warning in rawWarnings)
    {
        if (counts.TryGetValue(warning, out var current))
        {
            counts[warning] = current + 1;
        }
        else
        {
            counts[warning] = 1;
            order.Add(warning);
        }
    }

    var result = new List<string>(order.Count);
    foreach (var warning in order)
    {
        var count = counts[warning];
        result.Add(count > 1 ? $"{warning} (x{count})" : warning);
    }
    return result;
}

static int WriteResult(ConversionOutput output, JsonSerializerOptions options, int exitCode)
{
    Console.Out.WriteLine(JsonSerializer.Serialize(output, options));
    return exitCode;
}

static CliArgs ParseArgs(string[] args)
{
    string? input = null;
    string? output = null;
    string? format = null;
    string? version = null;

    for (var i = 0; i < args.Length; i++)
    {
        if (i + 1 >= args.Length)
        {
            break;
        }

        switch (args[i])
        {
            case "--input":
                input = args[++i];
                break;
            case "--output":
                output = args[++i];
                break;
            case "--format":
                format = args[++i];
                break;
            case "--version":
                version = args[++i];
                break;
        }
    }

    if (string.IsNullOrWhiteSpace(input) || string.IsNullOrWhiteSpace(output) ||
        string.IsNullOrWhiteSpace(format) || string.IsNullOrWhiteSpace(version))
    {
        throw new ArgumentException("Uso: dwgconv --input <ruta> --output <ruta> --format <dxf|dwg> --version <AC1012..AC1032>");
    }

    return new CliArgs(input, output, format, version);
}

internal sealed record CliArgs(string InputPath, string OutputPath, string TargetFormat, string TargetVersionCode);

internal sealed record ConversionOutput(
    bool Ok,
    string? SourceVersion,
    string? TargetVersion,
    string AcadsharpVersion,
    List<string> Warnings,
    string? Error
);