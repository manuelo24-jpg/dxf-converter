from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from ezdxf import bbox as dxf_bbox
from ezdxf.document import Drawing
from ezdxf.filemanagement import readfile
from ezdxf.lldxf.const import DXFError

from core.models import CadVersion, ConversionStatus
from engines.acis import explode_regions_in_drawing
from engines.filters import strip_reinforcement


@dataclass(slots=True)
class ValidationReport:
    status: ConversionStatus
    warnings: list[str] = field(default_factory=list)
    error: str | None = None
    source_entity_count: int | None = None
    output_entity_count: int | None = None
    source_units: int | None = None
    output_units: int | None = None
    lost_layers: list[str] = field(default_factory=list)
    bbox_width_diff_ratio: float | None = None
    bbox_height_diff_ratio: float | None = None


def validate_dxf_output(
    source_path: Path,
    output_path: Path,
    *,
    target_version: CadVersion | None = None,
    bbox_rel_tolerance: float = 1e-3,
    prior_warnings: Sequence[str] = (),
    ignore_reinforcement: bool = False,
    explode_regions: bool = False,
) -> ValidationReport:
    try:
        out_doc = readfile(output_path)
    except (OSError, UnicodeError, DXFError) as exc:
        return ValidationReport(
            status=ConversionStatus.ERROR,
            error=f"Validación: el archivo DXF de salida no se pudo leer: {exc}",
        )

    out_msp = out_doc.modelspace()
    out_count = len(out_msp)
    out_units = _read_insunits(out_doc)
    out_layers = _non_empty_layers(out_doc)
    out_dims = _compute_2d_dimensions(out_doc)

    if source_path.suffix.lower() != ".dxf" or not source_path.is_file():
        return ValidationReport(
            status=ConversionStatus.OK,
            output_entity_count=out_count,
            output_units=out_units,
        )

    try:
        src_doc = readfile(source_path)
    except (OSError, UnicodeError, DXFError):
        return ValidationReport(
            status=ConversionStatus.OK,
            output_entity_count=out_count,
            output_units=out_units,
        )

    if ignore_reinforcement:
        strip_reinforcement(src_doc)

    if explode_regions:
        explode_regions_in_drawing(src_doc)

    src_msp = src_doc.modelspace()
    src_count = len(src_msp)
    src_units = _read_insunits(src_doc)
    src_layers = _non_empty_layers(src_doc)
    src_dims = _compute_2d_dimensions(src_doc)

    warnings: list[str] = []

    # 1. Pérdida total de geometría
    if src_count > 0 and out_count == 0:
        already_explained = any(
            "0 entidades" in w or "omite entidades" in w for w in prior_warnings
        )
        if not already_explained:
            return ValidationReport(
                status=ConversionStatus.ERROR,
                error=(
                    f"Validación: el archivo de salida quedó vacío "
                    f"(0 entidades frente a {src_count} en el origen)."
                ),
                source_entity_count=src_count,
                output_entity_count=out_count,
                source_units=src_units,
                output_units=out_units,
                lost_layers=sorted(src_layers),
            )
        return ValidationReport(
            status=ConversionStatus.WARNING,
            source_entity_count=src_count,
            output_entity_count=out_count,
            source_units=src_units,
            output_units=out_units,
            lost_layers=sorted(src_layers),
        )

    # 2. Capas con geometría perdidas
    lost_layers = sorted(src_layers - out_layers)
    if lost_layers:
        warnings.append(
            "Validación: se perdieron capas con geometría respecto al origen: "
            f"{', '.join(lost_layers)}."
        )

    # 3. Unidades ($INSUNITS) — DXF R12 no soporta $INSUNITS en cabecera
    if target_version != CadVersion.R12 and src_units != out_units:
        warnings.append(
            f"Validación: las unidades ($INSUNITS) cambiaron de {src_units} a {out_units}."
        )

    # 4. Caja delimitadora 2D (ancho y alto)
    w_diff: float | None = None
    h_diff: float | None = None
    if src_dims is not None and out_dims is not None:
        src_w, src_h = src_dims
        out_w, out_h = out_dims
        w_diff = _relative_diff(src_w, out_w)
        h_diff = _relative_diff(src_h, out_h)
        if w_diff > bbox_rel_tolerance or h_diff > bbox_rel_tolerance:
            warnings.append(
                f"Validación: desviación en caja delimitadora 2D "
                f"(origen {src_w:.3f}x{src_h:.3f} vs salida {out_w:.3f}x{out_h:.3f}, "
                f"tolerancia {bbox_rel_tolerance * 100:.2f}%)."
            )

    status = ConversionStatus.WARNING if warnings else ConversionStatus.OK
    return ValidationReport(
        status=status,
        warnings=warnings,
        source_entity_count=src_count,
        output_entity_count=out_count,
        source_units=src_units,
        output_units=out_units,
        lost_layers=lost_layers,
        bbox_width_diff_ratio=w_diff,
        bbox_height_diff_ratio=h_diff,
    )


def _read_insunits(doc: Drawing) -> int:
    raw = doc.header.get("$INSUNITS", 0)
    try:
        return int(raw)
    except (TypeError, ValueError):
        return 0


def _non_empty_layers(doc: Drawing) -> set[str]:
    return {str(entity.dxf.get("layer", "0")) for entity in doc.modelspace()}


def _compute_2d_dimensions(doc: Drawing) -> tuple[float, float] | None:
    msp = doc.modelspace()
    if len(msp) == 0:
        return None
    try:
        box = dxf_bbox.extents(msp, fast=True)
    except (DXFError, ValueError, TypeError):
        return None
    if not box.has_data:
        return None
    size = box.size
    return float(size.x), float(size.y)


def _relative_diff(expected: float, actual: float) -> float:
    if abs(expected) <= 1e-6 and abs(actual) <= 1e-6:
        return 0.0
    return abs(actual - expected) / max(abs(expected), 1e-6)
