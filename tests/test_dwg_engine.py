from pathlib import Path

from ezdxf.filemanagement import new as new_dxf

from core.converter import Converter
from core.factory import build_registry
from core.models import CadFormat, CadVersion, ConversionRequest, ConversionStatus
from engines.dxf import inspect_dxf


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
    assert to_r12.status == ConversionStatus.OK
    assert to_r12.output_path is not None
    assert to_r12.output_path.suffix == ".dxf"
    assert any("SPLINE" in info for info in to_r12.infos)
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


def _create_planar_region_dxf(path: Path, layer: str = "PERFIL") -> None:
    doc = new_dxf(dxfversion="R2000")
    doc.layers.add(layer)
    region = doc.modelspace().add_region(dxfattribs={"layer": layer})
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
    doc.saveas(path)


def test_region_to_dwg_2018_without_explode_returns_error(tmp_path: Path) -> None:
    source = tmp_path / "region.dxf"
    _create_planar_region_dxf(source)

    converter = Converter(build_registry())
    result = converter.convert(
        ConversionRequest(
            source_path=source,
            output_dir=tmp_path / "out",
            target_format=CadFormat.DWG,
            target_version=CadVersion.V2018,
            explode_regions=False,
        )
    )

    assert result.status == ConversionStatus.ERROR
    assert result.error is not None
    assert "REGION" in result.error
    assert "--explode-regions" in result.error


def test_region_to_dwg_2018_with_explode_preserves_edges_and_layer(tmp_path: Path) -> None:
    source = tmp_path / "region.dxf"
    _create_planar_region_dxf(source, layer="PERFIL")

    converter = Converter(build_registry())
    to_dwg = converter.convert(
        ConversionRequest(
            source_path=source,
            output_dir=tmp_path / "dwg_out",
            target_format=CadFormat.DWG,
            target_version=CadVersion.V2018,
            explode_regions=True,
        )
    )

    assert to_dwg.status == ConversionStatus.OK
    assert to_dwg.output_path is not None
    assert any("REGION" in info for info in to_dwg.infos)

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

    from ezdxf.filemanagement import readfile

    reloaded = readfile(back_to_dxf.output_path)
    entities = list(reloaded.modelspace())
    assert len(entities) == 2
    assert all(entity.dxftype() == "LINE" for entity in entities)
    assert all(entity.dxf.layer == "PERFIL" for entity in entities)


def test_missing_header_references_adjusted_with_warning(tmp_path: Path) -> None:
    source = tmp_path / "missing_refs.dxf"
    doc = new_dxf(dxfversion="R2018")
    doc.modelspace().add_line((0, 0), (50, 0))
    doc.header["$TEXTSTYLE"] = "ESTILO_INEXISTENTE"
    doc.header["$CLAYER"] = "CAPA_INEXISTENTE"
    doc.saveas(source)

    converter = Converter(build_registry())
    result = converter.convert(
        ConversionRequest(
            source_path=source,
            output_dir=tmp_path / "out",
            target_format=CadFormat.DWG,
            target_version=CadVersion.V2018,
        )
    )

    assert result.status == ConversionStatus.OK
    assert result.output_path is not None
    assert any("ESTILO_INEXISTENTE" in info for info in result.infos)
    assert any("CAPA_INEXISTENTE" in info for info in result.infos)


def test_region_to_dxf_r13_with_explode_preserves_edges_and_layer(tmp_path: Path) -> None:
    source = tmp_path / "region.dxf"
    _create_planar_region_dxf(source, layer="PERFIL")

    converter = Converter(build_registry())
    result = converter.convert(
        ConversionRequest(
            source_path=source,
            output_dir=tmp_path / "r13_out",
            target_format=CadFormat.DXF,
            target_version=CadVersion.R13,
            explode_regions=True,
        )
    )

    assert result.status == ConversionStatus.OK
    assert result.output_path is not None
    assert any("REGION" in info for info in result.infos)

    from ezdxf.filemanagement import readfile

    reloaded = readfile(result.output_path)
    entities = list(reloaded.modelspace())
    assert len(entities) == 2
    assert all(entity.dxftype() == "LINE" for entity in entities)
    assert all(entity.dxf.layer == "PERFIL" for entity in entities)


def test_appid_not_valid_for_version_classified_as_info() -> None:
    from engines.dwg import DwgEngine

    raw = [
        (
            "[Warning] ACadSharp.Tables.AppId with name "
            "ACAD_DSTYLE_DIMJOGGED_JOGANGLE_SYMBOL is not valid for version AC1012."
        ),
        "[Warning] Entry without a name found in STYLE at line 2492",
        "[Warning] XRecord with handle 3246 reference with handle 3823 not found.",
        "[NotImplemented] NonGraphicalObject not supported read as a UnknownNonGraphicalObject",
        "[Warning] Entity in SortEntitiesTable 519 not found 4726",
        "[Warning] Reactor with handle 94851 not found",
        "[Warning] [ACAD_PROXY_OBJECT] Unidentified subclass AcDbAssocPersSubentManager",
        "[NotImplemented] Object not implemented : ACadSharp.Objects.ProxyObject",
        "[NotImplemented] Object not implemented : ACadSharp.Objects.DimensionAssociation",
        "[Warning] Block record [*Model_Space] not found at line 2162",
        "[Warning] Block record [*Paper_Space] not found at line 2196",
        "[Warning] ACadSharp.Entities.Hatch does not implement IDxfClassDefined",
        (
            "[Warning] ACadSharp.Tables.BlockRecord with name "
            "Alu-Wetterschenkel Mitteldichtungssystem is not valid for version AC1012."
        ),
    ]
    warnings, infos = DwgEngine._classify_adapter_warnings(raw)  # pyright: ignore[reportPrivateUsage]
    assert len(warnings) == 1
    assert "BlockRecord" in warnings[0]
    assert len(infos) == 1
    assert "ACAD_DSTYLE_DIMJOGGED_JOGANGLE_SYMBOL" in infos[0]
    assert "para la versión AC1012" in infos[0]
