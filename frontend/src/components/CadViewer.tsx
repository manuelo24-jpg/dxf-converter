import { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  Eye,
  Layers,
  Loader2,
  Maximize2,
  Moon,
  Ruler,
  Shapes,
  Sun,
  ZoomIn,
  ZoomOut,
} from "lucide-react";
import type { PreviewPayload } from "../types";

interface CadViewerProps {
  preview: PreviewPayload | null;
  loading: boolean;
  fileName: string | null;
}

export function CadViewer({ preview, loading, fileName }: CadViewerProps) {
  const [darkBg, setDarkBg] = useState(false);
  const [scale, setScale] = useState(1);
  const [offset, setOffset] = useState({ x: 0, y: 0 });
  const [dragging, setDragging] = useState(false);
  const dragStartRef = useRef({ x: 0, y: 0 });
  const offsetStartRef = useRef({ x: 0, y: 0 });

  const resetView = useCallback(() => {
    setScale(1);
    setOffset({ x: 0, y: 0 });
  }, []);

  useEffect(() => {
    resetView();
  }, [preview?.path, preview?.svg, resetView]);

  const handleWheel = (e: React.WheelEvent<HTMLDivElement>) => {
    if (!preview?.svg) return;
    e.preventDefault();
    const factor = e.deltaY < 0 ? 1.15 : 1 / 1.15;
    setScale((prev) => Math.min(25, Math.max(0.15, prev * factor)));
  };

  const handleMouseDown = (e: React.MouseEvent<HTMLDivElement>) => {
    if (!preview?.svg || e.button !== 0) return;
    setDragging(true);
    dragStartRef.current = { x: e.clientX, y: e.clientY };
    offsetStartRef.current = { ...offset };
  };

  const handleMouseMove = (e: React.MouseEvent<HTMLDivElement>) => {
    if (!dragging) return;
    setOffset({
      x: offsetStartRef.current.x + (e.clientX - dragStartRef.current.x),
      y: offsetStartRef.current.y + (e.clientY - dragStartRef.current.y),
    });
  };

  const stopDragging = () => setDragging(false);

  const dimsLabel =
    preview?.width != null && preview?.height != null
      ? `${preview.width.toLocaleString("es-ES", { maximumFractionDigits: 2 })} × ${preview.height.toLocaleString("es-ES", { maximumFractionDigits: 2 })}`
      : "—";

  return (
    <section className="flex h-full flex-col bg-white">
      {/* Header */}
      <div className="flex items-center justify-between gap-2 border-b border-slate-200 px-4 py-2.5">
        <div className="flex min-w-0 items-center gap-2">
          <Eye className="h-4 w-4 shrink-0 text-hetmo" />
          <h2 className="text-sm font-semibold text-slate-800">Visor 2D</h2>
          {fileName && (
            <span className="truncate rounded-md bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-600">
              {fileName}
            </span>
          )}
        </div>

        <div className="flex shrink-0 items-center gap-1">
          <button
            type="button"
            onClick={() => setDarkBg((v) => !v)}
            title={darkBg ? "Cambiar a fondo claro" : "Cambiar a fondo oscuro"}
            className="inline-flex h-7 w-7 items-center justify-center rounded-md border border-slate-200 text-slate-600 transition hover:bg-slate-50 hover:text-slate-900"
          >
            {darkBg ? <Sun className="h-3.5 w-3.5" /> : <Moon className="h-3.5 w-3.5" />}
          </button>
          <div className="mx-1 h-4 w-px bg-slate-200" />
          <button
            type="button"
            onClick={() => setScale((s) => Math.max(0.15, s / 1.25))}
            disabled={!preview?.svg}
            title="Alejar"
            className="inline-flex h-7 w-7 items-center justify-center rounded-md border border-slate-200 text-slate-600 transition hover:bg-slate-50 hover:text-slate-900 disabled:opacity-40"
          >
            <ZoomOut className="h-3.5 w-3.5" />
          </button>
          <span className="w-11 text-center text-xs font-medium tabular-nums text-slate-600">
            {Math.round(scale * 100)}%
          </span>
          <button
            type="button"
            onClick={() => setScale((s) => Math.min(25, s * 1.25))}
            disabled={!preview?.svg}
            title="Acercar"
            className="inline-flex h-7 w-7 items-center justify-center rounded-md border border-slate-200 text-slate-600 transition hover:bg-slate-50 hover:text-slate-900 disabled:opacity-40"
          >
            <ZoomIn className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={resetView}
            disabled={!preview?.svg}
            title="Ajustar a vista"
            className="ml-1 inline-flex h-7 items-center gap-1 rounded-md border border-slate-200 px-2 text-xs font-medium text-slate-700 transition hover:bg-slate-50 hover:text-slate-900 disabled:opacity-40"
          >
            <Maximize2 className="h-3.5 w-3.5" />
            Ajustar
          </button>
        </div>
      </div>

      {/* Canvas */}
      <div
        onWheel={handleWheel}
        onMouseDown={handleMouseDown}
        onMouseMove={handleMouseMove}
        onMouseUp={stopDragging}
        onMouseLeave={stopDragging}
        className={`relative flex-1 overflow-hidden select-none ${
          darkBg ? "cad-grid-dark" : "cad-grid-light"
        } ${preview?.svg ? (dragging ? "cursor-grabbing" : "cursor-grab") : "cursor-default"}`}
      >
        {loading && (
          <div className="absolute inset-0 z-10 flex flex-col items-center justify-center gap-2 bg-white/75 backdrop-blur-[1px]">
            <Loader2 className="h-6 w-6 animate-spin text-hetmo" />
            <span className="text-xs font-medium text-slate-600">
              Renderizando vista previa 2D…
            </span>
          </div>
        )}

        {!loading && !preview && (
          <div className="flex h-full flex-col items-center justify-center gap-2 px-6 text-center">
            <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-slate-100 text-slate-400">
              <Eye className="h-6 w-6" />
            </div>
            <p className="text-sm font-medium text-slate-700">Ningún plano seleccionado</p>
            <p className="max-w-xs text-xs text-slate-500">
              Haz clic en cualquier archivo de la cola o de la tabla de resultados para
              previsualizarlo bajo demanda.
            </p>
          </div>
        )}

        {!loading && preview?.error && (
          <div className="flex h-full flex-col items-center justify-center gap-2 px-6 text-center">
            <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-red-50 text-red-600">
              <AlertTriangle className="h-5 w-5" />
            </div>
            <p className="text-sm font-medium text-slate-800">No se pudo previsualizar</p>
            <p className="max-w-sm text-xs text-slate-500">{preview.error}</p>
          </div>
        )}

        {!loading && preview && !preview.error && !preview.svg && (
          <div className="flex h-full flex-col items-center justify-center gap-2 px-6 text-center">
            <AlertTriangle className="h-6 w-6 text-amber-500" />
            <p className="text-sm font-medium text-slate-700">Sin geometría 2D visible</p>
            {preview.warnings.length > 0 && (
              <p className="max-w-sm text-xs text-slate-500">{preview.warnings.join(" · ")}</p>
            )}
          </div>
        )}

        {preview?.svg && (
          <div className="flex h-full w-full items-center justify-center p-6">
            <div
              className={`cad-svg-stage h-full w-full transition-transform duration-75 ease-out ${
                darkBg ? "cad-svg-invert" : ""
              }`}
              style={{
                transform: `translate(${offset.x}px, ${offset.y}px) scale(${scale})`,
                transformOrigin: "center center",
              }}
              dangerouslySetInnerHTML={{ __html: preview.svg }}
            />
          </div>
        )}
      </div>

      {/* Warnings strip */}
      {preview && preview.warnings.length > 0 && preview.svg && (
        <div className="flex items-start gap-2 border-t border-amber-200 bg-amber-50/90 px-4 py-1.5 text-[11px] text-amber-800">
          <AlertTriangle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-amber-600" />
          <span className="line-clamp-2">{preview.warnings.join(" · ")}</span>
        </div>
      )}

      {/* Footer metadata */}
      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 bg-slate-50 px-4 py-2 text-xs text-slate-600">
        <div className="flex items-center gap-4">
          <span className="inline-flex items-center gap-1.5 font-medium text-slate-700">
            <span className="rounded bg-slate-200/80 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-slate-700">
              {preview?.format || "—"}
            </span>
            {preview?.dxf_version && (
              <span className="text-[11px] text-slate-500">{preview.dxf_version}</span>
            )}
          </span>
          <span className="inline-flex items-center gap-1" title="Entidades en espacio modelo">
            <Shapes className="h-3.5 w-3.5 text-slate-400" />
            <strong className="font-semibold text-slate-800">
              {preview ? preview.entity_count : "—"}
            </strong>{" "}
            ent.
          </span>
          <span className="inline-flex items-center gap-1" title="Capas">
            <Layers className="h-3.5 w-3.5 text-slate-400" />
            <strong className="font-semibold text-slate-800">
              {preview ? preview.layer_count : "—"}
            </strong>{" "}
            capas
          </span>
          <span className="inline-flex items-center gap-1" title="Dimensiones 2D (ancho × alto)">
            <Ruler className="h-3.5 w-3.5 text-slate-400" />
            <span className="font-medium tabular-nums text-slate-800">{dimsLabel}</span>
          </span>
        </div>
        <span className="text-[11px] text-slate-400">Rueda: zoom · Arrastrar: mover</span>
      </div>
    </section>
  );
}
