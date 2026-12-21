import logging
import shutil
import tempfile
import time
from pathlib import Path

from core.models import (
    CadFormat,
    CollisionPolicy,
    ConversionRequest,
    ConversionResult,
    ConversionStatus,
)
from core.registry import RouteRegistry
from core.validation import validate_dxf_output

logger = logging.getLogger(__name__)


class Converter:
    def __init__(
        self,
        registry: RouteRegistry,
        *,
        enable_validation: bool = True,
        bbox_rel_tolerance: float = 1e-3,
    ) -> None:
        self._registry = registry
        self._enable_validation = enable_validation
        self._bbox_rel_tolerance = bbox_rel_tolerance

    def convert(self, request: ConversionRequest) -> ConversionResult:
        start = time.perf_counter()

        if not request.source_path.is_file():
            return self._error(request, f"Archivo no encontrado: {request.source_path}", start)

        try:
            source_format = CadFormat.from_path(request.source_path)
        except ValueError as exc:
            return self._error(request, str(exc), start)

        if request.target_format in (CadFormat.DXF, CadFormat.DWG) and request.target_version is None:
            return self._error(
                request,
                f"El formato de salida '{request.target_format}' requiere especificar target_version.",
                start,
            )

        engine = self._registry.resolve(
            source_format=source_format,
            target_format=request.target_format,
            target_version=request.target_version,
        )
        if engine is None:
            return self._error(
                request,
                f"Ruta no soportada: {source_format} -> {request.target_format} ({request.target_version})",
                start,
            )

        final_path = self._resolve_output_path(request)
        if final_path is None:
            return ConversionResult(
                request=request,
                status=ConversionStatus.WARNING,
                engine_name=engine.name,
                engine_version=engine.version,
                duration_seconds=time.perf_counter() - start,
                warnings=["Archivo omitido por política de colisiones (skip)."],
            )

        try:
            with tempfile.TemporaryDirectory(prefix="cadconv_") as tmp_dir:
                temp_output = Path(tmp_dir) / final_path.name
                result = engine.convert(request, temp_output)

                if result.status == ConversionStatus.ERROR:
                    result.duration_seconds = time.perf_counter() - start
                    return result

                if not temp_output.is_file():
                    return self._error(
                        request,
                        f"El motor '{engine.name}' terminó sin generar archivo de salida.",
                        start,
                        engine_name=engine.name,
                        engine_version=engine.version,
                    )

                if self._enable_validation and request.target_format == CadFormat.DXF:
                    validation = validate_dxf_output(
                        source_path=request.source_path,
                        output_path=temp_output,
                        target_version=request.target_version,
                        bbox_rel_tolerance=self._bbox_rel_tolerance,
                        prior_warnings=result.warnings,
                        ignore_reinforcement=request.ignore_reinforcement,
                        explode_regions=request.explode_regions,
                    )
                    if validation.status == ConversionStatus.ERROR:
                        return ConversionResult(
                            request=request,
                            status=ConversionStatus.ERROR,
                            engine_name=result.engine_name or engine.name,
                            engine_version=result.engine_version or engine.version,
                            duration_seconds=time.perf_counter() - start,
                            infos=list(result.infos),
                            warnings=[*result.warnings, *validation.warnings],
                            error=validation.error,
                        )
                    if validation.warnings:
                        result.warnings.extend(validation.warnings)
                        if result.status == ConversionStatus.OK:
                            result.status = ConversionStatus.WARNING

                final_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(temp_output), str(final_path))
                result.output_path = final_path
                result.duration_seconds = time.perf_counter() - start
                logger.info(
                    "Conversión [%s] %s -> %s en %.2fs",
                    result.status,
                    request.source_path.name,
                    final_path.name,
                    result.duration_seconds,
                )
                return result
        except Exception as exc:
            logger.exception("Error inesperado convirtiendo %s", request.source_path)
            return self._error(
                request,
                f"Error inesperado: {exc}",
                start,
                engine_name=engine.name,
                engine_version=engine.version,
            )

    def _resolve_output_path(self, request: ConversionRequest) -> Path | None:
        base_name = f"{request.source_path.stem}.{request.target_format.value}"
        candidate = request.output_dir / base_name
        source_resolved = request.source_path.resolve()

        if candidate.resolve() == source_resolved:
            return self._next_available_path(request.output_dir, request.source_path.stem, request.target_format.value)

        if not candidate.exists():
            return candidate

        if request.collision_policy == CollisionPolicy.SKIP:
            return None
        if request.collision_policy == CollisionPolicy.OVERWRITE:
            return candidate

        return self._next_available_path(request.output_dir, request.source_path.stem, request.target_format.value)

    @staticmethod
    def _next_available_path(output_dir: Path, stem: str, ext: str) -> Path:
        index = 1
        while True:
            candidate = output_dir / f"{stem}_{index}.{ext}"
            if not candidate.exists():
                return candidate
            index += 1

    @staticmethod
    def _error(
        request: ConversionRequest,
        message: str,
        start: float,
        engine_name: str = "",
        engine_version: str = "",
    ) -> ConversionResult:
        return ConversionResult(
            request=request,
            status=ConversionStatus.ERROR,
            engine_name=engine_name,
            engine_version=engine_version,
            duration_seconds=time.perf_counter() - start,
            error=message,
        )