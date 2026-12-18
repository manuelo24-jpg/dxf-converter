import argparse
import ctypes
import logging
import sys
from typing import Any

import webview
from webview.dom import DOMEventHandler

from core.paths import get_resource_path
from ui.bridge import CadBridge

FRONTEND_DIST_INDEX = get_resource_path("frontend", "dist", "index.html")
APP_ICON_ICO = get_resource_path("assets", "hetmo-icon.ico")
APP_ICON_PNG = get_resource_path("assets", "hetmo-icon.png")
DEV_SERVER_URL = "http://localhost:5173"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Hetmo Conversor CAD (Desktop UI)")
    parser.add_argument(
        "--dev",
        action="store_true",
        default=False,
        help="Cargar el frontend desde el servidor Vite (http://localhost:5173).",
    )
    return parser.parse_args()


def _wire_native_drop(window: webview.Window, bridge: CadBridge) -> None:
    def _on_drop(event: dict[str, Any]) -> None:
        files = event.get("dataTransfer", {}).get("files", [])
        paths: list[str] = []
        for item in files:
            full_path = item.get("pywebviewFullPath")
            if isinstance(full_path, str) and full_path:
                paths.append(full_path)
        if paths:
            entries = bridge.inspect_paths(paths)
            if entries:
                bridge.emit_event({"type": "files_dropped", "entries": entries})

    def _on_dragover(_event: dict[str, Any]) -> None:
        return None

    dom: Any = window.dom
    if dom is not None:
        dom.document.events.dragover += DOMEventHandler(_on_dragover, prevent_default=True)
        dom.document.events.drop += DOMEventHandler(_on_drop, prevent_default=True)


def _set_windows_app_id() -> None:
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("hetmo.dxf-converter")
    except (AttributeError, OSError):
        return


def _apply_native_window_icon(window: webview.Window) -> None:
    if sys.platform != "win32" or not APP_ICON_ICO.is_file():
        return
    try:
        from System import Action  # type: ignore[import-not-found]
        from System.Drawing import Icon  # type: ignore[import-not-found]

        native: Any = window.native
        if native is None:
            return
        icon_obj = Icon(str(APP_ICON_ICO))

        def _assign() -> None:
            native.Icon = icon_obj
            native.ShowIcon = True

        if getattr(native, "InvokeRequired", False):
            native.Invoke(Action(_assign))
        else:
            _assign()
    except Exception:
        logging.getLogger(__name__).debug("No se pudo aplicar icono nativo WinForms.", exc_info=True)


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    _set_windows_app_id()
    args = parse_args()

    if args.dev:
        url = DEV_SERVER_URL
    else:
        if not FRONTEND_DIST_INDEX.is_file():
            msg = (
                f"ERROR: No se encontró {FRONTEND_DIST_INDEX}. "
                "Compila el frontend primero con: cd frontend; npm run build"
            )
            logging.getLogger(__name__).error(msg)
            if sys.stderr is not None:
                print(msg, file=sys.stderr)
            return 1
        url = FRONTEND_DIST_INDEX.as_uri()

    bridge = CadBridge()
    window = webview.create_window(
        title="Hetmo — Conversor CAD",
        url=url,
        js_api=bridge,
        width=1360,
        height=840,
        min_size=(1024, 680),
        background_color="#F8FAFC",
    )
    if window is None:
        msg = "ERROR: No se pudo crear la ventana de pywebview."
        logging.getLogger(__name__).error(msg)
        if sys.stderr is not None:
            print(msg, file=sys.stderr)
        return 1

    bridge.attach_window(window)
    window.events.loaded += lambda: _wire_native_drop(window, bridge)
    window.events.shown += lambda: _apply_native_window_icon(window)

    icon_arg = str(APP_ICON_ICO) if APP_ICON_ICO.is_file() else (
        str(APP_ICON_PNG) if APP_ICON_PNG.is_file() else None
    )
    webview.start(gui="edgechromium", debug=args.dev, icon=icon_arg)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
