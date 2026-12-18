"""Exportador vectorial nativo DXF -> EMF usando Windows GDI32 (sin Inkscape)."""

from __future__ import annotations

import ctypes
import sys
from collections.abc import Iterable
from ctypes import wintypes
from pathlib import Path
from typing import Any

from ezdxf.addons.drawing.backend import (
    BackendInterface,
    BkPath2d,
    BkPoints2d,
    ImageData,
)
from ezdxf.addons.drawing.config import BackgroundPolicy, ColorPolicy, Configuration
from ezdxf.addons.drawing.frontend import Frontend
from ezdxf.addons.drawing.properties import BackendProperties, Properties, RenderContext
from ezdxf.addons.drawing.recorder import Recorder
from ezdxf.entities.dxfgfx import DXFGraphic
from ezdxf.math import Vec2
from ezdxf.path.commands import Curve3To, Curve4To, LineTo, MoveTo

_MM_ANISOTROPIC = 8
_HORZSIZE = 4
_VERTSIZE = 6
_HORZRES = 8
_VERTRES = 10

_PS_SOLID = 0
_PS_GEOMETRIC = 0x00010000
_PS_ENDCAP_ROUND = 0x00000000
_PS_JOIN_ROUND = 0x00000000
_BS_SOLID = 0
_ALTERNATE = 1
_TRANSPARENT = 1

_LOGICAL_UNITS_PER_MM = 100.0  # Precisión de 0.01 mm (HIMETRIC)
_EMPTY_PAGE_MM = 100.0


class _LOGBRUSH(ctypes.Structure):
    _fields_ = [
        ("lbStyle", wintypes.UINT),
        ("lbColor", wintypes.DWORD),
        ("lbHatch", ctypes.c_size_t),
    ]


class _POINT(ctypes.Structure):
    _fields_ = [
        ("x", wintypes.LONG),
        ("y", wintypes.LONG),
    ]


def _hex_to_colorref(color: str) -> int:
    raw = color.strip().lstrip("#")
    if len(raw) < 6:
        return 0x000000
    try:
        r = int(raw[0:2], 16)
        g = int(raw[2:4], 16)
        b = int(raw[4:6], 16)
    except ValueError:
        return 0x000000
    return (b << 16) | (g << 8) | r


class _GdiEmfBackend(BackendInterface):
    """Backend vectorial mínimo de ezdxf que graba primitivas en un HDC EMF de GDI32."""

    def __init__(
        self,
        hdc: Any,
        *,
        origin_x: float,
        max_y: float,
        margin_mm: float,
        scale: float,
        units_per_mm: float,
    ) -> None:
        super().__init__()
        self._hdc = hdc
        self._gdi32: Any = ctypes.windll.gdi32
        self._origin_x = origin_x
        self._max_y = max_y
        self._margin_mm = margin_mm
        self._scale = scale
        self._units_per_mm = units_per_mm
        self._pen_cache: dict[tuple[int, int], Any] = {}
        self._brush_cache: dict[int, Any] = {}
        self._null_pen = self._gdi32.GetStockObject(8)  # NULL_PEN
        self._null_brush = self._gdi32.GetStockObject(5)  # NULL_BRUSH
        self._gdi32.SetBkMode(hdc, _TRANSPARENT)
        self._gdi32.SetPolyFillMode(hdc, _ALTERNATE)

    def _to_pt(self, x: float, y: float) -> tuple[int, int]:
        lx = ((x - self._origin_x) * self._scale + self._margin_mm) * self._units_per_mm
        ly = ((self._max_y - y) * self._scale + self._margin_mm) * self._units_per_mm
        return round(lx), round(ly)

    def _get_pen(self, color: str, lineweight_mm: float) -> Any:
        colorref = _hex_to_colorref(color)
        width = max(1, round(max(lineweight_mm, 0.05) * self._units_per_mm))
        key = (colorref, width)
        pen = self._pen_cache.get(key)
        if pen is None:
            lb = _LOGBRUSH(_BS_SOLID, colorref, 0)
            style = _PS_GEOMETRIC | _PS_SOLID | _PS_ENDCAP_ROUND | _PS_JOIN_ROUND
            pen = self._gdi32.ExtCreatePen(style, width, ctypes.byref(lb), 0, None)
            if not pen:
                pen = self._gdi32.CreatePen(_PS_SOLID, width, colorref)
            self._pen_cache[key] = pen
        return pen

    def _get_brush(self, color: str) -> Any:
        colorref = _hex_to_colorref(color)
        brush = self._brush_cache.get(colorref)
        if brush is None:
            brush = self._gdi32.CreateSolidBrush(colorref)
            self._brush_cache[colorref] = brush
        return brush

    def fill_background(self, width_logical: int, height_logical: int, color: str) -> None:
        brush = self._get_brush(color)
        old_pen = self._gdi32.SelectObject(self._hdc, self._null_pen)
        old_brush = self._gdi32.SelectObject(self._hdc, brush)
        self._gdi32.Rectangle(self._hdc, 0, 0, width_logical + 1, height_logical + 1)
        self._gdi32.SelectObject(self._hdc, old_pen)
        self._gdi32.SelectObject(self._hdc, old_brush)

    def _trace_path(self, path: BkPath2d, *, close: bool = False) -> bool:
        if len(path) == 0:
            return False
        sx, sy = self._to_pt(path.start.x, path.start.y)
        cur_x, cur_y = path.start.x, path.start.y
        self._gdi32.MoveToEx(self._hdc, sx, sy, None)

        for cmd in path.commands():
            if isinstance(cmd, MoveTo):
                end = cmd.end
                if close:
                    self._gdi32.CloseFigure(self._hdc)
                px, py = self._to_pt(end.x, end.y)
                self._gdi32.MoveToEx(self._hdc, px, py, None)
                cur_x, cur_y = end.x, end.y
            elif isinstance(cmd, LineTo):
                end = cmd.end
                px, py = self._to_pt(end.x, end.y)
                self._gdi32.LineTo(self._hdc, px, py)
                cur_x, cur_y = end.x, end.y
            elif isinstance(cmd, Curve3To):
                ctrl = cmd.ctrl
                end = cmd.end
                c1x = cur_x + (2.0 / 3.0) * (ctrl.x - cur_x)
                c1y = cur_y + (2.0 / 3.0) * (ctrl.y - cur_y)
                c2x = end.x + (2.0 / 3.0) * (ctrl.x - end.x)
                c2y = end.y + (2.0 / 3.0) * (ctrl.y - end.y)
                pts = (_POINT * 3)(
                    _POINT(*self._to_pt(c1x, c1y)),
                    _POINT(*self._to_pt(c2x, c2y)),
                    _POINT(*self._to_pt(end.x, end.y)),
                )
                self._gdi32.PolyBezierTo(self._hdc, pts, 3)
                cur_x, cur_y = end.x, end.y
            elif isinstance(cmd, Curve4To):
                c1 = cmd.ctrl1
                c2 = cmd.ctrl2
                end = cmd.end
                pts = (_POINT * 3)(
                    _POINT(*self._to_pt(c1.x, c1.y)),
                    _POINT(*self._to_pt(c2.x, c2.y)),
                    _POINT(*self._to_pt(end.x, end.y)),
                )
                self._gdi32.PolyBezierTo(self._hdc, pts, 3)
                cur_x, cur_y = end.x, end.y

        if close:
            self._gdi32.CloseFigure(self._hdc)
        return True

    def configure(self, config: Configuration) -> None:
        del config

    def set_background(self, color: str) -> None:
        del color

    def draw_point(self, pos: Vec2, properties: BackendProperties) -> None:
        px, py = self._to_pt(pos.x, pos.y)
        r = max(1, round(max(properties.lineweight, 0.05) * self._units_per_mm * 0.5))
        brush = self._get_brush(properties.color)
        old_pen = self._gdi32.SelectObject(self._hdc, self._null_pen)
        old_brush = self._gdi32.SelectObject(self._hdc, brush)
        self._gdi32.Ellipse(self._hdc, px - r, py - r, px + r + 1, py + r + 1)
        self._gdi32.SelectObject(self._hdc, old_pen)
        self._gdi32.SelectObject(self._hdc, old_brush)

    def draw_line(self, start: Vec2, end: Vec2, properties: BackendProperties) -> None:
        pen = self._get_pen(properties.color, properties.lineweight)
        old_pen = self._gdi32.SelectObject(self._hdc, pen)
        x1, y1 = self._to_pt(start.x, start.y)
        x2, y2 = self._to_pt(end.x, end.y)
        self._gdi32.MoveToEx(self._hdc, x1, y1, None)
        self._gdi32.LineTo(self._hdc, x2, y2)
        self._gdi32.SelectObject(self._hdc, old_pen)

    def draw_solid_lines(
        self,
        lines: Iterable[tuple[Vec2, Vec2]],
        properties: BackendProperties,
    ) -> None:
        pen = self._get_pen(properties.color, properties.lineweight)
        old_pen = self._gdi32.SelectObject(self._hdc, pen)
        for start, end in lines:
            x1, y1 = self._to_pt(start.x, start.y)
            x2, y2 = self._to_pt(end.x, end.y)
            self._gdi32.MoveToEx(self._hdc, x1, y1, None)
            self._gdi32.LineTo(self._hdc, x2, y2)
        self._gdi32.SelectObject(self._hdc, old_pen)

    def draw_path(self, path: BkPath2d, properties: BackendProperties) -> None:
        pen = self._get_pen(properties.color, properties.lineweight)
        old_pen = self._gdi32.SelectObject(self._hdc, pen)
        self._gdi32.BeginPath(self._hdc)
        has_geom = self._trace_path(path, close=False)
        self._gdi32.EndPath(self._hdc)
        if has_geom:
            self._gdi32.StrokePath(self._hdc)
        self._gdi32.SelectObject(self._hdc, old_pen)

    def draw_filled_paths(
        self,
        paths: Iterable[BkPath2d],
        properties: BackendProperties,
    ) -> None:
        path_list = list(paths)
        if not path_list:
            return
        brush = self._get_brush(properties.color)
        old_pen = self._gdi32.SelectObject(self._hdc, self._null_pen)
        old_brush = self._gdi32.SelectObject(self._hdc, brush)
        self._gdi32.BeginPath(self._hdc)
        has_geom = False
        for path in path_list:
            if self._trace_path(path, close=True):
                has_geom = True
        self._gdi32.EndPath(self._hdc)
        if has_geom:
            self._gdi32.FillPath(self._hdc)
        self._gdi32.SelectObject(self._hdc, old_pen)
        self._gdi32.SelectObject(self._hdc, old_brush)

    def draw_filled_polygon(self, points: BkPoints2d, properties: BackendProperties) -> None:
        vertices = points.vertices()
        if len(vertices) < 3:
            return
        pts = (_POINT * len(vertices))(*(_POINT(*self._to_pt(v.x, v.y)) for v in vertices))
        brush = self._get_brush(properties.color)
        old_pen = self._gdi32.SelectObject(self._hdc, self._null_pen)
        old_brush = self._gdi32.SelectObject(self._hdc, brush)
        self._gdi32.Polygon(self._hdc, pts, len(vertices))
        self._gdi32.SelectObject(self._hdc, old_pen)
        self._gdi32.SelectObject(self._hdc, old_brush)

    def draw_image(self, image_data: ImageData, properties: BackendProperties) -> None:
        del image_data, properties

    def enter_entity(self, entity: DXFGraphic, properties: Properties) -> None:
        del entity, properties

    def exit_entity(self, entity: DXFGraphic) -> None:
        del entity

    def clear(self) -> None:
        return None

    def finalize(self) -> None:
        for pen in self._pen_cache.values():
            if pen:
                self._gdi32.DeleteObject(pen)
        self._pen_cache.clear()
        for brush in self._brush_cache.values():
            if brush:
                self._gdi32.DeleteObject(brush)
        self._brush_cache.clear()


def _configure_gdi_prototypes(gdi32: Any, user32: Any) -> None:
    user32.GetDC.argtypes = [wintypes.HWND]
    user32.GetDC.restype = wintypes.HDC
    user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    user32.ReleaseDC.restype = ctypes.c_int

    gdi32.CreateEnhMetaFileW.argtypes = [
        wintypes.HDC,
        wintypes.LPCWSTR,
        ctypes.POINTER(wintypes.RECT),
        wintypes.LPCWSTR,
    ]
    gdi32.CreateEnhMetaFileW.restype = wintypes.HDC
    gdi32.CloseEnhMetaFile.argtypes = [wintypes.HDC]
    gdi32.CloseEnhMetaFile.restype = wintypes.HANDLE
    gdi32.DeleteEnhMetaFile.argtypes = [wintypes.HANDLE]
    gdi32.DeleteEnhMetaFile.restype = wintypes.BOOL
    gdi32.ExtCreatePen.argtypes = [
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(_LOGBRUSH),
        wintypes.DWORD,
        ctypes.c_void_p,
    ]
    gdi32.ExtCreatePen.restype = wintypes.HANDLE
    gdi32.CreatePen.argtypes = [ctypes.c_int, ctypes.c_int, wintypes.DWORD]
    gdi32.CreatePen.restype = wintypes.HANDLE
    gdi32.CreateSolidBrush.argtypes = [wintypes.DWORD]
    gdi32.CreateSolidBrush.restype = wintypes.HANDLE
    gdi32.GetStockObject.argtypes = [ctypes.c_int]
    gdi32.GetStockObject.restype = wintypes.HANDLE
    gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HANDLE]
    gdi32.SelectObject.restype = wintypes.HANDLE
    gdi32.DeleteObject.argtypes = [wintypes.HANDLE]
    gdi32.DeleteObject.restype = wintypes.BOOL
    gdi32.GetDeviceCaps.argtypes = [wintypes.HDC, ctypes.c_int]
    gdi32.GetDeviceCaps.restype = ctypes.c_int
    gdi32.SetMapMode.argtypes = [wintypes.HDC, ctypes.c_int]
    gdi32.SetMapMode.restype = ctypes.c_int
    gdi32.SetWindowExtEx.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_void_p]
    gdi32.SetWindowExtEx.restype = wintypes.BOOL
    gdi32.SetViewportExtEx.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_void_p]
    gdi32.SetViewportExtEx.restype = wintypes.BOOL
    gdi32.SetBkMode.argtypes = [wintypes.HDC, ctypes.c_int]
    gdi32.SetBkMode.restype = ctypes.c_int
    gdi32.SetPolyFillMode.argtypes = [wintypes.HDC, ctypes.c_int]
    gdi32.SetPolyFillMode.restype = ctypes.c_int
    gdi32.MoveToEx.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_void_p]
    gdi32.MoveToEx.restype = wintypes.BOOL
    gdi32.LineTo.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
    gdi32.LineTo.restype = wintypes.BOOL
    gdi32.PolyBezierTo.argtypes = [wintypes.HDC, ctypes.POINTER(_POINT), wintypes.DWORD]
    gdi32.PolyBezierTo.restype = wintypes.BOOL
    gdi32.Polygon.argtypes = [wintypes.HDC, ctypes.POINTER(_POINT), ctypes.c_int]
    gdi32.Polygon.restype = wintypes.BOOL
    gdi32.Rectangle.argtypes = [
        wintypes.HDC,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
    ]
    gdi32.Rectangle.restype = wintypes.BOOL
    gdi32.Ellipse.argtypes = [
        wintypes.HDC,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
    ]
    gdi32.Ellipse.restype = wintypes.BOOL
    gdi32.BeginPath.argtypes = [wintypes.HDC]
    gdi32.BeginPath.restype = wintypes.BOOL
    gdi32.EndPath.argtypes = [wintypes.HDC]
    gdi32.EndPath.restype = wintypes.BOOL
    gdi32.CloseFigure.argtypes = [wintypes.HDC]
    gdi32.CloseFigure.restype = wintypes.BOOL
    gdi32.StrokePath.argtypes = [wintypes.HDC]
    gdi32.StrokePath.restype = wintypes.BOOL
    gdi32.FillPath.argtypes = [wintypes.HDC]
    gdi32.FillPath.restype = wintypes.BOOL


def export_document_to_emf_gdi(
    doc: Any,
    emf_path: Path,
    *,
    margin_mm: float = 2.0,
    scale: float = 1.0,
    background_policy: BackgroundPolicy = BackgroundPolicy.WHITE,
    color_policy: ColorPolicy = ColorPolicy.BLACK,
) -> bool:
    """Renderiza el modelspace de un documento ezdxf a un archivo EMF vectorial con GDI32.

    Devuelve ``True`` si había geometría visible; ``False`` si se generó un EMF en blanco.
    """
    if sys.platform != "win32":
        raise RuntimeError("La exportación EMF nativa con GDI32 solo está disponible en Windows.")

    msp = doc.modelspace()
    recorder = Recorder()
    context = RenderContext(doc)
    config = Configuration(
        background_policy=background_policy,
        color_policy=color_policy,
    )
    Frontend(context, recorder, config=config).draw_layout(msp)

    player = recorder.player()
    box = player.bbox()
    has_geometry = bool(box.has_data)

    if has_geometry:
        origin_x = float(box.extmin.x)
        max_y = float(box.extmax.y)
        geom_w_mm = max(float(box.size.x) * scale, 1.0)
        geom_h_mm = max(float(box.size.y) * scale, 1.0)
        page_w_mm = geom_w_mm + 2.0 * margin_mm
        page_h_mm = geom_h_mm + 2.0 * margin_mm
    else:
        origin_x = 0.0
        max_y = _EMPTY_PAGE_MM
        page_w_mm = _EMPTY_PAGE_MM
        page_h_mm = _EMPTY_PAGE_MM

    # Evitar desbordamiento de int32 en planos extremadamente grandes
    max_mm = max(page_w_mm, page_h_mm)
    units_per_mm = _LOGICAL_UNITS_PER_MM
    if max_mm * units_per_mm > 500_000_000.0:
        units_per_mm = 500_000_000.0 / max_mm

    gdi32: Any = ctypes.windll.gdi32
    user32: Any = ctypes.windll.user32
    _configure_gdi_prototypes(gdi32, user32)

    ref_dc = user32.GetDC(None)
    try:
        horz_size = gdi32.GetDeviceCaps(ref_dc, _HORZSIZE) or 320
        vert_size = gdi32.GetDeviceCaps(ref_dc, _VERTSIZE) or 200
        horz_res = gdi32.GetDeviceCaps(ref_dc, _HORZRES) or 1280
        vert_res = gdi32.GetDeviceCaps(ref_dc, _VERTRES) or 800

        frame = wintypes.RECT(
            0,
            0,
            max(1, round(page_w_mm * 100.0)),
            max(1, round(page_h_mm * 100.0)),
        )
        emf_path.parent.mkdir(parents=True, exist_ok=True)
        hdc = gdi32.CreateEnhMetaFileW(ref_dc, str(emf_path), ctypes.byref(frame), None)
        if not hdc:
            raise OSError(f"CreateEnhMetaFileW no pudo crear: {emf_path}")

        backend: _GdiEmfBackend | None = None
        hemf = None
        try:
            win_w = max(1, round(page_w_mm * units_per_mm))
            win_h = max(1, round(page_h_mm * units_per_mm))
            vp_w = max(1, round(page_w_mm * horz_res / horz_size))
            vp_h = max(1, round(page_h_mm * vert_res / vert_size))
            gdi32.SetMapMode(hdc, _MM_ANISOTROPIC)
            gdi32.SetWindowExtEx(hdc, win_w, win_h, None)
            gdi32.SetViewportExtEx(hdc, vp_w, vp_h, None)

            backend = _GdiEmfBackend(
                hdc,
                origin_x=origin_x,
                max_y=max_y,
                margin_mm=margin_mm,
                scale=scale,
                units_per_mm=units_per_mm,
            )
            if background_policy != BackgroundPolicy.OFF:
                bg_color = (
                    "#000000"
                    if background_policy == BackgroundPolicy.BLACK
                    else "#ffffff"
                )
                backend.fill_background(win_w, win_h, bg_color)

            if has_geometry:
                player.replay(backend)
            backend.finalize()
            backend = None
        finally:
            if backend is not None:
                backend.finalize()
            hemf = gdi32.CloseEnhMetaFile(hdc)
            if hemf:
                gdi32.DeleteEnhMetaFile(hemf)
    finally:
        if ref_dc:
            user32.ReleaseDC(None, ref_dc)

    return has_geometry
