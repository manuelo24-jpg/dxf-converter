from pathlib import Path

import pytest
from ezdxf.filemanagement import new as new_dxf

from core.converter import Converter
from core.models import CadFormat, CadVersion, ConversionRequest, ConversionStatus
from core.registry import RouteRegistry
from engines.dwg import DWG_TARGET_VERSIONS, DwgEngine
from engines.dxf import DxfEngine
from engines.emf import EmfEngine


def _build_converter() -> Converter:
    registry = RouteRegistry()
    dxf_engine = DxfEngine()
    dwg_engine = DwgEngine(dxf_engine=dxf_engine)
    emf_engine = EmfEngine(dwg_engine=dwg_engine)

    for version in DWG_TARGET_VERSIONS:
        registry.register(CadFormat.DXF, CadFormat.DWG, dwg_engine, version)
    registry.register(CadFormat.DXF, CadFormat.EMF, emf_engine, None)
    registry.register(CadFormat.DWG, CadFormat.EMF, emf_engine, None)

    return Converter(registry)


def _create_sample_dxf(path: Path) -> None:
    doc = new_dxf(dxfversion="R2018")
    msp = doc.modelspace()
    msp.add_line((0, 0), (100, 0))
    msp.add_line((100, 0), (100, 50))
    msp.add_line((100, 50), (0, 50))
    msp.add_line((0, 50), (0, 0))
    msp.add_circle((50, 25), radius=10)
    doc.saveas(path)


def test_dxf_to_emf_generates_valid_emf(tmp_path: Path) -> None:
    source = tmp_path / "pieza.dxf"
    _create_sample_dxf(source)

    converter = _build_converter()
    result = converter.convert(
        ConversionRequest(
            source_path=source,
            output_dir=tmp_path / "out",
            target_format=CadFormat.EMF,
        )
    )

    assert result.status == ConversionStatus.OK
    assert result.output_path is not None
    assert result.output_path.suffix == ".emf"
    data = result.output_path.read_bytes()
    assert data[:4] == b"\x01\x00\x00\x00"
    assert data[40:44] == b" EMF"


def test_dwg_to_emf_generates_valid_emf(tmp_path: Path) -> None:
    source_dxf = tmp_path / "pieza.dxf"
    _create_sample_dxf(source_dxf)

    converter = _build_converter()
    out_dir = tmp_path / "out"

    dwg_result = converter.convert(
        ConversionRequest(
            source_path=source_dxf,
            output_dir=out_dir,
            target_format=CadFormat.DWG,
            target_version=CadVersion.V2018,
        )
    )
    assert dwg_result.output_path is not None

    emf_result = converter.convert(
        ConversionRequest(
            source_path=dwg_result.output_path,
            output_dir=out_dir,
            target_format=CadFormat.EMF,
        )
    )

    assert emf_result.status in (ConversionStatus.OK, ConversionStatus.WARNING)
    assert emf_result.output_path is not None
    assert emf_result.output_path.suffix == ".emf"
    data = emf_result.output_path.read_bytes()
    assert data[:4] == b"\x01\x00\x00\x00"
    assert data[40:44] == b" EMF"


def test_empty_dxf_to_emf_warns(tmp_path: Path) -> None:
    source = tmp_path / "vacio.dxf"
    doc = new_dxf(dxfversion="R2018")
    doc.saveas(source)

    converter = _build_converter()
    result = converter.convert(
        ConversionRequest(
            source_path=source,
            output_dir=tmp_path / "out",
            target_format=CadFormat.EMF,
        )
    )

    assert result.status == ConversionStatus.WARNING
    assert any("vacío" in warning for warning in result.warnings)


def test_corrupt_dxf_to_emf_returns_error(tmp_path: Path) -> None:
    source = tmp_path / "roto.dxf"
    source.write_text("no es un dxf", encoding="utf-8")

    converter = _build_converter()
    result = converter.convert(
        ConversionRequest(
            source_path=source,
            output_dir=tmp_path / "out",
            target_format=CadFormat.EMF,
        )
    )

    assert result.status == ConversionStatus.ERROR
    assert result.error is not None


def test_region_dxf_to_emf_warns_on_non_renderable_acis(tmp_path: Path) -> None:
    source = tmp_path / "region.dxf"
    doc = new_dxf(dxfversion="R2000")
    region = doc.modelspace().add_region()
    region.sat = ["700 0 1 0"]
    doc.saveas(source)

    converter = _build_converter()
    result = converter.convert(
        ConversionRequest(
            source_path=source,
            output_dir=tmp_path / "out",
            target_format=CadFormat.EMF,
        )
    )

    assert result.status == ConversionStatus.WARNING
    assert any("REGION" in warning for warning in result.warnings)


def test_planar_region_dxf_to_emf_extracts_edges(tmp_path: Path) -> None:
    source = tmp_path / "region_cuadrado.dxf"
    doc = new_dxf(dxfversion="R2000")
    region = doc.modelspace().add_region()
    # Rectángulo plano 20x10 en SAT mínimo (4 aristas rectas)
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
            target_format=CadFormat.EMF,
        )
    )

    assert result.status == ConversionStatus.WARNING
    assert result.output_path is not None
    assert any("2 arista(s) 2D" in warning for warning in result.warnings)
    assert result.output_path.stat().st_size > 436


def test_dxf_and_dwg_to_emf_without_inkscape_uses_native_gdi32(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from core.preview import _read_emf_frame_mm, render_cad_preview_svg

    monkeypatch.setattr(EmfEngine, "_resolve_inkscape_path", lambda _self: None)
    converter = _build_converter()
    out_dir = tmp_path / "out"

    source_dxf = tmp_path / "pieza.dxf"
    _create_sample_dxf(source_dxf)

    dxf_emf = converter.convert(
        ConversionRequest(
            source_path=source_dxf,
            output_dir=out_dir,
            target_format=CadFormat.EMF,
        )
    )
    assert dxf_emf.status == ConversionStatus.OK
    assert dxf_emf.engine_name == "ezdxf+gdi32"
    assert dxf_emf.output_path is not None
    assert EmfEngine.is_valid_emf(dxf_emf.output_path)
    assert _read_emf_frame_mm(dxf_emf.output_path) == (104.0, 54.0)

    preview = render_cad_preview_svg(dxf_emf.output_path)
    assert preview.error is None
    assert preview.svg_text is not None
    assert 'href="data:image/png;base64,' in preview.svg_text

    dwg_res = converter.convert(
        ConversionRequest(
            source_path=source_dxf,
            output_dir=out_dir,
            target_format=CadFormat.DWG,
            target_version=CadVersion.V2018,
        )
    )
    assert dwg_res.output_path is not None

    dwg_emf = converter.convert(
        ConversionRequest(
            source_path=dwg_res.output_path,
            output_dir=out_dir,
            target_format=CadFormat.EMF,
        )
    )
    assert dwg_emf.status in (ConversionStatus.OK, ConversionStatus.WARNING)
    assert dwg_emf.engine_name == "acadsharp+ezdxf+gdi32"
    assert dwg_emf.output_path is not None
    assert EmfEngine.is_valid_emf(dwg_emf.output_path)