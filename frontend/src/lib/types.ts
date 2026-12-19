export type FormatInfo = {
  category: string;
  targets: string[];
};

export type RegistryLimits = {
  max_file_size_mb: number;
  max_total_size_mb: number;
  max_files: number;
  max_image_dimension?: number;
  max_image_pixels?: number;
  max_pdf_pages?: number;
  max_pdf_dpi?: number;
  max_audio_duration_seconds?: number;
  max_video_duration_seconds?: number;
  max_output_bytes?: number;
};

export type Registry = {
  contract_version?: string;
  profile?: "render_free" | "full";
  ffmpeg_available: boolean;
  audio_enabled?: boolean;
  video_enabled?: boolean;
  office_enabled?: boolean;
  formats: Record<string, FormatInfo>;
  limits?: RegistryLimits;
};

export type BackendState = "checking" | "online" | "waking" | "offline";

export type ToolTab = "convert" | "pdf" | "history";
export type PdfMode = "merge" | "split" | "compress";
export type ExecutionMode = "local" | "server";

export type HistoryItem = {
  id: string;
  action: string;
  mode: ExecutionMode;
  inputName: string;
  outputName: string;
  beforeBytes: number;
  afterBytes: number;
  createdAt: string;
  expiresAt?: number;
};

export type StatusMessage = {
  type: "info" | "success" | "error";
  text: string;
  requestId?: string;
};
