import { useEffect, useMemo, useState } from "react";
import {
  CheckCircle2,
  Download,
  Eye,
  FileImage,
  FileText,
  Grid3X3,
  Layers,
  Loader2,
  Maximize2,
  Minimize2,
  Moon,
  PenTool,
  ScanLine,
  Search,
  Sparkles,
  Sun,
  Trash2,
  Upload,
  Wand2,
  X,
} from "lucide-react";
import {
  DiagramResult,
  HandwritingPack,
  PaperDetectResult,
  PaperStyle,
  RenderResult,
  StyleDna,
  checkHealth,
  createDemoPack,
  createHomemadeApplePack,
  deleteGlyph,
  deletePack,
  detectPaperLines,
  extractPdfText,
  generateDiagramFigure,
  getApiBaseUrl,
  getNetworkInfo,
  importGoogleFontPack,
  listPacks,
  relabelGlyph,
  renderHandwriting,
  resolveBackendUrl,
  scanDiagramFile,
  scanMoreIntoPack,
  scanSamplePack,
  setApiBaseUrl,
  uploadGridPack,
} from "./api";

const SAMPLE_PROMPT =
  "the quick brown fox jumps over the lazy dog 0123456789 ! ? , . -";

const INK_PRESETS = [
  { label: "Ballpoint Blue", hex: "#1A3A8A" },
  { label: "Fountain Black", hex: "#1C1C20" },
  { label: "Warm Sepia", hex: "#5C3A21" },
  { label: "Crimson Gel", hex: "#9B1C31" },
  { label: "Forest Ink", hex: "#1E4D3B" },
];

const TEXT_PRESETS = [
  {
    label: "Diary Entry",
    text: `dear diary,
today i built a real handwriting engine from scratch!
it detects ruled lines, straightens angled photos, and blends every letter naturally into the paper texture.
even numbers like 2026 and symbols (!, ?, -) look hand-written.`,
  },
  {
    label: "Study Notes",
    text: `# Computer Vision & Line Mapping
1. convert photo to grayscale & normalize shadows.
2. run canny edge detection + hough line transform.
3. cluster y-coordinates to find spacing and left margin.
4. composite glyphs with multiply blending!`,
  },
  {
    label: "Thank You Note",
    text: `hey friend,
just wanted to send a quick handwritten note to say thank you for all your help this week!
let's catch up over coffee soon.
best, alex`,
  },
];

type GlyphFilter = "all" | "letters" | "numbers" | "symbols";
type StudioTheme = "light" | "dark";
type NavTab = "packs" | "compose" | "preview";

export default function App() {
  const [activeTab, setActiveTab] = useState<NavTab>("packs");
  const [theme, setTheme] = useState<StudioTheme>(() => {
    try {
      const saved = localStorage.getItem("inkcraft_theme");
      return saved === "dark" ? "dark" : "light";
    } catch {
      return "light";
    }
  });

  function toggleTheme(e: React.MouseEvent<HTMLButtonElement>) {
    const next: StudioTheme = theme === "light" ? "dark" : "light";
    const rect = e.currentTarget.getBoundingClientRect();
    const x = `${Math.round(rect.left + rect.width / 2)}px`;
    const y = `${Math.round(rect.top + rect.height / 2)}px`;
    document.documentElement.style.setProperty("--theme-x", x);
    document.documentElement.style.setProperty("--theme-y", y);

    const docWithVT = document as Document & {
      startViewTransition?: (cb: () => void) => void;
    };
    if (typeof docWithVT.startViewTransition === "function") {
      docWithVT.startViewTransition(() => setTheme(next));
    } else {
      setTheme(next);
    }
  }
  const [backendOnline, setBackendOnline] = useState<boolean | null>(null);
  const [packs, setPacks] = useState<HandwritingPack[]>([]);
  const [selectedPackId, setSelectedPackId] = useState<string>("");
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const [showServerModal, setShowServerModal] = useState(false);
  const [serverUrlInput, setServerUrlInput] = useState(() => getApiBaseUrl());
  const [laptopLanUrl, setLaptopLanUrl] = useState<string | null>(null);

  // Phase 1 state
  const [scanMode, setScanMode] = useState<"sample" | "grid">("sample");
  const [appendToActivePack, setAppendToActivePack] = useState(false);
  const [packName, setPackName] = useState("My Cloned Handwriting");
  const [sampleTranscript, setSampleTranscript] = useState(SAMPLE_PROMPT);
  const [gridFile, setGridFile] = useState<File | null>(null);
  const [gridPreviewUrl, setGridPreviewUrl] = useState<string | null>(null);
  const [isGridDragging, setIsGridDragging] = useState(false);
  const [isExtracting, setIsExtracting] = useState(false);
  const [googleFontInput, setGoogleFontInput] = useState("");
  const [lastStyleDna, setLastStyleDna] = useState<StyleDna | null>(null);
  const [glyphFilter, setGlyphFilter] = useState<GlyphFilter>("all");
  const [glyphSearch, setGlyphSearch] = useState("");

  // Phase 2 & 3 state
  const [useDemoPaper, setUseDemoPaper] = useState(true);
  const [paperStyle, setPaperStyle] = useState<PaperStyle>("college_ruled");
  const [paperFile, setPaperFile] = useState<File | null>(null);
  const [paperPreviewUrl, setPaperPreviewUrl] = useState<string | null>(null);
  const [isPaperDragging, setIsPaperDragging] = useState(false);
  const [warpPage, setWarpPage] = useState(false);
  const [text, setText] = useState(TEXT_PRESETS[0].text);
  const [inkColor, setInkColor] = useState("#1A3A8A");
  const [jitter, setJitter] = useState(0.55);
  const [letterScale, setLetterScale] = useState(1.0);
  const [wordSpacing, setWordSpacing] = useState(1.0);
  const [letterSpacing, setLetterSpacing] = useState(1.0);
  const [slantDeg, setSlantDeg] = useState(0.0);
  const [baselineShift, setBaselineShift] = useState(0);
  const [inkOpacity, setInkOpacity] = useState(1.0);
  const [marginOffset, setMarginOffset] = useState(0);
  const [skipTopLines, setSkipTopLines] = useState(0);
  const [scanShadow, setScanShadow] = useState(false);
  const [showPageNumbers, setShowPageNumbers] = useState(false);
  const [formatHeadings, setFormatHeadings] = useState(true);

  // Diagram / Figure state
  const [diagMode, setDiagMode] = useState<"none" | "generate" | "scan">("none");
  const [diagKind, setDiagKind] = useState<"flowchart" | "bar_chart" | "line_graph" | "triangle">("flowchart");
  const [diagSpec, setDiagSpec] = useState("input -> process -> output");
  const [diagResult, setDiagResult] = useState<DiagramResult | null>(null);
  const [diagLinesSpan, setDiagLinesSpan] = useState(6);
  const [diagAlign, setDiagAlign] = useState<"center" | "left">("center");
  const [isDiagLoading, setIsDiagLoading] = useState(false);

  const [isDetecting, setIsDetecting] = useState(false);
  const [detectResult, setDetectResult] = useState<PaperDetectResult | null>(null);

  const [isRendering, setIsRendering] = useState(false);
  const [isExtractingPdf, setIsExtractingPdf] = useState(false);
  const [pdfFileName, setPdfFileName] = useState<string | null>(null);
  const [renderResult, setRenderResult] = useState<RenderResult | null>(null);
  const [activePageIndex, setActivePageIndex] = useState(0);
  const [renderTimestamp, setRenderTimestamp] = useState<number>(Date.now());
  const [previewMode, setPreviewMode] = useState<"render" | "lines">("render");
  const [zoomActual, setZoomActual] = useState(false);

  const selectedPack = packs.find((p) => p.id === selectedPackId) ?? packs[0] ?? null;

  function showToast(msg: string) {
    setToast(msg);
    setTimeout(() => {
      setToast((prev) => (prev === msg ? null : prev));
    }, 3200);
  }

  async function refreshPacks(selectId?: string) {
    const data = await listPacks();
    setPacks(data);
    if (selectId) {
      setSelectedPackId(selectId);
    } else if (data.length > 0 && !data.some((p) => p.id === selectedPackId)) {
      setSelectedPackId(data[0].id);
    }
  }

  useEffect(() => {
    try {
      localStorage.setItem("inkcraft_theme", theme);
    } catch {
      // ignore
    }
  }, [theme]);

  useEffect(() => {
    checkHealth().then((ok) => {
      setBackendOnline(ok);
      if (ok) {
        getNetworkInfo().then((info) => {
          if (info?.backend_url) setLaptopLanUrl(info.backend_url);
        });
      }
    });
    refreshPacks().catch(() => {});
  }, []);

  async function handleSaveServerUrl(e: React.FormEvent) {
    e.preventDefault();
    setApiBaseUrl(serverUrlInput);
    const ok = await checkHealth();
    setBackendOnline(ok);
    if (ok) {
      await refreshPacks().catch(() => {});
      setShowServerModal(false);
      showToast("Connected to laptop backend!");
    } else {
      setError("Could not reach backend at that URL. Ensure laptop FastAPI is running on --host 0.0.0.0.");
    }
  }

  useEffect(() => {
    if (!gridFile) {
      setGridPreviewUrl(null);
      return;
    }
    const url = URL.createObjectURL(gridFile);
    setGridPreviewUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [gridFile]);

  useEffect(() => {
    if (!paperFile) {
      setPaperPreviewUrl(null);
      return;
    }
    const url = URL.createObjectURL(paperFile);
    setPaperPreviewUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [paperFile]);

  const filteredGlyphs = useMemo(() => {
    if (!selectedPack) return [];
    return selectedPack.glyphs.filter((g) => {
      if (glyphSearch && !g.character.toLowerCase().includes(glyphSearch.toLowerCase())) {
        return false;
      }
      if (glyphFilter === "letters") return /^[a-z]$/i.test(g.character);
      if (glyphFilter === "numbers") return /^[0-9]$/.test(g.character);
      if (glyphFilter === "symbols") return !/^[a-z0-9]$/i.test(g.character);
      return true;
    });
  }, [selectedPack, glyphFilter, glyphSearch]);

  async function handleDemoPack() {
    setError(null);
    setIsExtracting(true);
    try {
      const pack = await createDemoPack("Demo Ballpoint Print");
      await refreshPacks(pack.id);
      showToast(`Extracted ${pack.glyph_count} demo glyphs.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create demo pack");
    } finally {
      setIsExtracting(false);
    }
  }

  async function handleImportGoogleFont(fontValue: string) {
    if (!fontValue.trim()) return;
    setError(null);
    setIsExtracting(true);
    try {
      const pack = await importGoogleFontPack(fontValue.trim());
      setGoogleFontInput("");
      await refreshPacks(pack.id);
      showToast(`Imported "${pack.name}" (${pack.glyph_count} glyphs).`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to import Google Font");
    } finally {
      setIsExtracting(false);
    }
  }

  async function handleHomemadeApplePack() {
    setError(null);
    setIsExtracting(true);
    try {
      const pack = await createHomemadeApplePack("Homemade Apple");
      await refreshPacks(pack.id);
      showToast(`Loaded ${pack.glyph_count} Homemade Apple glyphs.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Homemade Apple pack");
    } finally {
      setIsExtracting(false);
    }
  }

  async function handleUploadGrid(e: React.FormEvent) {
    e.preventDefault();
    if (!gridFile) return;
    setError(null);
    setIsExtracting(true);
    try {
      if (scanMode === "sample") {
        const transcript = sampleTranscript.trim() || SAMPLE_PROMPT;
        const pack =
          appendToActivePack && selectedPack
            ? await scanMoreIntoPack(selectedPack.id, transcript, gridFile)
            : await scanSamplePack(
                packName.trim() || "My Cloned Handwriting",
                transcript,
                gridFile
              );
        setLastStyleDna(pack.style_dna ?? null);
        setGridFile(null);
        await refreshPacks(pack.id);
        showToast(
          appendToActivePack && selectedPack
            ? `Added variations — pack now has ${pack.glyph_count} glyphs.`
            : `Cloned ${pack.glyph_count} glyphs (${pack.style_dna?.unique_chars ?? 0} unique).`
        );
      } else {
        const pack = await uploadGridPack(packName.trim() || "My Handwriting", gridFile);
        setLastStyleDna(null);
        setGridFile(null);
        await refreshPacks(pack.id);
        showToast(`Extracted ${pack.glyph_count} glyphs from calibration grid.`);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Handwriting scan failed");
    } finally {
      setIsExtracting(false);
    }
  }

  async function handleDeletePack(id: string) {
    setError(null);
    try {
      await deletePack(id);
      await refreshPacks();
      showToast("Handwriting pack deleted.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete pack");
    }
  }

  async function handleRelabelGlyph(glyphId: number, currentChar: string) {
    if (!selectedPack) return;
    const nextChar = window.prompt(`Relabel character "${currentChar}" to:`, currentChar);
    if (!nextChar || nextChar.trim().length !== 1 || nextChar.trim() === currentChar) return;
    try {
      await relabelGlyph(selectedPack.id, glyphId, nextChar.trim());
      await refreshPacks(selectedPack.id);
      showToast(`Relabeled "${currentChar}" → "${nextChar.trim()}"`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to relabel glyph");
    }
  }

  async function handleDeleteGlyph(glyphId: number) {
    if (!selectedPack) return;
    try {
      await deleteGlyph(selectedPack.id, glyphId);
      await refreshPacks(selectedPack.id);
      showToast("Removed glyph crop.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete glyph");
    }
  }

  async function handleDetectLines() {
    if (!useDemoPaper && !paperFile) {
      setError("Please upload a blank paper photo or select a Preset Paper.");
      return;
    }
    setError(null);
    setIsDetecting(true);
    try {
      const res = await detectPaperLines(paperFile, useDemoPaper, warpPage, paperStyle);
      setDetectResult(res);
      setPreviewMode("lines");
      setRenderTimestamp(Date.now());
      showToast(`Detected ${res.lines_detected} lines (spacing ${res.avg_spacing}px).`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Line detection failed");
    } finally {
      setIsDetecting(false);
    }
  }

  async function handleRender() {
    if (!selectedPack) {
      setError("Create or select a handwriting pack first.");
      return;
    }
    if (!useDemoPaper && !paperFile) {
      setError("Please upload a blank paper photo or select a Preset Paper.");
      return;
    }
    if (!text.trim()) {
      setError("Please enter some text to render.");
      return;
    }
    setError(null);
    setIsRendering(true);
    try {
      const res = await renderHandwriting({
        packId: selectedPack.id,
        text,
        inkColor,
        jitter,
        letterScale,
        wordSpacing,
        letterSpacing,
        slantDeg,
        baselineShift,
        inkOpacity,
        marginOffset,
        skipTopLines,
        scanShadow,
        showPageNumbers,
        formatHeadings,
        warpPage,
        useDemoPaper,
        paperStyle,
        diagramId: diagResult?.diagram_id ?? null,
        diagramLinesSpan: diagLinesSpan,
        diagramAlign: diagAlign,
        file: paperFile,
      });
      setRenderResult(res);
      setActivePageIndex(0);
      setPreviewMode("render");
      setRenderTimestamp(Date.now());
      if (window.innerWidth < 1024) {
        setActiveTab("preview");
      }
      showToast(
        `Rendered ${res.chars_rendered} chars across ${res.page_count} page${
          res.page_count === 1 ? "" : "s"
        }.`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Rendering failed");
    } finally {
      setIsRendering(false);
    }
  }

  async function handleGenerateDiagram() {
    if (!selectedPack) {
      setError("Select a handwriting pack first so diagram labels match your writing.");
      return;
    }
    setError(null);
    setIsDiagLoading(true);
    try {
      const res = await generateDiagramFigure({
        packId: selectedPack.id,
        kind: diagKind,
        spec: diagSpec,
        inkColor,
      });
      setDiagResult(res);
      showToast("Generated diagram with cloned handwriting labels.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to generate diagram");
    } finally {
      setIsDiagLoading(false);
    }
  }

  async function handleScanDiagram(file: File | null) {
    if (!file) return;
    setError(null);
    setIsDiagLoading(true);
    try {
      const res = await scanDiagramFile(file, inkColor);
      setDiagResult(res);
      showToast("Scanned diagram and removed background lines.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to scan diagram");
    } finally {
      setIsDiagLoading(false);
    }
  }

  async function handlePdfUpload(file: File | null) {
    if (!file) return;
    setError(null);
    setIsExtractingPdf(true);
    try {
      const res = await extractPdfText(file);
      setText(res.text);
      setPdfFileName(res.filename);
      showToast(
        `Loaded ${res.char_count} chars from ${res.filename} (${res.page_count} page${
          res.page_count === 1 ? "" : "s"
        }).`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not extract text from document");
    } finally {
      setIsExtractingPdf(false);
    }
  }

  const activePage =
    renderResult?.pages?.[activePageIndex] ??
    (renderResult
      ? {
          page: 1,
          output_url: renderResult.output_url,
          download_name: renderResult.download_name,
        }
      : null);

  const activePreviewUrl =
    previewMode === "render" && activePage
      ? `${resolveBackendUrl(activePage.output_url)}?t=${renderTimestamp}`
      : previewMode === "lines" && detectResult
      ? `${resolveBackendUrl(detectResult.preview_url)}?t=${renderTimestamp}`
      : activePage
      ? `${resolveBackendUrl(activePage.output_url)}?t=${renderTimestamp}`
      : detectResult
      ? `${resolveBackendUrl(detectResult.preview_url)}?t=${renderTimestamp}`
      : null;

  return (
    <div className={`studio-shell theme-${theme} flex flex-col overflow-x-hidden pb-24 sm:pb-0`}>
      {/* Pro Frosted Glass Top Navigation Bar */}
      <header className="glass-nav sticky top-0 z-30">
        <div className="max-w-[1440px] mx-auto px-3 sm:px-6 h-14 sm:h-16 flex items-center justify-between gap-3">
          {/* Brand */}
          <div className="flex items-center gap-2.5 min-w-0">
            <img
              src="/logo.png"
              alt="InkCraft Studio"
              className="w-8 h-8 sm:w-9 sm:h-9 rounded-lg shadow-xs shrink-0"
            />
            <div className="min-w-0">
              <h1 className="text-lg sm:text-xl font-editorial tracking-tight leading-none truncate">
                InkCraft Studio
              </h1>
              <p className="hidden md:block text-[11px] text-muted mt-0.5 truncate">
                Handwriting cloning &amp; paper compositing
              </p>
            </div>
          </div>

          {/* Desktop/Tablet Easy Navigation */}
          <nav className="hidden sm:flex items-center gap-1 p-1 rounded-xl glass-subcard">
            {(
              [
                { id: "packs", num: selectedPack ? "✓" : "1", label: "Handwriting", done: !!selectedPack },
                { id: "compose", num: "2", label: "Compose", done: false },
                { id: "preview", num: renderResult ? "✓" : "3", label: "Preview & Export", done: !!renderResult },
              ] as const
            ).map((item) => (
              <button
                key={item.id}
                onClick={() => setActiveTab(item.id)}
                className={`flex items-center gap-2 px-3.5 py-1.5 rounded-lg text-xs sm:text-sm font-semibold transition cursor-pointer ${
                  activeTab === item.id
                    ? "btn-accent shadow-xs"
                    : "text-muted hover:opacity-80"
                }`}
              >
                <span
                  className={`w-5 h-5 rounded-full text-[11px] flex items-center justify-center font-bold shrink-0 ${
                    activeTab === item.id
                      ? "bg-white/20 text-white"
                      : item.done
                      ? "bg-emerald-600/15 text-success"
                      : "bg-black/5 text-muted"
                  }`}
                >
                  {item.num}
                </span>
                <span>{item.label}</span>
              </button>
            ))}
          </nav>

          {/* Right Controls: Animated Light/Dark Toggle + Laptop Connection */}
          <div className="flex items-center gap-2 shrink-0">
            <button
              type="button"
              onClick={toggleTheme}
              title={theme === "light" ? "Switch to Dark Mode" : "Switch to Light Mode"}
              className="glass-pill relative flex items-center gap-1.5 px-2.5 py-1.5 rounded-full text-xs font-semibold cursor-pointer overflow-hidden"
            >
              <span
                className={`inline-flex items-center justify-center transition-transform duration-500 ${
                  theme === "dark" ? "rotate-0 scale-100" : "-rotate-90 scale-95"
                }`}
              >
                {theme === "light" ? (
                  <Sun className="w-3.5 h-3.5 text-amber-600" />
                ) : (
                  <Moon className="w-3.5 h-3.5 text-sky-300" />
                )}
              </span>
              <span className="hidden xs:inline">
                {theme === "light" ? "Light" : "Dark"}
              </span>
            </button>

            <button
              type="button"
              onClick={() => setShowServerModal(true)}
              className="flex items-center gap-1.5 px-2.5 sm:px-3 py-1.5 rounded-full glass-subcard hover:opacity-90 text-[11px] sm:text-xs font-medium shrink-0 cursor-pointer transition"
            >
              <span
                className={`w-2 h-2 rounded-full ${
                  backendOnline === true
                    ? "bg-emerald-600"
                    : backendOnline === false
                    ? "bg-rose-600"
                    : "bg-amber-500 animate-pulse"
                }`}
              />
              <span className="hidden xs:inline">
                {backendOnline === true
                  ? "Connected"
                  : backendOnline === false
                  ? "Connect"
                  : "..."}
              </span>
            </button>
          </div>
        </div>
      </header>

      {/* Toast */}
      {toast && (
        <div className="fixed bottom-4 left-4 right-4 sm:left-auto sm:right-5 sm:bottom-5 z-50 bg-[#18181B] text-white px-4 py-3 rounded-xl shadow-xl text-xs sm:text-sm font-medium flex items-center gap-2.5">
          <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
          <span className="truncate">{toast}</span>
        </div>
      )}

      {/* Error Banner */}
      {error && (
        <div className="max-w-[1440px] mx-auto w-full px-3 sm:px-6 mt-4">
          <div className="bg-rose-50 border border-rose-200 text-rose-900 px-4 py-3 rounded-xl text-xs sm:text-sm flex items-center justify-between gap-3">
            <span>{error}</span>
            <button
              onClick={() => setError(null)}
              className="p-1 text-rose-600 hover:text-rose-900 rounded-lg cursor-pointer shrink-0"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>
      )}

      {/* Main Content */}
      <main className="flex-1 max-w-[1440px] mx-auto w-full px-3.5 sm:px-6 pt-5 pb-6 sm:py-6">
        {activeTab === "packs" ? (
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 sm:gap-6 items-start">
            {/* Left Column */}
            <div className="lg:col-span-5 space-y-5 min-w-0">
              {/* Step 1A */}
              <div className="glass-card rounded-2xl p-4 sm:p-5">
                <div className="flex items-center justify-between gap-2 flex-wrap">
                  <span className="text-[11px] font-bold uppercase tracking-wider text-accent">
                    Step 1A · Collect or Import
                  </span>
                  <span className="text-[11px] text-muted font-mono-tech">
                    152 cells · A-Z, a-z, 0-9
                  </span>
                </div>
                <h2 className="text-base sm:text-lg font-semibold text-[var(--text-primary)] mt-1">
                  Printable Calibration Sheet
                </h2>
                <p className="text-xs sm:text-sm text-muted mt-1 leading-relaxed">
                  Print the A4 PDF/PNG grid, write each character twice with a dark pen, then upload a photo or scanned PDF.
                </p>

                <div className="mt-4 grid grid-cols-1 sm:grid-cols-3 gap-2">
                  <a
                    href={resolveBackendUrl("/api/grid/template.pdf")}
                    download="handwriting_calibration_grid.pdf"
                    className="inline-flex items-center justify-center gap-1.5 px-3 py-2.5 rounded-xl glass-btn-sec text-xs font-semibold transition min-h-[42px]"
                  >
                    <FileText className="w-4 h-4 text-accent" />
                    Grid PDF (A4)
                  </a>
                  <a
                    href={resolveBackendUrl("/api/grid/template")}
                    download="handwriting_calibration_grid.png"
                    className="inline-flex items-center justify-center gap-1.5 px-3 py-2.5 rounded-xl glass-btn-sec text-xs font-semibold transition min-h-[42px]"
                  >
                    <Download className="w-4 h-4 text-accent" />
                    Grid PNG
                  </a>
                  <button
                    type="button"
                    onClick={handleDemoPack}
                    disabled={isExtracting}
                    className="inline-flex items-center justify-center gap-1.5 px-3 py-2.5 rounded-xl btn-accent text-white text-xs font-semibold transition disabled:opacity-60 cursor-pointer min-h-[42px]"
                  >
                    {isExtracting ? (
                      <Loader2 className="w-4 h-4 animate-spin" />
                    ) : (
                      <Sparkles className="w-4 h-4" />
                    )}
                    Demo Pack
                  </button>
                </div>

                {/* Quick Add from Google Fonts */}
                <div className="mt-4 pt-4 border-t border-[var(--glass-hairline)] space-y-2.5">
                  <div className="flex items-center justify-between gap-2 flex-wrap">
                    <span className="text-[11px] font-bold uppercase tracking-wider text-muted">
                      Quick Add from Google Fonts
                    </span>
                    <a
                      href="https://fonts.google.com/?category=Handwriting"
                      target="_blank"
                      rel="noreferrer"
                      className="text-[11px] font-medium text-accent hover:underline"
                    >
                      Browse fonts.google.com ↗
                    </a>
                  </div>
                  <div className="flex flex-col sm:flex-row gap-2">
                    <input
                      type="text"
                      value={googleFontInput}
                      onChange={(e) => setGoogleFontInput(e.target.value)}
                      placeholder="Font name, URL, or @import (e.g. Caveat)"
                      className="glass-input flex-1 px-3 py-2 rounded-xl text-sm sm:text-xs"
                    />
                    <button
                      type="button"
                      onClick={() => handleImportGoogleFont(googleFontInput)}
                      disabled={isExtracting || !googleFontInput.trim()}
                      className="px-4 py-2 rounded-xl btn-accent text-white text-xs font-semibold transition disabled:opacity-40 cursor-pointer min-h-[38px]"
                    >
                      Add Font
                    </button>
                  </div>
                  <div className="flex items-center gap-1.5 flex-wrap">
                    {[
                      "Homemade Apple",
                      "Caveat",
                      "Patrick Hand",
                      "Indie Flower",
                      "Kalam",
                      "Shadows Into Light",
                    ].map((fontName) => (
                      <button
                        key={fontName}
                        type="button"
                        disabled={isExtracting}
                        onClick={() =>
                          fontName === "Homemade Apple"
                            ? handleHomemadeApplePack()
                            : handleImportGoogleFont(fontName)
                        }
                        className="px-2.5 py-1.5 rounded-lg border border-[var(--glass-hairline)] glass-btn-sec text-[11px] font-medium text-[var(--text-primary)] transition disabled:opacity-50 cursor-pointer"
                      >
                        + {fontName}
                      </button>
                    ))}
                  </div>
                </div>
              </div>

              {/* Step 1B */}
              <form
                onSubmit={handleUploadGrid}
                className="glass-card rounded-2xl p-4 sm:p-5 space-y-4"
              >
                <div>
                  <span className="text-[11px] font-bold uppercase tracking-wider text-accent">
                    Step 1B · Scan &amp; Clone Your Writing
                  </span>
                  <h2 className="text-base sm:text-lg font-semibold text-[var(--text-primary)] mt-1">
                    {scanMode === "sample"
                      ? "Clone From Handwriting Photo"
                      : "Upload Filled Calibration Grid"}
                  </h2>
                </div>

                <div className="grid grid-cols-2 gap-1.5 p-1 glass-subcard rounded-xl">
                  <button
                    type="button"
                    onClick={() => setScanMode("sample")}
                    className={`py-2 rounded-lg text-xs font-semibold transition cursor-pointer ${
                      scanMode === "sample"
                        ? "btn-accent shadow-xs"
                        : "text-muted hover:text-[var(--text-primary)]"
                    }`}
                  >
                    Scan Sample Photo
                  </button>
                  <button
                    type="button"
                    onClick={() => setScanMode("grid")}
                    className={`py-2 rounded-lg text-xs font-semibold transition cursor-pointer ${
                      scanMode === "grid"
                        ? "btn-accent shadow-xs"
                        : "text-muted hover:text-[var(--text-primary)]"
                    }`}
                  >
                    Calibration Grid
                  </button>
                </div>

                {scanMode === "sample" && selectedPack && (
                  <label className="flex items-center gap-2.5 text-xs font-medium text-muted cursor-pointer">
                    <input
                      type="checkbox"
                      checked={appendToActivePack}
                      onChange={(e) => setAppendToActivePack(e.target.checked)}
                      className="rounded accent-[var(--accent)] w-4 h-4"
                    />
                    <span>
                      Add variations to <strong className="text-[var(--text-primary)]">{selectedPack.name}</strong> (up to 5x/char)
                    </span>
                  </label>
                )}

                {(!appendToActivePack || !selectedPack || scanMode === "grid") && (
                  <div>
                    <label className="block text-xs font-semibold text-muted mb-1.5">
                      Pack Name
                    </label>
                    <input
                      type="text"
                      value={packName}
                      onChange={(e) => setPackName(e.target.value)}
                      placeholder="e.g. My Real Handwriting"
                      className="glass-input w-full px-3.5 py-2 rounded-xl text-base sm:text-sm"
                    />
                  </div>
                )}

                {scanMode === "sample" && (
                  <div>
                    <div className="flex items-center justify-between mb-1.5">
                      <label className="text-xs font-semibold text-muted">
                        What you wrote in the photo
                      </label>
                      <button
                        type="button"
                        onClick={() => setSampleTranscript(SAMPLE_PROMPT)}
                        className="text-[11px] font-medium text-accent hover:underline cursor-pointer"
                      >
                        Use Pangram Prompt
                      </button>
                    </div>
                    <textarea
                      rows={2}
                      value={sampleTranscript}
                      onChange={(e) => setSampleTranscript(e.target.value)}
                      placeholder="Write this exact sentence on paper, snap a photo, and upload below..."
                      className="glass-input w-full px-3 py-2 rounded-xl text-sm sm:text-xs font-mono-tech leading-relaxed"
                    />
                    <p className="text-[11px] text-muted mt-1">
                      Tip: Write letters slightly separated on clean paper for best accuracy.
                    </p>
                  </div>
                )}

                <label
                  onDragOver={(e) => {
                    e.preventDefault();
                    setIsGridDragging(true);
                  }}
                  onDragLeave={() => setIsGridDragging(false)}
                  onDrop={(e) => {
                    e.preventDefault();
                    setIsGridDragging(false);
                    const file = e.dataTransfer.files?.[0];
                    if (file) setGridFile(file);
                  }}
                  className={`block border-2 border-dashed rounded-xl p-4 text-center cursor-pointer transition ${
                    isGridDragging
                      ? "border-[#1E3A8A] bg-[#1E3A8A]/5"
                      : "border-[#CFCBC2] hover:border-[#1E3A8A] glass-subcard"
                  }`}
                >
                  {gridPreviewUrl ? (
                    <div className="space-y-2">
                      <img
                        src={gridPreviewUrl}
                        alt="Sample preview"
                        className="max-h-36 mx-auto rounded-lg object-contain border border-black/10"
                      />
                      <p className="text-xs font-medium text-[var(--text-primary)] truncate">
                        {gridFile?.name}
                      </p>
                    </div>
                  ) : (
                    <>
                      <Upload className="w-6 h-6 mx-auto text-muted mb-2" />
                      <p className="text-sm font-medium text-[var(--text-primary)]">
                        {scanMode === "sample"
                          ? "Drop handwritten sample photo or click"
                          : "Drop filled calibration grid or click"}
                      </p>
                      <p className="text-xs text-muted mt-1">
                        PNG, JPG, or Scanned PDF (300 DPI)
                      </p>
                    </>
                  )}
                  <input
                    type="file"
                    accept="image/*,.pdf,application/pdf"
                    capture="environment"
                    className="hidden"
                    onChange={(e) => setGridFile(e.target.files?.[0] ?? null)}
                  />
                </label>

                <button
                  type="submit"
                  disabled={!gridFile || isExtracting}
                  className="w-full py-2.5 rounded-xl btn-accent text-white text-sm font-semibold transition disabled:opacity-40 flex items-center justify-center gap-2 cursor-pointer min-h-[44px]"
                >
                  {isExtracting && <Loader2 className="w-4 h-4 animate-spin" />}
                  {scanMode === "sample"
                    ? "Scan & Clone My Handwriting"
                    : "Extract Letters & Remove Background"}
                </button>

                {(lastStyleDna || selectedPack?.style_dna) && (
                  <div className="glass-subcard rounded-xl p-3 text-xs space-y-1">
                    <p className="font-semibold text-accent">Handwriting Style DNA</p>
                    {(() => {
                      const dna = lastStyleDna ?? selectedPack?.style_dna;
                      if (!dna) return null;
                      return (
                        <p className="text-muted font-mono-tech leading-relaxed">
                          {dna.matched_glyphs} glyphs · {dna.unique_chars} unique · slant {dna.slant_deg ?? 0}° · letter {dna.recommended_letter_spacing ?? 1}x · word {dna.recommended_word_spacing ?? 1}x
                        </p>
                      );
                    })()}
                  </div>
                )}
              </form>

              {/* Saved Packs */}
              <div className="glass-card rounded-2xl p-4 sm:p-5">
                <h3 className="text-sm font-semibold text-[var(--text-primary)] mb-3 flex items-center gap-2">
                  <Layers className="w-4 h-4 text-accent" />
                  Saved Handwriting Packs ({packs.length})
                </h3>
                {packs.length === 0 ? (
                  <p className="text-sm text-muted">
                    No packs yet. Click <strong>Demo Pack</strong> or add a Google Font above.
                  </p>
                ) : (
                  <div className="space-y-2 max-h-64 overflow-y-auto pr-1">
                    {packs.map((pack) => {
                      const active = selectedPack?.id === pack.id;
                      return (
                        <div
                          key={pack.id}
                          onClick={() => setSelectedPackId(pack.id)}
                          className={`flex items-center justify-between p-3 rounded-xl border cursor-pointer transition ${
                            active
                              ? "border-[#1E3A8A] bg-[#1E3A8A]/[0.05]"
                              : "border-[var(--glass-hairline)] glass-subcard hover:opacity-90"
                          }`}
                        >
                          <div className="min-w-0">
                            <p className="text-sm font-semibold text-[var(--text-primary)] flex items-center gap-1.5 truncate">
                              {pack.name}
                              {active && (
                                <CheckCircle2 className="w-3.5 h-3.5 text-accent shrink-0" />
                              )}
                            </p>
                            <p className="text-xs text-muted font-mono-tech mt-0.5">
                              {pack.glyph_count} transparent glyphs
                            </p>
                          </div>
                          <button
                            type="button"
                            onClick={(e) => {
                              e.stopPropagation();
                              handleDeletePack(pack.id);
                            }}
                            className="p-2 text-muted hover:text-rose-600 hover:bg-rose-50 rounded-lg transition cursor-pointer shrink-0"
                            title="Delete pack"
                          >
                            <Trash2 className="w-4 h-4" />
                          </button>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>
            </div>

            {/* Right Column: Glyph Inspector */}
            <div className="lg:col-span-7 glass-card rounded-2xl p-4 sm:p-5 flex flex-col min-w-0">
              <div className="flex flex-wrap items-center justify-between gap-3 pb-4 border-b border-[var(--glass-hairline)]">
                <div className="min-w-0">
                  <h2 className="text-base sm:text-lg font-semibold text-[var(--text-primary)] truncate">
                    {selectedPack ? selectedPack.name : "Extracted Glyphs Inspector"}
                  </h2>
                  <p className="text-xs text-muted mt-0.5">
                    Click any label to fix it, or × to remove noisy crops
                  </p>
                </div>
                {selectedPack && (
                  <button
                    onClick={() => setActiveTab("compose")}
                    className="px-4 py-2 rounded-xl btn-accent text-white text-xs font-semibold transition cursor-pointer"
                  >
                    Compose on Paper →
                  </button>
                )}
              </div>

              {selectedPack && (
                <div className="flex flex-wrap items-center justify-between gap-3 mt-4">
                  <div className="flex items-center gap-1 glass-subcard p-1 rounded-xl overflow-x-auto max-w-full">
                    {(
                      [
                        ["all", "All"],
                        ["letters", "Letters"],
                        ["numbers", "Numbers"],
                        ["symbols", "Symbols"],
                      ] as const
                    ).map(([key, label]) => (
                      <button
                        key={key}
                        onClick={() => setGlyphFilter(key)}
                        className={`px-2.5 py-1 rounded-lg text-xs font-medium transition cursor-pointer shrink-0 ${
                          glyphFilter === key
                            ? "btn-accent shadow-2xs"
                            : "text-muted hover:text-[var(--text-primary)]"
                        }`}
                      >
                        {label}
                      </button>
                    ))}
                  </div>

                  <div className="relative w-full sm:w-auto">
                    <Search className="w-3.5 h-3.5 text-muted absolute left-3 top-1/2 -translate-y-1/2" />
                    <input
                      type="text"
                      value={glyphSearch}
                      onChange={(e) => setGlyphSearch(e.target.value)}
                      placeholder="Filter char..."
                      className="glass-input pl-8 pr-3 py-1.5 rounded-xl text-sm sm:text-xs w-full sm:w-36"
                    />
                  </div>
                </div>
              )}

              {!selectedPack ? (
                <div className="flex-1 flex flex-col items-center justify-center py-20 text-center text-muted">
                  <div className="w-14 h-14 rounded-2xl glass-subcard flex items-center justify-center mb-3">
                    <Grid3X3 className="w-7 h-7 opacity-45" />
                  </div>
                  <p className="text-sm font-semibold text-[var(--text-primary)]">
                    No handwriting pack selected
                  </p>
                  <p className="text-xs mt-1 max-w-xs leading-relaxed">
                    Click <strong>Demo Pack</strong>, add a Google Font, or scan your own writing to inspect glyphs.
                  </p>
                </div>
              ) : (
                <div className="grid grid-cols-3 xs:grid-cols-4 sm:grid-cols-6 md:grid-cols-8 gap-2.5 mt-4 max-h-[520px] lg:max-h-[640px] overflow-y-auto pr-1">
                  {filteredGlyphs.map((g) => (
                    <div
                      key={g.id}
                      title={`${g.character} (v${g.variation_idx + 1}) · ${g.width}×${g.height}px — Click label to fix, × to delete`}
                      className="glyph-tile group relative rounded-xl border border-[var(--glass-hairline)] hover:border-[var(--accent)] bg-checkerboard p-2 flex flex-col items-center justify-between transition"
                    >
                      <button
                        type="button"
                        onClick={() => handleDeleteGlyph(g.id)}
                        title="Remove noisy crop"
                        className="opacity-90 sm:opacity-0 group-hover:opacity-100 absolute -top-1.5 -right-1.5 w-5 h-5 rounded-full bg-rose-600 text-white text-[10px] flex items-center justify-center shadow-xs transition cursor-pointer"
                      >
                        ×
                      </button>
                      <div className="w-full flex items-center justify-between text-[10px] text-[#52504C] mb-1">
                        <button
                          type="button"
                          onClick={() => handleRelabelGlyph(g.id, g.character)}
                          title="Click to relabel character"
                          className="font-mono-tech font-semibold text-[#141413] hover:text-[#1E3A5F] hover:underline bg-white/90 px-1 rounded cursor-pointer"
                        >
                          {g.character}
                        </button>
                        <span className="bg-white/85 text-[#52504C] px-1 rounded">
                          v{g.variation_idx + 1}
                        </span>
                      </div>
                      <div className="h-11 sm:h-12 flex items-center justify-center">
                        <img
                          src={resolveBackendUrl(g.url)}
                          alt={g.character}
                          loading="lazy"
                          decoding="async"
                          className="max-h-10 sm:max-h-11 max-w-full object-contain group-hover:scale-110 transition-transform"
                        />
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        ) : (
          /* TAB 2 & 3: COMPOSE & PREVIEW */
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 sm:gap-6 items-start">
            {/* Left Controls (hidden on mobile when viewing Preview tab) */}
            <div
              className={`${
                activeTab === "preview" ? "hidden" : "lg:col-span-5"
              } space-y-5 min-w-0`}
            >
              {/* Paper & Line Mapping */}
              <div className="glass-card rounded-2xl p-4 sm:p-5 space-y-4">
                <div>
                  <span className="text-[11px] font-bold uppercase tracking-wider text-accent">
                    Step 2 · Paper &amp; Line Mapping
                  </span>
                  <h2 className="text-base sm:text-lg font-semibold text-[var(--text-primary)] mt-1">
                    Select Pack &amp; Target Paper
                  </h2>
                </div>

                <div>
                  <label className="block text-xs font-semibold text-muted mb-1.5">
                    Handwriting Pack
                  </label>
                  <select
                    value={selectedPack?.id ?? ""}
                    onChange={(e) => setSelectedPackId(e.target.value)}
                    className="glass-input w-full px-3.5 py-2.5 rounded-xl text-base sm:text-sm font-medium"
                  >
                    {packs.length === 0 && (
                      <option value="">No packs available — create one first</option>
                    )}
                    {packs.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name} ({p.glyph_count} glyphs)
                      </option>
                    ))}
                  </select>
                </div>

                <div className="grid grid-cols-2 gap-1.5 p-1 glass-subcard rounded-xl">
                  <button
                    type="button"
                    onClick={() => setUseDemoPaper(true)}
                    className={`py-2 rounded-lg text-xs font-semibold transition cursor-pointer ${
                      useDemoPaper
                        ? "btn-accent shadow-xs"
                        : "text-muted hover:text-[var(--text-primary)]"
                    }`}
                  >
                    Preset Paper
                  </button>
                  <button
                    type="button"
                    onClick={() => setUseDemoPaper(false)}
                    className={`py-2 rounded-lg text-xs font-semibold transition cursor-pointer ${
                      !useDemoPaper
                        ? "btn-accent shadow-xs"
                        : "text-muted hover:text-[var(--text-primary)]"
                    }`}
                  >
                    Upload My Paper
                  </button>
                </div>

                {useDemoPaper && (
                  <div className="grid grid-cols-3 gap-2">
                    {(
                      [
                        ["college_ruled", "College Ruled"],
                        ["plain", "Plain White"],
                        ["graph", "Graph Grid"],
                      ] as const
                    ).map(([styleKey, label]) => (
                      <button
                        key={styleKey}
                        type="button"
                        onClick={() => setPaperStyle(styleKey)}
                        className={`py-2 px-2 rounded-xl border text-xs font-medium transition cursor-pointer ${
                          paperStyle === styleKey
                            ? "border-[var(--accent)] bg-accent-soft text-accent font-semibold"
                            : "glass-btn-sec text-muted hover:bg-[#F7F6F2]"
                        }`}
                      >
                        {label}
                      </button>
                    ))}
                  </div>
                )}

                {!useDemoPaper && (
                  <label
                    onDragOver={(e) => {
                      e.preventDefault();
                      setIsPaperDragging(true);
                    }}
                    onDragLeave={() => setIsPaperDragging(false)}
                    onDrop={(e) => {
                      e.preventDefault();
                      setIsPaperDragging(false);
                      const file = e.dataTransfer.files?.[0];
                      if (file) setPaperFile(file);
                    }}
                    className={`block border-2 border-dashed rounded-xl p-4 text-center cursor-pointer transition ${
                      isPaperDragging
                        ? "border-[#1E3A8A] bg-[#1E3A8A]/5"
                        : "border-[#CFCBC2] hover:border-[#1E3A8A] glass-subcard"
                    }`}
                  >
                    {paperPreviewUrl ? (
                      <div className="space-y-1.5">
                        <img
                          src={paperPreviewUrl}
                          alt="Paper preview"
                          className="max-h-28 mx-auto rounded-lg object-contain border border-black/10"
                        />
                        <p className="text-xs font-medium text-[var(--text-primary)] truncate">
                          {paperFile?.name}
                        </p>
                      </div>
                    ) : (
                      <>
                        <FileImage className="w-5 h-5 mx-auto text-muted mb-1.5" />
                        <p className="text-sm font-medium text-[var(--text-primary)]">
                          Drop blank paper photo/PDF or click
                        </p>
                      </>
                    )}
                    <input
                      type="file"
                      accept="image/*,.pdf,application/pdf"
                      capture="environment"
                      className="hidden"
                      onChange={(e) => setPaperFile(e.target.files?.[0] ?? null)}
                    />
                  </label>
                )}

                <div className="flex items-center justify-between gap-2 flex-wrap pt-1">
                  <label className="flex items-center gap-2 text-xs font-medium text-muted cursor-pointer">
                    <input
                      type="checkbox"
                      checked={warpPage}
                      onChange={(e) => setWarpPage(e.target.checked)}
                      className="rounded accent-[var(--accent)] w-4 h-4"
                    />
                    Auto-straighten angled photo
                  </label>
                  <button
                    type="button"
                    onClick={handleDetectLines}
                    disabled={isDetecting}
                    className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-[var(--glass-hairline)] bg-white hover:bg-[#F7F6F2] text-[var(--text-primary)] text-xs font-semibold transition cursor-pointer"
                  >
                    {isDetecting ? (
                      <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    ) : (
                      <ScanLine className="w-3.5 h-3.5 text-accent" />
                    )}
                    Inspect Lines
                  </button>
                </div>
              </div>

              {/* Text, Adjustments & Diagram */}
              <div className="glass-card rounded-2xl p-4 sm:p-5 space-y-4">
                <div className="flex items-center justify-between gap-2">
                  <div>
                    <span className="text-[11px] font-bold uppercase tracking-wider text-accent">
                      Step 3 · Text &amp; Ink Realism
                    </span>
                    <h2 className="text-base sm:text-lg font-semibold text-[var(--text-primary)] mt-0.5">
                      Write &amp; Style Text
                    </h2>
                  </div>
                  <span className="text-[11px] font-mono-tech text-muted">
                    {text.length} chars
                  </span>
                </div>

                <div className="flex items-center justify-between gap-2 flex-wrap">
                  <div className="flex items-center gap-1.5 flex-wrap">
                    <span className="text-[11px] text-muted mr-0.5">Samples:</span>
                    {TEXT_PRESETS.map((preset) => (
                      <button
                        key={preset.label}
                        type="button"
                        onClick={() => {
                          setText(preset.text);
                          setPdfFileName(null);
                        }}
                        className="px-2.5 py-1 rounded-lg glass-pill hover:opacity-85 text-[11px] font-medium text-[var(--text-primary)] transition cursor-pointer"
                      >
                        {preset.label}
                      </button>
                    ))}
                  </div>

                  <label className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-[var(--accent)] bg-accent-soft hover:opacity-90 text-accent text-xs font-semibold transition cursor-pointer">
                    {isExtractingPdf ? (
                      <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    ) : (
                      <FileText className="w-3.5 h-3.5" />
                    )}
                    <span>{isExtractingPdf ? "Reading File..." : "Upload PDF / DOCX"}</span>
                    <input
                      type="file"
                      accept=".pdf,.docx,.txt,.md,application/pdf"
                      className="hidden"
                      onChange={(e) => {
                        const file = e.target.files?.[0] ?? null;
                        handlePdfUpload(file);
                        e.target.value = "";
                      }}
                    />
                  </label>
                </div>

                {pdfFileName && (
                  <div className="flex items-center justify-between px-3 py-1.5 rounded-lg glass-subcard/70 border border-[var(--glass-hairline)] text-xs text-muted">
                    <span className="flex items-center gap-1.5 truncate">
                      <FileText className="w-3.5 h-3.5 text-accent shrink-0" />
                      Loaded from <strong className="text-[var(--text-primary)]">{pdfFileName}</strong>
                    </span>
                    <button
                      type="button"
                      onClick={() => setPdfFileName(null)}
                      className="text-muted hover:text-[var(--text-primary)] ml-2 cursor-pointer"
                    >
                      <X className="w-3.5 h-3.5" />
                    </button>
                  </div>
                )}

                <textarea
                  rows={5}
                  value={text}
                  onChange={(e) => setText(e.target.value)}
                  placeholder="Paste or type the text you want written on the paper..."
                  className="glass-input w-full px-3.5 py-2.5 rounded-xl text-base sm:text-sm leading-relaxed"
                />

                {/* Ink Color */}
                <div>
                  <label className="block text-xs font-semibold text-muted mb-2">
                    Ink Color
                  </label>
                  <div className="flex items-center gap-2 flex-wrap">
                    {INK_PRESETS.map((preset) => (
                      <button
                        key={preset.hex}
                        type="button"
                        onClick={() => setInkColor(preset.hex)}
                        className={`flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border text-xs font-medium transition cursor-pointer ${
                          inkColor === preset.hex
                            ? "border-[var(--accent)] bg-accent-soft text-[var(--text-primary)] shadow-2xs"
                            : "border-[var(--glass-hairline)] glass-subcard text-muted hover:bg-white"
                        }`}
                      >
                        <span
                          className="w-3 h-3 rounded-full ring-1 ring-black/15"
                          style={{ backgroundColor: preset.hex }}
                        />
                        {preset.label}
                      </button>
                    ))}
                    <input
                      type="color"
                      value={inkColor}
                      onChange={(e) => setInkColor(e.target.value)}
                      className="w-8 h-8 rounded-lg border border-[var(--glass-hairline)] bg-white cursor-pointer"
                      title="Custom ink color"
                    />
                  </div>
                </div>

                {/* Writing Adjustments */}
                <div className="pt-1 space-y-3">
                  <div className="flex items-center justify-between gap-2 flex-wrap">
                    <span className="text-xs font-bold uppercase tracking-wider text-muted">
                      Writing Adjustments
                    </span>
                    <div className="flex items-center gap-3">
                      {selectedPack?.style_dna && (
                        <button
                          type="button"
                          onClick={() => {
                            const dna = selectedPack.style_dna!;
                            if (typeof dna.slant_deg === "number") setSlantDeg(Math.round(dna.slant_deg));
                            if (typeof dna.recommended_letter_spacing === "number")
                              setLetterSpacing(dna.recommended_letter_spacing);
                            if (typeof dna.recommended_word_spacing === "number")
                              setWordSpacing(dna.recommended_word_spacing);
                            showToast("Applied scanned Style DNA.");
                          }}
                          className="text-[11px] font-semibold text-success hover:underline cursor-pointer"
                        >
                          Apply My Style DNA
                        </button>
                      )}
                      <button
                        type="button"
                        onClick={() => {
                          setJitter(0.55);
                          setLetterScale(1.0);
                          setWordSpacing(1.0);
                          setLetterSpacing(1.0);
                          setSlantDeg(0.0);
                          setBaselineShift(0);
                          setInkOpacity(1.0);
                          setMarginOffset(0);
                          setSkipTopLines(0);
                        }}
                        className="text-[11px] font-medium text-accent hover:underline cursor-pointer"
                      >
                        Reset Defaults
                      </button>
                    </div>
                  </div>

                  <div className="grid grid-cols-1 xs:grid-cols-2 sm:grid-cols-2 gap-3.5">
                    <div>
                      <div className="flex justify-between text-xs mb-1">
                        <span className="font-semibold text-muted">Letter Size</span>
                        <span className="font-mono-tech text-[var(--text-primary)]">{letterScale.toFixed(2)}x</span>
                      </div>
                      <input
                        type="range"
                        min={0.6}
                        max={1.5}
                        step={0.05}
                        value={letterScale}
                        onChange={(e) => setLetterScale(Number(e.target.value))}
                        className="w-full accent-[var(--accent)] cursor-pointer"
                      />
                    </div>
                    <div>
                      <div className="flex justify-between text-xs mb-1">
                        <span className="font-semibold text-muted">Letter Spacing</span>
                        <span className="font-mono-tech text-[var(--text-primary)]">{letterSpacing.toFixed(2)}x</span>
                      </div>
                      <input
                        type="range"
                        min={0.4}
                        max={2.0}
                        step={0.05}
                        value={letterSpacing}
                        onChange={(e) => setLetterSpacing(Number(e.target.value))}
                        className="w-full accent-[var(--accent)] cursor-pointer"
                      />
                    </div>
                    <div>
                      <div className="flex justify-between text-xs mb-1">
                        <span className="font-semibold text-muted">Word Spacing</span>
                        <span className="font-mono-tech text-[var(--text-primary)]">{wordSpacing.toFixed(2)}x</span>
                      </div>
                      <input
                        type="range"
                        min={0.4}
                        max={2.2}
                        step={0.05}
                        value={wordSpacing}
                        onChange={(e) => setWordSpacing(Number(e.target.value))}
                        className="w-full accent-[var(--accent)] cursor-pointer"
                      />
                    </div>
                    <div>
                      <div className="flex justify-between text-xs mb-1">
                        <span className="font-semibold text-muted">Slant / Tilt</span>
                        <span className="font-mono-tech text-[var(--text-primary)]">
                          {slantDeg > 0 ? `+${slantDeg}` : slantDeg}°
                        </span>
                      </div>
                      <input
                        type="range"
                        min={-12}
                        max={12}
                        step={1}
                        value={slantDeg}
                        onChange={(e) => setSlantDeg(Number(e.target.value))}
                        className="w-full accent-[var(--accent)] cursor-pointer"
                      />
                    </div>
                    <div>
                      <div className="flex justify-between text-xs mb-1">
                        <span className="font-semibold text-muted">Baseline Offset</span>
                        <span className="font-mono-tech text-[var(--text-primary)]">
                          {baselineShift > 0 ? `+${baselineShift}` : baselineShift}px
                        </span>
                      </div>
                      <input
                        type="range"
                        min={-15}
                        max={15}
                        step={1}
                        value={baselineShift}
                        onChange={(e) => setBaselineShift(Number(e.target.value))}
                        className="w-full accent-[var(--accent)] cursor-pointer"
                      />
                    </div>
                    <div>
                      <div className="flex justify-between text-xs mb-1">
                        <span className="font-semibold text-muted">Left Margin Nudge</span>
                        <span className="font-mono-tech text-[var(--text-primary)]">
                          {marginOffset > 0 ? `+${marginOffset}` : marginOffset}px
                        </span>
                      </div>
                      <input
                        type="range"
                        min={-40}
                        max={80}
                        step={2}
                        value={marginOffset}
                        onChange={(e) => setMarginOffset(Number(e.target.value))}
                        className="w-full accent-[var(--accent)] cursor-pointer"
                      />
                    </div>
                    <div>
                      <div className="flex justify-between text-xs mb-1">
                        <span className="font-semibold text-muted">Human Jitter</span>
                        <span className="font-mono-tech text-[var(--text-primary)]">{Math.round(jitter * 100)}%</span>
                      </div>
                      <input
                        type="range"
                        min={0}
                        max={1}
                        step={0.05}
                        value={jitter}
                        onChange={(e) => setJitter(Number(e.target.value))}
                        className="w-full accent-[var(--accent)] cursor-pointer"
                      />
                    </div>
                    <div>
                      <div className="flex justify-between text-xs mb-1">
                        <span className="font-semibold text-muted">Ink Opacity</span>
                        <span className="font-mono-tech text-[var(--text-primary)]">{Math.round(inkOpacity * 100)}%</span>
                      </div>
                      <input
                        type="range"
                        min={0.5}
                        max={1.0}
                        step={0.05}
                        value={inkOpacity}
                        onChange={(e) => setInkOpacity(Number(e.target.value))}
                        className="w-full accent-[var(--accent)] cursor-pointer"
                      />
                    </div>
                    <div className="xs:col-span-2 sm:col-span-2">
                      <div className="flex justify-between text-xs mb-1">
                        <span className="font-semibold text-muted">Skip Top Lines</span>
                        <span className="font-mono-tech text-[var(--text-primary)]">{skipTopLines} lines</span>
                      </div>
                      <input
                        type="range"
                        min={0}
                        max={8}
                        step={1}
                        value={skipTopLines}
                        onChange={(e) => setSkipTopLines(Number(e.target.value))}
                        className="w-full accent-[var(--accent)] cursor-pointer"
                      />
                    </div>
                  </div>
                </div>

                {/* Realism Toggles */}
                <div className="flex items-center justify-between gap-3 pt-1 flex-wrap">
                  <label className="flex items-center gap-2 text-xs font-medium text-muted cursor-pointer">
                    <input
                      type="checkbox"
                      checked={scanShadow}
                      onChange={(e) => setScanShadow(e.target.checked)}
                      className="rounded accent-[var(--accent)] w-4 h-4"
                    />
                    Scanner shadow effect
                  </label>
                  <label className="flex items-center gap-2 text-xs font-medium text-muted cursor-pointer">
                    <input
                      type="checkbox"
                      checked={showPageNumbers}
                      onChange={(e) => setShowPageNumbers(e.target.checked)}
                      className="rounded accent-[var(--accent)] w-4 h-4"
                    />
                    Handwritten page numbers
                  </label>
                  <label className="flex items-center gap-2 text-xs font-medium text-muted cursor-pointer">
                    <input
                      type="checkbox"
                      checked={formatHeadings}
                      onChange={(e) => setFormatHeadings(e.target.checked)}
                      className="rounded accent-[var(--accent)] w-4 h-4"
                    />
                    Capitalize headings &amp; leave 1 blank line
                  </label>
                </div>

                {/* Hand-Drawn Diagram / Figure */}
                <div className="glass-subcard rounded-xl p-3.5 space-y-3">
                  <div className="flex items-center justify-between gap-2 flex-wrap">
                    <span className="text-xs font-bold uppercase tracking-wider text-muted">
                      Hand-Drawn Diagram / Figure
                    </span>
                    <div className="flex items-center gap-1 glass-subcard p-0.5 rounded-lg">
                      {(
                        [
                          ["none", "None"],
                          ["generate", "Sketch"],
                          ["scan", "Scan"],
                        ] as const
                      ).map(([m, lbl]) => (
                        <button
                          key={m}
                          type="button"
                          onClick={() => {
                            setDiagMode(m);
                            if (m === "none") setDiagResult(null);
                          }}
                          className={`px-2.5 py-1 rounded-md text-[11px] font-semibold transition cursor-pointer ${
                            diagMode === m
                              ? "btn-accent shadow-2xs"
                              : "text-muted hover:text-[var(--text-primary)]"
                          }`}
                        >
                          {lbl}
                        </button>
                      ))}
                    </div>
                  </div>

                  {diagMode === "generate" && (
                    <div className="space-y-2.5">
                      <div className="grid grid-cols-2 sm:grid-cols-4 gap-1.5">
                        {(
                          [
                            ["flowchart", "Flowchart", "input -> process -> output"],
                            ["bar_chart", "Bar Chart", "mon:40, tue:75, wed:55, thu:90"],
                            ["line_graph", "Graph", "15, 38, 28, 62, 54, 88"],
                            ["triangle", "Triangle", "a, b, c"],
                          ] as const
                        ).map(([k, lbl, defaultSpec]) => (
                          <button
                            key={k}
                            type="button"
                            onClick={() => {
                              setDiagKind(k);
                              setDiagSpec(defaultSpec);
                            }}
                            className={`py-1.5 rounded-lg border text-[11px] font-medium transition cursor-pointer ${
                              diagKind === k
                                ? "border-[var(--accent)] bg-accent-soft text-accent font-semibold"
                                : "glass-btn-sec text-muted"
                            }`}
                          >
                            {lbl}
                          </button>
                        ))}
                      </div>
                      <div className="flex flex-col sm:flex-row gap-2">
                        <input
                          type="text"
                          value={diagSpec}
                          onChange={(e) => setDiagSpec(e.target.value)}
                          placeholder="e.g. step 1 -> step 2 -> step 3"
                          className="glass-input flex-1 px-3 py-1.5 rounded-lg text-sm sm:text-xs font-mono-tech"
                        />
                        <button
                          type="button"
                          onClick={handleGenerateDiagram}
                          disabled={isDiagLoading || !selectedPack}
                          className="px-3.5 py-1.5 rounded-lg btn-accent text-white text-xs font-semibold transition disabled:opacity-40 cursor-pointer"
                        >
                          {isDiagLoading ? "..." : "Generate"}
                        </button>
                      </div>
                    </div>
                  )}

                  {diagMode === "scan" && (
                    <label className="block border border-dashed glass-dropzone hover:border-[var(--accent)] rounded-lg p-3 text-center cursor-pointer transition">
                      <p className="text-xs font-medium text-[var(--text-primary)]">
                        {isDiagLoading
                          ? "Extracting diagram..."
                          : "Click to upload hand-drawn diagram (Photo or PDF)"}
                      </p>
                      <input
                        type="file"
                        accept="image/*,.pdf,application/pdf"
                        className="hidden"
                        onChange={(e) => {
                          handleScanDiagram(e.target.files?.[0] ?? null);
                          e.target.value = "";
                        }}
                      />
                    </label>
                  )}

                  {diagResult && diagMode !== "none" && (
                    <div className="space-y-2 pt-1">
                      <div className="bg-checkerboard rounded-lg border border-[var(--glass-hairline)] p-2 flex items-center justify-center">
                        <img
                          src={resolveBackendUrl(diagResult.preview_url)}
                          alt="Diagram preview"
                          decoding="async"
                          className="max-h-28 object-contain"
                        />
                      </div>
                      <div className="flex items-center justify-between gap-2 text-xs flex-wrap">
                        <label className="flex items-center gap-1.5 text-muted">
                          <span>Lines:</span>
                          <input
                            type="number"
                            min={3}
                            max={14}
                            value={diagLinesSpan}
                            onChange={(e) => setDiagLinesSpan(Number(e.target.value))}
                            className="glass-input w-14 px-2 py-0.5 rounded font-mono-tech text-xs"
                          />
                        </label>
                        <select
                          value={diagAlign}
                          onChange={(e) => setDiagAlign(e.target.value as "center" | "left")}
                          className="glass-input px-2 py-0.5 rounded text-xs"
                        >
                          <option value="center">Center</option>
                          <option value="left">Left Margin</option>
                        </select>
                        <button
                          type="button"
                          onClick={() => {
                            if (!text.includes("[DIAGRAM]")) {
                              setText((t) => `${t.trimEnd()}\n[DIAGRAM]\n`);
                              showToast("Inserted [DIAGRAM] marker in text.");
                            }
                          }}
                          className="text-[11px] font-semibold text-accent hover:underline cursor-pointer"
                        >
                          + Place Inline
                        </button>
                      </div>
                    </div>
                  )}
                </div>

                <button
                  type="button"
                  onClick={handleRender}
                  disabled={isRendering || !selectedPack}
                  className="w-full py-3 rounded-xl btn-accent text-white text-sm font-semibold transition disabled:opacity-40 flex items-center justify-center gap-2 shadow-sm cursor-pointer min-h-[46px]"
                >
                  {isRendering ? (
                    <Loader2 className="w-4 h-4 animate-spin" />
                  ) : (
                    <Wand2 className="w-4 h-4" />
                  )}
                  Render Handwriting on Paper
                </button>
              </div>
            </div>

            {/* Right Preview Canvas (full width in Preview tab, side-by-side on desktop Compose) */}
            <div
              className={`${
                activeTab === "preview"
                  ? "lg:col-span-12"
                  : "hidden lg:flex lg:col-span-7"
              } glass-card rounded-2xl p-4 sm:p-5 flex-col min-w-0 lg:sticky lg:top-20`}
            >
              <div className="flex flex-wrap items-center justify-between gap-3 pb-4 border-b border-[var(--glass-hairline)]">
                <div className="min-w-0">
                  <h2 className="text-base sm:text-lg font-semibold text-[var(--text-primary)]">Paper Preview</h2>
                  <p className="text-xs text-muted font-mono-tech mt-0.5 truncate">
                    {previewMode === "render" && renderResult
                      ? `${renderResult.chars_rendered} chars · ${renderResult.lines_used}/${renderResult.total_lines_available} lines · spacing ${renderResult.avg_spacing}px`
                      : detectResult
                      ? `${detectResult.lines_detected} lines · spacing ${detectResult.avg_spacing}px · margin x=${detectResult.left_margin_x}px`
                      : "Inspect detected lines or render your handwriting"}
                  </p>
                </div>

                <div className="flex items-center gap-2 flex-wrap">
                  {renderResult && detectResult && (
                    <div className="flex items-center glass-subcard p-1 rounded-xl">
                      <button
                        onClick={() => setPreviewMode("render")}
                        className={`flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-medium transition cursor-pointer ${
                          previewMode === "render"
                            ? "btn-accent shadow-2xs"
                            : "text-muted hover:text-[var(--text-primary)]"
                        }`}
                      >
                        <Eye className="w-3.5 h-3.5" />
                        Result
                      </button>
                      <button
                        onClick={() => setPreviewMode("lines")}
                        className={`flex items-center gap-1 px-2.5 py-1 rounded-lg text-xs font-medium transition cursor-pointer ${
                          previewMode === "lines"
                            ? "btn-accent shadow-2xs"
                            : "text-muted hover:text-[var(--text-primary)]"
                        }`}
                      >
                        <ScanLine className="w-3.5 h-3.5" />
                        Lines
                      </button>
                    </div>
                  )}

                  {activePreviewUrl && (
                    <button
                      type="button"
                      onClick={() => setZoomActual((z) => !z)}
                      className="p-2 rounded-xl border border-[var(--glass-hairline)] bg-white hover:bg-[#F7F6F2] text-muted transition cursor-pointer"
                      title={zoomActual ? "Fit to preview" : "Zoom 100%"}
                    >
                      {zoomActual ? (
                        <Minimize2 className="w-4 h-4" />
                      ) : (
                        <Maximize2 className="w-4 h-4" />
                      )}
                    </button>
                  )}

                  {activePage && (
                    <a
                      href={resolveBackendUrl(activePage.output_url)}
                      download={activePage.download_name}
                      className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl bg-emerald-700 hover:bg-emerald-800 text-white text-xs font-semibold transition"
                    >
                      <Download className="w-4 h-4" />
                      Page {activePage.page} PNG
                    </a>
                  )}
                  {renderResult?.pdf_url && (
                    <a
                      href={resolveBackendUrl(renderResult.pdf_url)}
                      download={renderResult.pdf_download_name}
                      className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-xl btn-accent text-white text-xs font-semibold transition"
                    >
                      <FileText className="w-4 h-4" />
                      All Pages PDF
                    </a>
                  )}
                </div>
              </div>

              {previewMode === "render" &&
                renderResult &&
                renderResult.pages &&
                renderResult.pages.length > 1 && (
                  <div className="flex items-center justify-between gap-2 pt-3 flex-wrap">
                    <span className="text-xs font-medium text-muted">
                      Auto-cloned {renderResult.pages.length} pages to fit all text:
                    </span>
                    <div className="flex items-center gap-1.5 flex-wrap">
                      {renderResult.pages.map((pg, idx) => (
                        <button
                          key={pg.page}
                          type="button"
                          onClick={() => setActivePageIndex(idx)}
                          className={`px-2.5 py-1 rounded-lg text-xs font-semibold transition cursor-pointer ${
                            activePageIndex === idx
                              ? "bg-[#18181B] text-white"
                              : "glass-subcard text-[var(--text-primary)] hover:bg-[#DFDDD4]"
                          }`}
                        >
                          Page {pg.page}
                        </button>
                      ))}
                    </div>
                  </div>
                )}

              <div
                className={`flex-1 mt-4 bg-desk-dots rounded-xl border border-[var(--glass-hairline)] p-3 sm:p-5 min-h-[360px] lg:min-h-[600px] ${
                  zoomActual
                    ? "overflow-auto flex items-start justify-start"
                    : "flex items-center justify-center"
                }`}
              >
                {activePreviewUrl ? (
                  <img
                    src={activePreviewUrl}
                    alt="Handwriting preview"
                    className={
                      zoomActual
                        ? "max-w-none rounded-lg shadow-lg"
                        : "max-h-[60vh] lg:max-h-[700px] w-auto rounded-lg shadow-lg object-contain"
                    }
                  />
                ) : (
                  <div className="text-center text-muted max-w-xs px-4">
                    <div className="w-14 h-14 rounded-2xl glass-subcard flex items-center justify-center mx-auto mb-3 shadow-2xs">
                      <PenTool className="w-6 h-6 text-accent opacity-70" />
                    </div>
                    <p className="font-handwriting text-lg text-accent mb-1">
                      Your paper canvas is ready
                    </p>
                    <p className="text-xs mt-1 leading-relaxed">
                      Click <strong className="text-[var(--text-primary)]">Inspect Lines</strong> to verify line detection, or{" "}
                      <strong className="text-[var(--text-primary)]">Render Handwriting on Paper</strong> to generate your page.
                    </p>
                  </div>
                )}
              </div>
            </div>
          </div>
        )}
      </main>
      {/* Laptop Backend Connection Modal */}
      {showServerModal && (
        <div className="fixed inset-0 z-50 bg-black/40 backdrop-blur-xs flex items-center justify-center p-4">
          <form
            onSubmit={handleSaveServerUrl}
            className="glass-card glass-modal rounded-2xl p-5 max-w-md w-full space-y-4"
          >
            <div className="flex items-center justify-between">
              <h3 className="text-base font-semibold text-[var(--text-primary)]">
                Laptop Backend Connection
              </h3>
              <button
                type="button"
                onClick={() => setShowServerModal(false)}
                className="p-1 text-muted hover:text-[var(--text-primary)] cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <p className="text-xs text-muted leading-relaxed">
              On your Android phone (same Wi-Fi or hotspot as your laptop), enter your laptop&apos;s backend URL:
            </p>
            {laptopLanUrl && (
              <div className="rounded-xl glass-subcard px-3 py-2 text-xs text-[var(--text-primary)] flex items-center justify-between gap-2">
                <span>
                  Laptop LAN URL: <strong className="font-mono-tech">{laptopLanUrl}</strong>
                </span>
                <button
                  type="button"
                  onClick={() => setServerUrlInput(laptopLanUrl)}
                  className="text-accent font-semibold hover:underline cursor-pointer shrink-0"
                >
                  Use
                </button>
              </div>
            )}
            <input
              type="url"
              value={serverUrlInput}
              onChange={(e) => setServerUrlInput(e.target.value)}
              placeholder="http://192.168.1.5:8000 (blank = local proxy)"
              className="glass-input w-full px-3.5 py-2 rounded-xl text-sm font-mono-tech"
            />
            <div className="flex items-center justify-end gap-2">
              <button
                type="button"
                onClick={() => {
                  setServerUrlInput("");
                  setApiBaseUrl("");
                  setShowServerModal(false);
                }}
                className="px-3.5 py-2 rounded-xl border border-[var(--glass-hairline)] text-xs font-semibold text-muted hover:bg-[#F3F2EE] cursor-pointer"
              >
                Reset Local
              </button>
              <button
                type="submit"
                className="px-4 py-2 rounded-xl btn-accent text-white text-xs font-semibold cursor-pointer"
              >
                Save &amp; Connect
              </button>
            </div>
          </form>
        </div>
      )}
      {/* Mobile Bottom Navigation Bar */}
      <nav className="sm:hidden fixed bottom-0 inset-x-0 z-40 glass-bottom-nav px-2 py-1.5 grid grid-cols-3 gap-1">
        {(
          [
            { id: "packs", icon: Grid3X3, label: "Handwriting" },
            { id: "compose", icon: Wand2, label: "Compose" },
            { id: "preview", icon: Eye, label: "Preview" },
          ] as const
        ).map((item) => {
          const Icon = item.icon;
          const active = activeTab === item.id;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => setActiveTab(item.id)}
              className={`flex flex-col items-center justify-center py-1.5 rounded-xl text-[11px] font-semibold transition cursor-pointer ${
                active ? "btn-accent shadow-xs" : "text-muted"
              }`}
            >
              <Icon className="w-4 h-4 mb-0.5" />
              <span>{item.label}</span>
            </button>
          );
        })}
      </nav>
    </div>
  );
}
