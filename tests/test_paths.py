import sys
from pathlib import Path

import pytest
from ezdxf.filemanagement import new as new_dxf

from core import paths
from core.models import CadFormat, ConversionRequest, ConversionStatus
from core.profiles import list_profiles, load_profile
from engines.dwg import DwgEngine
from engines.emf import EmfEngine


def test_dev_mode_paths(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delattr(sys, "frozen", raising=False)
    monkeypatch.delattr(sys, "_MEIPASS", raising=False)

    assert paths.is_frozen() is False
    expected_root = Path(__file__).resolve().parent.parent
    assert paths.get_app_dir() == expected_root
    assert paths.get_resource_path("config", "profiles") == expected_root / "config" / "profiles"
    assert paths.get_default_output_dir() == Path("output")


def test_frozen_mode_paths_prioritize_app_dir_over_meipass(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app_dir = tmp_path / "install"
    meipass_dir = app_dir / "_internal"
    fake_exe = app_dir / "HetmoConversorCAD.exe"
    app_dir.mkdir(parents=True)
    meipass_dir.mkdir(parents=True)
    fake_exe.write_bytes(b"")

    # Recurso presente en ambos -> debe ganar app_dir (editable)
    (app_dir / "config" / "profiles").mkdir(parents=True)
    (app_dir / "config" / "profiles" / "custom.json").write_text(
        '{"name": "custom_override", "target_format": "emf"}',
        encoding="utf-8",
    )
    (meipass_dir / "config" / "profiles").mkdir(parents=True)
    (meipass_dir / "config" / "profiles" / "custom.json").write_text(
        '{"name": "bundled", "target_format": "emf"}',
        encoding="utf-8",
    )

    # Recurso solo en _MEIPASS -> debe resolver en _MEIPASS
    (meipass_dir / "frontend" / "dist").mkdir(parents=True)
    bundled_index = meipass_dir / "frontend" / "dist" / "index.html"
    bundled_index.write_text("<html></html>", encoding="utf-8")

    fake_docs = tmp_path / "Documentos"
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(fake_exe))
    monkeypatch.setattr(sys, "_MEIPASS", str(meipass_dir), raising=False)
    monkeypatch.setattr(paths, "_get_documents_dir", lambda: fake_docs)

    assert paths.is_frozen() is True
    assert paths.get_app_dir() == app_dir
    assert paths.get_resource_path("config", "profiles", "custom.json") == (
        app_dir / "config" / "profiles" / "custom.json"
    )
    assert paths.get_resource_path("frontend", "dist", "index.html") == bundled_index
    assert paths.get_resource_path("no", "existe") == app_dir / "no" / "existe"
    assert paths.get_default_output_dir() == fake_docs / "Hetmo Conversor CAD" / "output"

    assert list_profiles() == ["custom"]
    assert load_profile("custom").name == "custom_override"


def test_dwg_engine_prefers_packaged_exe_without_dotnet(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app_dir = tmp_path / "app"
    exe = app_dir / "dwgconv" / "dwgconv.exe"
    dll = app_dir / "tools" / "dwgconv" / "bin" / "Release" / "net10.0" / "dwgconv.dll"
    exe.parent.mkdir(parents=True)
    dll.parent.mkdir(parents=True)
    exe.write_bytes(b"")
    dll.write_bytes(b"")

    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(app_dir / "HetmoConversorCAD.exe"))
    monkeypatch.delattr(sys, "_MEIPASS", raising=False)
    monkeypatch.setattr(DwgEngine, "_resolve_dotnet_bin", staticmethod(lambda: None))

    engine = DwgEngine()
    cmd, err = engine._resolve_adapter_command()
    assert err is None
    assert cmd == [str(exe)]


def test_dwg_engine_uses_publish_exe_and_falls_back_to_dll(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    repo = tmp_path / "repo"
    publish_exe = (
        repo / "tools" / "dwgconv" / "bin" / "Release" / "net10.0" / "win-x64" / "publish" / "dwgconv.exe"
    )
    debug_dll = repo / "tools" / "dwgconv" / "bin" / "Debug" / "net10.0" / "dwgconv.dll"
    publish_exe.parent.mkdir(parents=True)
    debug_dll.parent.mkdir(parents=True)
    publish_exe.write_bytes(b"")
    debug_dll.write_bytes(b"")

    monkeypatch.setattr(paths, "get_app_dir", lambda: repo)
    monkeypatch.setattr(paths, "is_frozen", lambda: False)
    monkeypatch.setattr("engines.dwg.get_app_dir", lambda: repo)
    monkeypatch.setattr("engines.dwg.get_resource_path", lambda *p: repo.joinpath(*p))
    monkeypatch.setattr(DwgEngine, "_resolve_dotnet_bin", staticmethod(lambda: "dotnet"))

    engine = DwgEngine()
    cmd, err = engine._resolve_adapter_command()
    assert err is None
    assert cmd == [str(publish_exe)]

    # Sin .exe -> fallback a dotnet dwgconv.dll
    publish_exe.unlink()
    cmd_dll, err_dll = engine._resolve_adapter_command()
    assert err_dll is None
    assert cmd_dll == ["dotnet", str(debug_dll)]

    # Sin .exe ni .dll -> error claro
    debug_dll.unlink()
    cmd_none, err_none = engine._resolve_adapter_command()
    assert cmd_none is None
    assert err_none is not None
    assert "dwgconv" in err_none


def test_dwg_engine_explicit_exe_path(tmp_path: Path) -> None:
    custom_exe = tmp_path / "dwgconv.exe"
    custom_exe.write_bytes(b"")

    cmd, err = DwgEngine(dll_path=custom_exe)._resolve_adapter_command()
    assert err is None
    assert cmd == [str(custom_exe)]

    missing_exe = tmp_path / "missing.exe"
    cmd_missing, err_missing = DwgEngine(dll_path=missing_exe)._resolve_adapter_command()
    assert cmd_missing is None
    assert err_missing is not None


def test_emf_engine_uses_gdi32_on_windows_and_errors_on_other_os_without_inkscape(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dxf_path = tmp_path / "sample.dxf"
    doc = new_dxf(dxfversion="R2018")
    doc.modelspace().add_line((0, 0), (10, 0))
    doc.saveas(dxf_path)

    engine = EmfEngine()
    monkeypatch.setattr(engine, "_resolve_inkscape_path", lambda: None)

    out_emf = tmp_path / "out.emf"
    result_win = engine.convert(
        ConversionRequest(source_path=dxf_path, output_dir=tmp_path, target_format=CadFormat.EMF),
        out_emf,
    )
    assert result_win.status == ConversionStatus.OK
    assert result_win.engine_name == "ezdxf+gdi32"
    assert EmfEngine.is_valid_emf(out_emf)

    monkeypatch.setattr("engines.emf.sys.platform", "linux")
    result_linux = engine.convert(
        ConversionRequest(source_path=dxf_path, output_dir=tmp_path, target_format=CadFormat.EMF),
        tmp_path / "out_linux.emf",
    )
    assert result_linux.status == ConversionStatus.ERROR
    assert result_linux.error is not None
    assert "Inkscape" in result_linux.error
    assert "EMF" in result_linux.error
