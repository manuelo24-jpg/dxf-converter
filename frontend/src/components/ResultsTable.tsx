import { ArrowRight, Download, FileArchive, FolderOpen, FolderSearch, X } from "lucide-react";
import type { ConversionResultItem, ConversionStatus } from "../types";

export interface ResultCounts {
  all: number;
  ok: number;
  warning: number;
  error: number;
}

interface ResultsTableProps {
  results: ConversionResultItem[];
  counts: ResultCounts;
  statusFilter: "all" | ConversionStatus;
  selectedIdx: number | null;
  canExport: boolean;
  canExportZip: boolean;
  onFilterChange: (filter: "all" | ConversionStatus) => void;
  onSelectRow: (idx: number | null, item?: ConversionResultItem) => void;
  onRevealFile: (path: string) => void;
  onExportZip: () => void;
  onExportCsv: () => void;
  onExportJson: () => void;
  onOpenFolder: () => void;
}

export function ResultsTable({
  results,
  counts,
  statusFilter,
  selectedIdx,
  canExport,
  canExportZip,
  onFilterChange,
  onSelectRow,
  onRevealFile,
  onExportZip,
  onExportCsv,
  onExportJson,
  onOpenFolder,
}: ResultsTableProps) {
  const filtered = results
    .map((item, idx) => ({ item, idx }))
    .filter(({ item }) => statusFilter === "all" || item.status === statusFilter);

  const selected = selectedIdx !== null ? results[selectedIdx] ?? null : null;

  return (
    <section className="flex min-h-[210px] flex-1 flex-col rounded-xl border border-slate-200 bg-white shadow-[0_1px_2px_rgba(15,23,42,0.03)]">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 px-3.5 py-2.5">
        <div className="flex items-center gap-1">
          {(
            [
              ["all", `Todos (${counts.all})`],
              ["ok", `OK (${counts.ok})`],
              ["warning", `Avisos (${counts.warning})`],
              ["error", `Errores (${counts.error})`],
            ] as const
          ).map(([key, label]) => (
            <button
              key={key}
              type="button"
              onClick={() => onFilterChange(key)}
              className={`rounded-md px-2.5 py-1 text-xs font-medium transition ${
                statusFilter === key
                  ? "bg-slate-900 text-white"
                  : "text-slate-600 hover:bg-slate-100"
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            disabled={!canExportZip}
            onClick={onExportZip}
            className="inline-flex items-center gap-1 rounded-md border border-hetmo-border bg-hetmo-soft px-2.5 py-1 text-xs font-semibold text-hetmo transition hover:bg-hetmo hover:text-white disabled:border-slate-200 disabled:bg-white disabled:text-slate-400 disabled:opacity-50"
          >
            <FileArchive className="h-3.5 w-3.5" />
            Exportar ZIP
          </button>
          <button
            type="button"
            disabled={!canExport}
            onClick={onExportCsv}
            className="inline-flex items-center gap-1 rounded-md border border-slate-200 px-2.5 py-1 text-xs font-medium text-slate-700 transition hover:bg-slate-50 disabled:opacity-40"
          >
            <Download className="h-3.5 w-3.5 text-slate-500" />
            Informe CSV
          </button>
          <button
            type="button"
            disabled={!canExport}
            onClick={onExportJson}
            className="inline-flex items-center gap-1 rounded-md border border-slate-200 px-2.5 py-1 text-xs font-medium text-slate-700 transition hover:bg-slate-50 disabled:opacity-40"
          >
            <Download className="h-3.5 w-3.5 text-slate-500" />
            Informe JSON
          </button>
          <button
            type="button"
            onClick={onOpenFolder}
            className="inline-flex items-center gap-1 rounded-md border border-slate-200 px-2.5 py-1 text-xs font-medium text-slate-700 transition hover:bg-slate-50"
          >
            <FolderOpen className="h-3.5 w-3.5 text-slate-500" />
            Abrir carpeta
          </button>
        </div>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto">
        {filtered.length === 0 ? (
          <div className="flex h-full min-h-[110px] items-center justify-center text-xs text-slate-400">
            {results.length === 0
              ? "Los resultados de la conversión aparecerán aquí."
              : "No hay archivos con este estado."}
          </div>
        ) : (
          <table className="w-full border-collapse text-left text-xs">
            <thead className="sticky top-0 bg-slate-50 text-[11px] font-semibold text-slate-500">
              <tr className="border-b border-slate-200">
                <th className="px-3.5 py-2">Archivo → Salida</th>
                <th className="px-2 py-2">Estado</th>
                <th className="px-2 py-2 text-right">Tiempo</th>
                <th className="px-2 py-2">Detalle</th>
                <th className="w-10 px-2 py-2 text-center" aria-label="Acciones" />
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {filtered.map(({ item, idx }) => {
                const isSelected = selectedIdx === idx;
                const outName = item.output_path
                  ? item.output_path.split(/[/\\]/).pop() ?? item.output_path
                  : null;
                const note = item.error
                  ? item.error
                  : item.warnings.length > 0
                    ? item.warnings[0]
                    : item.infos.length > 0
                      ? item.infos[0]
                      : "—";
                const noteColor = item.error
                  ? "text-red-600"
                  : item.warnings.length > 0
                    ? "text-amber-700"
                    : item.infos.length > 0
                      ? "text-sky-700"
                      : "text-slate-400";
                return (
                  <tr
                    key={`${item.source_path}-${idx}`}
                    onClick={() => onSelectRow(idx, item)}
                    className={`cursor-pointer transition ${
                      isSelected ? "bg-hetmo-soft/70" : "hover:bg-slate-50"
                    }`}
                  >
                    <td className="max-w-[240px] px-3.5 py-2">
                      <div className="flex min-w-0 items-center gap-1.5">
                        <span className="truncate text-slate-500" title={item.source_path}>
                          {item.file_name}
                        </span>
                        {outName && (
                          <>
                            <ArrowRight className="h-3 w-3 shrink-0 text-slate-300" />
                            <span
                              className="truncate font-semibold text-slate-800"
                              title={item.output_path ?? undefined}
                            >
                              {outName}
                            </span>
                          </>
                        )}
                      </div>
                    </td>
                    <td className="px-2 py-2">
                      <StatusBadge status={item.status} />
                    </td>
                    <td className="px-2 py-2 text-right tabular-nums text-slate-500">
                      {item.duration_seconds.toFixed(2)}s
                    </td>
                    <td className={`max-w-[220px] truncate px-2 py-2 ${noteColor}`} title={note}>
                      {note}
                    </td>
                    <td className="px-2 py-2 text-center">
                      {item.output_path && (
                        <button
                          type="button"
                          title="Mostrar en carpeta"
                          onClick={(e) => {
                            e.stopPropagation();
                            if (item.output_path) onRevealFile(item.output_path);
                          }}
                          className="inline-flex h-6 w-6 items-center justify-center rounded-md text-slate-400 transition hover:bg-slate-200 hover:text-slate-800"
                        >
                          <FolderSearch className="h-3.5 w-3.5" />
                        </button>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>

      {selected && (
        <div className="border-t border-slate-200 bg-slate-50 px-3.5 py-2.5 text-xs">
          <div className="flex items-start justify-between gap-2">
            <div className="min-w-0 space-y-0.5">
              <p className="truncate font-semibold text-slate-800">
                {selected.file_name}{" "}
                <span className="font-normal text-slate-500">
                  · {selected.engine_name} {selected.engine_version}
                </span>
              </p>
              <p className="truncate text-[11px] text-slate-500">
                Salida: {selected.output_path ?? "—"}
              </p>
            </div>
            <button
              type="button"
              onClick={() => onSelectRow(null)}
              className="rounded p-0.5 text-slate-400 hover:bg-slate-200 hover:text-slate-700"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
          {selected.error && (
            <p className="mt-1.5 rounded-md border border-red-200 bg-red-50 px-2.5 py-1.5 text-[11px] text-red-700">
              {selected.error}
            </p>
          )}
          {selected.infos.length > 0 && (
            <ul className="mt-1.5 max-h-20 space-y-1 overflow-y-auto rounded-md border border-sky-200 bg-sky-50 px-2.5 py-1.5 text-[11px] text-sky-800">
              {selected.infos.map((info, i) => (
                <li key={i}>• {info}</li>
              ))}
            </ul>
          )}
          {selected.warnings.length > 0 && (
            <ul className="mt-1.5 max-h-20 space-y-1 overflow-y-auto rounded-md border border-amber-200 bg-amber-50 px-2.5 py-1.5 text-[11px] text-amber-800">
              {selected.warnings.map((w, i) => (
                <li key={i}>• {w}</li>
              ))}
            </ul>
          )}
        </div>
      )}
    </section>
  );
}

function StatusBadge({ status }: { status: ConversionStatus }) {
  if (status === "ok") {
    return (
      <span className="inline-flex items-center rounded-full bg-emerald-50 px-2 py-0.5 text-[10px] font-semibold text-emerald-700 ring-1 ring-emerald-600/20">
        OK
      </span>
    );
  }
  if (status === "warning") {
    return (
      <span className="inline-flex items-center rounded-full bg-amber-50 px-2 py-0.5 text-[10px] font-semibold text-amber-700 ring-1 ring-amber-600/20">
        AVISO
      </span>
    );
  }
  return (
    <span className="inline-flex items-center rounded-full bg-red-50 px-2 py-0.5 text-[10px] font-semibold text-red-700 ring-1 ring-red-600/20">
      ERROR
    </span>
  );
}
