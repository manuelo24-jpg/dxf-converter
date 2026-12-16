import argparse
import logging
import sys
from pathlib import Path

from core.converter import Converter
from core.models import (
    CadFormat,
    CadVersion,
    CollisionPolicy,
    ConversionRequest,
    ConversionStatus,
)
from core.registry import RouteRegistry
from engines.dwg import (
    DWG_TARGET_VERSIONS,
    DWG_TO_DXF_DIRECT_VERSIONS,
    DXF_TO_DXF_ACADSHARP_VERSIONS,
    DwgEngine,
)
from engines.dxf import DXF_SUPPORTED_TARGET_VERSIONS, DxfEngine
from engines.emf import EmfEngine


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Conversor CAD (CLI de pruebas)")
    parser.add_argument("input_file", type=Path, help="Ruta al archivo DXF o DWG de entrada")
    parser.add_argument(
        "--to",
        required=True,
        choices=[fmt.value for fmt in CadFormat],
        help="Formato de salida (dxf, dwg, emf)",
    )
    parser.add_argument(
        "--version",
        default=None,
        help="Versión de AutoCAD de salida (ej. R12, R14, 2000, 2018). Requerido para DXF/DWG.",
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("output"),
        help="Carpeta de salida (por defecto: ./output)",
    )
    parser.add_argument(
        "--collision",
        default=CollisionPolicy.RENAME.value,
        choices=[p.value for p in CollisionPolicy],
        help="Política si el archivo destino ya existe",
    )
    parser.add_argument(
        "--explode-regions",
        action="store_true",
        default=False,
        help="Descomponer entidades ACIS REGION a contornos 2D (requerido para DWG >= 2004 y DXF R12).",
    )
    return parser.parse_args()


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    args = parse_args()

    target_format = CadFormat(args.to)
    target_version = CadVersion.from_label(args.version) if args.version else None

    request = ConversionRequest(
        source_path=args.input_file,
        output_dir=args.out,
        target_format=target_format,
        target_version=target_version,
        collision_policy=CollisionPolicy(args.collision),
        explode_regions=bool(args.explode_regions),
    )

    converter = Converter(build_registry())
    result = converter.convert(request)

    if result.status == ConversionStatus.ERROR:
        print(f"ERROR: {result.error}", file=sys.stderr)
        return 1

    print(f"Estado: {result.status.value} | Salida: {result.output_path} | Tiempo: {result.duration_seconds:.2f}s")
    for warning in result.warnings:
        print(f"AVISO: {warning}")
    return 0

def build_registry() -> RouteRegistry:
    registry = RouteRegistry()
    dxf_engine = DxfEngine()
    dwg_engine = DwgEngine(dxf_engine=dxf_engine)
    emf_engine = EmfEngine(dwg_engine=dwg_engine)
    registry.register(CadFormat.DXF, CadFormat.EMF, emf_engine, None)
    registry.register(CadFormat.DWG, CadFormat.EMF, emf_engine, None)

    for version in DXF_SUPPORTED_TARGET_VERSIONS:
        registry.register(CadFormat.DXF, CadFormat.DXF, dxf_engine, version)

    for version in DXF_TO_DXF_ACADSHARP_VERSIONS:
        registry.register(CadFormat.DXF, CadFormat.DXF, dwg_engine, version)

    for version in DWG_TARGET_VERSIONS:
        registry.register(CadFormat.DXF, CadFormat.DWG, dwg_engine, version)
        registry.register(CadFormat.DWG, CadFormat.DWG, dwg_engine, version)

    for version in DWG_TO_DXF_DIRECT_VERSIONS:
        registry.register(CadFormat.DWG, CadFormat.DXF, dwg_engine, version)

    registry.register(CadFormat.DWG, CadFormat.DXF, dwg_engine, CadVersion.R12)
    return registry


if __name__ == "__main__":
    raise SystemExit(main())