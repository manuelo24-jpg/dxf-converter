from pathlib import Path

from core.converter import Converter
from core.models import (
    CadFormat,
    CadVersion,
    CollisionPolicy,
    ConversionRequest,
    ConversionResult,
    ConversionStatus,
)
from core.registry import RouteRegistry


class FakeEngine:
    name = "fake"
    version = "0.1"

    def convert(self, request: ConversionRequest, temp_output_path: Path) -> ConversionResult:
        temp_output_path.write_text("contenido convertido", encoding="utf-8")
        return ConversionResult(
            request=request,
            status=ConversionStatus.OK,
            engine_name=self.name,
            engine_version=self.version,
        )


def test_conversion_creates_output_and_protects_original(tmp_path: Path) -> None:
    source = tmp_path / "pieza.dxf"
    source.write_text("original", encoding="utf-8")

    registry = RouteRegistry()
    registry.register(CadFormat.DXF, CadFormat.DXF, FakeEngine(), CadVersion.R12)
    converter = Converter(registry, enable_validation=False)

    request = ConversionRequest(
        source_path=source,
        output_dir=tmp_path,  # Misma carpeta que el original
        target_format=CadFormat.DXF,
        target_version=CadVersion.R12,
        collision_policy=CollisionPolicy.OVERWRITE,
    )

    result = converter.convert(request)

    assert result.status == ConversionStatus.OK
    assert result.output_path is not None
    assert result.output_path != source
    assert result.output_path.name == "pieza_1.dxf"
    assert source.read_text(encoding="utf-8") == "original"


def test_unsupported_route_returns_error(tmp_path: Path) -> None:
    source = tmp_path / "pieza.dwg"
    source.write_bytes(b"fake")

    converter = Converter(RouteRegistry())
    request = ConversionRequest(
        source_path=source,
        output_dir=tmp_path / "out",
        target_format=CadFormat.EMF,
    )

    result = converter.convert(request)

    assert result.status == ConversionStatus.ERROR
    assert result.error is not None