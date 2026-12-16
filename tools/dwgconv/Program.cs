using System.Reflection;
using System.Text.Json;
using System.Text.Json.Serialization;
using ACadSharp;
using ACadSharp.IO;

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
        EnsureValidHeaderReferencesForDwg(doc, warnings);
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
            new ConversionOutput(false, sourceVersion, targetVersion.ToString(), acadSharpVersion, warnings, $"Formato de salida no soportado: {parsed.TargetFormat}"),
            options,
            1
        );
    }

    return WriteResult(
        new ConversionOutput(true, sourceVersion, targetVersion.ToString(), acadSharpVersion, warnings, null),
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

static void EnsureValidHeaderReferencesForDwg(CadDocument doc, List<string> warnings)
{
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