from pathlib import Path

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