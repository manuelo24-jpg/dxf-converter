import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { AlertCircle, CheckCircle2 } from "lucide-react";
import { ActionBar } from "./components/ActionBar";
import { CadViewer } from "./components/CadViewer";
import { HeaderBar } from "./components/HeaderBar";
import { InputDropzone } from "./components/InputDropzone";
import { OutputConfig } from "./components/OutputConfig";
import { ResultsTable } from "./components/ResultsTable";
import type {
  BatchSummaryItem,
  CadEvent,
  CadFormat,
  CollisionPolicy,
  ConversionResultItem,
  ConversionStatus,
  InputEntry,
  PreviewPayload,
  PreviewVariant,
  ProfileItem,
} from "./types";

interface PreviewPair {
  originalPath: string;
  newPath: string;
  canPreviewNew: boolean;
}

const PREVIEW_CACHE_LIMIT = 24;

function isPreviewableCad(filePath: string): boolean {
  return /\.(dxf|dwg|emf)$/i.test(filePath);
}

function getApi() {
  return window.pywebview?.api ?? null;
}

export function App() {
  const [apiReady, setApiReady] = useState(Boolean(getApi()));
  const [profiles, setProfiles] = useState<ProfileItem[]>([]);
  const [selectedProfile, setSelectedProfile] = useState<string | null>(null);

  const [inputs, setInputs] = useState<InputEntry[]>([]);
  const [queueCount, setQueueCount] = useState(0);
  const [recursive, setRecursive] = useState(false);
  const [preserveTree, setPreserveTree] = useState(false);
  const [isDragOver, setIsDragOver] = useState(false);

  const [targetFormat, setTargetFormat] = useState<CadFormat>("emf");
  const [targetVersion, setTargetVersion] = useState("AC1032");
  const [collisionPolicy, setCollisionPolicy] = useState<CollisionPolicy>("rename");
  const [explodeRegions, setExplodeRegions] = useState(false);
  const [ignoreReinforcement, setIgnoreReinforcement] = useState(true);
  const [workers, setWorkers] = useState(4);
  const [outputDir, setOutputDir] = useState("");
  const [showAdvanced, setShowAdvanced] = useState(false);

  const [running, setRunning] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [progress, setProgress] = useState({ completed: 0, total: 0 });
  const [results, setResults] = useState<ConversionResultItem[]>([]);
  const [summary, setSummary] = useState<BatchSummaryItem | null>(null);
  const [statusFilter, setStatusFilter] = useState<"all" | ConversionStatus>("all");
  const [selectedResultIdx, setSelectedResultIdx] = useState<number | null>(null);

  const [preview, setPreview] = useState<PreviewPayload | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [previewFileName, setPreviewFileName] = useState<string | null>(null);
  const [previewPair, setPreviewPair] = useState<PreviewPair | null>(null);
  const [previewVariant, setPreviewVariant] = useState<PreviewVariant>("new");
  const previewReqRef = useRef(0);
  const previewCacheRef = useRef<Map<string, PreviewPayload>>(new Map());
  const previewCacheEpochRef = useRef(0);

  const [toast, setToast] = useState<{ kind: "info" | "error"; text: string } | null>(null);

  const [leftPct, setLeftPct] = useState(58);
  const splitContainerRef = useRef<HTMLDivElement | null>(null);
  const resizingRef = useRef(false);

  const showToast = useCallback((text: string, kind: "info" | "error" = "info") => {
    setToast({ text, kind });
    window.setTimeout(() => {
      setToast((current) => (current?.text === text ? null : current));
    }, 4000);
  }, []);

  const applyProfile = useCallback((profile: ProfileItem) => {
    setSelectedProfile(profile.name);
    setTargetFormat(profile.target_format);
    if (profile.target_version) setTargetVersion(profile.target_version);
    setCollisionPolicy(profile.collision_policy);
    setExplodeRegions(profile.explode_regions);
    setIgnoreReinforcement(profile.ignore_reinforcement);
  }, []);

  const mergeInputEntries = useCallback((incoming: InputEntry[]) => {
    setInputs((prev) => {
      const seen = new Set(prev.map((item) => item.path.toLowerCase()));
      const next = [...prev];
      for (const item of incoming) {
        const key = item.path.toLowerCase();
        if (!seen.has(key)) {
          seen.add(key);
          next.push(item);
        }
      }
      return next;
    });
  }, []);

  const clearPreviewCache = useCallback(() => {
    previewCacheEpochRef.current += 1;
    previewCacheRef.current.clear();
  }, []);

  const loadPreview = useCallback(async (filePath: string) => {
    const reqId = ++previewReqRef.current;
    const name = filePath.split(/[/\\]/).pop() ?? filePath;
    setPreviewFileName(name);

    const cached = previewCacheRef.current.get(filePath);
    if (cached) {
      setPreview(cached);
      setPreviewLoading(false);
      return;
    }

    const api = getApi();
    if (!api) return;
    const epoch = previewCacheEpochRef.current;
    setPreviewLoading(true);
    try {
      const data = await api.get_preview(filePath);
      if (!data.error && epoch === previewCacheEpochRef.current) {
        const cache = previewCacheRef.current;
        if (cache.size >= PREVIEW_CACHE_LIMIT) {
          const oldestKey = cache.keys().next().value;
          if (oldestKey !== undefined) cache.delete(oldestKey);
        }
        cache.set(filePath, data);
      }
      if (reqId === previewReqRef.current) setPreview(data);
    } catch (err) {
      if (reqId === previewReqRef.current) {
        setPreview({
          path: filePath,
          name,
          svg: null,
          format: "",
          dxf_version: "",
          entity_count: 0,
          layer_count: 0,
          width: null,
          height: null,
          warnings: [],
          error: String(err),
        });
      }
    } finally {
      if (reqId === previewReqRef.current) setPreviewLoading(false);
    }
  }, []);

  const handlePreviewVariantChange = useCallback(
    (variant: PreviewVariant) => {
      if (!previewPair) return;
      if (variant === "new" && !previewPair.canPreviewNew) return;
      setPreviewVariant(variant);
      void loadPreview(variant === "new" ? previewPair.newPath : previewPair.originalPath);
    },
    [loadPreview, previewPair],
  );

  useEffect(() => {
    const onReady = () => setApiReady(true);
    if (getApi()) setApiReady(true);
    else window.addEventListener("pywebviewready", onReady);
    return () => window.removeEventListener("pywebviewready", onReady);
  }, []);

  useEffect(() => {
    if (!apiReady) return;
    const api = getApi();
    if (!api) return;
    void api.get_initial_state().then((state) => {
      setOutputDir(state.default_output_dir);
      setProfiles(state.profiles);
      if (state.profiles.length > 0) {
        const preferred =
          state.profiles.find((p) => p.name === "emf_ventanas") ?? state.profiles[0];
        applyProfile(preferred);
      }
    });
  }, [apiReady, applyProfile]);

  useEffect(() => {
    const api = getApi();
    if (!api || inputs.length === 0) {
      setQueueCount(inputs.filter((i) => !i.is_dir).length);
      return;
    }
    let active = true;
    void api
      .count_queue_files(
        inputs.map((i) => i.path),
        recursive,
      )
      .then((count) => {
        if (active) setQueueCount(count);
      });
    return () => {
      active = false;
    };
  }, [inputs, recursive]);

  useEffect(() => {
    window.__cadConverterEvent = (event: CadEvent) => {
      switch (event.type) {
        case "files_dropped":
          setIsDragOver(false);
          mergeInputEntries(event.entries);
          break;
        case "batch_started":
          setRunning(true);
          setCancelling(false);
          setProgress({ completed: 0, total: event.total });
          break;
        case "batch_progress":
          setProgress({ completed: event.completed, total: event.total });
          setResults((prev) => [...prev, event.result]);
          break;
        case "batch_finished":
          setRunning(false);
          setCancelling(false);
          setSummary(event.summary);
          setProgress({ completed: event.summary.completed, total: event.summary.total });
          break;
        case "batch_error":
          setRunning(false);
          setCancelling(false);
          showToast(event.error, "error");
          break;
      }
    };
    return () => {
      delete window.__cadConverterEvent;
    };
  }, [mergeInputEntries, showToast]);

  useEffect(() => {
    const onMove = (e: MouseEvent) => {
      if (!resizingRef.current || !splitContainerRef.current) return;
      const rect = splitContainerRef.current.getBoundingClientRect();
      const pct = ((e.clientX - rect.left) / rect.width) * 100;
      setLeftPct(Math.min(72, Math.max(38, pct)));
    };
    const onUp = () => {
      resizingRef.current = false;
      document.body.style.cursor = "";
    };
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
    return () => {
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };
  }, []);

  const handlePickFiles = async () => {
    const api = getApi();
    if (!api) return;
    const paths = await api.pick_files();
    if (paths.length > 0) mergeInputEntries(await api.inspect_paths(paths));
  };

  const handlePickFolder = async () => {
    const api = getApi();
    if (!api) return;
    const folder = await api.pick_folder();
    if (folder) mergeInputEntries(await api.inspect_paths([folder]));
  };

  const handlePickOutputDir = async () => {
    const api = getApi();
    if (!api) return;
    const folder = await api.pick_output_dir();
    if (folder) setOutputDir(folder);
  };

  const handleStartBatch = async () => {
    const api = getApi();
    if (!api) return showToast("Puente Python no disponible.", "error");
    if (inputs.length === 0) {
      return showToast("Añade al menos un archivo o carpeta antes de convertir.", "error");
    }
    setResults([]);
    setSummary(null);
    setSelectedResultIdx(null);
    setPreviewPair(null);
    clearPreviewCache();
    setStatusFilter("all");
    setProgress({ completed: 0, total: queueCount });

    const res = await api.start_batch({
      inputs: inputs.map((i) => i.path),
      output_dir: outputDir,
      profile: selectedProfile,
      target_format: targetFormat,
      target_version: targetFormat === "emf" ? null : targetVersion,
      collision_policy: collisionPolicy,
      explode_regions: explodeRegions,
      ignore_reinforcement: ignoreReinforcement,
      recursive,
      preserve_tree: preserveTree,
      max_workers: workers,
    });
    if (!res.ok) showToast(res.error ?? "No se pudo iniciar la conversión.", "error");
  };

  const handleCancelBatch = async () => {
    const api = getApi();
    if (!api) return;
    setCancelling(true);
    await api.cancel_batch();
  };

  const handleExportReport = async (kind: "csv" | "json") => {
    const api = getApi();
    if (!api) return;
    const res = await api.export_report(kind);
    if (res.ok && res.path) showToast(`Informe ${kind.toUpperCase()} guardado en ${res.path}`);
    else if (!res.cancelled && res.error) showToast(res.error, "error");
  };

  const handleExportZip = async () => {
    const api = getApi();
    if (!api) return;
    const res = await api.export_zip();
    if (res.ok && res.path) {
      showToast(`ZIP guardado con ${res.count ?? 0} archivo(s) en ${res.path}`);
    } else if (!res.cancelled && res.error) {
      showToast(res.error, "error");
    }
  };

  const handleRevealFile = async (filePath: string) => {
    const api = getApi();
    if (!api) return;
    const res = await api.reveal_in_folder(filePath);
    if (!res.ok && res.error) showToast(res.error, "error");
  };

  const handleOpenFolder = async () => {
    const api = getApi();
    if (!api) return;
    const res = await api.open_folder(outputDir);
    if (!res.ok && res.error) showToast(res.error, "error");
  };

  const counts = useMemo(() => {
    let ok = 0;
    let warning = 0;
    let error = 0;
    for (const r of results) {
      if (r.status === "ok") ok++;
      else if (r.status === "warning") warning++;
      else error++;
    }
    return { all: results.length, ok, warning, error };
  }, [results]);

  return (
    <div className="flex h-screen w-screen flex-col bg-slate-50 text-slate-900">
      <HeaderBar queueCount={queueCount} running={running} summary={summary} />

      <div ref={splitContainerRef} className="flex min-h-0 flex-1">
        <main
          style={{ width: `${leftPct}%` }}
          className="flex min-w-[380px] flex-col gap-3.5 overflow-y-auto p-4"
        >
          <InputDropzone
            inputs={inputs}
            running={running}
            isDragOver={isDragOver}
            recursive={recursive}
            preserveTree={preserveTree}
            onDragOverChange={setIsDragOver}
            onPickFiles={() => void handlePickFiles()}
            onPickFolder={() => void handlePickFolder()}
            onClear={() => {
              setInputs([]);
              setPreview(null);
              setPreviewFileName(null);
              setPreviewPair(null);
              clearPreviewCache();
            }}
            onRemove={(path) => setInputs((prev) => prev.filter((item) => item.path !== path))}
            onPreview={(path) => {
              setPreviewPair(null);
              setPreviewVariant("original");
              void loadPreview(path);
            }}
            onRecursiveChange={setRecursive}
            onPreserveTreeChange={setPreserveTree}
          />

          <OutputConfig
            profiles={profiles}
            selectedProfile={selectedProfile}
            targetFormat={targetFormat}
            targetVersion={targetVersion}
            collisionPolicy={collisionPolicy}
            explodeRegions={explodeRegions}
            ignoreReinforcement={ignoreReinforcement}
            workers={workers}
            outputDir={outputDir}
            showAdvanced={showAdvanced}
            running={running}
            onSelectProfile={applyProfile}
            onToggleAdvanced={() => setShowAdvanced((v) => !v)}
            onFormatChange={(fmt) => {
              setTargetFormat(fmt);
              setSelectedProfile(null);
            }}
            onVersionChange={(ver) => {
              setTargetVersion(ver);
              setSelectedProfile(null);
            }}
            onCollisionChange={(policy) => {
              setCollisionPolicy(policy);
              setSelectedProfile(null);
            }}
            onExplodeRegionsChange={(val) => {
              setExplodeRegions(val);
              setSelectedProfile(null);
            }}
            onIgnoreReinforcementChange={(val) => {
              setIgnoreReinforcement(val);
              setSelectedProfile(null);
            }}
            onWorkersChange={setWorkers}
            onOutputDirChange={setOutputDir}
            onPickOutputDir={() => void handlePickOutputDir()}
          />

          <ActionBar
            canStart={inputs.length > 0}
            running={running}
            cancelling={cancelling}
            completed={progress.completed}
            total={progress.total}
            summary={summary}
            okCount={counts.ok}
            warningCount={counts.warning}
            errorCount={counts.error}
            onStart={() => void handleStartBatch()}
            onCancel={() => void handleCancelBatch()}
          />

          <ResultsTable
            results={results}
            counts={counts}
            statusFilter={statusFilter}
            selectedIdx={selectedResultIdx}
            canExport={Boolean(summary) && results.length > 0}
            canExportZip={Boolean(summary) && counts.ok + counts.warning > 0}
            onFilterChange={setStatusFilter}
            onSelectRow={(idx, item) => {
              setSelectedResultIdx(idx);
              if (item) {
                if (item.output_path) {
                  const canPreviewNew = isPreviewableCad(item.output_path);
                  setPreviewPair({
                    originalPath: item.source_path,
                    newPath: item.output_path,
                    canPreviewNew,
                  });
                  const initialVariant: PreviewVariant = canPreviewNew ? "new" : "original";
                  setPreviewVariant(initialVariant);
                  void loadPreview(canPreviewNew ? item.output_path : item.source_path);
                } else {
                  setPreviewPair(null);
                  setPreviewVariant("original");
                  void loadPreview(item.source_path);
                }
              }
            }}
            onRevealFile={(path) => void handleRevealFile(path)}
            onExportZip={() => void handleExportZip()}
            onExportCsv={() => void handleExportReport("csv")}
            onExportJson={() => void handleExportReport("json")}
            onOpenFolder={() => void handleOpenFolder()}
          />
        </main>

        <div
          role="separator"
          aria-orientation="vertical"
          onMouseDown={() => {
            resizingRef.current = true;
            document.body.style.cursor = "col-resize";
          }}
          className="w-1.5 shrink-0 cursor-col-resize border-x border-slate-200 bg-slate-100 transition hover:bg-hetmo/25"
        />

        <aside className="min-w-[320px] flex-1">
          <CadViewer
            preview={preview}
            loading={previewLoading}
            fileName={previewFileName}
            viewKey={previewPair ? previewPair.originalPath : (preview?.path ?? null)}
            showVariantToggle={Boolean(previewPair)}
            variant={previewVariant}
            canSelectNew={previewPair?.canPreviewNew ?? false}
            onVariantChange={handlePreviewVariantChange}
          />
        </aside>
      </div>

      {toast && (
        <div
          className={`fixed right-5 bottom-5 z-50 flex items-center gap-2 rounded-lg border px-3.5 py-2.5 text-xs font-medium shadow-lg ${toast.kind === "error"
              ? "border-red-200 bg-red-50 text-red-800"
              : "border-slate-200 bg-white text-slate-800"
            }`}
        >
          {toast.kind === "error" ? (
            <AlertCircle className="h-4 w-4 text-red-600" />
          ) : (
            <CheckCircle2 className="h-4 w-4 text-emerald-600" />
          )}
          <span className="max-w-md truncate">{toast.text}</span>
        </div>
      )}
    </div>
  );
}
