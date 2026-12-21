import json
import sys
from pathlib import Path

import pytest
from ezdxf.filemanagement import new as new_dxf
from ezdxf.filemanagement import readfile

from core.converter import Converter
from core.factory import build_converter, build_registry
from core.models import CadFormat, CadVersion, ConversionRequest, ConversionStatus
from core.profiles import load_profile
from core.validation import validate_dxf_output
from engines.dxf import inspect_dxf
from engines.emf import EmfEngine
from engines.filters import strip_reinforcement
from main import main as cli_main
from ui.bridge import CadBridge


def _create_pvc_and_reinforcement_dxf(path: Path, *, version: str = "R2018") -> None:
    doc = new_dxf(dxfversion=version)
    doc.linetypes.add("DASHED", pattern=[0.6, 0.5, -0.1])
    doc.layers.add("PVC_PERFIL", linetype="CONTINUOUS")
    doc.layers.add("REFUERZO", linetype="DASHED")

    msp = doc.modelspace()
    # Perfil PVC (continuo, debe conservarse)
    msp.add_line((0, 0), (100, 0), dxfattribs={"layer": "PVC_PERFIL"})
    msp.add_line((100, 0), (100, 60), dxfattribs={"layer": "PVC_PERFIL"})
    msp.add_line((100, 60), (0, 60), dxfattribs={"layer": "PVC_PERFIL"})
    msp.add_line((0, 60), (0, 0), dxfattribs={"layer": "PVC_PERFIL"})

    # Refuerzo interior (BYLAYER -> DASHED en capa REFUERZO, debe eliminarse)
    msp.add_line((20, 15), (80, 15), dxfattribs={"layer": "REFUERZO"})
    msp.add_line((80, 15), (80, 45), dxfattribs={"layer": "REFUERZO"})
    msp.add_line((80, 45), (20, 45), dxfattribs={"layer": "REFUERZO"})
    msp.add_line((20, 45), (20, 15), dxfattribs={"layer": "REFUERZO"})
    doc.saveas(path)


def test_strip_reinforcement_pvc_and_refuerzo_bylayer() -> None:
    doc = new_dxf(dxfversion="R2018")
    doc.linetypes.add("DASHED", pattern=[0.6, 0.5, -0.1])
    doc.layers.add("PVC_PERFIL", linetype="CONTINUOUS")
    doc.layers.add("REFUERZO", linetype="DASHED")

    msp = doc.modelspace()
    msp.add_line((0, 0), (100, 0), dxfattribs={"layer": "PVC_PERFIL"})
    msp.add_circle((50, 25), radius=10, dxfattribs={"layer": "PVC_PERFIL"})
    msp.add_line((20, 10), (80, 10), dxfattribs={"layer": "REFUERZO"})
    msp.add_line((20, 20), (80, 20), dxfattribs={"layer": "REFUERZO", "linetype": "BYLAYER"})

    result = strip_reinforcement(doc)

    assert result.removed_count == 2
    assert result.removed_by_layer == {"REFUERZO": 2}
    assert result.removed_by_reason == {"layer+linetype": 2}
    assert result.warnings == []
    assert len(result.infos) == 1
    assert "2 entidad(es)" in result.infos[0]
    assert "REFUERZO (2)" in result.infos[0]

    remaining = list(doc.modelspace())
    assert len(remaining) == 2
    assert all(e.dxf.layer == "PVC_PERFIL" for e in remaining)


def test_strip_reinforcement_by_explicit_linetype_and_by_layer_name() -> None:
    doc = new_dxf(dxfversion="R2018")
    doc.linetypes.add("DASHED", pattern=[0.6, 0.5, -0.1])
    doc.linetypes.add("ACAD_ISO02W100", pattern=[1.5, 1.2, -0.3])
    doc.layers.add("PERFIL_A", linetype="CONTINUOUS")
    doc.layers.add("ACERO_INT", linetype="CONTINUOUS")
    doc.layers.add("steel_frame", linetype="CONTINUOUS")
    doc.layers.add("refuerzo_hoja", linetype="CONTINUOUS")

    msp = doc.modelspace()
    # Debe conservarse
    msp.add_line((0, 0), (10, 0), dxfattribs={"layer": "PERFIL_A", "linetype": "CONTINUOUS"})
    # Eliminados solo por linetype explícito discontinuo en capa normal
    msp.add_line((0, 10), (10, 10), dxfattribs={"layer": "PERFIL_A", "linetype": "DASHED"})
    msp.add_line((0, 20), (10, 20), dxfattribs={"layer": "PERFIL_A", "linetype": "ACAD_ISO02W100"})
    # Eliminados solo por nombre de capa aunque sean CONTINUOUS
    msp.add_line((0, 30), (10, 30), dxfattribs={"layer": "ACERO_INT", "linetype": "CONTINUOUS"})
    msp.add_line((0, 40), (10, 40), dxfattribs={"layer": "steel_frame"})
    msp.add_line((0, 50), (10, 50), dxfattribs={"layer": "refuerzo_hoja"})

    result = strip_reinforcement(doc)

    assert result.removed_count == 5
    assert result.removed_by_reason == {"layer": 3, "linetype": 2}
    remaining = list(doc.modelspace())
    assert len(remaining) == 1
    assert remaining[0].dxf.layer == "PERFIL_A"


def test_strip_reinforcement_multilingual_unicode_and_exact_words() -> None:
    doc = new_dxf(dxfversion="R2018")
    msp = doc.modelspace()

    # Capas que deben eliminarse (normalización Unicode + multiidioma + palabras exactas)
    for layer in (
        "Reforço",
        "Verstärkung",
        "Stahl_01",
        "Renfort_Acier",
        "Rinforzo",
        "Wzmocnienie",
        "Versterking_Staal",
        "STAL",
        "01_Stal-Profil",
        "Aço",
    ):
        doc.layers.add(layer, linetype="CONTINUOUS")
        msp.add_line((0, 0), (10, 0), dxfattribs={"layer": layer})

    # Capas que NO deben eliminarse (evitar falsos positivos con STAL / ACO)
    for safe_layer in ("ACRISTALAMIENTO", "CRISTAL", "INSTALACION", "ACOPLE", "PVC_PERFIL"):
        doc.layers.add(safe_layer, linetype="CONTINUOUS")
        msp.add_line((0, 10), (10, 10), dxfattribs={"layer": safe_layer})

    result = strip_reinforcement(doc)

    assert result.removed_count == 10
    remaining_layers = {e.dxf.layer for e in doc.modelspace()}
    assert remaining_layers == {"ACRISTALAMIENTO", "CRISTAL", "INSTALACION", "ACOPLE", "PVC_PERFIL"}


def test_strip_reinforcement_insert_rules_and_no_dashed_false_positives() -> None:
    doc = new_dxf(dxfversion="R2018")
    doc.linetypes.add("ACAD_ISO03W100", pattern=[1.5, 1.2, -0.3])
    doc.layers.add("Stahl", linetype="CONTINUOUS")
    doc.layers.add("PVC_PERFIL", linetype="CONTINUOUS")
    doc.layers.add("HERRAJES", linetype="ACAD_ISO03W100")

    # 1. Bloque normal (herraje) insertado en capa con línea discontinua -> NO eliminar
    blk_herraje = doc.blocks.new(name="HERRAJE_MANILLA")
    blk_herraje.add_line((0, 0), (10, 0), dxfattribs={"layer": "PVC_PERFIL"})

    # 2. Bloque con nombre de refuerzo -> eliminar INSERT
    blk_named_steel = doc.blocks.new(name="279020 Stahl")
    blk_named_steel.add_line((0, 0), (20, 0), dxfattribs={"layer": "0"})

    # 3. Bloque 100% refuerzo por capa (+ Defpoints ignorado) insertado en capa 0 -> eliminar INSERT
    blk_pure_steel = doc.blocks.new(name="249035")
    blk_pure_steel.add_line((0, 0), (30, 0), dxfattribs={"layer": "Stahl"})
    blk_pure_steel.add_point((0, 0), dxfattribs={"layer": "Defpoints"})

    # 4. Bloque mixto (PVC + Stahl) -> conservar INSERT y emitir aviso
    blk_mixed = doc.blocks.new(name="HOJA_MIXTA")
    blk_mixed.add_line((0, 0), (50, 0), dxfattribs={"layer": "PVC_PERFIL"})
    blk_mixed.add_line((10, 5), (40, 5), dxfattribs={"layer": "Stahl"})

    msp = doc.modelspace()
    # Deben eliminarse
    msp.add_blockref("HERRAJE_MANILLA", insert=(0, 0), dxfattribs={"layer": "Stahl"})
    msp.add_blockref("279020 Stahl", insert=(0, 0), dxfattribs={"layer": "0"})
    msp.add_blockref("249035", insert=(0, 0), dxfattribs={"layer": "0"})
    msp.add_line((0, 0), (10, 0), dxfattribs={"layer": "HERRAJES"})  # primitiva 2D discontinua

    # Deben conservarse (sin falso positivo por linetype discontinuo en INSERT / TEXT / MTEXT / HATCH)
    msp.add_blockref("HERRAJE_MANILLA", insert=(5, 5), dxfattribs={"layer": "HERRAJES"})
    msp.add_text("COTA", dxfattribs={"layer": "HERRAJES"})
    msp.add_mtext("NOTA", dxfattribs={"layer": "HERRAJES"})
    hatch = msp.add_hatch(dxfattribs={"layer": "HERRAJES"})
    hatch.paths.add_polyline_path([(0, 0), (10, 0), (10, 10), (0, 10)], is_closed=True)
    msp.add_blockref("HOJA_MIXTA", insert=(0, 0), dxfattribs={"layer": "PVC_PERFIL"})

    result = strip_reinforcement(doc)

    assert result.removed_count == 4
    assert result.removed_by_reason == {
        "block_name": 1,
        "block_reinforcement": 1,
        "layer": 1,
        "linetype": 1,
    }
    remaining = list(doc.modelspace())
    assert len(remaining) == 5
    remaining_types = sorted(e.dxftype() for e in remaining)
    assert remaining_types == ["HATCH", "INSERT", "INSERT", "MTEXT", "TEXT"]
    kept_blocks = sorted(str(e.dxf.name) for e in remaining if e.dxftype() == "INSERT")
    assert kept_blocks == ["HERRAJE_MANILLA", "HOJA_MIXTA"]
    assert any("HOJA_MIXTA" in w and "INSERT" in w for w in result.warnings)
    assert not any("HERRAJE_MANILLA" in w for w in result.warnings)


def test_strip_reinforcement_warns_on_insert_blocks_without_mutating_definitions() -> None:
    doc = new_dxf(dxfversion="R2018")
    doc.linetypes.add("DASHED", pattern=[0.6, 0.5, -0.1])
    doc.layers.add("PVC_PERFIL", linetype="CONTINUOUS")
    doc.layers.add("REFUERZO", linetype="DASHED")

    blk = doc.blocks.new(name="HOJA_VENTANA")
    blk.add_line((0, 0), (50, 0), dxfattribs={"layer": "PVC_PERFIL"})
    blk.add_line((10, 5), (40, 5), dxfattribs={"layer": "REFUERZO"})

    msp = doc.modelspace()
    msp.add_blockref("HOJA_VENTANA", insert=(0, 0), dxfattribs={"layer": "PVC_PERFIL"})

    result = strip_reinforcement(doc)

    assert result.removed_count == 0
    assert len(list(msp)) == 1
    # La definición del bloque permanece intacta
    assert len(list(doc.blocks.get("HOJA_VENTANA"))) == 2
    assert any("HOJA_VENTANA" in w and "INSERT" in w for w in result.warnings)


def test_dxf_to_dxf_2018_and_r12_with_ignore_reinforcement(tmp_path: Path) -> None:
    source = tmp_path / "ventana.dxf"
    _create_pvc_and_reinforcement_dxf(source)

    converter = build_converter()

    # 1. DXF -> DXF 2018
    res_2018 = converter.convert(
        ConversionRequest(
            source_path=source,
            output_dir=tmp_path / "out_2018",
            target_format=CadFormat.DXF,
            target_version=CadVersion.V2018,
            ignore_reinforcement=True,
        )
    )
    assert res_2018.status == ConversionStatus.OK
    assert res_2018.output_path is not None
    assert any("Filtro de refuerzo" in info for info in res_2018.infos)
    assert res_2018.warnings == []

    doc_2018 = readfile(res_2018.output_path)
    entities_2018 = list(doc_2018.modelspace())
    assert len(entities_2018) == 4
    assert {e.dxf.layer for e in entities_2018} == {"PVC_PERFIL"}

    # 2. DXF -> DXF R12
    res_r12 = converter.convert(
        ConversionRequest(
            source_path=source,
            output_dir=tmp_path / "out_r12",
            target_format=CadFormat.DXF,
            target_version=CadVersion.R12,
            ignore_reinforcement=True,
        )
    )
    assert res_r12.status == ConversionStatus.OK
    assert res_r12.output_path is not None
    assert any("Filtro de refuerzo" in info for info in res_r12.infos)
    info_r12 = inspect_dxf(res_r12.output_path)
    assert info_r12.dxf_version == CadVersion.R12.value
    assert info_r12.entity_count == 4


def test_dxf_dwg_roundtrip_with_ignore_reinforcement(tmp_path: Path) -> None:
    source = tmp_path / "ventana_dwg.dxf"
    _create_pvc_and_reinforcement_dxf(source)

    converter = Converter(build_registry())

    # DXF -> DWG 2000 con ignore_reinforcement=True
    to_dwg_2000 = converter.convert(
        ConversionRequest(
            source_path=source,
            output_dir=tmp_path / "dwg_2000",
            target_format=CadFormat.DWG,
            target_version=CadVersion.V2000,
            ignore_reinforcement=True,
        )
    )
    assert to_dwg_2000.status == ConversionStatus.OK
    assert to_dwg_2000.output_path is not None
    assert any("Filtro de refuerzo" in info for info in to_dwg_2000.infos)
    assert to_dwg_2000.warnings == []

    back_2000 = converter.convert(
        ConversionRequest(
            source_path=to_dwg_2000.output_path,
            output_dir=tmp_path / "back_2000",
            target_format=CadFormat.DXF,
            target_version=CadVersion.V2018,
        )
    )
    assert back_2000.output_path is not None
    doc_back_2000 = readfile(back_2000.output_path)
    assert len(list(doc_back_2000.modelspace())) == 4
    assert {e.dxf.layer for e in doc_back_2000.modelspace()} == {"PVC_PERFIL"}

    # DXF -> DWG 2018 con ignore_reinforcement=True
    to_dwg_2018 = converter.convert(
        ConversionRequest(
            source_path=source,
            output_dir=tmp_path / "dwg_2018",
            target_format=CadFormat.DWG,
            target_version=CadVersion.V2018,
            ignore_reinforcement=True,
        )
    )
    assert to_dwg_2018.status == ConversionStatus.OK
    assert to_dwg_2018.output_path is not None
    assert any("Filtro de refuerzo" in info for info in to_dwg_2018.infos)

    # DWG completo (sin filtrar) -> DXF 2018 con ignore_reinforcement=True
    full_dwg = converter.convert(
        ConversionRequest(
            source_path=source,
            output_dir=tmp_path / "dwg_full",
            target_format=CadFormat.DWG,
            target_version=CadVersion.V2018,
            ignore_reinforcement=False,
        )
    )
    assert full_dwg.output_path is not None

    dwg_to_dxf = converter.convert(
        ConversionRequest(
            source_path=full_dwg.output_path,
            output_dir=tmp_path / "dwg_to_dxf_filtered",
            target_format=CadFormat.DXF,
            target_version=CadVersion.V2018,
            ignore_reinforcement=True,
        )
    )
    assert dwg_to_dxf.status == ConversionStatus.OK
    assert dwg_to_dxf.output_path is not None
    assert any("Filtro de refuerzo" in info for info in dwg_to_dxf.infos)
    assert dwg_to_dxf.warnings == []
    doc_dwg_to_dxf = readfile(dwg_to_dxf.output_path)
    assert len(list(doc_dwg_to_dxf.modelspace())) == 4
    assert {e.dxf.layer for e in doc_dwg_to_dxf.modelspace()} == {"PVC_PERFIL"}


def test_emf_svg_and_gdi_routes_with_ignore_reinforcement(tmp_path: Path) -> None:
    source = tmp_path / "ventana_emf.dxf"
    _create_pvc_and_reinforcement_dxf(source)

    # Ruta SVG (usada por Inkscape)
    engine_svg = EmfEngine()
    svg_full = tmp_path / "full.svg"
    svg_filtered = tmp_path / "filtered.svg"
    warn_full, info_full = engine_svg._render_dxf_to_svg(
        source, svg_full, ignore_reinforcement=False
    )
    warn_filtered, info_filtered = engine_svg._render_dxf_to_svg(
        source, svg_filtered, ignore_reinforcement=True
    )
    assert warn_full == []
    assert info_full == []
    assert warn_filtered == []
    assert any("Filtro de refuerzo" in info for info in info_filtered)
    assert svg_filtered.stat().st_size < svg_full.stat().st_size

    # Ruta nativa Windows GDI32 (forzando Inkscape ausente)
    if sys.platform == "win32":
        engine_gdi = EmfEngine(inkscape_path=tmp_path / "no_inkscape.com")
        emf_out = tmp_path / "out_gdi.emf"
        req = ConversionRequest(
            source_path=source,
            output_dir=tmp_path,
            target_format=CadFormat.EMF,
            ignore_reinforcement=True,
        )
        res = engine_gdi.convert(req, emf_out)
        assert res.status == ConversionStatus.OK
        assert res.engine_name == "ezdxf+gdi32"
        assert res.warnings == []
        assert any("Filtro de refuerzo" in info for info in res.infos)
        assert EmfEngine.is_valid_emf(emf_out)


def test_validate_dxf_output_with_ignore_reinforcement(tmp_path: Path) -> None:
    source = tmp_path / "src.dxf"
    _create_pvc_and_reinforcement_dxf(source)

    # Salida con solo PVC_PERFIL (REFUERZO eliminado intencionadamente)
    out_ok = tmp_path / "out_ok.dxf"
    doc_ok = readfile(source)
    strip_reinforcement(doc_ok)
    doc_ok.saveas(out_ok)

    report_ok = validate_dxf_output(
        source,
        out_ok,
        target_version=CadVersion.V2018,
        ignore_reinforcement=True,
    )
    assert report_ok.status == ConversionStatus.OK
    assert report_ok.lost_layers == []
    assert report_ok.warnings == []

    # Salida donde además se perdió PVC_PERFIL (debe avisar/fallar)
    out_missing_pvc = tmp_path / "out_missing_pvc.dxf"
    doc_bad = new_dxf(dxfversion="R2018")
    doc_bad.layers.add("OTRA")
    doc_bad.modelspace().add_line((0, 0), (100, 60), dxfattribs={"layer": "OTRA"})
    doc_bad.saveas(out_missing_pvc)

    report_bad = validate_dxf_output(
        source,
        out_missing_pvc,
        target_version=CadVersion.V2018,
        ignore_reinforcement=True,
    )
    assert report_bad.status == ConversionStatus.WARNING
    assert "PVC_PERFIL" in report_bad.lost_layers
    assert "REFUERZO" not in report_bad.lost_layers

    # Archivo que solo contenía refuerzo -> salida vacía no debe dar ERROR
    only_reinf = tmp_path / "only_reinf.dxf"
    doc_only = new_dxf(dxfversion="R2018")
    doc_only.layers.add("REFUERZO")
    doc_only.modelspace().add_line((0, 0), (50, 0), dxfattribs={"layer": "REFUERZO"})
    doc_only.saveas(only_reinf)

    empty_out = tmp_path / "empty_out.dxf"
    new_dxf(dxfversion="R2018").saveas(empty_out)

    report_only = validate_dxf_output(
        only_reinf,
        empty_out,
        target_version=CadVersion.V2018,
        ignore_reinforcement=True,
    )
    assert report_only.status == ConversionStatus.OK


def test_profile_and_bridge_ignore_reinforcement(tmp_path: Path) -> None:
    profile_path = tmp_path / "sin_refuerzo.json"
    profile_path.write_text(
        json.dumps(
            {
                "name": "sin_refuerzo",
                "description": "Perfil de prueba sin refuerzo",
                "target_format": "dxf",
                "target_version": "2018",
                "ignore_reinforcement": True,
            }
        ),
        encoding="utf-8",
    )

    loaded = load_profile(profile_path)
    assert loaded.ignore_reinforcement is True

    bad_profile = tmp_path / "bad.json"
    bad_profile.write_text(
        json.dumps(
            {
                "target_format": "emf",
                "ignore_reinforcement": "yes",
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(TypeError, match="ignore_reinforcement"):
        load_profile(bad_profile)

    bridge = CadBridge(profiles_dir=tmp_path)
    serialized = bridge.list_profiles()
    by_name = {item["name"]: item for item in serialized}
    assert by_name["sin_refuerzo"]["ignore_reinforcement"] is True

    # Respaldo en perfil cuando payload omite ignore_reinforcement
    batch_from_profile, _ = bridge._parse_batch_payload(
        {
            "inputs": [str(tmp_path / "a.dxf")],
            "output_dir": str(tmp_path / "out"),
            "profile": "sin_refuerzo",
        }
    )
    assert batch_from_profile.ignore_reinforcement is True

    # Override explícito en payload
    batch_override, _ = bridge._parse_batch_payload(
        {
            "inputs": [str(tmp_path / "a.dxf")],
            "output_dir": str(tmp_path / "out"),
            "profile": "sin_refuerzo",
            "ignore_reinforcement": False,
        }
    )
    assert batch_override.ignore_reinforcement is False


def test_cli_ignore_reinforcement_flag(tmp_path: Path) -> None:
    source = tmp_path / "cli_ventana.dxf"
    _create_pvc_and_reinforcement_dxf(source)
    out_dir = tmp_path / "cli_out"

    exit_code = cli_main(
        [
            str(source),
            "--to",
            "dxf",
            "--version",
            "2018",
            "--out",
            str(out_dir),
            "--ignore-reinforcement",
        ]
    )
    assert exit_code == 0
    output_file = out_dir / "cli_ventana.dxf"
    assert output_file.is_file()
    doc = readfile(output_file)
    assert len(list(doc.modelspace())) == 4
    assert {e.dxf.layer for e in doc.modelspace()} == {"PVC_PERFIL"}
