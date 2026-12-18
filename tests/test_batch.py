import csv
import json
import threading
from pathlib import Path

from ezdxf.filemanagement import new as new_dxf

from core.batch import (
    BatchConverter,
    BatchRequest,
    export_report_csv,
    export_report_json,
)
from core.converter import Converter
from core.factory import build_registry
from core.models import (
    CadFormat,
    CadVersion,
    CollisionPolicy,
    ConversionResult,
    ConversionStatus,
)


def _write_simple_dxf(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = new_dxf(dxfversion="R2018")
    doc.modelspace().add_line((0, 0), (50, 0))
    doc.modelspace().add_circle((25, 10), radius=5)
    doc.saveas(path)


def test_batch_mixed_valid_and_corrupt_with_reports(tmp_path: Path) -> None:
    in_dir = tmp_path / "in"
    out_dir = tmp_path / "out"
    _write_simple_dxf(in_dir / "ok1.dxf")
    _write_simple_dxf(in_dir / "ok2.dxf")
    corrupt = in_dir / "roto.dxf"
    corrupt.write_text("corrupto", encoding="utf-8")

    progress_events: list[tuple[int, int, ConversionStatus]] = []

    def _progress(done: int, total: int, res: ConversionResult) -> None:
        progress_events.append((done, total, res.status))

    batch = BatchConverter(Converter(build_registry()))
    summary = batch.run(
        BatchRequest(
            inputs=[in_dir],
            output_dir=out_dir,
            target_format=CadFormat.DXF,
            target_version=CadVersion.V2018,
            max_workers=2,
        ),
        on_progress=_progress,
    )

    assert summary.total == 3
    assert summary.completed == 3
    assert summary.ok == 2
    assert summary.errors == 1
    assert not summary.cancelled
    assert len(progress_events) == 3

    json_report = tmp_path / "reports" / "summary.json"
    csv_report = tmp_path / "reports" / "summary.csv"
    export_report_json(summary, json_report)
    export_report_csv(summary, csv_report)

    parsed = json.loads(json_report.read_text(encoding="utf-8"))
    assert parsed["total"] == 3
    assert parsed["ok"] == 2
    assert parsed["errors"] == 1
    assert len(parsed["results"]) == 3

    with csv_report.open("r", encoding="utf-8-sig", newline="") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 3
    assert {row["status"] for row in rows} == {"ok", "error"}


def test_batch_recursive_preserve_tree_and_collision_skip(tmp_path: Path) -> None:
    in_dir = tmp_path / "in"
    out_dir = tmp_path / "out"
    _write_simple_dxf(in_dir / "a.dxf")
    _write_simple_dxf(in_dir / "sub" / "b.dxf")

    batch = BatchConverter(Converter(build_registry()))
    req = BatchRequest(
        inputs=[in_dir],
        output_dir=out_dir,
        target_format=CadFormat.DXF,
        target_version=CadVersion.V2018,
        recursive=True,
        preserve_tree=True,
        collision_policy=CollisionPolicy.SKIP,
        max_workers=2,
    )

    first = batch.run(req)
    assert first.total == 2
    assert first.ok == 2
    assert (out_dir / "a.dxf").is_file()
    assert (out_dir / "sub" / "b.dxf").is_file()

    second = batch.run(req)
    assert second.total == 2
    assert second.warnings == 2
    assert second.errors == 0


def test_batch_cancellation_before_start(tmp_path: Path) -> None:
    in_dir = tmp_path / "in"
    _write_simple_dxf(in_dir / "a.dxf")
    _write_simple_dxf(in_dir / "b.dxf")

    cancel = threading.Event()
    cancel.set()

    batch = BatchConverter(Converter(build_registry()))
    summary = batch.run(
        BatchRequest(
            inputs=[in_dir],
            output_dir=tmp_path / "out",
            target_format=CadFormat.DXF,
            target_version=CadVersion.V2018,
            max_workers=2,
        ),
        cancel_event=cancel,
    )

    assert summary.cancelled is True
    assert summary.completed == 0
