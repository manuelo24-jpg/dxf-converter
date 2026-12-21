export type CadFormat = "dxf" | "dwg" | "emf";
export type CollisionPolicy = "rename" | "overwrite" | "skip";
export type ConversionStatus = "ok" | "warning" | "error";
export type PreviewVariant = "original" | "new";

export interface ProfileItem {
  name: string;
  description: string;
  target_format: CadFormat;
  target_version: string | null;
  collision_policy: CollisionPolicy;
  explode_regions: boolean;
  ignore_reinforcement: boolean;
  timeout_seconds: number;
}

export interface InputEntry {
  path: string;
  name: string;
  is_dir: boolean;
  ext: string;
}

export interface ConversionResultItem {
  source_path: string;
  file_name: string;
  output_path: string | null;
  status: ConversionStatus;
  duration_seconds: number;
  engine_name: string;
  engine_version: string;
  infos: string[];
  warnings: string[];
  error: string | null;
}

export interface BatchSummaryItem {
  total: number;
  completed: number;
  ok: number;
  warnings: number;
  errors: number;
  cancelled: boolean;
  duration_seconds: number;
  files_per_minute: number;
}

export interface PreviewPayload {
  path: string;
  name: string;
  svg: string | null;
  format: string;
  dxf_version: string;
  entity_count: number;
  layer_count: number;
  width: number | null;
  height: number | null;
  warnings: string[];
  error: string | null;
}

export interface StartBatchPayload {
  inputs: string[];
  output_dir: string;
  profile: string | null;
  target_format: CadFormat;
  target_version: string | null;
  collision_policy: CollisionPolicy;
  explode_regions: boolean;
  ignore_reinforcement: boolean;
  recursive: boolean;
  preserve_tree: boolean;
  max_workers: number;
}

export type CadEvent =
  | { type: "files_dropped"; entries: InputEntry[] }
  | { type: "batch_started"; total: number }
  | { type: "batch_progress"; completed: number; total: number; result: ConversionResultItem }
  | { type: "batch_finished"; summary: BatchSummaryItem }
  | { type: "batch_error"; error: string };

export interface PyWebViewApi {
  get_initial_state(): Promise<{ default_output_dir: string; profiles: ProfileItem[] }>;
  list_profiles(): Promise<ProfileItem[]>;
  pick_files(): Promise<string[]>;
  pick_folder(): Promise<string | null>;
  pick_output_dir(): Promise<string | null>;
  inspect_paths(paths: string[]): Promise<InputEntry[]>;
  count_queue_files(paths: string[], recursive: boolean): Promise<number>;
  start_batch(payload: StartBatchPayload): Promise<{ ok: boolean; error?: string }>;
  cancel_batch(): Promise<{ ok: boolean; error?: string }>;
  get_preview(file_path: string): Promise<PreviewPayload>;
  export_report(kind: "csv" | "json"): Promise<{ ok: boolean; path?: string; cancelled?: boolean; error?: string }>;
  export_zip(): Promise<{ ok: boolean; path?: string; count?: number; cancelled?: boolean; error?: string }>;
  reveal_in_folder(path: string): Promise<{ ok: boolean; error?: string }>;
  open_folder(path: string): Promise<{ ok: boolean; error?: string }>;
}

declare global {
  interface Window {
    pywebview?: {
      api: PyWebViewApi;
    };
    __cadConverterEvent?: (event: CadEvent) => void;
  }
}
