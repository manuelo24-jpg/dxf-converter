# Instalaciones

### **Paso 1: Instalar las herramientas base en Windows**

Puedes instalar todo directamente con winget (no hace falta instalar Python aparte porque uv se encargará de descargarlo y gestionarlo):

PowerShell

```
# 1. Gestor de Python y entornos (uv)
winget install --id astral-sh.uv -e

# 2. SDK de .NET 10 LTS (para el adaptador C# con ACadSharp)
winget install --id Microsoft.DotNet.SDK.10 -e

# 3. Inkscape (para la ruta SVG -> EMF)
winget install --id Inkscape.Inkscape -e
```

**Importante:** Al terminar las instalaciones, **cierra y vuelve a abrir PowerShell** para que se actualice la variable PATH.

### **Paso 2: Comprobar que todo responde en consola**

Ejecuta estos comandos para verificar las instalaciones:

PowerShell

```
uv --version
dotnet --version
inkscape --version
```

*   
  Si inkscape \--version da error de comando no encontrado, es habitual en Windows: el ejecutable suele estar en C:\\Program Files\\Inkscape\\bin\\inkscape.exe. Puedes añadir C:\\Program Files\\Inkscape\\bin a tu PATH de usuario (o lo configuraremos luego en el proyecto).

### **Paso 3: Inicializar el proyecto Python en el repositorio**

Sitúate dentro de la carpeta de tu repositorio clonado (dxf-converter) y ejecuta:

PowerShell

```
# Descargar/fijar Python 3.13 (x64) e inicializar pyproject.toml sin pisar tu README.md
uv init --python 3.13

# Instalar la dependencia principal de CAD para Python
uv add ezdxf

# Instalar herramientas de desarrollo y calidad
uv add --dev pytest ruff pyright
```

*(Dejamos PySide6 para más adelante para mantener el entorno ligero mientras validamos los motores de conversión)*.

# Archivos conversores

### **1\. `tools/dwgconv/Program.cs` (El adaptador mínimo en C\#)**

Este programa existe únicamente como un **puente aislado** entre Python y `ACadSharp`. No tiene lógica de negocio: recibe 4 parámetros, convierte el archivo y devuelve un JSON por consola (`stdout`).

* **Flujo principal (código superior del archivo):**  
  1. Obtiene la versión instalada de `ACadSharp` por reflexión para informar a Python qué versión exacta del motor se usó.  
  2. Comprueba que el archivo de entrada existe y que el código de versión (`AC1012`..`AC1032`) es válido en el enum `ACadVersion` de ACadSharp.  
  3. Según la extensión de entrada (`.dwg` o `.dxf`), abre el dibujo con `DwgReader` o `DxfReader`.  
  4. Guarda la versión original (`sourceVersion`) y cambia `doc.Header.Version` a la versión destino.  
  5. Según el formato de salida (`dwg` o `dxf`), escribe el archivo con `DwgWriter` o `DxfWriter` (el `false` en `DxfWriter` indica DXF en texto ASCII, no binario).  
  6. Si ocurre cualquier excepción en cualquier punto, el `catch` global garantiza que **siempre** devuelva un JSON válido con `ok: false` y código de salida `1`, en vez de volcar una traza de error que Python no sabría parsear.  
* **`OnNotification(...)`:** se suscribe a los eventos internos de lectura/escritura de `ACadSharp`. Captura todos los avisos (entidades raras, propiedades no soportadas, etc.) y los mete en la lista `warnings` para enviarlos limpios en el JSON.  
* **`ParseArgs(string[] args)`:** recorre los argumentos de línea de comandos (`--input`, `--output`, `--format`, `--version`), comprueba que no falte ninguno y los empaqueta en un objeto `CliArgs`.  
* **`WriteResult(...)`:** serializa el objeto `ConversionOutput` a JSON en una sola línea (en `snake_case`, para que encaje con Python), lo imprime por `stdout` y devuelve el código de salida (`0` si fue bien, `1` si hubo error).  
* **`CliArgs` y `ConversionOutput` (`record`):** son estructuras de datos inmutables (equivalentes a un `@dataclass` en Python) para transportar los argumentos de entrada y la respuesta JSON.

### **2\. `engines/dwg.py` (El motor DWG en Python)**

Es el adaptador del lado de Python que cumple el contrato `ConversionEngine` (`engines/base.py`) para que el núcleo (`core/converter.py`) pueda usarlo igual que `DxfEngine`.

* **Constantes de versiones (`DWG_TARGET_VERSIONS`, `DWG_TO_DXF_DIRECT_VERSIONS`, `DXF_TO_DXF_ACADSHARP_VERSIONS`):** definen de forma explícita qué versiones de AutoCAD se permiten en cada dirección, evitando intentar conversiones que `ACadSharp` no soporta (como escribir DWG R12 o R13).  
* **`__init__(dll_path, dxf_engine)`:** permite pasarle una ruta manual a `dwgconv.dll` (útil en tests o despliegues) y recibe una instancia de `DxfEngine` para poder encadenar la conversión a R12.  
* **`convert(request, temp_output_path)`:** es el método público que llama `Converter`. Valida que haya `target_version` y formato soportado, y decide el camino:  
  1. Si se pide **`DWG → DXF R12`**, llama a `_convert_dwg_to_r12`.  
  2. Para el resto (`DXF ↔ DWG`, `DWG → DWG`, `DXF → DXF R13/R14`), llama a `_run_direct`.  
* **`_convert_dwg_to_r12(...)`:** implementa la ruta de dos pasos:  
  1. Pide a `dwgconv` convertir el DWG a un DXF 2018 temporal (`*_intermediate.dxf`) dentro de la misma carpeta temporal.  
  2. Pasa ese DXF temporal a `DxfEngine` para exportarlo a R12 con `r12export`.  
  3. En el bloque `finally`, borra el archivo intermedio pase lo que pase para no dejar basura.  
  4. Junta los avisos de ambos motores (`step1.warnings + step2.warnings`) y devuelve un único `ConversionResult`.  
* **`_run_direct(...)`:** ejecuta realmente el adaptador C\#:  
  1. Localiza `dwgconv.dll` y el comando `dotnet`.  
  2. Lanza `dotnet dwgconv.dll --input ...` usando `subprocess.run` con `timeout=request.timeout_seconds` para evitar que un plano corrupto deje colgado el programa.  
  3. Parsea el JSON de `stdout` con `_parse_response`.  
  4. Comprueba que `ok` sea `True`, que el código de salida sea `0` y que el archivo generado exista y no mida 0 bytes.  
  5. Devuelve `OK` o `WARNING` (si hubo avisos de ACadSharp).  
* **`_resolve_dll_path()`:** busca la DLL compilada automáticamente, primero en `bin/Release/net10.0/` y si no existe, en `bin/Debug/net10.0/`.  
* **`_parse_response(stdout)`:** toma la última línea no vacía de `stdout` y la convierte de JSON a `_AdapterResponse`. Leer la última línea protege contra posibles mensajes extra que `.NET` pueda soltar antes del JSON.  
* **`_error(request, message)`:** método auxiliar para construir rápidamente un `ConversionResult` con estado `ERROR` sin repetir código.

### **3\. `main.py` — `build_registry()`**

Aquí es donde se conectan los motores al núcleo. `RouteRegistry` funciona como una tabla de enrutamiento `(formato_origen, formato_destino, versión_destino) → motor`:

* `DXF → DXF` (R12 y 2000–2018) va a **`DxfEngine`** (`ezdxf`).  
* `DXF → DXF` (R13 y R14) va a **`DwgEngine`** (`ACadSharp`), porque `ezdxf` no escribe esas versiones.  
* `DXF → DWG` y `DWG → DWG` (R14–2018) van a **`DwgEngine`**.  
* `DWG → DXF` (R13–2018 y R12) va a **`DwgEngine`** (que internamente usa `DxfEngine` para el paso final de R12).

Gracias a esto, el resto de la aplicación (`Converter`, la CLI y en el futuro la interfaz PySide6) nunca necesita saber qué motor hay detrás de cada formato.

