from collections import Counter
from dataclasses import dataclass
from importlib.metadata import version as pkg_version
from pathlib import Path

from ezdxf.addons import r12export
from ezdxf.document import Drawing
from ezdxf.filemanagement import readfile
from ezdxf.lldxf.const import DXFError

from core.models import (
    CadFormat,
    CadVersion,
    ConversionRequest,
    ConversionResult,
    ConversionStatus,
)
from engines.acis import explode_regions_in_drawing
from engines.filters import strip_reinforcement

DXF_SUPPORTED_TARGET_VERSIONS: tuple[CadVersion, ...] = (
    CadVersion.R12,
    CadVersion.V2000,
    CadVersion.V2004,
    CadVersion.V2007,
    CadVersion.V2010,
    CadVersion.V2013,
    CadVersion.V2018,
)

R12_SIMPLIFIED_ENTITIES: frozenset[str] = frozenset(
    {
        "SPLINE",
        "ELLIPSE",
        "MTEXT",
        "HATCH",
        "LEADER",
        "MLEADER",
        "MULTILEADER",
        "MLINE",
        "MPOLYGON",
        "ACAD_TABLE",
        "MESH",
    }
)

R12_UNSUPPORTED_ENTITIES: frozenset[str] = frozenset(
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
        "OLE2FRAME",
        "IMAGE",
        "WIPEOUT",
        "PDFUNDERLAY",
        "DWFUNDERLAY",
        "DGNUNDERLAY",
    }
)


@dataclass(slots=True)
class DxfInspection:
    dxf_version: str
    entity_count: int
    layer_count: int
    entity_types: dict[str, int]


def inspect_dxf(path: Path) -> DxfInspection:
    doc = readfile(path)
    msp = doc.modelspace()
    counts = Counter(entity.dxftype() for entity in msp)
    return DxfInspection(
        dxf_version=doc.dxfversion,
        entity_count=sum(counts.values()),
        layer_count=len(doc.layers),
        entity_types=dict(counts),
    )


class DxfEngine:
    name: str = "ezdxf"
    version: str = pkg_version("ezdxf")

    def convert(
        self,
        request: ConversionRequest,
        temp_output_path: Path,
    ) -> ConversionResult:
        if request.target_format != CadFormat.DXF:
            return self._error(
                request,
                f"DxfEngine solo soporta salida DXF, recibido: {request.target_format}",
            )

        target_version = request.target_version
        if target_version is None or target_version not in DXF_SUPPORTED_TARGET_VERSIONS:
            return self._error(
                request,
                f"Versión DXF no soportada por ezdxf: {target_version}",
            )

        try:
            doc = readfile(request.source_path)
        except (OSError, UnicodeError, DXFError) as exc:
            return self._error(request, f"No se pudo leer el DXF de entrada: {exc}")

        infos: list[str] = []
        warnings: list[str] = []
        source_version = doc.dxfversion
        source_entity_count = len(doc.modelspace())

        try:
            if request.ignore_reinforcement:
                filter_result = strip_reinforcement(doc)
                infos.extend(filter_result.infos)
                warnings.extend(filter_result.warnings)
                source_entity_count = len(doc.modelspace())

            if target_version == CadVersion.R12:
                if request.explode_regions:
                    region_result = explode_regions_in_drawing(doc)
                    infos.extend(region_result.infos)
                    warnings.extend(region_result.warnings)
                r12_warnings, r12_infos = self._check_r12_simplifications(doc)
                infos.extend(r12_infos)
                warnings.extend(r12_warnings)
                r12export.saveas(doc, temp_output_path)
            else:
                if source_version > target_version.value:
                    infos.append(
                        f"Descenso de versión DXF ({source_version} -> "
                        f"{target_version.value}) con ezdxf."
                    )
                if doc.dxfversion != target_version.value:
                    doc.dxfversion = target_version.value
                doc.saveas(temp_output_path)
        except (OSError, DXFError, ValueError) as exc:
            return self._error(request, f"Error al escribir DXF ({target_version}): {exc}")

        validation_error, validation_warnings = self._verify_output(
            temp_output_path,
            target_version,
            source_entity_count,
        )
        if validation_error is not None:
            return self._error(request, validation_error)
        warnings.extend(validation_warnings)

        status = ConversionStatus.WARNING if warnings else ConversionStatus.OK
        return ConversionResult(
            request=request,
            status=status,
            engine_name=self.name,
            engine_version=self.version,
            infos=infos,
            warnings=warnings,
        )

    @staticmethod
    def _check_r12_simplifications(doc: Drawing) -> tuple[list[str], list[str]]:
        warnings: list[str] = []
        infos: list[str] = []
        msp_types = [entity.dxftype() for entity in doc.modelspace()]

        simplified_counts = Counter(t for t in msp_types if t in R12_SIMPLIFIED_ENTITIES)
        if simplified_counts:
            summary = ", ".join(
                f"{etype} ({count})" for etype, count in sorted(simplified_counts.items())
            )
            infos.append(
                "Exportación R12 simplifica o explota entidades no nativas de R12: "
                f"{summary}."
            )

        unsupported_counts = Counter(t for t in msp_types if t in R12_UNSUPPORTED_ENTITIES)
        if unsupported_counts:
            summary = ", ".join(
                f"{etype} ({count})" for etype, count in sorted(unsupported_counts.items())
            )
            warnings.append(
                "Exportación R12 omite entidades no soportadas en DXF R12 (posible pérdida de geometría): "
                f"{summary}."
            )

        return warnings, infos

    @staticmethod
    def _verify_output(
        output_path: Path,
        expected_version: CadVersion,
        source_entity_count: int,
    ) -> tuple[str | None, list[str]]:
        try:
            reloaded = readfile(output_path)
        except (OSError, UnicodeError, DXFError) as exc:
            return f"El DXF generado no se pudo reabrir para validación: {exc}", []

        if reloaded.dxfversion != expected_version.value:
            msg = (
                f"Versión generada ({reloaded.dxfversion}) distinta de la "
                f"solicitada ({expected_version.value})."
            )
            return msg, []

        warnings: list[str] = []
        output_entity_count = len(reloaded.modelspace())
        if source_entity_count > 0 and output_entity_count == 0:
            warnings.append(
                f"El DXF original tenía {source_entity_count} entidad(es), pero el resultado "
                "tiene 0 entidades en el espacio modelo."
            )
        return None, warnings

    def _error(self, request: ConversionRequest, message: str) -> ConversionResult:
        return ConversionResult(
            request=request,
            status=ConversionStatus.ERROR,
            engine_name=self.name,
            engine_version=self.version,
            error=message,
        )