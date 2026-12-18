# Documentación técnica de motores de conversión (`engines/` y `tools/dwgconv/`)

## 1. Arquitectura común de los motores

Todos los motores del proyecto desacoplan la lógica de conversión CAD del núcleo (`core/converter.py`) y de la interfaz de usuario (`ui/`).

### Contrato común (`engines/base.py`)
Cada motor debe cumplir el protocolo `ConversionEngine`:

```python
class ConversionEngine(Protocol):
    name: str
    version: str

    def convert(
        self,
        request: ConversionRequest,
        temp_output_path: Path,
    ) -> ConversionResult: ...
```

### Reglas de funcionamiento compartidas
- **Aislamiento en directorio temporal:** `Converter` crea un `TemporaryDirectory` antes de llamar al motor y le entrega `temp_output_path`. Ningún motor escribe directamente en la carpeta de destino ni toca el archivo original.
- **Trazabilidad y avisos:** Ningún motor simplifica ni descarta geometrías en silencio. Ante cualquier posible pérdida o conversión con limitaciones, devuelve `ConversionStatus.WARNING` con mensajes descriptivos en `result.warnings`.
- **Enrutamiento explícito (`core/registry.py` y `main.py`):** Solo están habilitadas las combinaciones `(formato_origen, formato_destino, versión_destino)` registradas expresamente en `build_registry()`.

### Mapa general de rutas

| Origen → Destino | Versiones | Motor / Flujo interno |
|---|---|---|
| `DXF → DXF` | `R12 (AC1009)` | `DxfEngine` (`ezdxf.addons.r12export`) |
| `DXF → DXF` | `2000–2018` (`AC1015`–`AC1032`) | `DxfEngine` (`ezdxf`) |
| `DXF → DXF` | `R13`, `R14` (`AC1012`, `AC1014`) | `DwgEngine` (`ACadSharp`) |
| `DXF → DWG` | `R14–2018` (`AC1014`–`AC1032`) | `DwgEngine` (`ACadSharp`) |
| `DWG → DWG` | `R14–2018` (`AC1014`–`AC1032`) | `DwgEngine` (`ACadSharp`) |
| `DWG → DXF` | `R13–2018` (`AC1012`–`AC1032`) | `DwgEngine` (`ACadSharp`) |
| `DWG → DXF` | `R12 (AC1009)` | `DwgEngine` → DXF 2018 temporal → `DxfEngine` (`r12export`) |
| `DXF → EMF` | — | `EmfEngine` (`ezdxf` SVG → `Inkscape CLI`) |
| `DWG → EMF` | — | `DwgEngine` → DXF 2018 temporal → `EmfEngine` (SVG → `Inkscape`) |

---

## 2. Motor DXF (`engines/dxf.py`)

Motor nativo en Python basado en **`ezdxf`** para lectura, inspección y escritura de archivos DXF.

### Responsabilidades y constantes
- `DXF_SUPPORTED_TARGET_VERSIONS`: versiones soportadas por `ezdxf` (`R12`, `2000`, `2004`, `2007`, `2010`, `2013`, `2018`).
- `R12_SIMPLIFIED_ENTITIES`: conjunto de entidades que AutoCAD R12 no soporta de forma nativa (`SPLINE`, `ELLIPSE`, `MTEXT`, `HATCH`, `LEADER`, `MLEADER`, `MULTILEADER`, `MLINE`, `MPOLYGON`, `ACAD_TABLE`, `MESH`).

### Funciones y métodos principales
- **`DxfInspection` y `inspect_dxf(path)`:**
  - Lee un archivo DXF con `ezdxf` y devuelve un resumen estructurado con su versión (`dxf_version`), total de entidades en `modelspace`, número de capas y conteo por tipo de entidad (`LINE`, `CIRCLE`, `ARC`, etc.).
- **`DxfEngine.convert(request, temp_output_path)`:**
  - Lee el archivo origen capturando errores de formato o codificación (`DXFError`, `OSError`, `UnicodeError`).
  - **Si el destino es `R12 (AC1009)`:** llama a `_check_r12_simplifications(doc)` y exporta mediante `r12export.saveas()`. El archivo generado mantiene siempre la extensión `.dxf` (nunca `.12`).
  - **Si el destino es moderno (`2000`–`2018`):** si el archivo origen es más reciente que el destino (`source_version > target_version.value`), añade un aviso de descenso de versión; actualiza `doc.dxfversion` y guarda con `doc.saveas()`.
  - Ejecuta `_verify_output()` antes de devolver el resultado.
- **`_check_r12_simplifications(doc)`:**
  - Recorre el `modelspace` buscando entidades incluidas en `R12_SIMPLIFIED_ENTITIES`. Si encuentra alguna, devuelve un aviso detallando cuántas entidades de cada tipo serán simplificadas o explotadas, forzando el estado `ConversionStatus.WARNING`.
- **`_verify_output(output_path, expected_version)`:**
  - Reabre el archivo recién escrito con `readfile()` para comprobar que es íntegro y que su cabecera coincide exactamente con `expected_version.value`.

### Tests (`tests/test_dxf_engine.py`)
- `test_dxf_to_modern_preserves_entities_and_version`: verifica conversión `R2000 → 2018` conservando líneas, círculos y arcos.
- `test_dxf_to_r12_converts_and_warns_on_spline`: verifica exportación a `AC1009` y emisión de `WARNING` ante una `SPLINE`.
- `test_corrupt_dxf_returns_error`: verifica fallo controlado (`ERROR`) ante archivos inválidos.

---

## 3. Motor DWG (`engines/dwg.py`) + Adaptador C# (`tools/dwgconv/`)

Motor híbrido que utiliza **`ACadSharp`** (.NET 10 LTS) en un proceso independiente para leer y escribir formatos binarios DWG y versiones antiguas de DXF (`R13`, `R14`).

### 3.1. Adaptador C# (`tools/dwgconv/Program.cs` y `dwgconv.csproj`)
Proyecto de consola mínimo en `.NET 10` con referencia NuGet fijada a `ACadSharp`. No contiene lógica de negocio ni reglas de carpetas.

- **Entrada por CLI:**
  ```text
  dotnet dwgconv.dll --input <ruta> --output <ruta> --format <dxf|dwg> --version <AC1012..AC1032>
  ```
- **Flujo interno de `Program.cs`:**
  1. Obtiene por reflexión la versión exacta del ensamblado `ACadSharp` instalado.
  2. Valida la existencia del archivo de entrada y que el código de versión pertenezca al enum `ACadVersion`.
  3. Abre el plano mediante `DwgReader` (para `.dwg`) o `DxfReader` (para `.dxf`).
  4. Registra la versión original (`source_version`) y asigna `doc.Header.Version = targetVersion`.
  5. Escribe el resultado mediante `DwgWriter` o `DxfWriter` (en modo ASCII, `binary: false`).
  6. Captura cualquier excepción en un `try/catch` global para garantizar una salida JSON limpia incluso ante fallos graves.
- **`OnNotification(sender, e)`:**
  - Suscrito a los eventos de lectura y escritura de `ACadSharp`. Recoge todas las notificaciones internas en `warnings` sin contaminar `stdout`.
- **`WriteResult(output, options, exitCode)`:**
  - Serializa `ConversionOutput` (`ok`, `source_version`, `target_version`, `acadsharp_version`, `warnings`, `error`) en JSON (`snake_case`) en una única línea por `stdout` y devuelve código `0` (éxito) o `1` (error).
- **Rendimiento:** se compila una vez con `dotnet build tools/dwgconv` y Python ejecuta directamente `dwgconv.dll` con `dotnet`, evitando el coste de recompilación de `dotnet run`.

### 3.2. Adaptador Python (`engines/dwg.py`)
Envuelve la llamada al proceso .NET cumpliendo `ConversionEngine` (sin usar `pythonnet` para aislar fallos de memoria o archivos corruptos).

- **Constantes de compatibilidad:**
  - `DWG_TARGET_VERSIONS`: `R14` a `2018` (salidas `.dwg`).
  - `DWG_TO_DXF_DIRECT_VERSIONS`: `R13` a `2018` (salidas `.dxf` directas desde DWG).
  - `DXF_TO_DXF_ACADSHARP_VERSIONS`: `R13` y `R14` (salidas `.dxf` desde DXF).
- **`DwgEngine.convert(request, temp_output_path)`:**
  - Si se solicita **`DWG → DXF R12`**, delega en `_convert_dwg_to_r12()`.
  - Para el resto de rutas, ejecuta `_run_direct()`.
- **`_convert_dwg_to_r12(request, temp_output_path)`:**
  - Ejecuta una conversión encadenada en dos pasos:
    1. `DWG → DXF 2018` temporal (`*_intermediate.dxf`) mediante `dwgconv`.
    2. `DXF 2018 temporal → DXF R12` mediante `DxfEngine` (`r12export`).
  - Elimina el archivo intermedio en un bloque `finally` y combina los avisos de ambos motores.
- **`_run_direct(...)`:**
  - Localiza `dwgconv.dll` (`_resolve_dll_path`, buscando en `bin/Release/net10.0/` y `bin/Debug/net10.0/`) y el ejecutable `dotnet`.
  - Lanza `subprocess.run(..., timeout=request.timeout_seconds)`.
  - Parsea la última línea no vacía de `stdout` con `_parse_response()` y comprueba que `ok == True`, `returncode == 0` y que el archivo generado no esté vacío.

### Tests (`tests/test_dwg_engine.py`)
- `test_dxf_to_dwg_and_back_preserves_entities`: ciclo completo `DXF → DWG 2018 → DXF 2018` comprobando integridad de geometría.
- `test_dwg_to_dxf_r12_two_step_route`: verifica la ruta de dos pasos `DWG → DXF R12` (`AC1009`).
- `test_dxf_to_dxf_r14_via_acadsharp`: verifica conversión `DXF → DXF R14` (`AC1014`).
- `test_corrupt_dwg_returns_error`: verifica control de errores con DWG dañado.

---

## 4. Motor EMF (`engines/emf.py`)

Motor gráfico vectorial que convierte planos `DXF` y `DWG` a **Enhanced Metafile (`.emf`)** para su importación en el programa de ventanas de la empresa.

### Configuración gráfica (`EmfOptions`)
Permite ajustar el aspecto del EMF generado sin modificar el código del motor:
- `margin_mm` (`2.0`): margen exterior en milímetros alrededor de la geometría.
- `scale` (`1.0`): escala de exportación (1:1 por defecto).
- `fit_page` (`False`): con `False`, el lienzo se ajusta al tamaño real del dibujo; con `True`, escala el dibujo a una página fija.
- `background_policy` (`BackgroundPolicy.WHITE`): fondo blanco (cambiable a `BackgroundPolicy.OFF` para transparencia).
- `color_policy` (`ColorPolicy.BLACK`): exporta todas las líneas en negro (cambiable a `ColorPolicy.COLOR` para mantener colores de capa).

### Funciones y métodos principales
- **`EmfEngine.convert(request, temp_output_path)`:**
  - Si la entrada es **`DWG`**, llama a `_convert_dwg_to_emf()`.
  - Si la entrada es **`DXF`**, llama a `_convert_dxf_to_emf()`.
- **`_convert_dwg_to_emf(request, temp_output_path)`:**
  - Convierte primero el `DWG` a un `DXF 2018` temporal (`*_intermediate.dxf`) usando `DwgEngine`, lo pasa a `_convert_dxf_to_emf()`, elimina el DXF temporal en `finally` y unifica los avisos.
- **`_convert_dxf_to_emf(request, dxf_path, temp_output_path)`:**
  1. Localiza el ejecutable de Inkscape con `_resolve_inkscape_path()`.
  2. Renderiza el DXF a un archivo `.svg` temporal (`*_render.svg`) con `_render_dxf_to_svg()`.
  3. Convierte el SVG a EMF invocando Inkscape CLI con `_export_svg_to_emf()` y elimina el `.svg` temporal en `finally`.
  4. Verifica la validez binaria del EMF con `_verify_emf()`.
- **`_render_dxf_to_svg(dxf_path, svg_path)`:**
  - Abre el DXF con `ezdxf`. Si `modelspace` está vacío, añade un aviso a `warnings`.
  - Renderiza el layout usando `RenderContext`, `SVGBackend` y `Frontend` con las políticas de `EmfOptions`, generando el SVG mediante `Page(0, 0, Units.mm, Margins.all(...))` y `Settings(scale=..., fit_page=...)`.
- **`_export_svg_to_emf(inkscape_bin, svg_path, emf_path, timeout_seconds)`:**
  - Ejecuta por `subprocess.run`:
    ```text
    inkscape.com <svg> --export-type=emf --export-filename=<emf>
    ```
- **`_resolve_inkscape_path()`:**
  - Busca primero una ruta explícita si se configuró, después `inkscape.com` en el `PATH`, luego las rutas estándar de Windows (`C:\Program Files\Inkscape\bin\inkscape.com`) y por último `inkscape`.
  - **Nota técnica Windows:** se prioriza `inkscape.com` frente a `inkscape.exe` porque `.com` es el envoltorio de consola de Inkscape y permite capturar correctamente `stdout`, `stderr` y códigos de salida.
- **`_verify_emf(emf_path)`:**
  - Comprueba que el archivo exista, tenga al menos 88 bytes y contenga los bytes mágicos de cabecera Windows Enhanced Metafile (`\x01\x00\x00\x00` para `EMR_HEADER` en offset 0 y `b" EMF"` en offset 40..44).

### Tests (`tests/test_emf_engine.py`)
- `test_dxf_to_emf_generates_valid_emf`: verifica `DXF → EMF` y cabecera binaria válida.
- `test_dwg_to_emf_generates_valid_emf`: verifica ruta completa `DWG → DXF temporal → SVG → EMF`.
- `test_empty_dxf_to_emf_warns`: verifica emisión de `WARNING` cuando el plano no tiene entidades.
- `test_corrupt_dxf_to_emf_returns_error`: verifica fallo controlado (`ERROR`) ante archivos corruptos.