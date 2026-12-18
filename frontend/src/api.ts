import { Capacitor } from "@capacitor/core";

const STORAGE_KEY = "inkcraft_api_url";
const ENV_API_URL = ((import.meta.env.VITE_API_URL as string | undefined) ?? "").trim().replace(/\/+$/, "");
const DEFAULT_MOBILE_API_URL = ENV_API_URL || "http://10.251.142.212:8000";

export function getApiBaseUrl(): string {
  try {
    const saved = (localStorage.getItem(STORAGE_KEY) ?? "").trim().replace(/\/+$/, "");
    if (saved) return saved;
    if (ENV_API_URL) return ENV_API_URL;
    if (Capacitor.isNativePlatform()) return DEFAULT_MOBILE_API_URL;
    return "";
  } catch {
    return ENV_API_URL || (Capacitor.isNativePlatform() ? DEFAULT_MOBILE_API_URL : "");
  }
}

export function setApiBaseUrl(url: string): void {
  const cleaned = url.trim().replace(/\/+$/, "");
  try {
    if (cleaned) {
      localStorage.setItem(STORAGE_KEY, cleaned);
    } else {
      localStorage.removeItem(STORAGE_KEY);
    }
  } catch {
    // ignore storage errors
  }
}

export function resolveBackendUrl(path: string): string {
  if (!path) return path;
  if (path.startsWith("http://") || path.startsWith("https://")) return path;
  const base = getApiBaseUrl();
  return `${base}${path.startsWith("/") ? path : `/${path}`}`;
}

export interface GlyphInfo {
  id: number;
  character: string;
  variation_idx: number;
  filename: string;
  url: string;
  width: number;
  height: number;
  baseline_offset: number;
}

export interface StyleDna {
  detected_blobs: number;
  detected_words?: number;
  transcript_words?: number;
  matched_glyphs: number;
  unique_chars: number;
  avg_char_height_px: number;
  lines_found: number;
  slant_deg?: number;
  recommended_letter_spacing?: number;
  recommended_word_spacing?: number;
}

export interface HandwritingPack {
  id: string;
  name: string;
  created_at: string | null;
  glyph_count: number;
  glyphs: GlyphInfo[];
  style_dna?: StyleDna;
}

export interface PaperDetectResult {
  was_warped: boolean;
  lines_detected: number;
  avg_spacing: number;
  left_margin_x: number;
  margin_detected: boolean;
  preview_url: string;
}

export interface RenderedPage {
  page: number;
  output_url: string;
  download_name: string;
}

export type PaperStyle = "college_ruled" | "plain" | "graph";

export interface RenderResult {
  output_url: string;
  download_name: string;
  pdf_url: string;
  pdf_download_name: string;
  pages: RenderedPage[];
  page_count: number;
  was_warped: boolean;
  avg_spacing: number;
  left_margin_x: number;
  chars_rendered: number;
  lines_used: number;
  total_lines_available: number;
}

async function handleResponse<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let message = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      if (data?.detail) message = data.detail;
    } catch {
      // ignore json parse failure
    }
    throw new Error(message);
  }
  return res.json() as Promise<T>;
}

export async function checkHealth(): Promise<boolean> {
  try {
    const res = await fetch(resolveBackendUrl("/api/health"));
    return res.ok;
  } catch {
    return false;
  }
}

export async function getNetworkInfo(): Promise<{ lan_ip: string; backend_url: string } | null> {
  try {
    const res = await fetch(resolveBackendUrl("/api/network-info"));
    if (!res.ok) return null;
    return res.json();
  } catch {
    return null;
  }
}

export async function listPacks(): Promise<HandwritingPack[]> {
  const res = await fetch(resolveBackendUrl("/api/packs"));
  return handleResponse<HandwritingPack[]>(res);
}

export async function createDemoPack(name: string): Promise<HandwritingPack> {
  const form = new FormData();
  form.append("name", name);
  const res = await fetch(resolveBackendUrl("/api/packs/demo"), { method: "POST", body: form });
  return handleResponse<HandwritingPack>(res);
}

export async function createHomemadeApplePack(name = "Homemade Apple"): Promise<HandwritingPack> {
  const form = new FormData();
  form.append("name", name);
  const res = await fetch(resolveBackendUrl("/api/packs/homemade-apple"), { method: "POST", body: form });
  return handleResponse<HandwritingPack>(res);
}

export async function importGoogleFontPack(
  fontInput: string,
  packName = ""
): Promise<HandwritingPack> {
  const form = new FormData();
  form.append("font_input", fontInput);
  form.append("pack_name", packName);
  const res = await fetch(resolveBackendUrl("/api/packs/google-font"), { method: "POST", body: form });
  return handleResponse<HandwritingPack>(res);
}

export async function uploadGridPack(name: string, file: File): Promise<HandwritingPack> {
  const form = new FormData();
  form.append("name", name);
  form.append("file", file);
  const res = await fetch(resolveBackendUrl("/api/packs/upload"), { method: "POST", body: form });
  return handleResponse<HandwritingPack>(res);
}

export async function scanSamplePack(
  name: string,
  transcript: string,
  file: File
): Promise<HandwritingPack> {
  const form = new FormData();
  form.append("name", name);
  form.append("transcript", transcript);
  form.append("file", file);
  const res = await fetch(resolveBackendUrl("/api/packs/scan-sample"), { method: "POST", body: form });
  return handleResponse<HandwritingPack>(res);
}

export async function scanMoreIntoPack(
  packId: string,
  transcript: string,
  file: File
): Promise<HandwritingPack> {
  const form = new FormData();
  form.append("transcript", transcript);
  form.append("file", file);
  const res = await fetch(resolveBackendUrl(`/api/packs/${packId}/scan-more`), { method: "POST", body: form });
  return handleResponse<HandwritingPack>(res);
}

export async function deletePack(packId: string): Promise<void> {
  const res = await fetch(resolveBackendUrl(`/api/packs/${packId}`), { method: "DELETE" });
  await handleResponse(res);
}

export async function relabelGlyph(
  packId: string,
  glyphId: number,
  character: string
): Promise<void> {
  const form = new FormData();
  form.append("character", character);
  const res = await fetch(resolveBackendUrl(`/api/packs/${packId}/glyphs/${glyphId}`), {
    method: "PATCH",
    body: form,
  });
  await handleResponse(res);
}

export async function deleteGlyph(packId: string, glyphId: number): Promise<void> {
  const res = await fetch(resolveBackendUrl(`/api/packs/${packId}/glyphs/${glyphId}`), {
    method: "DELETE",
  });
  await handleResponse(res);
}

export async function detectPaperLines(
  file: File | null,
  useDemoPaper: boolean,
  warpPage: boolean,
  paperStyle: PaperStyle = "college_ruled"
): Promise<PaperDetectResult> {
  const form = new FormData();
  form.append("use_demo_paper", String(useDemoPaper));
  form.append("paper_style", paperStyle);
  form.append("warp_page", String(warpPage));
  if (file && !useDemoPaper) {
    form.append("file", file);
  }
  const res = await fetch(resolveBackendUrl("/api/paper/detect"), { method: "POST", body: form });
  return handleResponse<PaperDetectResult>(res);
}

export interface PdfExtractResult {
  filename: string;
  page_count: number;
  text: string;
  char_count: number;
}

export async function extractPdfText(file: File): Promise<PdfExtractResult> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(resolveBackendUrl("/api/text/extract-doc"), { method: "POST", body: form });
  return handleResponse<PdfExtractResult>(res);
}

export interface DiagramResult {
  diagram_id: string;
  preview_url: string;
  width: number;
  height: number;
}

export async function scanDiagramFile(
  file: File,
  inkColor: string
): Promise<DiagramResult> {
  const form = new FormData();
  form.append("file", file);
  form.append("ink_color", inkColor);
  const res = await fetch(resolveBackendUrl("/api/diagrams/scan"), { method: "POST", body: form });
  return handleResponse<DiagramResult>(res);
}

export async function generateDiagramFigure(params: {
  packId: string;
  kind: "flowchart" | "bar_chart" | "line_graph" | "triangle";
  spec: string;
  inkColor: string;
}): Promise<DiagramResult> {
  const form = new FormData();
  form.append("pack_id", params.packId);
  form.append("kind", params.kind);
  form.append("spec", params.spec);
  form.append("ink_color", params.inkColor);
  const res = await fetch(resolveBackendUrl("/api/diagrams/generate"), { method: "POST", body: form });
  return handleResponse<DiagramResult>(res);
}

export async function renderHandwriting(params: {
  packId: string;
  text: string;
  inkColor: string;
  jitter: number;
  letterScale: number;
  wordSpacing: number;
  letterSpacing: number;
  slantDeg: number;
  baselineShift: number;
  inkOpacity: number;
  marginOffset: number;
  skipTopLines: number;
  scanShadow: boolean;
  showPageNumbers: boolean;
  formatHeadings: boolean;
  warpPage: boolean;
  useDemoPaper: boolean;
  paperStyle: PaperStyle;
  diagramId?: string | null;
  diagramLinesSpan?: number;
  diagramAlign?: "center" | "left";
  file: File | null;
}): Promise<RenderResult> {
  const form = new FormData();
  form.append("pack_id", params.packId);
  form.append("text", params.text);
  form.append("ink_color", params.inkColor);
  form.append("jitter", String(params.jitter));
  form.append("letter_scale", String(params.letterScale));
  form.append("word_spacing", String(params.wordSpacing));
  form.append("letter_spacing", String(params.letterSpacing));
  form.append("slant_deg", String(params.slantDeg));
  form.append("baseline_shift", String(params.baselineShift));
  form.append("ink_opacity", String(params.inkOpacity));
  form.append("margin_offset", String(params.marginOffset));
  form.append("skip_top_lines", String(params.skipTopLines));
  form.append("scan_shadow", String(params.scanShadow));
  form.append("show_page_numbers", String(params.showPageNumbers));
  form.append("format_headings", String(params.formatHeadings));
  form.append("warp_page", String(params.warpPage));
  form.append("use_demo_paper", String(params.useDemoPaper));
  form.append("paper_style", params.paperStyle);
  if (params.diagramId) {
    form.append("diagram_id", params.diagramId);
    form.append("diagram_lines_span", String(params.diagramLinesSpan ?? 6));
    form.append("diagram_align", params.diagramAlign ?? "center");
  }
  if (params.file && !params.useDemoPaper) {
    form.append("file", params.file);
  }
  const res = await fetch(resolveBackendUrl("/api/render"), { method: "POST", body: form });
  return handleResponse<RenderResult>(res);
}
