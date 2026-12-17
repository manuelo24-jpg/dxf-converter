import { AlertCircle, AlertTriangle, CheckCircle2, Play, Square } from "lucide-react";
import type { BatchSummaryItem } from "../types";

interface ActionBarProps {
  canStart: boolean;
  running: boolean;
  cancelling: boolean;
  completed: number;
  total: number;
  summary: BatchSummaryItem | null;
  okCount: number;
  warningCount: number;
  errorCount: number;
  onStart: () => void;
  onCancel: () => void;
}

export function ActionBar({
  canStart,
  running,
  cancelling,
  completed,
  total,
  summary,
  okCount,
  warningCount,
  errorCount,
  onStart,
  onCancel,
}: ActionBarProps) {
  const pct = total > 0 ? Math.round((completed / total) * 100) : 0;

  return (
    <section className="flex flex-wrap items-center gap-3 rounded-xl border border-slate-200 bg-white px-3.5 py-3 shadow-[0_1px_2px_rgba(15,23,42,0.03)]">
      <button
        type="button"
        onClick={onStart}
        disabled={running || !canStart}
        className="inline-flex items-center gap-2 rounded-lg bg-hetmo px-4 py-2 text-xs font-semibold text-white shadow-sm transition hover:bg-hetmo-hover disabled:cursor-not-allowed disabled:opacity-50"
      >
        <Play className="h-3.5 w-3.5 fill-current" />
        {running ? "Convirtiendo…" : "Convertir"}
      </button>

      <button
        type="button"
        onClick={onCancel}
        disabled={!running || cancelling}
        className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-medium text-slate-700 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-40"
      >
        <Square className="h-3 w-3 fill-current" />
        {cancelling ? "Cancelando…" : "Cancelar"}
      </button>

      <div className="flex min-w-[140px] flex-1 flex-col gap-1">
        <div className="flex items-center justify-between text-[11px] font-medium text-slate-500">
          <span>
            {running
              ? `Procesando ${completed} de ${total}`
              : summary
                ? summary.cancelled
                  ? "Lote cancelado"
                  : "Completado"
                : "Listo para convertir"}
          </span>
          <span className="tabular-nums">{pct}%</span>
        </div>
        <div className="h-2 w-full overflow-hidden rounded-full bg-slate-100">
          <div
            className={`h-full rounded-full transition-all duration-300 ${
              errorCount > 0 && !running
                ? "bg-amber-500"
                : running
                  ? "animate-pulse bg-hetmo"
                  : pct === 100
                    ? "bg-emerald-600"
                    : "bg-hetmo"
            }`}
            style={{ width: `${pct}%` }}
          />
        </div>
      </div>

      <div className="flex items-center gap-2 text-xs font-semibold tabular-nums">
        <span className="inline-flex items-center gap-1 rounded-md bg-emerald-50 px-2 py-1 text-emerald-700">
          <CheckCircle2 className="h-3.5 w-3.5" />
          {okCount}
        </span>
        <span className="inline-flex items-center gap-1 rounded-md bg-amber-50 px-2 py-1 text-amber-700">
          <AlertTriangle className="h-3.5 w-3.5" />
          {warningCount}
        </span>
        <span className="inline-flex items-center gap-1 rounded-md bg-red-50 px-2 py-1 text-red-700">
          <AlertCircle className="h-3.5 w-3.5" />
          {errorCount}
        </span>
      </div>
    </section>
  );
}
