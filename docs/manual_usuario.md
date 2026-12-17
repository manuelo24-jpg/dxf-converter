# Manual de Usuario — Hetmo Conversor CAD

Este manual explica cómo abrir, configurar y utilizar **Hetmo Conversor CAD** en el día a día, tanto desde la **aplicación de escritorio** como desde la **línea de comandos (CLI)**.

---

## 1. Cómo abrir la aplicación

### Desde el acceso directo del Escritorio (uso diario)
Haz doble clic en el icono **Hetmo Conversor CAD** del Escritorio (se abre directamente sin consola negra).

> Si necesitas crear el acceso directo en un equipo nuevo, abre PowerShell dentro de la carpeta del proyecto y ejecuta:
> ```powershell
> $repo     = (Get-Location).Path
> $desktop  = [Environment]::GetFolderPath("Desktop")
> $lnkPath  = Join-Path $desktop "Hetmo Conversor CAD.lnk"
> $shell    = New-Object -ComObject WScript.Shell
> $shortcut = $shell.CreateShortcut($lnkPath)
> $shortcut.TargetPath       = Join-Path $repo ".venv\Scripts\pythonw.exe"
> $shortcut.Arguments        = "app.py"
> $shortcut.WorkingDirectory = $repo
> $shortcut.IconLocation     = Join-Path $repo "assets\hetmo-icon.ico"
> $shortcut.Description      = "Hetmo — Conversor CAD (DXF / DWG / EMF)"
> $shortcut.Save()
> ```

### Desde PowerShell
```powershell
uv run python app.py
```

---

## 2. Recorrido por la interfaz de escritorio

La ventana principal está dividida en **dos columnas redimensionables** (puedes arrastrar el separador central para dar más espacio a la tabla o al visor 2D):

### Columna izquierda — Flujo de conversión

#### 1. Archivos de entrada
- **Arrastrar y soltar (*Drag & Drop*):** arrastra archivos `.dxf` / `.dwg` o carpetas completas directamente desde el Explorador de Windows sobre el recuadro.
- **Botones rápidos:** *Añadir archivos*, *Añadir carpeta* y *Limpiar*.
- **Opciones de carpeta:**
  - **Incluir subcarpetas:** busca planos recursivamente dentro de las subcarpetas de la carpeta añadida.
  - **Preservar estructura de carpetas:** replica en la carpeta de salida la misma jerarquía de subcarpetas que tenían los archivos originales.
- **Previsualizar antes de convertir:** haz clic en cualquier archivo de la lista para cargarlo al instante en el **Visor 2D** de la derecha.

#### 2. Perfil y salida
Elige uno de los **4 perfiles predefinidos** haciendo clic en su tarjeta:

| Perfil | Salida | Cuándo usarlo |
|---|---|---|
| **DWG 2000** (`AC1015`) | `.dwg` | Máxima compatibilidad CAD (abre en AutoCAD 2000–2026) y conserva entidades `REGION` intactas sin descomponerlas. |
| **DWG 2018 (2D)** (`AC1032`) | `.dwg` | Formato DWG moderno. Activa automáticamente la descomposición de `REGION` a contornos 2D para evitar fallos en visores modernos. |
| **DXF R12** (`AC1009`) | `.dxf` | Máxima compatibilidad con máquinas CNC, corte o programas antiguos. Activa la descomposición de `REGION` a 2D. |
| **EMF Ventanas** | `.emf` | Exportación gráfica vectorial preparada para importar en el programa de ventanas de la empresa. |

- **Ajuste fino (panel desplegable):** si necesitas cambiar algún parámetro puntual sin crear un perfil nuevo, despliega *Ajuste fino* para modificar:
  - **Formato y versión** de salida.
  - **Política de colisiones** si ya existe un archivo con el mismo nombre en la carpeta destino:
    - `rename` *(por defecto)*: guarda como `pieza_1.dwg`, `pieza_2.dwg`, etc.
    - `overwrite`: reemplaza el archivo en destino *(nunca sobrescribe el archivo original aunque la carpeta de salida sea la misma)*.
    - `skip`: omite el archivo si ya existe en destino.
  - **Descomponer REGION (ACIS) a contornos 2D:** sustituye entidades `REGION` por sus aristas 2D (`LINE`, `ARC`, `CIRCLE`, `ELLIPSE`) manteniendo la capa original.
  - **Workers (1–8, por defecto 4):** número de archivos que se procesan en paralelo.
- **Carpeta de salida:** pulsa *Carpeta de salida* para elegir dónde se guardarán los archivos convertidos.

#### 3. Barra de acción y progreso
- **Convertir:** inicia la conversión del lote en segundo plano sin bloquear la ventana.
- **Cancelar:** detiene ordenadamente el lote en curso (los archivos ya finalizados se conservan).
- **Barra de progreso y contadores:** muestran en vivo el porcentaje completado y el total de archivos en **OK**, **Avisos** y **Errores**.

#### 4. Tabla de resultados y exportación
- **Filtros rápidos:** alterna entre *Todos*, *OK*, *Avisos* y *Errores* para localizar incidencias en lotes grandes.
- **Columna `Archivo → Salida`:** muestra claramente el archivo original y el nombre generado (`1004.dxf → 1004.dwg`).
- **Botón por fila (*Mostrar en carpeta*):** abre el Explorador de Windows con ese archivo ya seleccionado.
- **Detalle de avisos/errores:** haz clic en cualquier fila para ver el texto completo de los avisos o del error y cargar el archivo resultante en el **Visor 2D**.
- **Botones de lote:**
  - **Exportar ZIP:** comprime en un único archivo `.zip` todos los planos convertidos con éxito (`OK` y `WARNING`) del último lote, listo para compartir por correo o Teams.
  - **Informe CSV / Informe JSON:** exporta una tabla resumen con el estado, tiempos, rutas, motor utilizado y avisos de todo el lote (útil para trazabilidad o control de calidad).
  - **Abrir carpeta:** abre directamente la carpeta de salida configurada.

---

### Columna derecha — Visor 2D interactivo

El visor carga únicamente el plano que selecciones (bajo demanda, sin saturar la memoria):
- **Zoom:** gira la rueda del ratón o usa los botones `+` / `-`.
- **Mover (paneo):** mantén pulsado el botón izquierdo y arrastra.
- **Ajustar:** encuadra toda la pieza en el visor.
- **Fondo claro / oscuro (icono luna/sol):** invierte el fondo y las líneas. Muy útil cuando un plano DXF trae capas dibujadas en color blanco.
- **Barra inferior de metadatos:** muestra formato, versión CAD (`AC1015`, `AC1032`, etc.), número total de entidades, número de capas y dimensiones reales de la pieza (`ancho × alto`).

---

## 3. Interpretación de estados: OK, WARNING y ERROR

El conversor **nunca modifica ni descarta geometrías en silencio**. Cada archivo termina con uno de estos tres estados:

- **🟢 OK:** conversión completada sin incidencias y validación geométrica correcta.
- **🟡 WARNING (Aviso):** el archivo se ha generado correctamente y es utilizable, pero hay información relevante que conviene conocer. Los casos más habituales son:
  - *Descomposición de `REGION` ACIS:* el plano tenía una entidad `REGION` que se convirtió a sus aristas 2D equivalentes (conservando capa y medidas).
  - *Simplificación en DXF R12:* entidades modernas como `ELLIPSE`, `SPLINE`, `MTEXT` o `HATCH` se han discretizado/simplificado para que R12 las soporte.
  - *Descenso de versión DXF:* el origen era una versión más moderna que la de destino.
  - *Cabecera incompleta corregida:* un DXF antiguo carecía de alguna referencia de estilo/capa estándar y se asignó una válida automáticamente.
  - *Desviación geométrica o cambio de `$INSUNITS`:* detectado por la validación post-conversión.
- **🔴 ERROR:** el archivo **no se ha publicado** porque falló la lectura, el formato es corrupto o la conversión no es fiable. Casos habituales:
  - Se pidió **DWG ≥ 2004** en un plano con `REGION` sin activar la opción *Descomponer REGION* (solución: usar perfil **DWG 2000** o **DWG 2018 (2D)**).
  - El plano contiene sólidos 3D (`3DSOLID`, `BODY`, `SURFACE`) y se pidió **DWG ≥ 2004** (solución: usar **DWG 2000**).
  - Archivo DXF/DWG dañado o truncado.

---

## 4. Uso por línea de comandos (CLI)

La CLI (`main.py`) comparte exactamente el mismo núcleo que la interfaz gráfica y permite automatizar conversiones o lanzar lotes desde scripts PowerShell.

### Parámetros disponibles

| Argumento | Descripción |
|---|---|
| `input_paths` | Uno o varios archivos (`.dxf`/`.dwg`) o carpetas de entrada. |
| `--profile <nombre\|ruta>` | Aplica un perfil de `config/profiles/` (`dwg_2000`, `dwg_2018_explode`, `dxf_r12`, `emf_ventanas`) o una ruta a un `.json`. |
| `--to <dxf\|dwg\|emf>` | Formato de salida (si no se usa `--profile` o para sobrescribirlo). |
| `--version <ver>` | Versión de AutoCAD (`R12`, `R13`, `R14`, `2000`, `2004`, `2007`, `2010`, `2013`, `2018`). |
| `--out <carpeta>` | Carpeta de destino (por defecto `output`). |
| `--collision <rename\|overwrite\|skip>` | Política ante archivos existentes en destino (por defecto `rename`). |
| `--explode-regions` | Descompone entidades `REGION` ACIS a contornos 2D en `DWG ≥ 2004` y `DXF R12`. |
| `--recursive` | Incluye subcarpetas al pasar una carpeta de entrada. |
| `--preserve-tree` | Mantiene la estructura de subcarpetas en la carpeta de salida. |
| `--workers <N>` | Número de hilos en paralelo para lotes (por defecto `4`). |
| `--report-csv <ruta>` | Guarda el informe del lote en formato CSV. |
| `--report-json <ruta>` | Guarda el informe del lote en formato JSON. |

### Ejemplos frecuentes

```powershell
# Convertir un plano concreto a EMF
uv run python main.py "C:\Planos\1004.dxf" --profile emf_ventanas --out "C:\Salida\emf"

# Convertir una carpeta entera a DWG 2018 descomponiendo REGION, con 4 workers e informe CSV
uv run python main.py "C:\Planos" --profile dwg_2018_explode --recursive --preserve-tree --workers 4 `
  --out "C:\Salida\dwg" --report-csv "C:\Salida\dwg\informe.csv"

# Convertir un DWG a DXF R12
uv run python main.py "C:\Planos\pieza.dwg" --profile dxf_r12 --out "C:\Salida\r12"
```

---

## 5. Cómo crear o personalizar un perfil

Los perfiles se guardan como archivos `.json` dentro de `config/profiles/`. Cualquier archivo `.json` nuevo que añadas a esa carpeta aparecerá automáticamente en la interfaz gráfica al abrirla.

Ejemplo (`config/profiles/dwg_2018_explode.json`):

```json
{
  "name": "dwg_2018_explode",
  "label": "DWG 2018 (2D)",
  "description": "Explode REGION · DWG AC1032",
  "target_format": "dwg",
  "target_version": "2018",
  "collision_policy": "rename",
  "explode_regions": true,
  "timeout_seconds": 60.0
}
```

---

## 6. Solución de problemas frecuentes

| Síntoma | Causa probable | Solución |
|---|---|---|
| El acceso directo del Escritorio no abre nada | Error de entorno oculto por `pythonw.exe` | Abrir PowerShell en la carpeta del proyecto y ejecutar `uv run python app.py` para ver el error exacto. |
| Error `No se encontró dwgconv.dll` | Falta compilar el adaptador C# | Ejecutar `dotnet build tools\dwgconv -c Release`. |
| Error `No se encontró Inkscape CLI` | Inkscape no está instalado o no está en la ruta esperada | Instalar Inkscape en `C:\Program Files\Inkscape\` o añadir su carpeta `bin\` al `PATH` de Windows. |
| Un plano aparece "en blanco" en el Visor 2D | Las capas del plano usan color blanco puro | Pulsar el botón de **fondo oscuro (luna)** en la barra superior del Visor 2D. |
| Error al guardar un plano con `REGION` en DWG 2018 | Modo estricto activo (`explode_regions=false`) | Usar el perfil **DWG 2018 (2D)** (o activar *Descomponer REGION*) o guardar en **DWG 2000**. |
| La exportación a EMF tarda ~4 s por archivo suelto | Arranque en frío de Inkscape | Normal en archivos individuales; en lotes, usar **4 workers** multiplica por ~3× la velocidad (~41 archivos/min). |