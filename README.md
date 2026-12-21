# Hetmo — Conversor CAD (`dxf-converter`)

Aplicación interna de escritorio y línea de comandos para **Windows** orientada a la conversión de planos CAD 2D entre **DXF, DWG y EMF** sin depender de AutoCAD ni licencias CAD comerciales.

Prioriza la **fidelidad geométrica** (capas, entidades, arcos, dimensiones y unidades), la **seguridad no destructiva** (nunca modifica ni sobrescribe archivos originales) y la **trazabilidad explícita** de avisos y errores.

---

## Características principales

- **Formatos soportados:**
  - **Entrada:** `DXF` (desde R12) y `DWG` (desde R14).
  - **Salida:** `DXF` (`R12` a `2018`), `DWG` (`R14` a `2018`) y `EMF` (para importación en el programa de ventanas).
- **Aplicación de escritorio Windows (identidad Hetmo):** interfaz moderna en **React + TypeScript + Tailwind CSS** embebida con **`pywebview` (Edge WebView2)**, con *drag & drop* nativo, visor 2D interactivo bajo demanda, barra de progreso en tiempo real, botón *Mostrar en carpeta* y exportación de lotes a **ZIP**, **CSV** y **JSON**.
- **Procesamiento por lotes en paralelo:** carpetas completas con subcarpetas opcionales, preservación de estructura, política de colisiones, cancelación limpia y concurrencia configurable (`1`–`8` *workers*, por defecto `4`).
- **Validación geométrica automática:** reapertura post-conversión comparando conteo de entidades, capas no vacías, unidades (`$INSUNITS`) y caja delimitadora 2D (*bounding box*).
- **Soporte explícito para `REGION` (ACIS):** extracción de contornos 2D (`LINE`, `ARC`, `CIRCLE`, `ELLIPSE`) conservando capa, color y tipo de línea en `EMF`, `DXF R12` y `DWG ≥ 2004` (activable mediante `--explode-regions` o perfil).
- **Filtro opcional de refuerzo (`--ignore-reinforcement`):** omite capas de refuerzo/acero y entidades con líneas discontinuas antes de exportar, conservando intacto el perfil PVC.
- **Perfiles configurables en JSON:** *presets* listos para usar (`dwg_2000`, `dwg_2018_explode`, `dxf_r12`, `emf_ventanas`).

---

## Matriz de rutas y motores

| Origen → Destino | Versiones | Motor / Ruta interna |
|---|---|---|
| `DXF → DXF` | `R12 (AC1009)` | `ezdxf` (`r12export`) |
| `DXF → DXF` | `2000–2018` (`AC1015`–`AC1032`) | `ezdxf` |
| `DXF → DXF` | `R13`, `R14` (`AC1012`, `AC1014`) | `ACadSharp` (`tools/dwgconv`) |
| `DXF → DWG` | `R14–2018` (`AC1014`–`AC1032`) | `ACadSharp` (`tools/dwgconv`) |
| `DWG → DWG` | `R14–2018` (`AC1014`–`AC1032`) | `ACadSharp` (`tools/dwgconv`) |
| `DWG → DXF` | `R13–2018` (`AC1012`–`AC1032`) | `ACadSharp` (`tools/dwgconv`) |
| `DWG → DXF` | `R12 (AC1009)` | `ACadSharp` → DXF 2018 temporal → `ezdxf` (`r12export`) |
| `DXF → EMF` | — | `ezdxf` (SVG) → `Inkscape CLI` (`inkscape.com`) |
| `DWG → EMF` | — | `ACadSharp` → DXF 2018 temporal → `ezdxf` (SVG) → `Inkscape CLI` |

> **Nota sobre entidades ACIS (`REGION`, `3DSOLID`, `BODY`, `SURFACE`):**
> - En **DWG 2000 (`AC1015`)**, `ACadSharp` conserva las entidades ACIS de forma nativa.
> - En **DWG ≥ 2004 (`AC1018`–`AC1032`)**, el modo estricto bloquea la escritura con `ERROR` para evitar archivos corruptos. Con `--explode-regions`, las entidades `REGION` 2D se descomponen a geometría 2D equivalente emitiendo `WARNING` explícito.

---

## Requisitos del entorno (Windows)

- **Windows 10 / 11 (x64)** con Microsoft Edge WebView2 (incluido de serie).
- **Python 3.13 (x64)** gestionado con [`uv`](https://docs.astral.sh/uv/).
- **.NET 10 LTS SDK** (para compilar y ejecutar el adaptador `tools/dwgconv`).
- **Inkscape** instalado (por defecto en `C:\Program Files\Inkscape\bin\inkscape.com` o en el `PATH`) para la exportación a `EMF`.
- **Node.js LTS** *(solo necesario para desarrollar o recompilar el frontal React en `frontend/`)*.

---

## Instalación y puesta en marcha

```powershell
# 1. Instalar dependencias Python
uv sync

# 2. Compilar el adaptador C# (.NET 10 / ACadSharp)
dotnet build tools\dwgconv -c Release

# 3. Compilar el frontal React (solo si se modifica frontend/ o no existe frontend/dist/)
cd frontend
npm install
npm run build
cd ..
```

---

## Uso rápido

### Aplicación de escritorio (GUI)

```powershell
# Modo normal (carga el build estático en frontend/dist/)
uv run python app.py
```

Para desarrollo del frontal con recarga instantánea (en dos terminales):

```powershell
# Terminal 1
cd frontend
npm run dev

# Terminal 2
uv run python app.py --dev
```

### Línea de comandos (CLI)

```powershell
# Archivo individual
uv run python main.py samples\pieza.dxf --to dwg --version 2000 --out output
uv run python main.py samples\pieza.dxf --to dwg --version 2018 --explode-regions --out output
uv run python main.py samples\pieza.dwg --to dxf --version R12 --explode-regions --out output
uv run python main.py samples\pieza.dxf --to emf --out output
uv run python main.py samples\pieza.dxf --to emf --ignore-reinforcement --out output

# Lote completo usando un perfil e informes CSV/JSON
uv run python main.py samples --profile emf_ventanas --workers 4 --out output\lote_emf `
  --report-csv output\lote_emf\informe.csv `
  --report-json output\lote_emf\informe.json

# Carpeta con subcarpetas preservando la estructura
uv run python main.py C:\Planos --profile dwg_2018_explode --recursive --preserve-tree --workers 4 --out output\dwg
```

---

## Estructura del repositorio

```text
dxf-converter/
├── app.py                        # Lanzador de escritorio (pywebview / Edge WebView2)
├── main.py                       # Interfaz CLI (individual y por lotes)
├── pyproject.toml                # Dependencias Python, ruff, pyright y pytest
├── assets/                       # Logos e icono corporativo Hetmo (.svg, .png, .ico)
├── config/
│   └── profiles/                 # Perfiles JSON (dwg_2000, dwg_2018_explode, dxf_r12, emf_ventanas)
├── core/
│   ├── models.py                 # Contratos de datos (CadFormat, CadVersion, Request, Result)
│   ├── registry.py               # Tabla explícita de rutas soportadas
│   ├── converter.py              # Orquestador no destructivo (temporales, colisiones, validación)
│   ├── validation.py             # Validación geométrica post-conversión (entidades, capas, bbox)
│   ├── batch.py                  # Procesamiento paralelo (ThreadPoolExecutor), cancelación e informes
│   ├── profiles.py               # Carga y validación de perfiles JSON
│   └── preview.py                # Generación de SVG bajo demanda + metadatos para el visor 2D
├── engines/
│   ├── base.py                   # Protocolo ConversionEngine
│   ├── dxf.py                    # Motor DXF (ezdxf + r12export)
│   ├── dwg.py                    # Motor DWG (subproceso dwgconv + ruta 2 pasos a R12)
│   ├── emf.py                    # Motor EMF (ezdxf SVG + Inkscape CLI / GDI32)
│   ├── filters.py                # Filtro opcional de refuerzo (capas/líneas discontinuas)
│   └── acis.py                   # Extracción de contornos 2D desde REGION ACIS (SAT/SAB)
├── tools/
│   └── dwgconv/                  # Adaptador mínimo en C# (.NET 10 + ACadSharp) -> JSON por stdout
├── ui/
│   └── bridge.py                 # Puente JS <-> Python (CadBridge) desacoplado de los motores
├── frontend/                     # Frontal React + TypeScript + Vite + Tailwind CSS v4 + Lucide
│   └── src/components/           # HeaderBar, InputDropzone, OutputConfig, ActionBar, ResultsTable, CadViewer
├── tests/                        # Suite automatizada pytest (35 tests)
└── docs/                         # Documentación técnica y manual de usuario
```

---

## Verificación y pruebas

Antes de cerrar cualquier cambio o preparar un commit, ejecutar desde la raíz:

```powershell
dotnet build tools\dwgconv
uv run ruff check .
uv run pyright
uv run pytest
git status
```

Si se ha modificado `frontend/`:

```powershell
cd frontend
npm run build
```

> **Confidencialidad:** las carpetas `samples/` y `output/` están excluidas en `.gitignore`. Nunca subir planos reales de la empresa al repositorio.

---

## Documentación adicional

- **Manual completo de usuario:** [`docs/MANUAL_USUARIO.md`](docs/MANUAL_USUARIO.md)
- **Documentación técnica de motores:** [`docs/MOTORES.md`](docs/MOTORES.md)
- **Comandos rápidos de conversión:** [`docs/comandos_conversion.txt`](docs/comandos_conversion.txt)