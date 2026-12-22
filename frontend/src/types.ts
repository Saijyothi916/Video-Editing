// Mirrors backend/app/schema.py. The project is one JSON document shared with the server.

export type Dict = Record<string, any>;

export interface Asset {
  id: string;
  name: string;
  kind: "video" | "image" | "audio";
  duration: number;
  width?: number;
  height?: number;
  fps?: number;
  hasAudio?: boolean;
  status: "uploading" | "processing" | "ready" | "error";
  ready?: boolean;
  proxy?: string;
  thumbs?: boolean;
  waveform?: boolean;
  error?: string;
  analysis?: Dict;
  transcript?: Dict;
}

export interface ColorSettings {
  exposure: number; brightness: number; contrast: number; saturation: number;
  highlights: number; shadows: number; temperature: number; tint: number;
  sharpen: number; denoise: number; vignette: number; grain: number;
  skin: number; lowLight: number; glow: number;
  look: string; lookIntensity: number; auto: Dict | null;
}

export interface Transform {
  fit: "fill" | "fit" | "custom" | "panel";
  panel?: { y: number; h: number };
  scale: number; x: number; y: number; rotation: number; flipH: boolean;
  crop: { l: number; t: number; r: number; b: number };
}

export interface Clip {
  id: string; assetId: string; in: number; out: number;
  speed: number; volume: number; muted: boolean;
  transform: Transform; color: ColorSettings;
  enhance: { stabilize: number; tilt: number; reframe: { cx: number; cy: number; zoom: number } | null };
  background: { mode: string; blur: number; color: string; image: string | null; keyColor: string; similarity: number; blend: number };
  transition: { type: string; duration: number } | null;
  start?: number; // overlay clips
}

export interface AudioClip {
  id: string; assetId: string; start: number; in: number; out: number;
  volume: number; fadeIn: number; fadeOut: number; duck: boolean; role: string;
}

export interface TextItem {
  id: string; start: number; duration: number; type: string; text: string; subtext: string;
  x: number; y: number; anchor: "none" | "face"; font: string; bold: boolean; size: number;
  color: string; accent: string; bg: string; bgColor: string; bgOpacity: number; outline: number; shadow: number;
  animIn: string; animOut: string; animDuration: number; direction: string; emphasis: string; layer: number;
}

export interface Sticker {
  id: string; start: number; duration: number; shape: string; x: number; y: number; size: number;
  rotation: number; color: string; outline: string; anim: string; direction: string; animDuration: number; layer: number;
}

export interface Effect {
  id: string; start: number; duration: number; type: string; amount: number; x: number; y: number;
}

export interface FxItem { id: string; start: number; duration: number; fx: string; text: string; opts: Record<string, string>; auto?: string; alts?: { fx: string; text?: string; opts?: Record<string, string> }[] }
export interface FxInfo { fx: string; label: string; desc: string; options: Record<string, string>; kind: "camera" | "graphic" | "look"; category?: string; base?: string; look?: string }

export interface Word { id: string; assetId: string; start: number; end: number; text: string; hl: boolean; conf: number }

export interface CaptionStyle {
  preset: string; font: string; bold: boolean; size: number; uppercase: boolean;
  color: string; hlColor: string; activeColor: string; highlightActive: boolean;
  outline: number; outlineColor: string; shadow: number; bg: string; bgColor: string; bgOpacity: number;
  position: number; animation: string; maxWords: number; maxChars: number; hlScale: number; lines: number;
}

export interface Track<T> { muted: boolean; hidden: boolean; locked: boolean; clips?: T[]; items?: T[] }

export interface Project {
  id: string; name: string; version: number; created: number; updated: number;
  settings: { aspect: string; width: number; height: number; fps: number; bg: { mode: string; color: string; blur: number }; fadeIn: number; fadeOut: number };
  tracks: {
    main: Track<Clip> & { clips: Clip[] };
    overlay: Track<Clip> & { clips: Clip[] };
    audio: Track<AudioClip> & { clips: AudioClip[] };
    text: Track<TextItem> & { items: TextItem[] };
    stickers: Track<Sticker> & { items: Sticker[] };
    effects: Track<Effect> & { items: Effect[] };
    fx: Track<FxItem> & { items: FxItem[] };
  };
  workbench: Workbench;
  script?: { text?: string; lines?: ScriptLine[]; overrides?: Record<string, { text: string; spoken?: boolean; start?: number; end?: number }>; opening?: string[]; ending?: string[] };
  review?: { retakes?: Retake[] };
  captions: { enabled: boolean; language: string; model: string | null; words: Word[]; style: CaptionStyle };
  audio: {
    voice: { denoise: string; dereverb: number; clarity: number; deess: boolean; compress: boolean; eq: number[]; volume: number };
    normalize: { enabled: boolean; target: number; truePeak: number };
    duckAmount: number; fadeIn: number; fadeOut: number;
  };
}

export interface WbHighlight { kind: "column" | "keyword"; start: number; end: number; table?: number; column?: string; text?: string; chars?: [number, number]; label?: string | null }
export interface Workbench {
  enabled: boolean; split: number; grow: number; title: string; kicker: string; question: string; hook: string;
  tables: { name: string; columns: string[]; rows: (string | number)[][] }[];
  query: string; challenge: string; follow: string; handle: string; labels: Record<string, string>;
  result: { columns: string[]; rows: (string | number)[][]; error: string | null } | null;
  events: {
    asset?: string; card_end?: number | null; type_start?: number | null; type_end?: number | null; execute?: number | null;
    challenge?: number | null; outro?: number | null; tables?: (number | null)[]; keys?: [number, number][];
    grow?: [number, number][]; highlights?: WbHighlight[];
  };
}
export interface ScriptLine { text: string; tag: string | null; spoken: boolean; start: number | null; end: number | null }
export interface Retake { type: "repeat" | "stretched" | "pause"; start: number; end: number; text: string; note: string; cut: [number, number] | null }
export interface QcCheck { name: string; status: "ok" | "warn" | "fail"; detail: string }

export interface Job {
  id: string; kind: string; project: string | null; label: string;
  status: "queued" | "running" | "done" | "error" | "cancelled";
  progress: number; message: string; result: any; error: string | null;
}

export interface Catalog {
  aspects: string[];
  captionPresets: Record<string, Partial<CaptionStyle>>;
  looks: Record<string, string>;
  transitions: Record<string, string>;
  stickers: Record<string, string>;
  fonts: string[];
  fontFiles: Record<string, [string, string | null]>;
  audioPresets: Record<string, Dict>;
  exportPresets: Record<string, { label: string; aspect?: string; height?: number; fps?: number }>;
  resolutions: string[];
  whisperModels: string[];
  ops: { op: string; description: string; params: Record<string, string> }[];
  defaults: { clip: Clip; overlay: Clip; audio: AudioClip; text: TextItem; stickers: Sticker; effects: Effect; fx: FxItem };
  fx: FxInfo[];
}

export interface Health { animations?: boolean; animationsNote?: string; ok: boolean; ffmpeg: boolean; gpuEncoders: Record<string, boolean>; whisperModel: string; rnnoise: boolean; claude: boolean }

export type Selection =
  | { kind: "main" | "overlay" | "audio" | "text" | "stickers" | "effects" | "fx"; id: string }
  | null;
