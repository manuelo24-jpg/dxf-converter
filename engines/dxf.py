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

        warnings: list[str] = []
        source_version = doc.dxfversion

        try:
            if target_version == CadVersion.R12:
                warnings.extend(self._check_r12_simplifications(doc))
                r12export.saveas(doc, temp_output_path)
            else:
                if source_version > target_version.value:
                    warnings.append(
                        f"Descenso de versión DXF ({source_version} -> "
                        f"{target_version.value}) con ezdxf; verificar en el "
                        "programa receptor."
                    )
                if doc.dxfversion != target_version.value:
                    doc.dxfversion = target_version.value
                doc.saveas(temp_output_path)
        except (OSError, DXFError, ValueError) as exc:
            return self._error(request, f"Error al escribir DXF ({target_version}): {exc}")

        validation_error = self._verify_output(temp_output_path, target_version)
        if validation_error is not None:
            return self._error(request, validation_error)

        status = ConversionStatus.WARNING if warnings else ConversionStatus.OK
        return ConversionResult(
            request=request,
            status=status,
            engine_name=self.name,
            engine_version=self.version,
            warnings=warnings,
        )

    @staticmethod
    def _check_r12_simplifications(doc: Drawing) -> list[str]:
        counts = Counter(
            entity.dxftype()
            for entity in doc.modelspace()
            if entity.dxftype() in R12_SIMPLIFIED_ENTITIES
        )
        if not counts:
            return []
        summary = ", ".join(
            f"{etype} ({count})" for etype, count in sorted(counts.items())
        )
        msg = (
            "Exportación R12 simplifica o explota entidades no nativas de R12: "
            f"{summary}."
        )
        return [msg]

    @staticmethod
    def _verify_output(output_path: Path, expected_version: CadVersion) -> str | None:
        try:
            reloaded = readfile(output_path)
        except (OSError, UnicodeError, DXFError) as exc:
            return f"El DXF generado no se pudo reabrir para validación: {exc}"

        if reloaded.dxfversion != expected_version.value:
            return (
                f"Versión generada ({reloaded.dxfversion}) distinta de la "
                f"solicitada ({expected_version.value})."
            )
        return None

    def _error(self, request: ConversionRequest, message: str) -> ConversionResult:
        return ConversionResult(
            request=request,
            status=ConversionStatus.ERROR,
            engine_name=self.name,
            engine_version=self.version,
            error=message,
        )