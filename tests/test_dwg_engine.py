from pathlib import Path

from ezdxf.filemanagement import new as new_dxf

from core.converter import Converter
from core.models import CadFormat, CadVersion, ConversionRequest, ConversionStatus
from engines.dxf import inspect_dxf
from main import build_registry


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


def test_dxf_to_dwg_to_dxf_roundtrip(tmp_path: Path) -> None:
    source_dxf = tmp_path / "pieza.dxf"
    _create_sample_dxf(source_dxf, version="R2018")

    converter = Converter(build_registry())

    to_dwg = converter.convert(
        ConversionRequest(
            source_path=source_dxf,
            output_dir=tmp_path / "dwg_out",
            target_format=CadFormat.DWG,
            target_version=CadVersion.V2018,
        )
    )
    assert to_dwg.status in (ConversionStatus.OK, ConversionStatus.WARNING)
    assert to_dwg.output_path is not None
    assert to_dwg.output_path.suffix == ".dwg"
    assert to_dwg.output_path.stat().st_size > 0

    back_to_dxf = converter.convert(
        ConversionRequest(
            source_path=to_dwg.output_path,
            output_dir=tmp_path / "dxf_out",
            target_format=CadFormat.DXF,
            target_version=CadVersion.V2018,
        )
    )
    assert back_to_dxf.status in (ConversionStatus.OK, ConversionStatus.WARNING)
    assert back_to_dxf.output_path is not None
    info = inspect_dxf(back_to_dxf.output_path)
    assert info.dxf_version == CadVersion.V2018.value
    assert info.entity_count == 3
    assert info.entity_types == {"LINE": 1, "CIRCLE": 1, "ARC": 1}


def test_dwg_to_dxf_r12_two_step(tmp_path: Path) -> None:
    source_dxf = tmp_path / "pieza_r12.dxf"
    _create_sample_dxf(source_dxf, version="R2018", with_spline=True)

    converter = Converter(build_registry())

    to_dwg = converter.convert(
        ConversionRequest(
            source_path=source_dxf,
            output_dir=tmp_path / "dwg_out",
            target_format=CadFormat.DWG,
            target_version=CadVersion.V2018,
        )
    )
    assert to_dwg.status in (ConversionStatus.OK, ConversionStatus.WARNING)
    assert to_dwg.output_path is not None

    to_r12 = converter.convert(
        ConversionRequest(
            source_path=to_dwg.output_path,
            output_dir=tmp_path / "r12_out",
            target_format=CadFormat.DXF,
            target_version=CadVersion.R12,
        )
    )
    assert to_r12.status == ConversionStatus.WARNING
    assert to_r12.output_path is not None
    assert to_r12.output_path.suffix == ".dxf"
    assert any("SPLINE" in warning for warning in to_r12.warnings)
    info = inspect_dxf(to_r12.output_path)
    assert info.dxf_version == CadVersion.R12.value


def test_dxf_to_dxf_r14_via_acadsharp(tmp_path: Path) -> None:
    source_dxf = tmp_path / "pieza_r14.dxf"
    _create_sample_dxf(source_dxf, version="R2018")

    converter = Converter(build_registry())

    result = converter.convert(
        ConversionRequest(
            source_path=source_dxf,
            output_dir=tmp_path / "r14_out",
            target_format=CadFormat.DXF,
            target_version=CadVersion.R14,
        )
    )
    assert result.status in (ConversionStatus.OK, ConversionStatus.WARNING)
    assert result.output_path is not None
    assert result.engine_name == "acadsharp"
    content_head = result.output_path.read_text(encoding="utf-8", errors="ignore")[:2048]
    assert CadVersion.R14.value in content_head


def test_corrupt_dwg_returns_error(tmp_path: Path) -> None:
    corrupt_dwg = tmp_path / "roto.dwg"
    corrupt_dwg.write_bytes(b"esto no es un archivo dwg valido")

    converter = Converter(build_registry())

    result = converter.convert(
        ConversionRequest(
            source_path=corrupt_dwg,
            output_dir=tmp_path / "out",
            target_format=CadFormat.DXF,
            target_version=CadVersion.V2018,
        )
    )
    assert result.status == ConversionStatus.ERROR
    assert result.error is not None
