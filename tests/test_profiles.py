from pathlib import Path

import pytest
from ezdxf.addons.drawing.config import BackgroundPolicy, ColorPolicy

from core.models import CadFormat, CadVersion, CollisionPolicy
from core.profiles import list_profiles, load_profile


def test_bundled_profiles_load_validly() -> None:
    names = list_profiles()
    assert set(names) >= {"emf_ventanas", "dwg_2000", "dwg_2018_explode", "dxf_r13"}

    emf = load_profile("emf_ventanas")
    assert emf.target_format == CadFormat.EMF
    assert emf.target_version is None
    assert emf.ignore_reinforcement is True
    assert emf.emf_options is not None
    assert emf.emf_options.background_policy == BackgroundPolicy.WHITE
    assert emf.emf_options.color_policy == ColorPolicy.BLACK

    dwg2000 = load_profile("dwg_2000")
    assert dwg2000.target_format == CadFormat.DWG
    assert dwg2000.target_version == CadVersion.V2000
    assert dwg2000.explode_regions is False
    assert dwg2000.ignore_reinforcement is True

    dwg2018 = load_profile("dwg_2018_explode")
    assert dwg2018.target_format == CadFormat.DWG
    assert dwg2018.target_version == CadVersion.V2018
    assert dwg2018.explode_regions is True
    assert dwg2018.ignore_reinforcement is True

    r13 = load_profile("dxf_r13")
    assert r13.target_format == CadFormat.DXF
    assert r13.target_version == CadVersion.R13
    assert r13.explode_regions is True
    assert r13.ignore_reinforcement is True


def test_load_custom_profile_by_path(tmp_path: Path) -> None:
    custom = tmp_path / "mi_perfil.json"
    custom.write_text(
        '{"name": "custom", "target_format": "dxf", "target_version": "2010", '
        '"collision_policy": "overwrite", "timeout_seconds": 30}',
        encoding="utf-8",
    )

    profile = load_profile(custom)
    assert profile.name == "custom"
    assert profile.target_format == CadFormat.DXF
    assert profile.target_version == CadVersion.V2010
    assert profile.collision_policy == CollisionPolicy.OVERWRITE
    assert profile.timeout_seconds == 30.0


def test_invalid_profiles_raise_value_error(tmp_path: Path) -> None:
    missing_ver = tmp_path / "bad_dwg.json"
    missing_ver.write_text('{"target_format": "dwg"}', encoding="utf-8")
    with pytest.raises(ValueError, match="target_version"):
        load_profile(missing_ver)

    bad_timeout = tmp_path / "bad_timeout.json"
    bad_timeout.write_text(
        '{"target_format": "emf", "timeout_seconds": -5}',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="timeout_seconds"):
        load_profile(bad_timeout)

    with pytest.raises(FileNotFoundError):
        load_profile("perfil_que_no_existe")
