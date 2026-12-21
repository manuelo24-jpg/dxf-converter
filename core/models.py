from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path


class CadFormat(StrEnum):
    DXF = "dxf"
    DWG = "dwg"
    EMF = "emf"

    @classmethod
    def from_path(cls, path: Path) -> "CadFormat":
        ext = path.suffix.lower().lstrip(".")
        try:
            return cls(ext)
        except ValueError as exc:
            raise ValueError(f"Formato no soportado: '{path.suffix}'") from exc


class CadVersion(StrEnum):
    R12 = "AC1009"
    R13 = "AC1012"
    R14 = "AC1014"
    V2000 = "AC1015"
    V2004 = "AC1018"
    V2007 = "AC1021"
    V2010 = "AC1024"
    V2013 = "AC1027"
    V2018 = "AC1032"

    @classmethod
    def from_label(cls, label: str) -> "CadVersion":
        normalized = label.strip().upper()
        aliases: dict[str, CadVersion] = {
            "R12": cls.R12,
            "R13": cls.R13,
            "R14": cls.R14,
            "2000": cls.V2000,
            "V2000": cls.V2000,
            "2004": cls.V2004,
            "V2004": cls.V2004,
            "2007": cls.V2007,
            "V2007": cls.V2007,
            "2010": cls.V2010,
            "V2010": cls.V2010,
            "2013": cls.V2013,
            "V2013": cls.V2013,
            "2018": cls.V2018,
            "V2018": cls.V2018,
        }
        if normalized in aliases:
            return aliases[normalized]
        try:
            return cls(normalized)
        except ValueError as exc:
            raise ValueError(f"Versión CAD no reconocida: '{label}'") from exc


class ConversionStatus(StrEnum):
    OK = "ok"
    WARNING = "warning"
    ERROR = "error"


class CollisionPolicy(StrEnum):
    RENAME = "rename"
    OVERWRITE = "overwrite"
    SKIP = "skip"


@dataclass(slots=True)
class ConversionRequest:
    source_path: Path
    output_dir: Path
    target_format: CadFormat
    target_version: CadVersion | None = None
    collision_policy: CollisionPolicy = CollisionPolicy.RENAME
    timeout_seconds: float = 60.0
    explode_regions: bool = False
    ignore_reinforcement: bool = False


@dataclass(slots=True)
class ConversionResult:
    request: ConversionRequest
    status: ConversionStatus
    output_path: Path | None = None
    engine_name: str = ""
    engine_version: str = ""
    duration_seconds: float = 0.0
    infos: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    error: str | None = None