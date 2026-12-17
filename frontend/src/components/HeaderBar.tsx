import { FileCode2 } from "lucide-react";
import logoHetmo from "../assets/logo-hetmo.svg";
import type { BatchSummaryItem } from "../types";

interface HeaderBarProps {
  queueCount: number;
  running: boolean;
  summary: BatchSummaryItem | null;
}

export function HeaderBar({ queueCount, running, summary }: HeaderBarProps) {
  return (
    <header className="flex h-14 shrink-0 items-center justify-between border-b border-slate-200 bg-white px-5 shadow-[0_1px_2px_rgba(15,23,42,0.03)]">
      <div className="flex items-center gap-3.5">
        <img src={logoHetmo} alt="Hetmo" className="h-9 w-auto object-contain" />
        <div className="h-6 w-px bg-slate-200" />
        <div>
          <h1 className="text-sm font-semibold leading-tight text-slate-900">Conversor CAD</h1>
          <p className="text-[11px] font-medium text-slate-500">DXF · DWG · EMF</p>
        </div>
      </div>

      <div className="flex items-center gap-3">
        {summary && !running && (
          <span className="hidden rounded-full border border-slate-200 bg-slate-50 px-3 py-1 text-xs font-medium text-slate-600 sm:inline-flex">
            Último lote: {summary.duration_seconds.toFixed(1)}s ({summary.files_per_minute}{" "}
            arch/min)
          </span>
        )}
        <div
          className={`inline-flex items-center gap-2 rounded-full border px-3 py-1 text-xs font-semibold ${
            queueCount > 0
              ? "border-hetmo-border bg-hetmo-soft text-hetmo"
              : "border-slate-200 bg-slate-50 text-slate-500"
          }`}
        >
          <FileCode2 className="h-3.5 w-3.5" />
          {queueCount} {queueCount === 1 ? "archivo en cola" : "archivos en cola"}
        </div>
      </div>
    </header>
  );
}
