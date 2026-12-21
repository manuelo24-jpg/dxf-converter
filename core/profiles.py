import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ezdxf.addons.drawing.config import BackgroundPolicy, ColorPolicy

from core.models import CadFormat, CadVersion, CollisionPolicy
from core.paths import get_resource_path
from engines.emf import EmfOptions

DEFAULT_PROFILES_DIR: Path = get_resource_path("config", "profiles")

_BACKGROUND_POLICIES: dict[str, BackgroundPolicy] = {
    "white": BackgroundPolicy.WHITE,
    "black": BackgroundPolicy.BLACK,
    "off": BackgroundPolicy.OFF,
    "default": BackgroundPolicy.DEFAULT,
}

_COLOR_POLICIES: dict[str, ColorPolicy] = {
    "black": ColorPolicy.BLACK,
    "white": ColorPolicy.WHITE,
    "color": ColorPolicy.COLOR,
}


@dataclass(slots=True)
class ConversionProfile:
    name: str
    description: str
    target_format: CadFormat
    target_version: CadVersion | None = None
    collision_policy: CollisionPolicy = CollisionPolicy.RENAME
    explode_regions: bool = False
    ignore_reinforcement: bool = False
    timeout_seconds: float = 60.0
    emf_options: EmfOptions | None = None


def list_profiles(profiles_dir: Path | None = None) -> list[str]:
    base_dir = profiles_dir if profiles_dir is not None else get_resource_path("config", "profiles")
    if not base_dir.is_dir():
        return []
    return sorted(p.stem for p in base_dir.glob("*.json"))


def load_profile(
    name_or_path: str | Path,
    profiles_dir: Path | None = None,
) -> ConversionProfile:
    path = _resolve_profile_path(name_or_path, profiles_dir)
    if not path.is_file():
        raise FileNotFoundError(f"Perfil de conversión no encontrado: {name_or_path}")

    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"JSON inválido en perfil '{path.name}': {exc}") from exc

    if not isinstance(raw, dict):
        raise TypeError(f"El perfil '{path.name}' debe contener un objeto JSON.")

    return _parse_profile_dict(raw, fallback_name=path.stem)


def _resolve_profile_path(name_or_path: str | Path, profiles_dir: Path | None) -> Path:
    candidate = Path(name_or_path)
    if candidate.is_file():
        return candidate

    base_dir = profiles_dir if profiles_dir is not None else get_resource_path("config", "profiles")
    if candidate.suffix.lower() == ".json":
        return base_dir / candidate.name
    return base_dir / f"{candidate.name}.json"


def _parse_profile_dict(raw: dict[str, Any], fallback_name: str) -> ConversionProfile:
    raw_format = raw.get("target_format")
    if not isinstance(raw_format, str):
        raise TypeError("El perfil debe especificar 'target_format' (dxf, dwg o emf).")
    try:
        target_format = CadFormat(raw_format.strip().lower())
    except ValueError as exc:
        raise ValueError(f"Formato de destino no válido en perfil: '{raw_format}'") from exc

    raw_version = raw.get("target_version")
    target_version: CadVersion | None = None
    if raw_version is not None:
        if not isinstance(raw_version, str):
            raise ValueError("'target_version' debe ser una cadena o null.")
        target_version = CadVersion.from_label(raw_version)

    if target_format in (CadFormat.DXF, CadFormat.DWG) and target_version is None:
        raise ValueError(
            f"El perfil para '{target_format.value}' debe especificar 'target_version'."
        )

    raw_collision = raw.get("collision_policy", CollisionPolicy.RENAME.value)
    if not isinstance(raw_collision, str):
        raise TypeError("'collision_policy' debe ser una cadena.")
    try:
        collision_policy = CollisionPolicy(raw_collision.strip().lower())
    except ValueError as exc:
        raise ValueError(f"Política de colisiones no válida: '{raw_collision}'") from exc

    explode_regions = raw.get("explode_regions", False)
    if not isinstance(explode_regions, bool):
        raise TypeError("'explode_regions' debe ser booleano.")

    ignore_reinforcement = raw.get("ignore_reinforcement", False)
    if not isinstance(ignore_reinforcement, bool):
        raise TypeError("'ignore_reinforcement' debe ser booleano.")

    timeout_raw = raw.get("timeout_seconds", 60.0)
    if not isinstance(timeout_raw, (int, float)) or isinstance(timeout_raw, bool) or timeout_raw <= 0:
        raise ValueError("'timeout_seconds' debe ser un número mayor que 0.")

    emf_options = _parse_emf_options(raw.get("emf_options"))

    return ConversionProfile(
        name=str(raw.get("name", fallback_name)),
        description=str(raw.get("description", "")),
        target_format=target_format,
        target_version=target_version,
        collision_policy=collision_policy,
        explode_regions=explode_regions,
        ignore_reinforcement=ignore_reinforcement,
        timeout_seconds=float(timeout_raw),
        emf_options=emf_options,
    )


def _parse_emf_options(raw: Any) -> EmfOptions | None:
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise TypeError("'emf_options' debe ser un objeto JSON.")

    margin_mm = raw.get("margin_mm", 2.0)
    scale = raw.get("scale", 1.0)
    fit_page = raw.get("fit_page", False)
    bg_raw = str(raw.get("background_policy", "white")).strip().lower()
    color_raw = str(raw.get("color_policy", "black")).strip().lower()

    if not isinstance(margin_mm, (int, float)) or isinstance(margin_mm, bool) or margin_mm < 0:
        raise ValueError("'emf_options.margin_mm' debe ser un número >= 0.")
    if not isinstance(scale, (int, float)) or isinstance(scale, bool) or scale <= 0:
        raise ValueError("'emf_options.scale' debe ser un número > 0.")
    if not isinstance(fit_page, bool):
        raise TypeError("'emf_options.fit_page' debe ser booleano.")
    if bg_raw not in _BACKGROUND_POLICIES:
        raise ValueError(f"'emf_options.background_policy' no válida: '{bg_raw}'")
    if color_raw not in _COLOR_POLICIES:
        raise ValueError(f"'emf_options.color_policy' no válida: '{color_raw}'")

    return EmfOptions(
        margin_mm=float(margin_mm),
        scale=float(scale),
        fit_page=fit_page,
        background_policy=_BACKGROUND_POLICIES[bg_raw],
        color_policy=_COLOR_POLICIES[color_raw],
    )
