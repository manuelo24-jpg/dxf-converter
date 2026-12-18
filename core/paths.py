import ctypes
import sys
from pathlib import Path

APP_DISPLAY_NAME = "Hetmo Conversor CAD"


def is_frozen() -> bool:
    """Devuelve True cuando la aplicación se ejecuta empaquetada (PyInstaller)."""
    return bool(getattr(sys, "frozen", False))


def get_app_dir() -> Path:
    """Carpeta del ejecutable en modo empaquetado o raíz del repositorio en desarrollo."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def get_resource_path(*parts: str | Path) -> Path:
    """Resuelve un recurso priorizando archivos editables junto al ejecutable.

    En modo empaquetado busca primero en ``get_app_dir()`` (por ejemplo,
    ``config/profiles/``) y luego en ``sys._MEIPASS`` (``_internal/``).
    En desarrollo apunta directamente a la raíz del repositorio.
    """
    app_candidate = get_app_dir().joinpath(*parts)
    if app_candidate.exists():
        return app_candidate

    if is_frozen():
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass is not None:
            bundle_candidate = Path(meipass).resolve().joinpath(*parts)
            if bundle_candidate.exists():
                return bundle_candidate

    return app_candidate


def _get_documents_dir() -> Path:
    """Obtiene la carpeta Documentos del usuario (respetando redirecciones en Windows)."""
    if sys.platform == "win32":
        try:
            buf = ctypes.create_unicode_buffer(260)
            csidl_personal = 5
            result = ctypes.windll.shell32.SHGetFolderPathW(None, csidl_personal, None, 0, buf)
            if result == 0 and buf.value:
                return Path(buf.value)
        except (AttributeError, OSError):
            pass
    return Path.home() / "Documents"


def get_default_output_dir() -> Path:
    """Carpeta de salida por defecto: Documentos/Hetmo Conversor CAD/output o ./output."""
    if is_frozen():
        return _get_documents_dir() / APP_DISPLAY_NAME / "output"
    return Path("output")
