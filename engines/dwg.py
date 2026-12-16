import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from core.models import (
    CadFormat,
    CadVersion,
    ConversionRequest,
    ConversionResult,
    ConversionStatus,
)
from engines.dxf import DxfEngine

DWG_TARGET_VERSIONS: tuple[CadVersion, ...] = (
    CadVersion.R14,
    CadVersion.V2000,
    CadVersion.V2004,
    CadVersion.V2007,
    CadVersion.V2010,
    CadVersion.V2013,
    CadVersion.V2018,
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

DEFAULT_DLL_CANDIDATES: tuple[Path, ...] = (
    Path("tools/dwgconv/bin/Release/net10.0/dwgconv.dll"),
    Path("tools/dwgconv/bin/Debug/net10.0/dwgconv.dll"),
)

DEFAULT_DOTNET_FALLBACKS: tuple[Path, ...] = (
    Path(r"C:\Program Files\dotnet\dotnet.exe"),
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

        return self._run_direct(
            request=request,
            input_path=request.source_path,
            output_path=temp_output_path,
            target_format=request.target_format,
            target_version=target_version,
        )

    def _convert_dwg_to_r12(
        self,
        request: ConversionRequest,
        temp_output_path: Path,
    ) -> ConversionResult:
        intermediate_dxf = temp_output_path.parent / f"{temp_output_path.stem}_intermediate.dxf"
        step1 = self._run_direct(
            request=request,
            input_path=request.source_path,
            output_path=intermediate_dxf,
            target_format=CadFormat.DXF,
            target_version=CadVersion.V2018,
        )
        if step1.status == ConversionStatus.ERROR:
            return step1

        try:
            dxf_request = ConversionRequest(
                source_path=intermediate_dxf,
                output_dir=request.output_dir,
                target_format=CadFormat.DXF,
                target_version=CadVersion.R12,
                collision_policy=request.collision_policy,
                timeout_seconds=request.timeout_seconds,
            )
            step2 = self._dxf_engine.convert(dxf_request, temp_output_path)
        finally:
            if intermediate_dxf.exists():
                intermediate_dxf.unlink()

        combined_warnings = [*step1.warnings, *step2.warnings]
        if step2.status == ConversionStatus.ERROR:
            return ConversionResult(
                request=request,
                status=ConversionStatus.ERROR,
                engine_name=f"{self.name}+{self._dxf_engine.name}",
                engine_version=f"{step1.engine_version}+{self._dxf_engine.version}",
                warnings=combined_warnings,
                error=step2.error,
            )

        status = ConversionStatus.WARNING if combined_warnings else ConversionStatus.OK
        return ConversionResult(
            request=request,
            status=status,
            engine_name=f"{self.name}+{self._dxf_engine.name}",
            engine_version=f"{step1.engine_version}+{self._dxf_engine.version}",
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
        dll_path = self._resolve_dll_path()
        if dll_path is None:
            return self._error(
                request,
                "No se encontró dwgconv.dll. Compila el adaptador con: dotnet build tools/dwgconv",
            )

        dotnet_bin = self._resolve_dotnet_bin()
        if dotnet_bin is None:
            return self._error(request, "No se encontró el ejecutable 'dotnet' en el PATH.")

        cmd = [
            dotnet_bin,
            str(dll_path),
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

        if not parsed.ok or proc.returncode != 0:
            error_msg = parsed.error or proc.stderr.strip() or "Error desconocido en dwgconv."
            return ConversionResult(
                request=request,
                status=ConversionStatus.ERROR,
                engine_name=self.name,
                engine_version=parsed.acadsharp_version,
                warnings=parsed.warnings,
                error=error_msg,
            )

        if not output_path.is_file() or output_path.stat().st_size == 0:
            return ConversionResult(
                request=request,
                status=ConversionStatus.ERROR,
                engine_name=self.name,
                engine_version=parsed.acadsharp_version,
                warnings=parsed.warnings,
                error="dwgconv finalizó correctamente pero el archivo de salida está vacío.",
            )

        status = ConversionStatus.WARNING if parsed.warnings else ConversionStatus.OK
        return ConversionResult(
            request=request,
            status=status,
            engine_name=self.name,
            engine_version=parsed.acadsharp_version,
            warnings=parsed.warnings,
        )

    def _resolve_dll_path(self) -> Path | None:
        if self._explicit_dll_path is not None:
            return self._explicit_dll_path if self._explicit_dll_path.is_file() else None

        project_root = Path(__file__).resolve().parent.parent
        for rel_path in DEFAULT_DLL_CANDIDATES:
            candidate = project_root / rel_path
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
