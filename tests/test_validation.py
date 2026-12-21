from pathlib import Path

from ezdxf.filemanagement import new as new_dxf

from core.models import CadVersion, ConversionStatus
from core.validation import validate_dxf_output


def _write_rect_dxf(
    path: Path,
    *,
    width: float = 100.0,
    height: float = 50.0,
    layer: str = "CORTE",
    insunits: int = 4,
    version: str = "R2018",
) -> None:
    doc = new_dxf(dxfversion=version)
    doc.header["$INSUNITS"] = insunits
    if layer != "0":
        doc.layers.add(layer)
    msp = doc.modelspace()
    msp.add_lwpolyline(
        [(0, 0), (width, 0), (width, height), (0, height)],
        close=True,
        dxfattribs={"layer": layer},
    )
    doc.saveas(path)


def test_validation_ok_for_identical_geometry(tmp_path: Path) -> None:
    src = tmp_path / "src.dxf"
    out = tmp_path / "out.dxf"
    _write_rect_dxf(src, width=100.0, height=50.0, layer="CORTE", insunits=4)
    _write_rect_dxf(out, width=100.0, height=50.0, layer="CORTE", insunits=4)

    report = validate_dxf_output(src, out, target_version=CadVersion.V2018)

    assert report.status == ConversionStatus.OK
    assert report.warnings == []
    assert report.error is None
    assert report.lost_layers == []
    assert report.bbox_width_diff_ratio == 0.0
    assert report.bbox_height_diff_ratio == 0.0


def test_validation_warns_on_lost_layer_units_and_bbox_deviation(tmp_path: Path) -> None:
    src = tmp_path / "src.dxf"
    out = tmp_path / "out.dxf"
    _write_rect_dxf(src, width=100.0, height=50.0, layer="CORTE", insunits=4)
    _write_rect_dxf(out, width=120.0, height=50.0, layer="OTRA", insunits=1)

    report = validate_dxf_output(src, out, target_version=CadVersion.V2018, bbox_rel_tolerance=1e-3)

    assert report.status == ConversionStatus.WARNING
    assert report.lost_layers == ["CORTE"]
    assert any("capas" in w for w in report.warnings)
    assert any("$INSUNITS" in w for w in report.warnings)
    assert any("caja delimitadora" in w for w in report.warnings)


def test_validation_errors_on_unexpected_empty_output(tmp_path: Path) -> None:
    src = tmp_path / "src.dxf"
    out = tmp_path / "out.dxf"
    _write_rect_dxf(src)
    new_dxf(dxfversion="R2018").saveas(out)

    report = validate_dxf_output(src, out, target_version=CadVersion.V2018)

    assert report.status == ConversionStatus.ERROR
    assert report.error is not None
    assert "vacío" in report.error


def test_validation_errors_on_unreadable_output(tmp_path: Path) -> None:
    src = tmp_path / "src.dxf"
    out = tmp_path / "out.dxf"
    _write_rect_dxf(src)
    out.write_text("no es un dxf", encoding="utf-8")

    report = validate_dxf_output(src, out, target_version=CadVersion.V2018)

    assert report.status == ConversionStatus.ERROR
    assert report.error is not None


def test_validation_with_explode_regions_avoids_false_bbox_deviation(tmp_path: Path) -> None:
    src = tmp_path / "mixed_region.dxf"
    out = tmp_path / "exploded.dxf"

    src_doc = new_dxf(dxfversion="R2000")
    src_msp = src_doc.modelspace()
    src_msp.add_line((2, 2), (7, 4))
    region = src_msp.add_region()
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
    src_doc.saveas(src)

    out_doc = new_dxf(dxfversion="R2018")
    out_msp = out_doc.modelspace()
    out_msp.add_line((2, 2), (7, 4))
    out_msp.add_line((0, 0), (20, 0))
    out_msp.add_line((20, 0), (20, 10))
    out_doc.saveas(out)

    report = validate_dxf_output(
        src,
        out,
        target_version=CadVersion.R13,
        explode_regions=True,
    )

    assert report.status == ConversionStatus.OK
    assert report.warnings == []
