import json
import threading
import zipfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from ezdxf.filemanagement import new as new_dxf

from core.models import CadFormat, ConversionRequest, ConversionStatus
from core.preview import render_cad_preview_svg
from engines.emf import EmfEngine
from ui.bridge import CadBridge


class _FakeWindow:
    def __init__(self, save_path: Path | None = None) -> None:
        self.events: list[dict[str, Any]] = []
        self.finished_event = threading.Event()
        self._save_path = save_path

    def evaluate_js(self, script: str) -> None:
        prefix = "window.__cadConverterEvent && window.__cadConverterEvent("
        suffix = ");"
        assert script.startswith(prefix) and script.endswith(suffix)
        payload = json.loads(script[len(prefix) : -len(suffix)])
        self.events.append(payload)
        if payload.get("type") in {"batch_finished", "batch_error"}:
            self.finished_event.set()

    def create_file_dialog(
        self,
        dialog_type: int = 10,
        directory: str = "",
        allow_multiple: bool = False,
        save_filename: str = "",
        file_types: Sequence[str] = (),
    ) -> Sequence[str] | str | None:
        del dialog_type, directory, allow_multiple, save_filename, file_types
        if self._save_path is not None:
            return [str(self._save_path)]
        return None


def _create_sample_dxf(path: Path) -> None:
    doc = new_dxf(dxfversion="R2018")
    doc.layers.add("CORTE")
    doc.modelspace().add_line((0, 0), (100, 0), dxfattribs={"layer": "CORTE"})
    doc.modelspace().add_line((100, 0), (100, 50), dxfattribs={"layer": "CORTE"})
    doc.saveas(path)


def test_bridge_list_profiles_and_initial_state() -> None:
    bridge = CadBridge()
    state = bridge.get_initial_state()
    assert "default_output_dir" in state
    names = {p["name"] for p in state["profiles"]}
    assert names >= {"emf_ventanas", "dwg_2000", "dwg_2018_explode", "dxf_r13"}


def test_bridge_get_preview_returns_svg_and_metadata(tmp_path: Path) -> None:
    source = tmp_path / "pieza.dxf"
    _create_sample_dxf(source)

    bridge = CadBridge()
    preview = bridge.get_preview(str(source))

    assert preview["error"] is None
    assert preview["svg"] is not None
    assert "<svg" in preview["svg"]
    assert preview["format"] == "DXF"
    assert preview["entity_count"] == 2
    assert preview["width"] == 100.0
    assert preview["height"] == 50.0


def test_render_cad_preview_svg_missing_file(tmp_path: Path) -> None:
    preview = render_cad_preview_svg(tmp_path / "no_existe.dxf")
    assert preview.error is not None
    assert preview.svg_text is None


def test_render_cad_preview_svg_invalid_emf(tmp_path: Path) -> None:
    bad_emf = tmp_path / "roto.emf"
    bad_emf.write_bytes(b"not-an-emf")
    preview = render_cad_preview_svg(bad_emf)
    assert preview.source_format == "EMF"
    assert preview.error is not None
    assert preview.svg_text is None


def test_render_cad_preview_svg_emf_roundtrip(tmp_path: Path) -> None:
    source = tmp_path / "pieza.dxf"
    emf_path = tmp_path / "pieza.emf"
    _create_sample_dxf(source)

    req = ConversionRequest(source_path=source, output_dir=tmp_path, target_format=CadFormat.EMF)
    res = EmfEngine().convert(req, emf_path)
    assert res.status == ConversionStatus.OK

    preview = render_cad_preview_svg(emf_path)
    assert preview.error is None
    assert preview.source_format == "EMF"
    assert preview.svg_text is not None
    assert "<svg" in preview.svg_text
    assert "viewBox=" in preview.svg_text
    assert 'preserveAspectRatio="xMidYMid meet"' in preview.svg_text
    assert preview.entity_count == 2
    assert preview.width is not None and preview.width > 100
    assert preview.height is not None and preview.height > 50


def test_render_cad_preview_svg_emf_without_inkscape_uses_raster_fallback(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    source = tmp_path / "pieza.dxf"
    emf_path = tmp_path / "pieza.emf"
    _create_sample_dxf(source)

    req = ConversionRequest(source_path=source, output_dir=tmp_path, target_format=CadFormat.EMF)
    res = EmfEngine().convert(req, emf_path)
    assert res.status == ConversionStatus.OK

    monkeypatch.setattr(EmfEngine, "_resolve_inkscape_path", lambda _self: None)
    preview = render_cad_preview_svg(emf_path)
    assert preview.error is None
    assert preview.source_format == "EMF"
    assert preview.svg_text is not None
    assert "<svg" in preview.svg_text
    assert 'href="data:image/png;base64,' in preview.svg_text
    assert 'preserveAspectRatio="xMidYMid meet"' in preview.svg_text
    assert preview.width is not None and preview.width > 100
    assert preview.height is not None and preview.height > 50
    assert any("rasterizada" in w for w in preview.warnings)


def test_bridge_start_batch_emits_events_and_exports_reports(tmp_path: Path) -> None:
    in_dir = tmp_path / "in"
    in_dir.mkdir()
    _create_sample_dxf(in_dir / "a.dxf")
    _create_sample_dxf(in_dir / "b.dxf")
    out_dir = tmp_path / "out"

    csv_target = tmp_path / "report.csv"
    fake_win = _FakeWindow(save_path=csv_target)
    bridge = CadBridge()
    bridge.attach_window(fake_win)

    started = bridge.start_batch(
        {
            "inputs": [str(in_dir)],
            "output_dir": str(out_dir),
            "target_format": "dxf",
            "target_version": "2018",
            "max_workers": 2,
        }
    )
    assert started == {"ok": True}
    assert fake_win.finished_event.wait(timeout=15.0)

    event_types = [e["type"] for e in fake_win.events]
    assert "batch_started" in event_types
    assert event_types.count("batch_progress") == 2
    assert "batch_finished" in event_types

    finished_evt = next(e for e in fake_win.events if e["type"] == "batch_finished")
    assert finished_evt["summary"]["ok"] == 2
    assert finished_evt["summary"]["errors"] == 0

    exported = bridge.export_report("csv")
    assert exported["ok"] is True
    assert csv_target.is_file()


def test_bridge_export_zip_packs_converted_files_preserving_tree(tmp_path: Path) -> None:
    in_dir = tmp_path / "in"
    (in_dir / "sub").mkdir(parents=True)
    _create_sample_dxf(in_dir / "root.dxf")
    _create_sample_dxf(in_dir / "sub" / "nested.dxf")
    out_dir = tmp_path / "out"
    zip_target = tmp_path / "lote.zip"

    fake_win = _FakeWindow(save_path=zip_target)
    bridge = CadBridge()
    bridge.attach_window(fake_win)

    started = bridge.start_batch(
        {
            "inputs": [str(in_dir)],
            "output_dir": str(out_dir),
            "target_format": "dxf",
            "target_version": "2018",
            "recursive": True,
            "preserve_tree": True,
            "max_workers": 2,
        }
    )
    assert started == {"ok": True}
    assert fake_win.finished_event.wait(timeout=15.0)

    zipped = bridge.export_zip()
    assert zipped["ok"] is True
    assert zipped["count"] == 2
    assert zip_target.is_file()

    with zipfile.ZipFile(zip_target, "r") as zf:
        assert set(zf.namelist()) == {"root.dxf", "sub/nested.dxf"}
