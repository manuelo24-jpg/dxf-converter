import json
import logging
import shutil
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from ezdxf.filemanagement import readfile
from ezdxf.lldxf.const import DXFError

from core.models import (
    CadFormat,
    CadVersion,
    ConversionRequest,
    ConversionResult,
    ConversionStatus,
)
from core.paths import get_app_dir, get_resource_path
from engines.acis import explode_regions_in_drawing, find_acis_3d_entities
from engines.dxf import DxfEngine
from engines.filters import strip_reinforcement

logger = logging.getLogger(__name__)
_NO_WINDOW_FLAGS = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0

DWG_TARGET_VERSIONS: tuple[CadVersion, ...] = (
    CadVersion.R14,
    CadVersion.V2000,
    CadVersion.V2004,
    CadVersion.V2007,
    CadVersion.V2010,
    CadVersion.V2013,
    CadVersion.V2018,
)

DWG_ACIS_RESTRICTED_VERSIONS: frozenset[CadVersion] = frozenset(
    {
        CadVersion.V2004,
        CadVersion.V2007,
        CadVersion.V2010,
        CadVersion.V2013,
        CadVersion.V2018,
    }
)

DWG_TO_DXF_DIRECT_VERSIONS: tuple[CadVersion, ...] = (
    CadVersion.R13,
    CadVersion.R14,
    CadVersion.V2000,
    CadVersion.V2004,
    CadVersion.V2007,
    CadVersion.V2010,
    CadVersion.V2013,
    CadVersion.V2018,
)

DXF_TO_DXF_ACADSHARP_VERSIONS: tuple[CadVersion, ...] = (
    CadVersion.R13,
    CadVersion.R14,
)

DEFAULT_EXE_CANDIDATES: tuple[Path, ...] = (
    Path("dwgconv/dwgconv.exe"),
    Path("build_staging/dwgconv/dwgconv.exe"),
    Path("tools/dwgconv/bin/Release/net10.0/win-x64/publish/dwgconv.exe"),
)

DEFAULT_DLL_CANDIDATES: tuple[Path, ...] = (
    Path("tools/dwgconv/bin/Release/net10.0/dwgconv.dll"),
    Path("tools/dwgconv/bin/Debug/net10.0/dwgconv.dll"),
)

DEFAULT_DOTNET_FALLBACKS: tuple[Path, ...] = (
    Path(r"C:\Program Files\dotnet\dotnet.exe"),
)

_NON_GRAPHICAL_NOISE_TOKENS: tuple[str, ...] = (
    "ACDBDETAILVIEWSTYLE",
    "ACDBSECTIONVIEWSTYLE",
    "CELLSTYLEMAP",
    "ACDBASSOCPERSSUBENTMANAGER",
    "ACadSharp.Objects.VisualStyle",
    "ACadSharp.Objects.ProxyObject",
    "ACadSharp.Objects.DimensionAssociation",
    "NonGraphicalObject",
    "Entry without a name found in STYLE",
    "Block record [*Model_Space] not found",
    "Block record [*Paper_Space] not found",
    "does not implement IDxfClassDefined",
)


@dataclass(slots=True)
class _AdapterResponse:
    ok: bool
    source_version: str | None
    target_version: str | None
    acadsharp_version: str
    warnings: list[str]
    error: str | None


class DwgEngine:
    name: str = "acadsharp"
    version: str = "unknown"

    def __init__(
        self,
        dll_path: Path | None = None,
        dxf_engine: DxfEngine | None = None,
    ) -> None:
        self._explicit_dll_path = dll_path
        self._dxf_engine = dxf_engine or DxfEngine()

    def convert(
        self,
        request: ConversionRequest,
        temp_output_path: Path,
    ) -> ConversionResult:
        target_version = request.target_version
        if target_version is None:
            return self._error(request, "DwgEngine requiere especificar target_version.")

        if request.target_format not in (CadFormat.DWG, CadFormat.DXF):
            return self._error(
                request,
                f"Formato de salida no soportado por DwgEngine: {request.target_format}",
            )

        # Ruta de dos pasos: DWG -> DXF moderno temporal -> DXF R12 (ezdxf)
        if request.target_format == CadFormat.DXF and target_version == CadVersion.R12:
            return self._convert_dwg_to_r12(request, temp_output_path)

        # Ruta con preprocesado en DXF (filtro de refuerzo y/o descomposición de REGION)
        needs_explode = request.explode_regions and (
            (
                request.target_format == CadFormat.DWG
                and target_version in DWG_ACIS_RESTRICTED_VERSIONS
            )
            or (
                request.target_format == CadFormat.DXF
                and target_version in DXF_TO_DXF_ACADSHARP_VERSIONS
            )
        )
        if needs_explode or request.ignore_reinforcement:
            return self._convert_with_dxf_preprocessing(
                request=request,
                temp_output_path=temp_output_path,
                target_version=target_version,
                explode_regions=needs_explode,
                ignore_reinforcement=request.ignore_reinforcement,
            )

        return self._run_direct(
            request=request,
            input_path=request.source_path,
            output_path=temp_output_path,
            target_format=request.target_format,
            target_version=target_version,
        )

    @contextmanager
    def temp_dxf_from_dwg(
        self,
        request: ConversionRequest,
        work_dir: Path,
        stem: str,
    ) -> Iterator[tuple[Path, ConversionResult]]:
        intermediate_dxf = work_dir / f"{stem}_intermediate.dxf"
        step1 = self._run_direct(
            request=request,
            input_path=request.source_path,
            output_path=intermediate_dxf,
            target_format=CadFormat.DXF,
            target_version=CadVersion.V2018,
        )
        try:
            yield intermediate_dxf, step1
        finally:
            if intermediate_dxf.exists():
                intermediate_dxf.unlink()

    def _convert_with_dxf_preprocessing(
        self,
        request: ConversionRequest,
        temp_output_path: Path,
        target_version: CadVersion,
        *,
        explode_regions: bool,
        ignore_reinforcement: bool,
    ) -> ConversionResult:
        try:
            source_format = CadFormat.from_path(request.source_path)
        except ValueError as exc:
            return self._error(request, str(exc))

        if source_format == CadFormat.DWG:
            with self.temp_dxf_from_dwg(
                request, temp_output_path.parent, temp_output_path.stem
            ) as (intermediate_dxf, step1):
                if step1.status == ConversionStatus.ERROR:
                    return step1
                return self._preprocess_dxf_and_run_direct(
                    request=request,
                    dxf_to_inspect=intermediate_dxf,
                    temp_output_path=temp_output_path,
                    target_version=target_version,
                    prior_infos=step1.infos,
                    prior_warnings=step1.warnings,
                    explode_regions=explode_regions,
                    ignore_reinforcement=ignore_reinforcement,
                )

        return self._preprocess_dxf_and_run_direct(
            request=request,
            dxf_to_inspect=request.source_path,
            temp_output_path=temp_output_path,
            target_version=target_version,
            prior_infos=[],
            prior_warnings=[],
            explode_regions=explode_regions,
            ignore_reinforcement=ignore_reinforcement,
        )

    def _preprocess_dxf_and_run_direct(
        self,
        *,
        request: ConversionRequest,
        dxf_to_inspect: Path,
        temp_output_path: Path,
        target_version: CadVersion,
        prior_infos: list[str],
        prior_warnings: list[str],
        explode_regions: bool,
        ignore_reinforcement: bool,
    ) -> ConversionResult:
        try:
            doc = readfile(dxf_to_inspect)
        except (OSError, UnicodeError, DXFError) as exc:
            return self._error(
                request,
                f"No se pudo leer el DXF para preprocesado: {exc}",
            )

        preprocessing_infos: list[str] = []
        preprocessing_warnings: list[str] = []
        modified = False

        if ignore_reinforcement:
            filter_result = strip_reinforcement(doc)
            preprocessing_infos.extend(filter_result.infos)
            preprocessing_warnings.extend(filter_result.warnings)
            if filter_result.removed_count > 0:
                modified = True

        if explode_regions:
            acis_3d = find_acis_3d_entities(doc.modelspace())
            if acis_3d:
                summary = ", ".join(f"{etype} ({count})" for etype, count in acis_3d.items())
                return self._error(
                    request,
                    f"El plano contiene entidades ACIS 3D no descomponibles a 2D ({summary}) "
                    f"incompatibles con {request.target_format.value.upper()} "
                    f"{target_version.value}. Usa --version 2000.",
                )

            region_result = explode_regions_in_drawing(doc)
            if region_result.regions_failed > 0:
                return self._error(
                    request,
                    f"No se pudieron descomponer {region_result.regions_failed} entidad(es) "
                    f"REGION a contornos 2D para {request.target_format.value.upper()} "
                    f"{target_version.value}. Usa --version 2000 (AC1015).",
                )
            if region_result.regions_total > 0:
                preprocessing_infos.extend(region_result.infos)
                preprocessing_warnings.extend(region_result.warnings)
                modified = True

        if not modified:
            direct_result = self._run_direct(
                request=request,
                input_path=request.source_path,
                output_path=temp_output_path,
                target_format=request.target_format,
                target_version=target_version,
            )
            if (preprocessing_warnings or preprocessing_infos) and direct_result.status != ConversionStatus.ERROR:
                combined_infos = [*preprocessing_infos, *direct_result.infos]
                combined_warnings = [*preprocessing_warnings, *direct_result.warnings]
                status = ConversionStatus.WARNING if combined_warnings else ConversionStatus.OK
                return ConversionResult(
                    request=request,
                    status=status,
                    engine_name=direct_result.engine_name,
                    engine_version=direct_result.engine_version,
                    infos=combined_infos,
                    warnings=combined_warnings,
                )
            return direct_result

        processed_dxf = temp_output_path.parent / f"{temp_output_path.stem}_preprocessed.dxf"
        try:
            doc.saveas(processed_dxf)
            final_step = self._run_direct(
                request=request,
                input_path=processed_dxf,
                output_path=temp_output_path,
                target_format=request.target_format,
                target_version=target_version,
            )
        finally:
            if processed_dxf.exists():
                processed_dxf.unlink()

        combined_infos = [
            *prior_infos,
            *preprocessing_infos,
            *final_step.infos,
        ]
        combined_warnings = [
            *prior_warnings,
            *preprocessing_warnings,
            *final_step.warnings,
        ]
        if final_step.status == ConversionStatus.ERROR:
            return ConversionResult(
                request=request,
                status=ConversionStatus.ERROR,
                engine_name=final_step.engine_name,
                engine_version=final_step.engine_version,
                infos=combined_infos,
                warnings=combined_warnings,
                error=final_step.error,
            )

        status = ConversionStatus.WARNING if combined_warnings else ConversionStatus.OK
        return ConversionResult(
            request=request,
            status=status,
            engine_name=final_step.engine_name,
            engine_version=final_step.engine_version,
            infos=combined_infos,
            warnings=combined_warnings,
        )

    def _convert_dwg_to_r12(
        self,
        request: ConversionRequest,
        temp_output_path: Path,
    ) -> ConversionResult:
        with self.temp_dxf_from_dwg(
            request, temp_output_path.parent, temp_output_path.stem
        ) as (intermediate_dxf, step1):
            if step1.status == ConversionStatus.ERROR:
                return step1

            dxf_request = ConversionRequest(
                source_path=intermediate_dxf,
                output_dir=request.output_dir,
                target_format=CadFormat.DXF,
                target_version=CadVersion.R12,
                collision_policy=request.collision_policy,
                timeout_seconds=request.timeout_seconds,
                explode_regions=request.explode_regions,
                ignore_reinforcement=request.ignore_reinforcement,
            )
            step2 = self._dxf_engine.convert(dxf_request, temp_output_path)

        combined_infos = [*step1.infos, *step2.infos]
        combined_warnings = [*step1.warnings, *step2.warnings]
        if step2.status == ConversionStatus.ERROR:
            return ConversionResult(
                request=request,
                status=ConversionStatus.ERROR,
                engine_name=f"{self.name}+{self._dxf_engine.name}",
                engine_version=f"{step1.engine_version}+{self._dxf_engine.version}",
                infos=combined_infos,
                warnings=combined_warnings,
                error=step2.error,
            )

        status = ConversionStatus.WARNING if combined_warnings else ConversionStatus.OK
        return ConversionResult(
            request=request,
            status=status,
            engine_name=f"{self.name}+{self._dxf_engine.name}",
            engine_version=f"{step1.engine_version}+{self._dxf_engine.version}",
            infos=combined_infos,
            warnings=combined_warnings,
        )

    def _run_direct(
        self,
        request: ConversionRequest,
        input_path: Path,
        output_path: Path,
        target_format: CadFormat,
        target_version: CadVersion,
    ) -> ConversionResult:
        cmd_prefix, resolve_error = self._resolve_adapter_command()
        if cmd_prefix is None:
            return self._error(request, resolve_error or "No se encontró el adaptador dwgconv.")

        cmd = [
            *cmd_prefix,
            "--input",
            str(input_path),
            "--output",
            str(output_path),
            "--format",
            target_format.value,
            "--version",
            target_version.value,
        ]

        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=request.timeout_seconds,
                check=False,
                creationflags=_NO_WINDOW_FLAGS,
            )
        except subprocess.TimeoutExpired:
            return self._error(
                request,
                f"Tiempo de espera agotado ({request.timeout_seconds}s) ejecutando dwgconv.",
            )
        except OSError as exc:
            return self._error(request, f"No se pudo lanzar dwgconv: {exc}")

        parsed = self._parse_response(proc.stdout)
        if parsed is None:
            stderr_info = proc.stderr.strip() or proc.stdout.strip() or "sin salida"
            return self._error(
                request,
                f"Respuesta inválida de dwgconv (código {proc.returncode}): {stderr_info}",
            )

        self.version = parsed.acadsharp_version
        filtered_warnings, adapter_infos = self._classify_adapter_warnings(parsed.warnings)

        if not parsed.ok or proc.returncode != 0:
            error_msg = parsed.error or proc.stderr.strip() or "Error desconocido en dwgconv."
            return ConversionResult(
                request=request,
                status=ConversionStatus.ERROR,
                engine_name=self.name,
                engine_version=parsed.acadsharp_version,
                infos=adapter_infos,
                warnings=filtered_warnings,
                error=error_msg,
            )

        if not output_path.is_file() or output_path.stat().st_size == 0:
            return ConversionResult(
                request=request,
                status=ConversionStatus.ERROR,
                engine_name=self.name,
                engine_version=parsed.acadsharp_version,
                infos=adapter_infos,
                warnings=filtered_warnings,
                error="dwgconv finalizó correctamente pero el archivo de salida está vacío.",
            )

        status = ConversionStatus.WARNING if filtered_warnings else ConversionStatus.OK
        return ConversionResult(
            request=request,
            status=status,
            engine_name=self.name,
            engine_version=parsed.acadsharp_version,
            infos=adapter_infos,
            warnings=filtered_warnings,
        )

    @classmethod
    def _classify_adapter_warnings(cls, warnings: list[str]) -> tuple[list[str], list[str]]:
        kept_warnings: list[str] = []
        infos: list[str] = []
        for warning in warnings:
            warning_upper = warning.upper()
            if (
                any(token.upper() in warning_upper for token in _NON_GRAPHICAL_NOISE_TOKENS)
                or ("Entry not found " in warning and " for dictionary " in warning)
                or ("XRecord with handle " in warning and " not found" in warning)
                or ("Entity in SortEntitiesTable " in warning and " not found" in warning)
                or ("Reactor with handle " in warning and " not found" in warning)
            ):
                logger.debug("ACadSharp aviso no gráfico filtrado: %s", warning)
            elif "para compatibilidad DWG." in warning:
                cleaned = warning.removeprefix("[Warning] ").strip()
                infos.append(cleaned)
            elif (
                "ACadSharp.Tables.AppId with name " in warning
                and " is not valid for version " in warning
            ):
                cleaned = cls._localize_adapter_message(warning).removeprefix("[Aviso] ").strip()
                infos.append(cleaned)
            else:
                kept_warnings.append(cls._localize_adapter_message(warning))
        return kept_warnings, infos

    @staticmethod
    def _localize_adapter_message(message: str) -> str:
        text = message.strip()
        prefix_map = (
            ("[Warning] ", "[Aviso] "),
            ("[NotImplemented] ", "[No implementado] "),
            ("[NotSupported] ", "[No soportado] "),
        )
        for en_prefix, es_prefix in prefix_map:
            if text.startswith(en_prefix):
                text = es_prefix + text[len(en_prefix) :]
                break

        replacements = (
            ("Entity type ", "Tipo de entidad "),
            ("Object type ", "Tipo de objeto "),
            ("DwgObject ", "Objeto DWG "),
            ("Entity ", "Entidad "),
            ("Error reading ", "Error al leer "),
            ("Error writing ", "Error al escribir "),
            ("Could not ", "No se pudo "),
            ("is not implemented", "no está implementado"),
            ("not implemented", "no implementado"),
            ("is not supported", "no está soportado"),
            ("not supported", "no soportado"),
            ("not found", "no encontrado"),
            ("has been skipped", "se ha omitido"),
            ("for version ", "para la versión "),
            ("in version ", "en la versión "),
        )
        for en_phrase, es_phrase in replacements:
            if en_phrase in text:
                text = text.replace(en_phrase, es_phrase)
        return text

    def _resolve_adapter_command(self) -> tuple[list[str] | None, str | None]:
        exe_path = self._resolve_exe_path()
        if exe_path is not None:
            return [str(exe_path)], None

        if self._explicit_dll_path is not None and self._explicit_dll_path.suffix.lower() == ".exe":
            return None, f"No se encontró el ejecutable dwgconv: {self._explicit_dll_path}"

        dll_path = self._resolve_dll_path()
        if dll_path is None:
            return (
                None,
                (
                    "No se encontró dwgconv.exe ni dwgconv.dll. "
                    "Compila el adaptador con: dotnet build tools/dwgconv"
                ),
            )

        dotnet_bin = self._resolve_dotnet_bin()
        if dotnet_bin is None:
            return None, "No se encontró el ejecutable 'dotnet' en el PATH."

        return [dotnet_bin, str(dll_path)], None

    def _resolve_exe_path(self) -> Path | None:
        if self._explicit_dll_path is not None:
            if (
                self._explicit_dll_path.suffix.lower() == ".exe"
                and self._explicit_dll_path.is_file()
            ):
                return self._explicit_dll_path
            return None

        for rel_path in DEFAULT_EXE_CANDIDATES:
            candidate = get_resource_path(rel_path)
            if candidate.is_file():
                return candidate
        return None

    def _resolve_dll_path(self) -> Path | None:
        if self._explicit_dll_path is not None:
            if self._explicit_dll_path.suffix.lower() == ".exe":
                return None
            return self._explicit_dll_path if self._explicit_dll_path.is_file() else None

        app_dir = get_app_dir()
        for rel_path in DEFAULT_DLL_CANDIDATES:
            candidate = app_dir / rel_path
            if candidate.is_file():
                return candidate
        return None

    @staticmethod
    def _resolve_dotnet_bin() -> str | None:
        found = shutil.which("dotnet")
        if found is not None:
            return found
        for candidate in DEFAULT_DOTNET_FALLBACKS:
            if candidate.is_file():
                return str(candidate)
        return None

    @staticmethod
    def _parse_response(stdout: str) -> _AdapterResponse | None:
        raw = stdout.strip()
        if not raw:
            return None
        last_line = raw.splitlines()[-1]
        try:
            data = json.loads(last_line)
        except json.JSONDecodeError:
            return None

        if not isinstance(data, dict):
            return None

        raw_warnings = data.get("warnings")
        warnings = (
            [str(item) for item in raw_warnings]
            if isinstance(raw_warnings, list)
            else []
        )
        source_ver = data.get("source_version")
        target_ver = data.get("target_version")
        acad_ver = data.get("acadsharp_version")
        err = data.get("error")

        return _AdapterResponse(
            ok=bool(data.get("ok", False)),
            source_version=str(source_ver) if source_ver is not None else None,
            target_version=str(target_ver) if target_ver is not None else None,
            acadsharp_version=str(acad_ver) if acad_ver is not None else "unknown",
            warnings=warnings,
            error=str(err) if err is not None else None,
        )

    def _error(self, request: ConversionRequest, message: str) -> ConversionResult:
        return ConversionResult(
            request=request,
            status=ConversionStatus.ERROR,
            engine_name=self.name,
            engine_version=self.version,
            error=message,
        )
