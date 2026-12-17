import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from ezdxf import bbox as dxf_bbox
from ezdxf.addons.drawing.config import BackgroundPolicy, ColorPolicy, Configuration
from ezdxf.addons.drawing.frontend import Frontend
from ezdxf.addons.drawing.layout import Margins, Page, Settings, Units
from ezdxf.addons.drawing.properties import RenderContext
from ezdxf.addons.drawing.svg import SVGBackend
from ezdxf.filemanagement import readfile
from ezdxf.layouts.layout import Modelspace
from ezdxf.lldxf.const import DXFError

from core.models import CadFormat, CadVersion, ConversionRequest, ConversionStatus
from engines.acis import extract_region_edges_to_msp, find_acis_3d_entities
from engines.dwg import DwgEngine


@dataclass(slots=True)
class PreviewData:
    svg_text: str | None = None
    source_format: str = ""
    dxf_version: str = ""
    entity_count: int = 0
    layer_count: int = 0
    width: float | None = None
    height: float | None = None
    warnings: list[str] = field(default_factory=list)
    error: str | None = None


def render_cad_preview_svg(
    source_path: Path,
    *,
    timeout_seconds: float = 30.0,
) -> PreviewData:
    if not source_path.is_file():
        return PreviewData(error=f"Archivo no encontrado: {source_path}")

    try:
        fmt = CadFormat.from_path(source_path)
    except ValueError as exc:
        return PreviewData(error=str(exc))

    if fmt == CadFormat.DWG:
        return _render_dwg_preview(source_path, timeout_seconds=timeout_seconds)
    if fmt == CadFormat.DXF:
        return _render_dxf_preview(source_path, source_format="DXF")

    return PreviewData(
        source_format=fmt.value.upper(),
        error=f"Vista previa 2D no disponible para formato: {fmt.value.upper()}",
    )


def _render_dwg_preview(source_path: Path, *, timeout_seconds: float) -> PreviewData:
    dwg_engine = DwgEngine()
    with tempfile.TemporaryDirectory(prefix="cadpreview_") as tmp_dir:
        work_dir = Path(tmp_dir)
        req = ConversionRequest(
            source_path=source_path,
            output_dir=work_dir,
            target_format=CadFormat.DXF,
            target_version=CadVersion.V2018,
            timeout_seconds=timeout_seconds,
        )
        with dwg_engine.temp_dxf_from_dwg(req, work_dir, source_path.stem) as (
            intermediate_dxf,
            step1,
        ):
            if step1.status == ConversionStatus.ERROR:
                return PreviewData(
                    source_format="DWG",
                    warnings=step1.warnings,
                    error=step1.error or "No se pudo leer el DWG para vista previa.",
                )
            preview = _render_dxf_preview(intermediate_dxf, source_format="DWG")
            preview.warnings = [*step1.warnings, *preview.warnings]
            return preview


def _render_dxf_preview(dxf_path: Path, *, source_format: str) -> PreviewData:
    try:
        doc = readfile(dxf_path)
    except (OSError, UnicodeError, DXFError) as exc:
        return PreviewData(
            source_format=source_format,
            error=f"No se pudo leer el archivo DXF: {exc}",
        )

    msp = doc.modelspace()
    original_count = len(msp)
    layer_count = len(doc.layers)
    dxf_version = doc.dxfversion
    warnings: list[str] = []

    if original_count == 0:
        warnings.append("El espacio modelo está vacío.")
    else:
        region_result = extract_region_edges_to_msp(msp, remove_regions=False)
        warnings.extend(region_result.warnings)

        acis_3d = find_acis_3d_entities(msp)
        if acis_3d:
            summary = ", ".join(f"{etype} ({count})" for etype, count in acis_3d.items())
            warnings.append(f"Entidades ACIS/3D no visibles en vista 2D: {summary}.")

    width, height = _compute_bbox_size(msp)

    context = RenderContext(doc)
    backend = SVGBackend()
    config = Configuration(
        background_policy=BackgroundPolicy.OFF,
        color_policy=ColorPolicy.BLACK,
    )
    frontend = Frontend(context, backend, config=config)
    frontend.draw_layout(msp)

    page = Page(0, 0, Units.mm, margins=Margins.all(2.0))
    settings = Settings(scale=1.0, fit_page=False)
    try:
        svg_text = backend.get_string(page, settings=settings)
    except ValueError as exc:
        if "empty bounding box" not in str(exc).lower():
            return PreviewData(
                source_format=source_format,
                dxf_version=dxf_version,
                entity_count=original_count,
                layer_count=layer_count,
                width=width,
                height=height,
                warnings=warnings,
                error=f"Error al generar vista previa SVG: {exc}",
            )
        return PreviewData(
            svg_text=None,
            source_format=source_format,
            dxf_version=dxf_version,
            entity_count=original_count,
            layer_count=layer_count,
            width=width,
            height=height,
            warnings=warnings or ["No hay geometría 2D visible para previsualizar."],
        )

    return PreviewData(
        svg_text=svg_text,
        source_format=source_format,
        dxf_version=dxf_version,
        entity_count=original_count,
        layer_count=layer_count,
        width=width,
        height=height,
        warnings=warnings,
    )


def _compute_bbox_size(msp: Modelspace) -> tuple[float | None, float | None]:
    if len(msp) == 0:
        return None, None
    try:
        box = dxf_bbox.extents(msp, fast=True)
    except (DXFError, ValueError, TypeError):
        return None, None
    if not box.has_data:
        return None, None
    size = box.size
    return round(float(size.x), 3), round(float(size.y), 3)
