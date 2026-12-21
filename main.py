import argparse
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

from core.batch import (
    BatchConverter,
    BatchRequest,
    export_report_csv,
    export_report_json,
)
from core.factory import build_converter
from core.models import (
    CadFormat,
    CadVersion,
    CollisionPolicy,
    ConversionRequest,
    ConversionResult,
    ConversionStatus,
)
from core.profiles import ConversionProfile, load_profile


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Conversor CAD 2D (DXF / DWG / EMF)")
    parser.add_argument(
        "inputs",
        nargs="+",
        type=Path,
        help="Uno o varios archivos DXF/DWG o carpetas de entrada",
    )
    parser.add_argument(
        "--profile",
        default=None,
        help="Nombre de perfil en config/profiles/ o ruta a un JSON de perfil",
    )
    parser.add_argument(
        "--to",
        default=None,
        choices=[fmt.value for fmt in CadFormat],
        help="Formato de salida (dxf, dwg, emf). Requerido si no se usa --profile.",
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
        default=None,
        choices=[p.value for p in CollisionPolicy],
        help="Política si el archivo destino ya existe (rename, overwrite, skip)",
    )
    parser.add_argument(
        "--explode-regions",
        action="store_true",
        default=None,
        help="Descomponer entidades ACIS REGION a contornos 2D (para DWG >= 2004 y DXF R12).",
    )
    parser.add_argument(
        "--ignore-reinforcement",
        action="store_true",
        default=None,
        help="Ignorar entidades de refuerzo (capas de refuerzo/acero o líneas discontinuas).",
    )
    parser.add_argument(
        "--recursive",
        action="store_true",
        default=False,
        help="Incluir subcarpetas al procesar carpetas en lote.",
    )
    parser.add_argument(
        "--preserve-tree",
        action="store_true",
        default=False,
        help="Preservar la estructura de subcarpetas en la carpeta de salida.",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=4,
        help="Número de workers concurrentes en modo lote (por defecto: 4).",
    )
    parser.add_argument(
        "--report-json",
        type=Path,
        default=None,
        help="Ruta opcional para guardar el informe de lote en JSON.",
    )
    parser.add_argument(
        "--report-csv",
        type=Path,
        default=None,
        help="Ruta opcional para guardar el informe de lote en CSV.",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    args = parse_args(argv)

    profile: ConversionProfile | None = None
    if args.profile is not None:
        try:
            profile = load_profile(args.profile)
        except (FileNotFoundError, ValueError, TypeError) as exc:
            print(f"ERROR cargando perfil: {exc}", file=sys.stderr)
            return 2

    if args.to is not None:
        target_format = CadFormat(args.to)
    elif profile is not None:
        target_format = profile.target_format
    else:
        print("ERROR: debes especificar --to o --profile.", file=sys.stderr)
        return 2

    if args.version is not None:
        try:
            target_version: CadVersion | None = CadVersion.from_label(args.version)
        except ValueError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 2
    elif profile is not None:
        target_version = profile.target_version
    else:
        target_version = None

    collision_policy = (
        CollisionPolicy(args.collision)
        if args.collision is not None
        else (profile.collision_policy if profile is not None else CollisionPolicy.RENAME)
    )
    explode_regions = (
        True
        if args.explode_regions is True
        else (profile.explode_regions if profile is not None else False)
    )
    ignore_reinforcement = (
        True
        if args.ignore_reinforcement is True
        else (profile.ignore_reinforcement if profile is not None else False)
    )
    timeout_seconds = profile.timeout_seconds if profile is not None else 60.0
    emf_options = profile.emf_options if profile is not None else None

    converter = build_converter(emf_options=emf_options)
    inputs: list[Path] = list(args.inputs)

    is_single_file = (
        len(inputs) == 1
        and inputs[0].is_file()
        and args.report_json is None
        and args.report_csv is None
    )

    if is_single_file:
        request = ConversionRequest(
            source_path=inputs[0],
            output_dir=args.out,
            target_format=target_format,
            target_version=target_version,
            collision_policy=collision_policy,
            timeout_seconds=timeout_seconds,
            explode_regions=explode_regions,
            ignore_reinforcement=ignore_reinforcement,
        )
        result = converter.convert(request)
        if result.status == ConversionStatus.ERROR:
            print(f"ERROR: {result.error}", file=sys.stderr)
            return 1

        print(
            f"Estado: {result.status.value} | Salida: {result.output_path} | "
            f"Tiempo: {result.duration_seconds:.2f}s"
        )
        for info in result.infos:
            print(f"INFO: {info}")
        for warning in result.warnings:
            print(f"AVISO: {warning}")
        return 0

    batch_converter = BatchConverter(converter)
    batch_request = BatchRequest(
        inputs=inputs,
        output_dir=args.out,
        target_format=target_format,
        target_version=target_version,
        collision_policy=collision_policy,
        timeout_seconds=timeout_seconds,
        explode_regions=explode_regions,
        ignore_reinforcement=ignore_reinforcement,
        recursive=bool(args.recursive),
        preserve_tree=bool(args.preserve_tree),
        max_workers=max(1, int(args.workers)),
    )

    def _on_progress(completed: int, total: int, res: ConversionResult) -> None:
        print(
            f"[{completed}/{total}] {res.request.source_path.name} -> "
            f"{res.status.value} ({res.duration_seconds:.2f}s)"
        )

    summary = batch_converter.run(batch_request, on_progress=_on_progress)

    if args.report_json is not None:
        export_report_json(summary, args.report_json)
    if args.report_csv is not None:
        export_report_csv(summary, args.report_csv)

    print(
        f"Lote finalizado: total={summary.total} ok={summary.ok} "
        f"warnings={summary.warnings} errors={summary.errors} "
        f"tiempo={summary.duration_seconds:.2f}s ({summary.files_per_minute:.1f} arch/min)"
    )
    return 1 if summary.errors > 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
