import { FilePlus2, FolderPlus, Trash2, UploadCloud, X } from "lucide-react";
import type { InputEntry } from "../types";

interface InputDropzoneProps {
  inputs: InputEntry[];
  running: boolean;
  isDragOver: boolean;
  recursive: boolean;
  preserveTree: boolean;
  onDragOverChange: (over: boolean) => void;
  onPickFiles: () => void;
  onPickFolder: () => void;
  onClear: () => void;
  onRemove: (path: string) => void;
  onPreview: (path: string) => void;
  onRecursiveChange: (value: boolean) => void;
  onPreserveTreeChange: (value: boolean) => void;
}

export function InputDropzone({
  inputs,
  running,
  isDragOver,
  recursive,
  preserveTree,
  onDragOverChange,
  onPickFiles,
  onPickFolder,
  onClear,
  onRemove,
  onPreview,
  onRecursiveChange,
  onPreserveTreeChange,
}: InputDropzoneProps) {
  return (
    <section className="rounded-xl border border-slate-200 bg-white p-3.5 shadow-[0_1px_2px_rgba(15,23,42,0.03)]">
      <div className="mb-2.5 flex items-center justify-between">
        <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
          1. Archivos de entrada
        </h2>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={onPickFiles}
            disabled={running}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 transition hover:bg-slate-50 disabled:opacity-50"
          >
            <FilePlus2 className="h-3.5 w-3.5 text-slate-500" />
            Añadir archivos
          </button>
          <button
            type="button"
            onClick={onPickFolder}
            disabled={running}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 transition hover:bg-slate-50 disabled:opacity-50"
          >
            <FolderPlus className="h-3.5 w-3.5 text-slate-500" />
            Añadir carpeta
          </button>
          {inputs.length > 0 && (
            <button
              type="button"
              onClick={onClear}
              disabled={running}
              className="inline-flex items-center gap-1 rounded-lg px-2 py-1.5 text-xs font-medium text-slate-500 transition hover:bg-red-50 hover:text-hetmo disabled:opacity-50"
            >
              <Trash2 className="h-3.5 w-3.5" />
              Limpiar
            </button>
          )}
        </div>
      </div>

      <div
        onDragOver={(e) => {
          e.preventDefault();
          onDragOverChange(true);
        }}
        onDragLeave={() => onDragOverChange(false)}
        onDrop={(e) => {
          e.preventDefault();
          onDragOverChange(false);
        }}
        className={`rounded-lg border-2 border-dashed transition ${
          isDragOver
            ? "border-hetmo bg-hetmo-soft/70"
            : "border-slate-200 bg-slate-50/60 hover:border-slate-300"
        }`}
      >
        {inputs.length === 0 ? (
          <div className="flex flex-col items-center justify-center gap-1.5 py-5 text-center">
            <UploadCloud
              className={`h-6 w-6 ${isDragOver ? "text-hetmo" : "text-slate-400"}`}
            />
            <p className="text-xs font-medium text-slate-700">
              Arrastra archivos <span className="font-semibold">.dxf</span>,{" "}
              <span className="font-semibold">.dwg</span> o carpetas aquí
            </p>
            <p className="text-[11px] text-slate-400">
              Los archivos originales nunca se sobrescriben
            </p>
          </div>
        ) : (
          <ul className="max-h-28 divide-y divide-slate-200/70 overflow-y-auto px-2 py-1">
            {inputs.map((entry) => (
              <li
                key={entry.path}
                className="group flex items-center justify-between gap-2 py-1 text-xs"
              >
                <button
                  type="button"
                  onClick={() => !entry.is_dir && onPreview(entry.path)}
                  className={`flex min-w-0 flex-1 items-center gap-2 text-left ${
                    entry.is_dir
                      ? "cursor-default text-slate-700"
                      : "cursor-pointer text-slate-700 hover:text-hetmo"
                  }`}
                  title={entry.path}
                >
                  <span
                    className={`shrink-0 rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase ${
                      entry.is_dir
                        ? "bg-amber-100 text-amber-800"
                        : "bg-slate-200/80 text-slate-700"
                    }`}
                  >
                    {entry.is_dir ? "DIR" : entry.ext}
                  </span>
                  <span className="truncate font-medium">{entry.name}</span>
                </button>
                <button
                  type="button"
                  onClick={() => onRemove(entry.path)}
                  disabled={running}
                  className="rounded p-0.5 text-slate-400 opacity-0 transition hover:bg-slate-200 hover:text-slate-700 group-hover:opacity-100 disabled:opacity-0"
                  title="Quitar"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      <div className="mt-2.5 flex flex-wrap items-center gap-5 text-xs text-slate-600">
        <label className="inline-flex cursor-pointer items-center gap-2 select-none">
          <input
            type="checkbox"
            checked={recursive}
            onChange={(e) => onRecursiveChange(e.target.checked)}
            disabled={running}
            className="h-3.5 w-3.5 rounded border-slate-300 accent-hetmo"
          />
          Incluir subcarpetas
        </label>
        <label className="inline-flex cursor-pointer items-center gap-2 select-none">
          <input
            type="checkbox"
            checked={preserveTree}
            onChange={(e) => onPreserveTreeChange(e.target.checked)}
            disabled={running}
            className="h-3.5 w-3.5 rounded border-slate-300 accent-hetmo"
          />
          Preservar estructura de carpetas
        </label>
      </div>
    </section>
  );
}
