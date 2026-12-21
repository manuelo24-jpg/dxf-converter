import shutil
import subprocess
import sys
from dataclasses import dataclass
from importlib.metadata import version as pkg_version
from pathlib import Path

from ezdxf.addons.drawing.config import BackgroundPolicy, ColorPolicy, Configuration
from ezdxf.addons.drawing.frontend import Frontend
from ezdxf.addons.drawing.layout import Margins, Page, Settings, Units
from ezdxf.addons.drawing.properties import RenderContext
from ezdxf.addons.drawing.svg import SVGBackend
from ezdxf.filemanagement import readfile
from ezdxf.lldxf.const import DXFError

from core.models import (
    CadFormat,
    ConversionRequest,
    ConversionResult,
    ConversionStatus,
)
from engines.acis import extract_region_edges_to_msp, find_acis_3d_entities
from engines.dwg import DwgEngine
from engines.emf_gdi import export_document_to_emf_gdi
from engines.filters import strip_reinforcement

_NO_WINDOW_FLAGS = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
_INKSCAPE_MISSING_ERROR = (
    "No se encontró Inkscape CLI (inkscape.com) en PATH ni en Program Files. "
    "Instala Inkscape para exportar a EMF."
)

DEFAULT_INKSCAPE_CANDIDATES: tuple[Path, ...] = (
    Path(r"C:\Program Files\Inkscape\bin\inkscape.com"),
    Path(r"C:\Program Files (x86)\Inkscape\bin\inkscape.com"),
)


@dataclass(slots=True)
class EmfOptions:
    margin_mm: float = 2.0
    scale: float = 1.0
    fit_page: bool = False
    background_policy: BackgroundPolicy = BackgroundPolicy.WHITE
    color_policy: ColorPolicy = ColorPolicy.BLACK


class EmfEngine:
    name: str = "ezdxf+inkscape"
    version: str = f"ezdxf-{pkg_version('ezdxf')}"

    def __init__(
        self,
        inkscape_path: Path | None = None,
        dwg_engine: DwgEngine | None = None,
        options: EmfOptions | None = None,
    ) -> None:
        self._explicit_inkscape_path = inkscape_path
        self._dwg_engine = dwg_engine or DwgEngine()
        self._options = options or EmfOptions()

    def convert(
        self,
        request: ConversionRequest,
        temp_output_path: Path,
    ) -> ConversionResult:
        if request.target_format != CadFormat.EMF:
            return self._error(
                request,
                f"EmfEngine solo soporta salida EMF, recibido: {request.target_format}",
            )

        try:
            source_format = CadFormat.from_path(request.source_path)
        except ValueError as exc:
            return self._error(request, str(exc))

        if source_format == CadFormat.DWG:
            return self._convert_dwg_to_emf(request, temp_output_path)

        if source_format == CadFormat.DXF:
            return self._convert_dxf_to_emf(
                request=request,
                dxf_path=request.source_path,
                temp_output_path=temp_output_path,
            )

        return self._error(
            request,
            f"Formato de entrada no soportado por EmfEngine: {source_format}",
        )

    def _convert_dwg_to_emf(
        self,
        request: ConversionRequest,
        temp_output_path: Path,
    ) -> ConversionResult:
        if self._resolve_inkscape_path() is None and sys.platform != "win32":
            return self._error(request, _INKSCAPE_MISSING_ERROR)

        with self._dwg_engine.temp_dxf_from_dwg(
            request, temp_output_path.parent, temp_output_path.stem
        ) as (intermediate_dxf, step1):
            if step1.status == ConversionStatus.ERROR:
                return step1

            step2 = self._convert_dxf_to_emf(
                request=request,
                dxf_path=intermediate_dxf,
                temp_output_path=temp_output_path,
            )

        combined_infos = [*step1.infos, *step2.infos]
        combined_warnings = [*step1.warnings, *step2.warnings]
        engine_name = f"{self._dwg_engine.name}+{self.name}"
        engine_version = f"{step1.engine_version}+{step2.engine_version}"

        if step2.status == ConversionStatus.ERROR:
            return ConversionResult(
                request=request,
                status=ConversionStatus.ERROR,
                engine_name=engine_name,
                engine_version=engine_version,
                infos=combined_infos,
                warnings=combined_warnings,
                error=step2.error,
            )

        status = ConversionStatus.WARNING if combined_warnings else ConversionStatus.OK
        return ConversionResult(
            request=request,
            status=status,
            engine_name=f"{self._dwg_engine.name}+{step2.engine_name}",
            engine_version=engine_version,
            infos=combined_infos,
            warnings=combined_warnings,
        )

    def _convert_dxf_to_emf(
        self,
        request: ConversionRequest,
        dxf_path: Path,
        temp_output_path: Path,
    ) -> ConversionResult:
        inkscape_bin = self._resolve_inkscape_path()
        if inkscape_bin is None:
            if sys.platform != "win32":
                return self._error(request, _INKSCAPE_MISSING_ERROR)
            return self._convert_dxf_to_emf_native(request, dxf_path, temp_output_path)

        infos: list[str] = []
        warnings: list[str] = []
        svg_path = temp_output_path.parent / f"{temp_output_path.stem}_render.svg"

        try:
            svg_warnings, svg_infos = self._render_dxf_to_svg(
                dxf_path,
                svg_path,
                ignore_reinforcement=request.ignore_reinforcement,
            )
            infos.extend(svg_infos)
            warnings.extend(svg_warnings)
        except (OSError, UnicodeError, DXFError, ValueError) as exc:
            return self._error(request, f"Error al renderizar DXF a SVG: {exc}")

        try:
            proc_error = self._export_svg_to_emf(
                inkscape_bin=inkscape_bin,
                svg_path=svg_path,
                emf_path=temp_output_path,
                timeout_seconds=request.timeout_seconds,
            )
        finally:
            if svg_path.exists():
                svg_path.unlink()

        if proc_error is not None:
            return self._error(request, proc_error)

        if not self._is_valid_emf(temp_output_path):
            return self._error(
                request,
                "Inkscape finalizó pero el archivo EMF generado está vacío o no tiene cabecera EMF válida.",
            )

        status = ConversionStatus.WARNING if warnings else ConversionStatus.OK
        return ConversionResult(
            request=request,
            status=status,
            engine_name=self.name,
            engine_version=self.version,
            infos=infos,
            warnings=warnings,
        )

    def _convert_dxf_to_emf_native(
        self,
        request: ConversionRequest,
        dxf_path: Path,
        temp_output_path: Path,
    ) -> ConversionResult:
        infos: list[str] = []
        warnings: list[str] = []
        try:
            doc = readfile(dxf_path)
            if request.ignore_reinforcement:
                filter_result = strip_reinforcement(doc)
                infos.extend(filter_result.infos)
                warnings.extend(filter_result.warnings)
            msp = doc.modelspace()
            if len(msp) == 0:
                warnings.append(
                    "El espacio modelo del DXF está vacío; el EMF generado no contendrá geometría."
                )
            else:
                region_result = extract_region_edges_to_msp(msp, remove_regions=False)
                infos.extend(region_result.infos)
                warnings.extend(region_result.warnings)

                acis_3d = find_acis_3d_entities(msp)
                if acis_3d:
                    summary = ", ".join(f"{etype} ({count})" for etype, count in acis_3d.items())
                    warnings.append(
                        f"Entidades ACIS/3D no renderizables a EMF por ezdxf: {summary}."
                    )

            has_geometry = export_document_to_emf_gdi(
                doc,
                temp_output_path,
                margin_mm=self._options.margin_mm,
                scale=self._options.scale,
                background_policy=self._options.background_policy,
                color_policy=self._options.color_policy,
            )
            if not has_geometry and not warnings:
                warnings.append(
                    "El DXF no contiene geometría visible (espacio modelo vacío); se generó un EMF en blanco."
                )
        except (OSError, UnicodeError, DXFError, ValueError, RuntimeError) as exc:
            return self._error(request, f"Error al exportar EMF nativo (GDI32): {exc}")

        if not self._is_valid_emf(temp_output_path):
            return self._error(
                request,
                "El archivo EMF nativo generado está vacío o no tiene cabecera EMF válida.",
            )

        status = ConversionStatus.WARNING if warnings else ConversionStatus.OK
        return ConversionResult(
            request=request,
            status=status,
            engine_name="ezdxf+gdi32",
            engine_version=self.version,
            infos=infos,
            warnings=warnings,
        )

    def _render_dxf_to_svg(
        self,
        dxf_path: Path,
        svg_path: Path,
        *,
        ignore_reinforcement: bool = False,
    ) -> tuple[list[str], list[str]]:
        doc = readfile(dxf_path)
        infos: list[str] = []
        warnings: list[str] = []
        if ignore_reinforcement:
            filter_result = strip_reinforcement(doc)
            infos.extend(filter_result.infos)
            warnings.extend(filter_result.warnings)
        msp = doc.modelspace()

        if len(msp) == 0:
            warnings.append(
                "El espacio modelo del DXF está vacío; el EMF generado no contendrá geometría."
            )
        else:
            region_result = extract_region_edges_to_msp(msp, remove_regions=False)
            infos.extend(region_result.infos)
            warnings.extend(region_result.warnings)

            acis_3d = find_acis_3d_entities(msp)
            if acis_3d:
                summary = ", ".join(f"{etype} ({count})" for etype, count in acis_3d.items())
                warnings.append(
                    f"Entidades ACIS/3D no renderizables a SVG/EMF por ezdxf: {summary}."
                )

        context = RenderContext(doc)
        backend = SVGBackend()
        config = Configuration(
            background_policy=self._options.background_policy,
            color_policy=self._options.color_policy,
        )
        frontend = Frontend(context, backend, config=config)
        frontend.draw_layout(msp)

        page = Page(
            0,
            0,
            Units.mm,
            margins=Margins.all(self._options.margin_mm),
        )
        settings = Settings(
            scale=self._options.scale,
            fit_page=self._options.fit_page,
        )
        try:
            svg_text = backend.get_string(page, settings=settings)
        except ValueError as exc:
            if "empty bounding box" not in str(exc).lower():
                raise
            if not warnings:
                warnings.append(
                    "El DXF no contiene geometría visible (espacio modelo vacío); se generó un EMF en blanco."
                )
            svg_text = (
                '<svg xmlns="http://www.w3.org/2000/svg" '
                'width="100mm" height="100mm" viewBox="0 0 100 100"></svg>'
            )

        svg_path.write_text(svg_text, encoding="utf-8")
        return warnings, infos

    def has_inkscape(self) -> bool:
        """Indica si el ejecutable CLI de Inkscape está disponible en el sistema."""
        return self._resolve_inkscape_path() is not None

    def export_emf_to_svg(
        self,
        emf_path: Path,
        svg_path: Path,
        *,
        timeout_seconds: float = 30.0,
    ) -> str | None:
        if not self._is_valid_emf(emf_path):
            return "El archivo EMF no es válido o está corrupto."

        inkscape_bin = self._resolve_inkscape_path()
        if inkscape_bin is None:
            return "No se encontró Inkscape para previsualizar archivos EMF."

        cmd = [
            inkscape_bin,
            str(emf_path),
            "--export-type=svg",
            "--export-plain-svg",
            f"--export-filename={svg_path}",
        ]
        return self._run_inkscape(cmd, timeout_seconds)

    @classmethod
    def _export_svg_to_emf(
        cls,
        inkscape_bin: str,
        svg_path: Path,
        emf_path: Path,
        timeout_seconds: float,
    ) -> str | None:
        cmd = [
            inkscape_bin,
            str(svg_path),
            "--export-type=emf",
            f"--export-filename={emf_path}",
        ]
        return cls._run_inkscape(cmd, timeout_seconds)

    @staticmethod
    def _run_inkscape(cmd: list[str], timeout_seconds: float) -> str | None:
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_seconds,
                check=False,
                creationflags=_NO_WINDOW_FLAGS,
            )
        except subprocess.TimeoutExpired:
            return f"Tiempo de espera agotado ({timeout_seconds}s) ejecutando Inkscape."
        except OSError as exc:
            return f"No se pudo lanzar Inkscape: {exc}"

        if proc.returncode != 0:
            details = proc.stderr.strip() or proc.stdout.strip() or "sin detalles"
            return f"Inkscape falló (código {proc.returncode}): {details}"
        return None

    def _resolve_inkscape_path(self) -> str | None:
        if self._explicit_inkscape_path is not None:
            return (
                str(self._explicit_inkscape_path)
                if self._explicit_inkscape_path.is_file()
                else None
            )

        found_com = shutil.which("inkscape.com")
        if found_com is not None:
            return found_com

        for candidate in DEFAULT_INKSCAPE_CANDIDATES:
            if candidate.is_file():
                return str(candidate)

        return shutil.which("inkscape")

    @staticmethod
    def is_valid_emf(path: Path) -> bool:
        if not path.is_file() or path.stat().st_size < 44:
            return False
        with path.open("rb") as fh:
            header = fh.read(44)
        return header[:4] == b"\x01\x00\x00\x00" and header[40:44] == b" EMF"

    _is_valid_emf = is_valid_emf

    def _error(self, request: ConversionRequest, message: str) -> ConversionResult:
        return ConversionResult(
            request=request,
            status=ConversionStatus.ERROR,
            engine_name=self.name,
            engine_version=self.version,
            error=message,
        )
