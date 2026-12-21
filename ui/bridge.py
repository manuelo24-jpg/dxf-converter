import json
import logging
import os
import subprocess
import sys
import threading
import zipfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Protocol

from core.batch import (
    BatchConverter,
    BatchRequest,
    BatchSummary,
    discover_cad_files,
    export_report_csv,
    export_report_json,
)
from core.factory import build_converter
from core.models import (
    CadFormat,
    CadVersion,
    CollisionPolicy,
    ConversionResult,
    ConversionStatus,
)
from core.paths import get_default_output_dir
from core.preview import render_cad_preview_svg
from core.profiles import ConversionProfile, list_profiles, load_profile

logger = logging.getLogger(__name__)


class WebViewWindowLike(Protocol):
    def evaluate_js(self, script: str) -> Any: ...
    def create_file_dialog(
        self,
        dialog_type: int = 10,
        directory: str = "",
        allow_multiple: bool = False,
        save_filename: str = "",
        file_types: Sequence[str] = (),
    ) -> Sequence[str] | str | None: ...


class CadBridge:
    def __init__(self, profiles_dir: Path | None = None) -> None:
        self._window: WebViewWindowLike | None = None
        self._profiles_dir = profiles_dir
        self._lock = threading.Lock()
        self._cancel_event: threading.Event | None = None
        self._worker_thread: threading.Thread | None = None
        self._last_summary: BatchSummary | None = None
        self._last_output_dir: Path | None = None

    def attach_window(self, window: WebViewWindowLike) -> None:
        self._window = window

    def get_initial_state(self) -> dict[str, Any]:
        return {
            "default_output_dir": str(get_default_output_dir().resolve()),
            "profiles": self.list_profiles(),
        }

    def list_profiles(self) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for name in list_profiles(self._profiles_dir):
            try:
                profile = load_profile(name, self._profiles_dir)
            except (FileNotFoundError, ValueError, TypeError) as exc:
                logger.warning("Perfil '%s' omitido por error: %s", name, exc)
                continue
            items.append(self._serialize_profile(profile))
        return items

    def pick_files(self) -> list[str]:
        if self._window is None:
            return []
        import webview

        result = self._window.create_file_dialog(
            webview.FileDialog.OPEN,
            allow_multiple=True,
            file_types=("Archivos CAD (*.dxf;*.dwg)", "Todos los archivos (*.*)"),
        )
        if not result:
            return []
        return [str(p) for p in result]

    def pick_folder(self) -> str | None:
        if self._window is None:
            return None
        import webview

        result = self._window.create_file_dialog(webview.FileDialog.FOLDER)
        if not result:
            return None
        return str(result[0])

    def pick_output_dir(self) -> str | None:
        return self.pick_folder()

    def inspect_paths(self, raw_paths: list[str]) -> list[dict[str, Any]]:
        entries: list[dict[str, Any]] = []
        for raw in raw_paths:
            path = Path(raw)
            if not path.exists():
                continue
            is_dir = path.is_dir()
            if not is_dir and path.suffix.lower() not in {".dxf", ".dwg"}:
                continue
            entries.append(
                {
                    "path": str(path),
                    "name": path.name,
                    "is_dir": is_dir,
                    "ext": "" if is_dir else path.suffix.lower().lstrip("."),
                }
            )
        return entries

    def count_queue_files(self, raw_paths: list[str], recursive: bool = False) -> int:
        paths = [Path(p) for p in raw_paths]
        return len(discover_cad_files(paths, recursive=recursive))

    def start_batch(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            if self._worker_thread is not None and self._worker_thread.is_alive():
                return {"ok": False, "error": "Ya hay una conversión en curso."}

        try:
            batch_request, profile = self._parse_batch_payload(payload)
        except (FileNotFoundError, ValueError, TypeError) as exc:
            return {"ok": False, "error": str(exc)}

        cancel_event = threading.Event()
        with self._lock:
            self._cancel_event = cancel_event
            self._last_summary = None
            self._last_output_dir = batch_request.output_dir
            thread = threading.Thread(
                target=self._run_batch_thread,
                args=(batch_request, profile, cancel_event),
                daemon=True,
                name="cad-batch-worker",
            )
            self._worker_thread = thread
            thread.start()

        return {"ok": True}

    def cancel_batch(self) -> dict[str, Any]:
        with self._lock:
            if self._cancel_event is not None:
                self._cancel_event.set()
                return {"ok": True}
        return {"ok": False, "error": "No hay ninguna conversión activa."}

    def get_preview(self, file_path: str) -> dict[str, Any]:
        data = render_cad_preview_svg(Path(file_path))
        return {
            "path": file_path,
            "name": Path(file_path).name,
            "svg": data.svg_text,
            "format": data.source_format,
            "dxf_version": data.dxf_version,
            "entity_count": data.entity_count,
            "layer_count": data.layer_count,
            "width": data.width,
            "height": data.height,
            "warnings": data.warnings,
            "error": data.error,
        }

    def export_report(self, kind: str) -> dict[str, Any]:
        normalized = kind.strip().lower()
        if normalized not in {"csv", "json"}:
            return {"ok": False, "error": f"Formato de informe no soportado: {kind}"}

        with self._lock:
            summary = self._last_summary

        if summary is None:
            return {"ok": False, "error": "No hay resultados de lote para exportar."}

        if self._window is None:
            return {"ok": False, "error": "Ventana no disponible para abrir diálogo."}

        import webview

        default_name = f"informe_lote.{normalized}"
        file_types = (
            ("Archivo CSV (*.csv)",)
            if normalized == "csv"
            else ("Archivo JSON (*.json)",)
        )
        chosen = self._window.create_file_dialog(
            webview.FileDialog.SAVE,
            save_filename=default_name,
            file_types=file_types,
        )
        if not chosen:
            return {"ok": False, "cancelled": True}

        target = Path(chosen if isinstance(chosen, str) else chosen[0])
        if normalized == "csv":
            export_report_csv(summary, target)
        else:
            export_report_json(summary, target)
        return {"ok": True, "path": str(target)}

    def export_zip(self) -> dict[str, Any]:
        with self._lock:
            summary = self._last_summary
            base_out_dir = self._last_output_dir

        if summary is None:
            return {"ok": False, "error": "No hay resultados de lote para exportar."}

        valid_files = [
            r.output_path
            for r in summary.results
            if r.status in (ConversionStatus.OK, ConversionStatus.WARNING)
            and r.output_path is not None
            and r.output_path.is_file()
        ]
        if not valid_files:
            return {"ok": False, "error": "No hay archivos convertidos con éxito para comprimir."}

        if self._window is None:
            return {"ok": False, "error": "Ventana no disponible para abrir diálogo."}

        import webview

        chosen = self._window.create_file_dialog(
            webview.FileDialog.SAVE,
            save_filename="lote_convertido.zip",
            file_types=("Archivo ZIP (*.zip)",),
        )
        if not chosen:
            return {"ok": False, "cancelled": True}

        target = Path(chosen if isinstance(chosen, str) else chosen[0])
        target.parent.mkdir(parents=True, exist_ok=True)
        resolved_base = base_out_dir.resolve() if base_out_dir is not None else None
        used_names: set[str] = set()

        with zipfile.ZipFile(target, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for file_path in valid_files:
                resolved_file = file_path.resolve()
                if resolved_base is not None:
                    try:
                        arcname = resolved_file.relative_to(resolved_base).as_posix()
                    except ValueError:
                        arcname = file_path.name
                else:
                    arcname = file_path.name

                if arcname.lower() in used_names:
                    stem = Path(arcname).stem
                    suffix = Path(arcname).suffix
                    parent = Path(arcname).parent.as_posix()
                    idx = 1
                    while True:
                        candidate = f"{stem}_{idx}{suffix}"
                        if parent and parent != ".":
                            candidate = f"{parent}/{candidate}"
                        if candidate.lower() not in used_names:
                            arcname = candidate
                            break
                        idx += 1

                used_names.add(arcname.lower())
                zf.write(resolved_file, arcname=arcname)

        return {"ok": True, "path": str(target), "count": len(valid_files)}

    def reveal_in_folder(self, path: str) -> dict[str, Any]:
        target = Path(path.strip())
        if not target.exists():
            return self.open_folder(str(target.parent))
        resolved = target.resolve()
        if sys.platform == "win32" and resolved.is_file():
            try:
                subprocess.Popen(["explorer", f"/select,{resolved}"])
            except OSError as exc:
                return {"ok": False, "error": str(exc)}
            return {"ok": True}
        return self.open_folder(str(resolved))

    def open_folder(self, path: str) -> dict[str, Any]:
        cleaned = path.strip()
        target = Path(cleaned) if cleaned else get_default_output_dir()
        if target.is_file():
            target = target.parent
        target.mkdir(parents=True, exist_ok=True)
        try:
            os.startfile(str(target.resolve()))
        except OSError as exc:
            return {"ok": False, "error": str(exc)}
        return {"ok": True}

    def emit_event(self, payload: dict[str, Any]) -> None:
        window = self._window
        if window is None:
            return
        serialized = json.dumps(payload, ensure_ascii=False)
        try:
            window.evaluate_js(
                f"window.__cadConverterEvent && window.__cadConverterEvent({serialized});"
            )
        except Exception as exc:  # noqa: BLE001
            logger.debug("No se pudo emitir evento a JS: %s", exc)

    def _run_batch_thread(
        self,
        batch_request: BatchRequest,
        profile: ConversionProfile | None,
        cancel_event: threading.Event,
    ) -> None:
        try:
            emf_options = profile.emf_options if profile is not None else None
            converter = build_converter(emf_options=emf_options)
            batch_converter = BatchConverter(converter)

            discovered = discover_cad_files(batch_request.inputs, recursive=batch_request.recursive)
            self.emit_event({"type": "batch_started", "total": len(discovered)})

            def _on_progress(completed: int, total: int, result: ConversionResult) -> None:
                self.emit_event(
                    {
                        "type": "batch_progress",
                        "completed": completed,
                        "total": total,
                        "result": self._serialize_result(result),
                    }
                )

            summary = batch_converter.run(
                batch_request,
                cancel_event=cancel_event,
                on_progress=_on_progress,
            )
            with self._lock:
                self._last_summary = summary

            self.emit_event(
                {
                    "type": "batch_finished",
                    "summary": self._serialize_summary(summary),
                }
            )
        except Exception as exc:
            logger.exception("Error inesperado en lote desde UI")
            self.emit_event({"type": "batch_error", "error": str(exc)})
        finally:
            with self._lock:
                self._cancel_event = None
                self._worker_thread = None

    def _parse_batch_payload(
        self,
        payload: dict[str, Any],
    ) -> tuple[BatchRequest, ConversionProfile | None]:
        raw_inputs = payload.get("inputs")
        if not isinstance(raw_inputs, list) or len(raw_inputs) == 0:
            raise ValueError("Añade al menos un archivo o carpeta antes de convertir.")
        inputs = [Path(str(item)) for item in raw_inputs]

        out_dir_raw = str(payload.get("output_dir", "")).strip()
        if not out_dir_raw:
            raise ValueError("Especifica una carpeta de salida.")

        profile_name = payload.get("profile")
        profile: ConversionProfile | None = None
        if isinstance(profile_name, str) and profile_name.strip():
            profile = load_profile(profile_name.strip(), self._profiles_dir)

        raw_format = payload.get("target_format")
        target_format = (
            CadFormat(str(raw_format).strip().lower())
            if raw_format
            else (profile.target_format if profile is not None else None)
        )
        if target_format is None:
            raise ValueError("Debes seleccionar un formato de salida.")

        raw_version = payload.get("target_version")
        if target_format == CadFormat.EMF:
            target_version: CadVersion | None = None
        elif raw_version:
            target_version = CadVersion.from_label(str(raw_version))
        elif profile is not None:
            target_version = profile.target_version
        else:
            raise ValueError(f"Debes seleccionar una versión para {target_format.value.upper()}.")

        raw_collision = payload.get("collision_policy")
        collision_policy = (
            CollisionPolicy(str(raw_collision).strip().lower())
            if raw_collision
            else (profile.collision_policy if profile is not None else CollisionPolicy.RENAME)
        )

        explode_raw = payload.get("explode_regions")
        explode_regions = (
            bool(explode_raw)
            if isinstance(explode_raw, bool)
            else (profile.explode_regions if profile is not None else False)
        )

        ignore_reinf_raw = payload.get("ignore_reinforcement")
        ignore_reinforcement = (
            bool(ignore_reinf_raw)
            if isinstance(ignore_reinf_raw, bool)
            else (profile.ignore_reinforcement if profile is not None else False)
        )

        workers_raw = int(payload.get("max_workers", 4))
        max_workers = max(1, min(8, workers_raw))
        timeout_seconds = profile.timeout_seconds if profile is not None else 60.0

        return (
            BatchRequest(
                inputs=inputs,
                output_dir=Path(out_dir_raw),
                target_format=target_format,
                target_version=target_version,
                collision_policy=collision_policy,
                timeout_seconds=timeout_seconds,
                explode_regions=explode_regions,
                ignore_reinforcement=ignore_reinforcement,
                recursive=bool(payload.get("recursive", False)),
                preserve_tree=bool(payload.get("preserve_tree", False)),
                max_workers=max_workers,
            ),
            profile,
        )

    @staticmethod
    def _serialize_profile(profile: ConversionProfile) -> dict[str, Any]:
        return {
            "name": profile.name,
            "description": profile.description,
            "target_format": profile.target_format.value,
            "target_version": profile.target_version.value if profile.target_version else None,
            "collision_policy": profile.collision_policy.value,
            "explode_regions": profile.explode_regions,
            "ignore_reinforcement": profile.ignore_reinforcement,
            "timeout_seconds": profile.timeout_seconds,
        }

    @staticmethod
    def _serialize_result(result: ConversionResult) -> dict[str, Any]:
        return {
            "source_path": str(result.request.source_path),
            "file_name": result.request.source_path.name,
            "output_path": str(result.output_path) if result.output_path is not None else None,
            "status": result.status.value,
            "duration_seconds": round(result.duration_seconds, 3),
            "engine_name": result.engine_name,
            "engine_version": result.engine_version,
            "infos": result.infos,
            "warnings": result.warnings,
            "error": result.error,
        }

    @classmethod
    def _serialize_summary(cls, summary: BatchSummary) -> dict[str, Any]:
        return {
            "total": summary.total,
            "completed": summary.completed,
            "ok": summary.ok,
            "warnings": summary.warnings,
            "errors": summary.errors,
            "cancelled": summary.cancelled,
            "duration_seconds": round(summary.duration_seconds, 3),
            "files_per_minute": round(summary.files_per_minute, 1),
        }
