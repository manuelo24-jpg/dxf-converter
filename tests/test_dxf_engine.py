from pathlib import Path

from ezdxf.filemanagement import new as new_dxf

from core.converter import Converter
from core.models import CadFormat, CadVersion, ConversionRequest, ConversionStatus
from core.registry import RouteRegistry
from engines.dxf import DXF_SUPPORTED_TARGET_VERSIONS, DxfEngine, inspect_dxf


def _build_converter() -> Converter:
    registry = RouteRegistry()
    engine = DxfEngine()
    for version in DXF_SUPPORTED_TARGET_VERSIONS:
        registry.register(CadFormat.DXF, CadFormat.DXF, engine, version)
    return Converter(registry)


def _create_sample_dxf(path: Path, version: str = "R2018", with_spline: bool = False) -> None:
    doc = new_dxf(dxfversion=version)
    doc.layers.add("CORTE")
    msp = doc.modelspace()
    msp.add_line((0, 0), (100, 0), dxfattribs={"layer": "CORTE"})
    msp.add_circle((50, 25), radius=10, dxfattribs={"layer": "CORTE"})
    msp.add_arc((0, 0), radius=20, start_angle=0, end_angle=90)
    if with_spline:
        msp.add_spline([(0, 0), (10, 20), (30, 15), (40, 0)])
    doc.saveas(path)


def test_dxf_to_modern_preserves_entities_and_version(tmp_path: Path) -> None:
    source = tmp_path / "pieza.dxf"
    _create_sample_dxf(source, version="R2000")

    converter = _build_converter()
    request = ConversionRequest(
        source_path=source,
        output_dir=tmp_path / "out",
        target_format=CadFormat.DXF,
        target_version=CadVersion.V2018,
    )

    result = converter.convert(request)

    assert result.status == ConversionStatus.OK
    assert result.output_path is not None
    info = inspect_dxf(result.output_path)
    assert info.dxf_version == CadVersion.V2018.value
    assert info.entity_count == 3
    assert info.entity_types == {"LINE": 1, "CIRCLE": 1, "ARC": 1}


def test_dxf_to_r12_converts_and_warns_on_spline(tmp_path: Path) -> None:
    source = tmp_path / "pieza_curva.dxf"
    _create_sample_dxf(source, version="R2018", with_spline=True)

    converter = _build_converter()
    request = ConversionRequest(
        source_path=source,
        output_dir=tmp_path / "out",
        target_format=CadFormat.DXF,
        target_version=CadVersion.R12,
    )

    result = converter.convert(request)

    assert result.status == ConversionStatus.WARNING
    assert result.output_path is not None
    assert result.output_path.suffix == ".dxf"
    assert any("SPLINE" in warning for warning in result.warnings)
    info = inspect_dxf(result.output_path)
    assert info.dxf_version == CadVersion.R12.value


def test_corrupt_dxf_returns_error(tmp_path: Path) -> None:
    source = tmp_path / "roto.dxf"
    source.write_text("esto no es un dxf valido", encoding="utf-8")

    converter = _build_converter()
    request = ConversionRequest(
        source_path=source,
        output_dir=tmp_path / "out",
        target_format=CadFormat.DXF,
        target_version=CadVersion.R12,
    )

    result = converter.convert(request)

    assert result.status == ConversionStatus.ERROR
    assert result.error is not None