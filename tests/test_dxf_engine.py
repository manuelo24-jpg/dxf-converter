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


def test_dxf_region_to_r12_warns_on_unsupported_entity_and_loss(tmp_path: Path) -> None:
    source = tmp_path / "region.dxf"
    doc = new_dxf(dxfversion="R2000")
    region = doc.modelspace().add_region()
    region.sat = ["700 0 1 0"]
    doc.saveas(source)

    converter = _build_converter()
    request = ConversionRequest(
        source_path=source,
        output_dir=tmp_path / "out",
        target_format=CadFormat.DXF,
        target_version=CadVersion.R12,
    )

    result = converter.convert(request)

    assert result.status == ConversionStatus.WARNING
    assert any("REGION" in warning for warning in result.warnings)
    assert any("0 entidades" in warning for warning in result.warnings)


def test_dxf_region_to_r12_with_explode_generates_2d_geometry(tmp_path: Path) -> None:
    source = tmp_path / "region_r12.dxf"
    doc = new_dxf(dxfversion="R2000")
    doc.layers.add("PERFIL")
    region = doc.modelspace().add_region(dxfattribs={"layer": "PERFIL"})
    region.sat = [
        "400 18 1 0",
        "10 test_suite 10 test_acis 0",
        "1 1e-006 1e-010",
        "body $-1 $1 $-1 $-1 #",
        "lump $-1 $-1 $2 $0 #",
        "shell $-1 $-1 $-1 $3 $-1 $1 #",
        "face $-1 $-1 $4 $2 $-1 $5 forward double out #",
        "loop $-1 $-1 $6 $3 #",
        "plane-surface $-1 0 0 0 0 0 1 1 0 0 forward_v I I I I #",
        "coedge $-1 $6 $6 $-1 $7 forward $4 $-1 #",
        "edge $-1 $8 $9 $6 $12 forward #",
        "vertex $-1 $7 $14 #",
        "vertex $-1 $7 $15 #",
        "edge $-1 $9 $11 $6 $13 forward #",
        "vertex $-1 $10 $16 #",
        "straight-curve $-1 0 0 0 1 0 0 I I #",
        "straight-curve $-1 20 0 0 0 1 0 I I #",
        "point $-1 0 0 0 #",
        "point $-1 20 0 0 #",
        "point $-1 20 10 0 #",
        "End-of-ACIS-data",
    ]
    doc.saveas(source)

    converter = _build_converter()
    result = converter.convert(
        ConversionRequest(
            source_path=source,
            output_dir=tmp_path / "out",
            target_format=CadFormat.DXF,
            target_version=CadVersion.R12,
            explode_regions=True,
        )
    )

    assert result.status == ConversionStatus.WARNING
    assert result.output_path is not None
    assert any("REGION" in warning for warning in result.warnings)
    info = inspect_dxf(result.output_path)
    assert info.dxf_version == CadVersion.R12.value
    assert info.entity_count == 2
    assert info.entity_types == {"LINE": 2}