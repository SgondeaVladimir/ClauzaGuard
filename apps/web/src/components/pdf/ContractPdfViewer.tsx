"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { Document, Page, pdfjs } from "react-pdf";
import { FileText, ZoomIn, ZoomOut } from "lucide-react";
import type { AuditClauseItem } from "@/components/audit/ClauseCard";

pdfjs.GlobalWorkerOptions.workerSrc = "/pdf.worker.min.mjs";

interface ContractPdfViewerProps {
  documentId: string;
  source: "PDF_UPLOAD" | "IMAGE_UPLOAD" | "EXTENSION_WEB" | "PASTE_TEXT";
  hasStoredFile: boolean;
  filename: string;
  clauses: AuditClauseItem[];
  selectedClauseId: string | null;
  onSelectClause: (clauseId: string) => void;
}

export function ContractPdfViewer({
  documentId,
  source,
  hasStoredFile,
  filename,
  clauses,
  selectedClauseId,
  onSelectClause,
}: ContractPdfViewerProps) {
  const [numPages, setNumPages] = useState<number>(0);
  const [scale, setScale] = useState<number>(1.0);
  const [containerWidth, setContainerWidth] = useState<number>(640);
  const [pdfError, setPdfError] = useState<string | null>(null);
  const containerRef = useRef<HTMLDivElement | null>(null);

  const isPdfFile =
    hasStoredFile &&
    source === "PDF_UPLOAD" &&
    filename.toLowerCase().endsWith(".pdf");
  const isImageFile = hasStoredFile && source === "IMAGE_UPLOAD";

  const fileUrl = `/api/documents/${documentId}/file`;

  // Keep PDF page width responsive to the left split-screen pane
  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const updateWidth = () => {
      const next = Math.max(320, Math.min(el.clientWidth - 40, 860));
      setContainerWidth(next);
    };
    updateWidth();
    const observer = new ResizeObserver(updateWidth);
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  // Scroll smoothly to the selected highlight when clicked from the right-hand clause list
  useEffect(() => {
    if (!selectedClauseId) return;
    const target = document.getElementById(`doc-highlight-${selectedClauseId}`);
    if (target) {
      target.scrollIntoView({ behavior: "smooth", block: "center" });
    }
  }, [selectedClauseId]);

  const highlightsByPage = useMemo(() => {
    const map = new Map<number, AuditClauseItem[]>();
    for (const clause of clauses) {
      if (clause.severity === "SAFE") continue;
      if (!clause.boundingBoxJson || !clause.pageNumber) continue;
      const list = map.get(clause.pageNumber) ?? [];
      list.push(clause);
      map.set(clause.pageNumber, list);
    }
    return map;
  }, [clauses]);

  function renderBoundingOverlays(pageNum: number) {
    const pageClauses = highlightsByPage.get(pageNum) ?? [];
    return pageClauses.map((clause) => {
      const bb = clause.boundingBoxJson;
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

      const isSelected = selectedClauseId === clause.id;
      const isAbusive = clause.severity === "ABUSIVE";

      return (
        <button
          key={clause.id}
          id={`doc-highlight-${clause.id}`}
          type="button"
          onClick={() => onSelectClause(clause.id)}
          title={`${isAbusive ? "Red Flag" : "Caution"}: ${clause.sectionHeading ?? `Clause #${clause.clauseIndex + 1}`}`}
          style={{
            left: `${leftPct}%`,
            top: `${topPct}%`,
            width: `${widthPct}%`,
            height: `${heightPct}%`,
          }}
          className={`absolute z-10 cursor-pointer rounded-xs border transition-all ${
            isAbusive
              ? isSelected
                ? "border-red-600 bg-red-500/35 ring-2 ring-red-500 ring-offset-1"
                : "border-red-500/70 bg-red-500/20 hover:bg-red-500/30"
              : isSelected
                ? "border-amber-600 bg-amber-400/40 ring-2 ring-amber-500 ring-offset-1"
                : "border-amber-500/70 bg-amber-400/22 hover:bg-amber-400/35"
          }`}
        />
      );
    });
  }

  // Fallback structured document view for pasted text, DOCX, or missing PDF
  if (!isPdfFile && !isImageFile) {
    return (
      <div className="flex h-full flex-col overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-xs">
        <div className="flex items-center justify-between border-b border-slate-200 bg-slate-50 px-4 py-3">
          <div className="flex items-center gap-2 text-xs font-semibold text-slate-700">
            <FileText className="h-4 w-4 text-slate-500" />
            <span className="truncate">{filename}</span>
          </div>
          <span className="rounded-full bg-slate-200/70 px-2.5 py-0.5 text-[11px] font-medium text-slate-600">
            Highlighted Text View
          </span>
        </div>

        <div className="flex-1 space-y-3 overflow-y-auto p-6">
          {clauses.map((clause) => {
            const isSelected = selectedClauseId === clause.id;
            const highlightCls =
              clause.severity === "ABUSIVE"
                ? isSelected
                  ? "border-red-500 bg-red-100/80 ring-2 ring-red-300"
                  : "border-red-300 bg-red-50/80 hover:bg-red-100/60"
                : clause.severity === "CAUTION"
                  ? isSelected
                    ? "border-amber-500 bg-amber-100/80 ring-2 ring-amber-300"
                    : "border-amber-300 bg-amber-50/80 hover:bg-amber-100/60"
                  : isSelected
                    ? "border-slate-400 bg-slate-100"
                    : "border-transparent bg-transparent hover:bg-slate-50";

            return (
              <div
                key={clause.id}
                id={`doc-highlight-${clause.id}`}
                onClick={() => onSelectClause(clause.id)}
                className={`cursor-pointer rounded-xl border px-4 py-3 transition ${highlightCls}`}
              >
                {clause.sectionHeading && (
                  <p className="mb-1 text-xs font-bold uppercase tracking-wide text-slate-500">
                    {clause.sectionHeading}
                  </p>
                )}
                <p className="text-sm leading-relaxed text-slate-800">
                  {clause.originalText}
                </p>
              </div>
            );
          })}
        </div>
      </div>
    );
  }

  return (
    <div
      ref={containerRef}
      className="flex h-full flex-col overflow-hidden rounded-2xl border border-slate-200 bg-slate-100 shadow-xs"
    >
      {/* Toolbar */}
      <div className="flex items-center justify-between border-b border-slate-200 bg-white px-4 py-2.5">
        <div className="flex min-w-0 items-center gap-2 text-xs font-semibold text-slate-700">
          <FileText className="h-4 w-4 shrink-0 text-slate-500" />
          <span className="truncate">{filename}</span>
          {numPages > 0 && (
            <span className="shrink-0 rounded-md bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-500">
              {numPages} {numPages === 1 ? "page" : "pages"}
            </span>
          )}
        </div>

        <div className="flex items-center gap-1.5">
          <span className="hidden items-center gap-2 pr-2 text-[11px] text-slate-500 sm:flex">
            <span className="inline-flex items-center gap-1">
              <span className="h-2.5 w-2.5 rounded-xs bg-red-500/60" />
              Abusive
            </span>
            <span className="inline-flex items-center gap-1">
              <span className="h-2.5 w-2.5 rounded-xs bg-amber-400/70" />
              Caution
            </span>
          </span>

          <button
            type="button"
            onClick={() => setScale((s) => Math.max(0.7, Number((s - 0.15).toFixed(2))))}
            className="rounded-lg border border-slate-200 bg-white p-1.5 text-slate-600 hover:bg-slate-50"
            aria-label="Zoom out"
          >
            <ZoomOut className="h-3.5 w-3.5" />
          </button>
          <span className="w-11 text-center text-xs font-semibold text-slate-600">
            {Math.round(scale * 100)}%
          </span>
          <button
            type="button"
            onClick={() => setScale((s) => Math.min(1.6, Number((s + 0.15).toFixed(2))))}
            className="rounded-lg border border-slate-200 bg-white p-1.5 text-slate-600 hover:bg-slate-50"
            aria-label="Zoom in"
          >
            <ZoomIn className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      {/* Document Canvas */}
      <div className="flex-1 overflow-auto p-4">
        {isImageFile ? (
          <div className="mx-auto w-fit overflow-hidden rounded-xl border border-slate-300 bg-white shadow-sm">
            <div className="relative" style={{ width: Math.round(containerWidth * scale) }}>
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src={fileUrl}
                alt={filename}
                className="block h-auto w-full select-none"
              />
              {renderBoundingOverlays(1)}
            </div>
          </div>
        ) : (
          <div className="flex flex-col items-center gap-5">
            {pdfError ? (
              <div className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700">
                Could not render PDF preview ({pdfError}). You can still inspect
                every extracted clause in the audit panel on the right.
              </div>
            ) : (
              <Document
                file={fileUrl}
                onLoadSuccess={({ numPages: count }) => {
                  setNumPages(count);
                  setPdfError(null);
                }}
                onLoadError={(err) => setPdfError(err.message)}
                loading={
                  <div className="flex h-96 w-full max-w-xl animate-pulse items-center justify-center rounded-xl bg-white text-sm text-slate-400 shadow-xs">
                    Loading contract PDF...
                  </div>
                }
              >
                {Array.from({ length: numPages }, (_, index) => {
                  const pageNumber = index + 1;
                  return (
                    <div
                      key={pageNumber}
                      className="relative mb-5 overflow-hidden rounded-lg border border-slate-300 bg-white shadow-sm"
                    >
                      <Page
                        pageNumber={pageNumber}
                        width={Math.round(containerWidth * scale)}
                        renderTextLayer={false}
                        renderAnnotationLayer={false}
                      />
                      {renderBoundingOverlays(pageNumber)}
                      <span className="absolute right-2.5 bottom-2 rounded bg-slate-900/70 px-2 py-0.5 text-[10px] font-semibold text-white">
                        Page {pageNumber}
                      </span>
                    </div>
                  );
                })}
              </Document>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
