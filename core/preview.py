import base64
import io
import re
import struct
import sys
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
from engines.emf import EmfEngine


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
    if fmt == CadFormat.EMF:
        return _render_emf_preview(source_path, timeout_seconds=timeout_seconds)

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


_EMF_RASTER_MAX_DIM_PX = 2400
_EMF_RASTER_MIN_DPI = 12
_EMF_RASTER_MAX_DPI = 1200


def _render_emf_preview(source_path: Path, *, timeout_seconds: float) -> PreviewData:
    if not EmfEngine.is_valid_emf(source_path):
        return PreviewData(
            source_format="EMF",
            error="El archivo EMF no es válido o está corrupto.",
        )

    emf_engine = EmfEngine()
    width, height = _read_emf_frame_mm(source_path)

    if not emf_engine.has_inkscape():
        return _render_emf_preview_raster(source_path, width_mm=width, height_mm=height)

    with tempfile.TemporaryDirectory(prefix="cadpreview_") as tmp_dir:
        svg_path = Path(tmp_dir) / f"{source_path.stem}.svg"
        error = emf_engine.export_emf_to_svg(
            source_path,
            svg_path,
            timeout_seconds=timeout_seconds,
        )
        if error is not None or not svg_path.is_file():
            if sys.platform == "win32":
                return _render_emf_preview_raster(
                    source_path,
                    width_mm=width,
                    height_mm=height,
                )
            return PreviewData(
                source_format="EMF",
                error=error or "Inkscape no generó el archivo SVG de vista previa.",
            )
        raw_svg = svg_path.read_text(encoding="utf-8", errors="replace")
        svg_text, svg_w_mm, svg_h_mm = _normalize_emf_svg(raw_svg)
        return PreviewData(
            svg_text=svg_text,
            source_format="EMF",
            entity_count=_count_svg_shapes(svg_text),
            width=width if width is not None else svg_w_mm,
            height=height if height is not None else svg_h_mm,
        )


def _render_emf_preview_raster(
    source_path: Path,
    *,
    width_mm: float | None,
    height_mm: float | None,
) -> PreviewData:
    if sys.platform != "win32":
        return PreviewData(
            source_format="EMF",
            error="No se encontró Inkscape para previsualizar archivos EMF.",
        )

    from PIL import Image, UnidentifiedImageError, WmfImagePlugin

    try:
        with Image.open(source_path) as img:
            orig_w, orig_h = img.size
            if orig_w <= 0 or orig_h <= 0:
                return PreviewData(
                    source_format="EMF",
                    error="El archivo EMF no tiene dimensiones válidas.",
                )

            raw_dpi = img.info.get("dpi", (96.0, 96.0))
            if isinstance(raw_dpi, tuple) and len(raw_dpi) == 2:
                base_dpi = max(float(raw_dpi[0]), float(raw_dpi[1]))
            else:
                base_dpi = float(raw_dpi) if isinstance(raw_dpi, (int, float)) else 96.0
            if base_dpi <= 0:
                base_dpi = 96.0

            longest = max(orig_w, orig_h)
            target_dpi = round(base_dpi * (_EMF_RASTER_MAX_DIM_PX / longest))
            target_dpi = max(_EMF_RASTER_MIN_DPI, min(_EMF_RASTER_MAX_DPI, target_dpi))

            if isinstance(img, WmfImagePlugin.WmfStubImageFile):
                img.load(dpi=target_dpi)
            else:
                img.load()

            if max(img.size) > _EMF_RASTER_MAX_DIM_PX * 2:
                img.thumbnail(
                    (_EMF_RASTER_MAX_DIM_PX, _EMF_RASTER_MAX_DIM_PX),
                    Image.Resampling.LANCZOS,
                )

            final_w, final_h = img.size
            buffer = io.BytesIO()
            img.convert("RGB").save(buffer, format="PNG")
            encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
    except (OSError, UnidentifiedImageError, ValueError) as exc:
        return PreviewData(
            source_format="EMF",
            error=f"No se pudo previsualizar el EMF sin Inkscape: {exc}",
        )

    svg_text = (
        f'<svg xmlns="http://www.w3.org/2000/svg" '
        f'width="{final_w}" height="{final_h}" '
        f'viewBox="0 0 {final_w} {final_h}" '
        f'preserveAspectRatio="xMidYMid meet">'
        f'<image href="data:image/png;base64,{encoded}" '
        f'x="0" y="0" width="{final_w}" height="{final_h}" />'
        f"</svg>"
    )
    resolved_w = width_mm if width_mm is not None else round(final_w * 25.4 / target_dpi, 2)
    resolved_h = height_mm if height_mm is not None else round(final_h * 25.4 / target_dpi, 2)
    return PreviewData(
        svg_text=svg_text,
        source_format="EMF",
        entity_count=0,
        width=resolved_w,
        height=resolved_h,
        warnings=[
            "Inkscape no está instalado: vista previa rasterizada nativa (Windows)."
        ],
    )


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
        warnings.extend(region_result.infos)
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


_SVG_UNIT_TO_PX: dict[str, float] = {
    "": 1.0,
    "px": 1.0,
    "in": 96.0,
    "cm": 96.0 / 2.54,
    "mm": 96.0 / 25.4,
    "pt": 96.0 / 72.0,
    "pc": 16.0,
}
_SVG_OPEN_TAG_RE = re.compile(r"<svg\b[^>]*>", re.IGNORECASE | re.DOTALL)
_SVG_DIM_RE = re.compile(
    r"""\b(width|height)\s*=\s*["']\s*([0-9]+(?:\.[0-9]+)?)\s*([a-z%]*)\s*["']""",
    re.IGNORECASE,
)
_SVG_DEFS_RE = re.compile(r"<defs\b[^>]*>.*?</defs>", re.IGNORECASE | re.DOTALL)
_SVG_SHAPE_RE = re.compile(
    r"<(path|line|polyline|polygon|rect|circle|ellipse|text)\b([^>]*)>",
    re.IGNORECASE | re.DOTALL,
)
_SVG_BG_PATH_RE = re.compile(r"""\bd\s*=\s*["']\s*M\s*0[,\s]+0\b""")


def _read_emf_frame_mm(emf_path: Path) -> tuple[float | None, float | None]:
    try:
        with emf_path.open("rb") as fh:
            header = fh.read(40)
    except OSError:
        return None, None
    if len(header) < 40:
        return None, None
    left, top, right, bottom = struct.unpack_from("<4i", header, 24)
    width_mm = (right - left) / 100.0
    height_mm = (bottom - top) / 100.0
    if width_mm <= 0 or height_mm <= 0:
        return None, None
    return round(width_mm, 2), round(height_mm, 2)


def _normalize_emf_svg(svg_text: str) -> tuple[str, float | None, float | None]:
    match = _SVG_OPEN_TAG_RE.search(svg_text)
    if match is None:
        return svg_text, None, None

    tag = match.group(0)
    dims: dict[str, tuple[float, str]] = {}
    for attr_match in _SVG_DIM_RE.finditer(tag):
        key = attr_match.group(1).lower()
        dims[key] = (float(attr_match.group(2)), attr_match.group(3).lower())

    w_px = h_px = w_mm = h_mm = None
    if "width" in dims and "height" in dims:
        w_val, w_unit = dims["width"]
        h_val, h_unit = dims["height"]
        if w_unit in _SVG_UNIT_TO_PX and h_unit in _SVG_UNIT_TO_PX and w_val > 0 and h_val > 0:
            w_px = w_val * _SVG_UNIT_TO_PX[w_unit]
            h_px = h_val * _SVG_UNIT_TO_PX[h_unit]
            w_mm = round(w_px * 25.4 / 96.0, 2)
            h_mm = round(h_px * 25.4 / 96.0, 2)

    additions: list[str] = []
    tag_lower = tag.lower()
    if "viewbox" not in tag_lower and w_px is not None and h_px is not None:
        additions.append(f'viewBox="0 0 {w_px:.4f} {h_px:.4f}"')
    if "preserveaspectratio" not in tag_lower:
        additions.append('preserveAspectRatio="xMidYMid meet"')

    if not additions:
        return svg_text, w_mm, h_mm

    new_tag = f"{tag[:-1]} {' '.join(additions)}>"
    return f"{svg_text[:match.start()]}{new_tag}{svg_text[match.end():]}", w_mm, h_mm


def _count_svg_shapes(svg_text: str) -> int:
    body = _SVG_DEFS_RE.sub("", svg_text)
    count = 0
    for match in _SVG_SHAPE_RE.finditer(body):
        tag_name = match.group(1).lower()
        attrs = match.group(2)
        attrs_lower = attrs.lower()
        if (
            tag_name == "path"
            and "fill:#ffffff" in attrs_lower
            and "stroke:none" in attrs_lower
            and _SVG_BG_PATH_RE.search(attrs) is not None
        ):
            continue
        count += 1
    return count
