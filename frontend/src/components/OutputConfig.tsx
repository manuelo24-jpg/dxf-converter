import { Check, ChevronDown, ChevronUp, FolderOpen, SlidersHorizontal } from "lucide-react";
import type { CadFormat, CollisionPolicy, ProfileItem } from "../types";

const VERSION_OPTIONS: ReadonlyArray<{ label: string; value: string }> = [
  { label: "R12 (AC1009)", value: "AC1009" },
  { label: "R13 (AC1012)", value: "AC1012" },
  { label: "R14 (AC1014)", value: "AC1014" },
  { label: "2000 (AC1015)", value: "AC1015" },
  { label: "2004 (AC1018)", value: "AC1018" },
  { label: "2007 (AC1021)", value: "AC1021" },
  { label: "2010 (AC1024)", value: "AC1024" },
  { label: "2013 (AC1027)", value: "AC1027" },
  { label: "2018 (AC1032)", value: "AC1032" },
];

const PROFILE_LABELS: Record<string, { title: string; badge: string }> = {
  emf_ventanas: { title: "EMF Ventanas", badge: "EMF" },
  dwg_2000: { title: "DWG 2000", badge: "AC1015" },
  dwg_2018_explode: { title: "DWG 2018 (2D)", badge: "AC1032" },
  dxf_r13: { title: "DXF R13", badge: "AC1012" },
};

interface OutputConfigProps {
  profiles: ProfileItem[];
  selectedProfile: string | null;
  targetFormat: CadFormat;
  targetVersion: string;
  collisionPolicy: CollisionPolicy;
  explodeRegions: boolean;
  ignoreReinforcement: boolean;
  workers: number;
  outputDir: string;
  showAdvanced: boolean;
  running: boolean;
  onSelectProfile: (profile: ProfileItem) => void;
  onToggleAdvanced: () => void;
  onFormatChange: (fmt: CadFormat) => void;
  onVersionChange: (ver: string) => void;
  onCollisionChange: (policy: CollisionPolicy) => void;
  onExplodeRegionsChange: (value: boolean) => void;
  onIgnoreReinforcementChange: (value: boolean) => void;
  onWorkersChange: (value: number) => void;
  onOutputDirChange: (value: string) => void;
  onPickOutputDir: () => void;
}

export function OutputConfig({
  profiles,
  selectedProfile,
  targetFormat,
  targetVersion,
  collisionPolicy,
  explodeRegions,
  ignoreReinforcement,
  workers,
  outputDir,
  showAdvanced,
  running,
  onSelectProfile,
  onToggleAdvanced,
  onFormatChange,
  onVersionChange,
  onCollisionChange,
  onExplodeRegionsChange,
  onIgnoreReinforcementChange,
  onWorkersChange,
  onOutputDirChange,
  onPickOutputDir,
}: OutputConfigProps) {
  return (
    <section className="rounded-xl border border-slate-200 bg-white p-3.5 shadow-[0_1px_2px_rgba(15,23,42,0.03)]">
      <div className="mb-2.5 flex items-center justify-between">
        <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
          2. Perfil y salida
        </h2>
        <button
          type="button"
          onClick={onToggleAdvanced}
          className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs font-medium text-slate-600 transition hover:bg-slate-100 hover:text-slate-900"
        >
          <SlidersHorizontal className="h-3.5 w-3.5" />
          Ajuste fino
          {showAdvanced ? (
            <ChevronUp className="h-3.5 w-3.5" />
          ) : (
            <ChevronDown className="h-3.5 w-3.5" />
          )}
        </button>
      </div>

      <div className="grid grid-cols-2 gap-2 xl:grid-cols-4">
        {profiles.map((profile) => {
          const active = selectedProfile === profile.name;
          const meta = PROFILE_LABELS[profile.name] ?? {
            title: profile.name,
            badge: profile.target_format.toUpperCase(),
          };
          return (
            <button
              key={profile.name}
              type="button"
              disabled={running}
              onClick={() => onSelectProfile(profile)}
              title={profile.description}
              className={`relative flex flex-col items-start rounded-lg border px-3 py-2 text-left transition disabled:opacity-60 ${
                active
                  ? "border-hetmo bg-hetmo-soft/80 ring-1 ring-hetmo/20"
                  : "border-slate-200 bg-white hover:border-slate-300 hover:bg-slate-50/70"
              }`}
            >
              <div className="flex w-full items-center justify-between gap-1">
                <span className={`text-xs font-semibold ${active ? "text-hetmo" : "text-slate-800"}`}>
                  {meta.title}
                </span>
                {active ? (
                  <Check className="h-3.5 w-3.5 shrink-0 text-hetmo" />
                ) : (
                  <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium text-slate-500">
                    {meta.badge}
                  </span>
                )}
              </div>
              <span className="mt-0.5 line-clamp-1 text-[10px] text-slate-500">
                {profile.explode_regions ? "REGION 2D · " : ""}
                {profile.ignore_reinforcement ? "Sin refuerzo · " : ""}
                {profile.target_format.toUpperCase()}
                {profile.target_version ? ` ${profile.target_version}` : ""}
              </span>
            </button>
          );
        })}
      </div>

      {showAdvanced && (
        <div className="mt-3 grid grid-cols-2 gap-2.5 rounded-lg border border-slate-200/80 bg-slate-50/80 p-3 sm:grid-cols-4">
          <label className="flex flex-col gap-1 text-[11px] font-medium text-slate-600">
            Formato
            <select
              value={targetFormat}
              disabled={running}
              onChange={(e) => onFormatChange(e.target.value as CadFormat)}
              className="rounded-md border border-slate-200 bg-white px-2 py-1.5 text-xs text-slate-800 outline-none focus:border-hetmo"
            >
              <option value="emf">EMF</option>
              <option value="dwg">DWG</option>
              <option value="dxf">DXF</option>
            </select>
          </label>

          <label className="flex flex-col gap-1 text-[11px] font-medium text-slate-600">
            Versión
            <select
              value={targetVersion}
              disabled={running || targetFormat === "emf"}
              onChange={(e) => onVersionChange(e.target.value)}
              className="rounded-md border border-slate-200 bg-white px-2 py-1.5 text-xs text-slate-800 outline-none focus:border-hetmo disabled:bg-slate-100 disabled:text-slate-400"
            >
              {VERSION_OPTIONS.map((v) => (
                <option key={v.value} value={v.value}>
                  {v.label}
                </option>
              ))}
            </select>
          </label>

          <label className="flex flex-col gap-1 text-[11px] font-medium text-slate-600">
            Colisiones
            <select
              value={collisionPolicy}
              disabled={running}
              onChange={(e) => onCollisionChange(e.target.value as CollisionPolicy)}
              className="rounded-md border border-slate-200 bg-white px-2 py-1.5 text-xs text-slate-800 outline-none focus:border-hetmo"
            >
              <option value="rename">Renombrar</option>
              <option value="overwrite">Sobrescribir</option>
              <option value="skip">Omitir</option>
            </select>
          </label>

          <label className="flex flex-col gap-1 text-[11px] font-medium text-slate-600">
            Hilos ({workers})
            <input
              type="number"
              min={1}
              max={8}
              value={workers}
              disabled={running}
              onChange={(e) => onWorkersChange(Math.min(8, Math.max(1, Number(e.target.value) || 1)))}
              className="rounded-md border border-slate-200 bg-white px-2 py-1.5 text-xs text-slate-800 outline-none focus:border-hetmo"
            />
          </label>

          <label className="col-span-full inline-flex cursor-pointer items-center gap-2 pt-0.5 text-xs text-slate-700 select-none">
            <input
              type="checkbox"
              checked={explodeRegions}
              disabled={running}
              onChange={(e) => onExplodeRegionsChange(e.target.checked)}
              className="h-3.5 w-3.5 rounded border-slate-300 accent-hetmo"
            />
            Descomponer entidades ACIS <code className="text-[11px]">REGION</code> a contornos 2D
            (necesario para DWG ≥ 2004 y DXF R12/R13/R14)
          </label>

          <label className="col-span-full inline-flex cursor-pointer items-center gap-2 pt-0.5 text-xs text-slate-700 select-none">
            <input
              type="checkbox"
              checked={ignoreReinforcement}
              disabled={running}
              onChange={(e) => onIgnoreReinforcementChange(e.target.checked)}
              className="h-3.5 w-3.5 rounded border-slate-300 accent-hetmo"
            />
            Ignorar refuerzo (capas/líneas discontinuas)
          </label>
        </div>
      )}

      <div className="mt-3 flex items-center gap-2">
        <input
          type="text"
          value={outputDir}
          onChange={(e) => onOutputDirChange(e.target.value)}
          disabled={running}
          placeholder="Carpeta de salida..."
          className="flex-1 rounded-lg border border-slate-200 bg-slate-50/70 px-3 py-1.5 text-xs text-slate-700 outline-none transition focus:border-hetmo focus:bg-white"
        />
        <button
          type="button"
          onClick={onPickOutputDir}
          disabled={running}
          className="inline-flex shrink-0 items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 transition hover:bg-slate-50 disabled:opacity-50"
        >
          <FolderOpen className="h-3.5 w-3.5 text-slate-500" />
          Carpeta de salida
        </button>
      </div>
    </section>
  );
}
