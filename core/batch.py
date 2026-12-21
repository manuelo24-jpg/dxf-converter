import csv
import json
import threading
import time
from collections.abc import Callable, Sequence
from concurrent.futures import Future, ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path

from core.converter import Converter
from core.models import (
    CadFormat,
    CadVersion,
    CollisionPolicy,
    ConversionRequest,
    ConversionResult,
    ConversionStatus,
)

SUPPORTED_INPUT_SUFFIXES: frozenset[str] = frozenset({".dxf", ".dwg"})

ProgressCallback = Callable[[int, int, ConversionResult], None]


@dataclass(slots=True)
class BatchRequest:
    inputs: Sequence[Path]
    output_dir: Path
    target_format: CadFormat
    target_version: CadVersion | None = None
    collision_policy: CollisionPolicy = CollisionPolicy.RENAME
    timeout_seconds: float = 60.0
    explode_regions: bool = False
    ignore_reinforcement: bool = False
    recursive: bool = False
    preserve_tree: bool = False
    max_workers: int = 4


@dataclass(slots=True)
class BatchSummary:
    total: int
    completed: int
    ok: int
    warnings: int
    errors: int
    cancelled: bool
    duration_seconds: float
    results: list[ConversionResult] = field(default_factory=list)

    @property
    def files_per_minute(self) -> float:
        if self.duration_seconds <= 0.0:
            return 0.0
        return (self.completed / self.duration_seconds) * 60.0


def discover_cad_files(
    inputs: Sequence[Path],
    *,
    recursive: bool = False,
) -> list[tuple[Path, Path | None]]:
    discovered: list[tuple[Path, Path | None]] = []
    seen: set[Path] = set()

    for raw_input in inputs:
        if raw_input.is_file():
            resolved = raw_input.resolve()
            if raw_input.suffix.lower() in SUPPORTED_INPUT_SUFFIXES and resolved not in seen:
                seen.add(resolved)
                discovered.append((raw_input, None))
        elif raw_input.is_dir():
            iterator = raw_input.rglob("*") if recursive else raw_input.iterdir()
            candidates = sorted(
                (
                    p
                    for p in iterator
                    if p.is_file() and p.suffix.lower() in SUPPORTED_INPUT_SUFFIXES
                ),
                key=lambda p: str(p).lower(),
            )
            for path in candidates:
                resolved = path.resolve()
                if resolved not in seen:
                    seen.add(resolved)
                    discovered.append((path, raw_input))

    return discovered


class BatchConverter:
    def __init__(self, converter: Converter) -> None:
        self._converter = converter

    def run(
        self,
        batch: BatchRequest,
        *,
        cancel_event: threading.Event | None = None,
        on_progress: ProgressCallback | None = None,
    ) -> BatchSummary:
        start = time.perf_counter()
        entries = discover_cad_files(batch.inputs, recursive=batch.recursive)
        total = len(entries)

        if total == 0:
            return BatchSummary(
                total=0,
                completed=0,
                ok=0,
                warnings=0,
                errors=0,
                cancelled=bool(cancel_event and cancel_event.is_set()),
                duration_seconds=time.perf_counter() - start,
                results=[],
            )

        requests = [self._build_request(path, root, batch) for path, root in entries]
        results: list[ConversionResult] = []
        completed = 0
        cancelled = False

        workers = max(1, batch.max_workers)
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures: dict[Future[ConversionResult], ConversionRequest] = {}
            for req in requests:
                if cancel_event is not None and cancel_event.is_set():
                    cancelled = True
                    break
                future = executor.submit(self._run_single, req, cancel_event)
                futures[future] = req

            for future in as_completed(futures):
                req = futures[future]
                if future.cancelled():
                    cancelled = True
                    continue
                try:
                    res = future.result()
                except Exception as exc:  # noqa: BLE001
                    res = ConversionResult(
                        request=req,
                        status=ConversionStatus.ERROR,
                        error=f"Error inesperado en lote: {exc}",
                    )

                results.append(res)
                completed += 1
                if on_progress is not None:
                    on_progress(completed, total, res)

                if cancel_event is not None and cancel_event.is_set():
                    cancelled = True
                    for pending in futures:
                        pending.cancel()

        ok_count = sum(1 for r in results if r.status == ConversionStatus.OK)
        warn_count = sum(1 for r in results if r.status == ConversionStatus.WARNING)
        err_count = sum(1 for r in results if r.status == ConversionStatus.ERROR)

        return BatchSummary(
            total=total,
            completed=completed,
            ok=ok_count,
            warnings=warn_count,
            errors=err_count,
            cancelled=cancelled or (cancel_event is not None and cancel_event.is_set()),
            duration_seconds=time.perf_counter() - start,
            results=results,
        )

    def _run_single(
        self,
        request: ConversionRequest,
        cancel_event: threading.Event | None,
    ) -> ConversionResult:
        if cancel_event is not None and cancel_event.is_set():
            return ConversionResult(
                request=request,
                status=ConversionStatus.ERROR,
                error="Conversión cancelada antes de iniciarse.",
            )
        return self._converter.convert(request)

    @staticmethod
    def _build_request(
        file_path: Path,
        base_root: Path | None,
        batch: BatchRequest,
    ) -> ConversionRequest:
        target_dir = batch.output_dir
        if batch.preserve_tree and base_root is not None:
            rel_parent = file_path.parent.relative_to(base_root)
            target_dir = batch.output_dir / rel_parent

        return ConversionRequest(
            source_path=file_path,
            output_dir=target_dir,
            target_format=batch.target_format,
            target_version=batch.target_version,
            collision_policy=batch.collision_policy,
            timeout_seconds=batch.timeout_seconds,
            explode_regions=batch.explode_regions,
            ignore_reinforcement=batch.ignore_reinforcement,
        )


def export_report_json(summary: BatchSummary, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "total": summary.total,
        "completed": summary.completed,
        "ok": summary.ok,
        "warnings": summary.warnings,
        "errors": summary.errors,
        "cancelled": summary.cancelled,
        "duration_seconds": round(summary.duration_seconds, 4),
        "files_per_minute": round(summary.files_per_minute, 2),
        "results": [
            {
                "source_path": str(r.request.source_path),
                "output_path": str(r.output_path) if r.output_path is not None else None,
                "status": r.status.value,
                "duration_seconds": round(r.duration_seconds, 4),
                "engine_name": r.engine_name,
                "engine_version": r.engine_version,
                "infos": r.infos,
                "warnings": r.warnings,
                "error": r.error,
            }
            for r in summary.results
        ],
    }
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")


def export_report_csv(summary: BatchSummary, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "source_path",
        "output_path",
        "status",
        "duration_seconds",
        "engine_name",
        "engine_version",
        "infos",
        "warnings",
        "error",
    ]
    with path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for r in summary.results:
            writer.writerow(
                {
                    "source_path": str(r.request.source_path),
                    "output_path": str(r.output_path) if r.output_path is not None else "",
                    "status": r.status.value,
                    "duration_seconds": f"{r.duration_seconds:.4f}",
                    "engine_name": r.engine_name,
                    "engine_version": r.engine_version,
                    "infos": " | ".join(r.infos),
                    "warnings": " | ".join(r.warnings),
                    "error": r.error or "",
                }
            )
