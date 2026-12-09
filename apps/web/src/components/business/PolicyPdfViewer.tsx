"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { Document, Page, pdfjs } from "react-pdf";
import { FileText, ZoomIn, ZoomOut } from "lucide-react";
import type { PolicyFindingItem } from "@/components/business/RedlineDiffCard";

pdfjs.GlobalWorkerOptions.workerSrc = "/pdf.worker.min.mjs";

interface PolicyPdfViewerProps {
  policyId: string;
  hasStoredFile: boolean;
  fileStorageKey: string | null;
  title: string;
  findings: PolicyFindingItem[];
  selectedFindingId: string | null;
  onSelectFinding: (findingId: string) => void;
}

const OVERLAY_STYLES: Record<
  PolicyFindingItem["severity"],
  { idle: string; active: string }
> = {
  CRITICAL: {
    idle: "border-red-600/80 bg-red-500/20 hover:bg-red-500/30",
    active: "border-red-700 bg-red-500/35 ring-2 ring-red-600 ring-offset-1",
  },
  HIGH: {
    idle: "border-orange-500/80 bg-orange-400/22 hover:bg-orange-400/35",
    active:
      "border-orange-600 bg-orange-400/40 ring-2 ring-orange-500 ring-offset-1",
  },
  MEDIUM: {
    idle: "border-amber-500/80 bg-amber-300/22 hover:bg-amber-300/35",
    active:
      "border-amber-600 bg-amber-300/40 ring-2 ring-amber-500 ring-offset-1",
  },
  LOW: {
    idle: "border-sky-500/80 bg-sky-400/20 hover:bg-sky-400/30",
    active: "border-sky-600 bg-sky-400/35 ring-2 ring-sky-500 ring-offset-1",
  },
};

export function PolicyPdfViewer({
  policyId,
  hasStoredFile,
  fileStorageKey,
  title,
  findings,
  selectedFindingId,
  onSelectFinding,
}: PolicyPdfViewerProps) {
  const [numPages, setNumPages] = useState(0);
  const [scale, setScale] = useState(1.0);
  const [containerWidth, setContainerWidth] = useState(600);
  const [pdfError, setPdfError] = useState<string | null>(null);
  const containerRef = useRef<HTMLDivElement | null>(null);

  const isPdf =
    hasStoredFile && Boolean(fileStorageKey?.toLowerCase().endsWith(".pdf"));
  const fileUrl = `/api/business/policies/${policyId}/file`;

  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const updateWidth = () => {
      setContainerWidth(Math.max(320, Math.min(el.clientWidth - 36, 820)));
    };
    updateWidth();
    const observer = new ResizeObserver(updateWidth);
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    if (!selectedFindingId) return;
    const target = document.getElementById(
      `policy-highlight-${selectedFindingId}`,
    );
    if (target) {
      target.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }, [selectedFindingId]);

  const highlightsByPage = useMemo(() => {
    const map = new Map<number, PolicyFindingItem[]>();
    for (const f of findings) {
      if (!f.boundingBoxJson || !f.pageNumber) continue;
      const list = map.get(f.pageNumber) ?? [];
      list.push(f);
      map.set(f.pageNumber, list);
    }
    return map;
  }, [findings]);

  function renderOverlays(pageNum: number) {
    const items = highlightsByPage.get(pageNum) ?? [];
    return items.map((f) => {
      const bb = f.boundingBoxJson;
      if (!bb) return null;
      const pageW = bb.pageWidth && bb.pageWidth > 0 ? bb.pageWidth : 595;
      const pageH = bb.pageHeight && bb.pageHeight > 0 ? bb.pageHeight : 842;

      const leftPct = Math.max(0, Math.min(98, (bb.x0 / pageW) * 100));
      const topPct = Math.max(0, Math.min(98, (bb.y0 / pageH) * 100));
      const widthPct = Math.max(
        3,
        Math.min(100 - leftPct, ((bb.x1 - bb.x0) / pageW) * 100),
      );
      const heightPct = Math.max(
        1.8,
        Math.min(100 - topPct, ((bb.y1 - bb.y0) / pageH) * 100),
      );

      const isSelected = selectedFindingId === f.id;
      const style = OVERLAY_STYLES[f.severity] ?? OVERLAY_STYLES.MEDIUM;

      return (
        <button
          key={f.id}
          id={`policy-highlight-${f.id}`}
          type="button"
          onClick={() => onSelectFinding(f.id)}
          title={`[${f.severity}] ${f.issueTitle}`}
          style={{
            left: `${leftPct}%`,
            top: `${topPct}%`,
            width: `${widthPct}%`,
            height: `${heightPct}%`,
          }}
          className={`absolute z-10 cursor-pointer rounded-xs border transition-all ${
            isSelected ? style.active : style.idle
          }`}
        />
      );
    });
  }

  return (
    <div className="flex h-full flex-col overflow-hidden rounded-2xl border border-slate-300/80 bg-slate-200/70">
      {/* Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-300 bg-slate-900 px-4 py-2.5 text-white">
        <div className="flex min-w-0 items-center gap-2 text-xs font-bold">
          <FileText className="h-4 w-4 shrink-0 text-sky-400" />
          <span className="truncate">{title}</span>
          {numPages > 0 && (
            <span className="shrink-0 rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-slate-300">
              {numPages} pg
            </span>
          )}
        </div>

        <div className="flex items-center gap-2 text-[10px]">
          <span className="hidden items-center gap-1 sm:inline-flex">
            <span className="h-2.5 w-2.5 rounded-xs bg-red-500" /> Critical
            <span className="ml-1.5 h-2.5 w-2.5 rounded-xs bg-orange-400" /> High
            <span className="ml-1.5 h-2.5 w-2.5 rounded-xs bg-amber-300" /> Med
            <span className="ml-1.5 h-2.5 w-2.5 rounded-xs bg-sky-400" /> Low
          </span>

          {isPdf && (
            <div className="flex items-center gap-1 pl-1">
              <button
                type="button"
                onClick={() => setScale((s) => Math.max(0.7, +(s - 0.15).toFixed(2)))}
                className="rounded border border-slate-700 bg-slate-800 p-1 hover:bg-slate-700"
                aria-label="Zoom out"
              >
                <ZoomOut className="h-3.5 w-3.5" />
              </button>
              <span className="w-10 text-center font-semibold">
                {Math.round(scale * 100)}%
              </span>
              <button
                type="button"
                onClick={() => setScale((s) => Math.min(1.8, +(s + 0.15).toFixed(2)))}
                className="rounded border border-slate-700 bg-slate-800 p-1 hover:bg-slate-700"
                aria-label="Zoom in"
              >
                <ZoomIn className="h-3.5 w-3.5" />
              </button>
            </div>
          )}
        </div>
      </div>

      {/* Scrollable Document Surface */}
      <div
        ref={containerRef}
        className="flex-1 overflow-y-auto p-4 space-y-4"
      >
        {isPdf && !pdfError ? (
          <Document
            file={fileUrl}
            onLoadSuccess={({ numPages: count }) => setNumPages(count)}
            onLoadError={(err) =>
              setPdfError(err?.message || "Could not render PDF document.")
            }
            loading={
              <div className="rounded-xl bg-white p-8 text-center text-xs text-slate-500">
                Rendering corporate policy PDF...
              </div>
            }
          >
            {Array.from({ length: numPages }, (_, i) => i + 1).map((pageNum) => (
              <div
                key={pageNum}
                className="relative mx-auto mb-4 w-fit overflow-hidden rounded-lg bg-white shadow-md ring-1 ring-slate-300"
              >
                <Page
                  pageNumber={pageNum}
                  width={Math.round(containerWidth * scale)}
                  renderTextLayer={false}
                  renderAnnotationLayer={false}
                />
                {renderOverlays(pageNum)}
              </div>
            ))}
          </Document>
        ) : (
          <div className="space-y-2.5">
            <div className="rounded-xl border border-slate-300 bg-white px-4 py-3 text-xs text-slate-600">
              {pdfError
                ? `PDF preview fallback (${pdfError}). Showing extracted defective statements below:`
                : "Interactive statement view (DOCX / non-PDF document). Click any flagged excerpt to inspect its redline:"}
            </div>
            {findings
              .filter((f) => Boolean(f.originalText))
              .map((f) => (
                <button
                  key={f.id}
                  id={`policy-highlight-${f.id}`}
                  type="button"
                  onClick={() => onSelectFinding(f.id)}
                  className={`block w-full rounded-xl border bg-white p-3.5 text-left text-xs transition ${
                    selectedFindingId === f.id
                      ? "border-sky-600 ring-2 ring-sky-500/30"
                      : "border-slate-200 hover:border-slate-300"
                  }`}
                >
                  <div className="flex items-center justify-between text-[10px] font-bold uppercase text-slate-500">
                    <span>{f.sectionHeading ?? "Policy Clause"}</span>
                    <span>{f.severity}</span>
                  </div>
                  <p className="mt-1 leading-relaxed text-slate-800">
                    {f.originalText}
                  </p>
                </button>
              ))}
          </div>
        )}
      </div>
    </div>
  );
}
