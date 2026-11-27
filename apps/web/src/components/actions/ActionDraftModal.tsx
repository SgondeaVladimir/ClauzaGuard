"use client";

import { useCallback, useEffect, useState } from "react";
import {
  Check,
  Copy,
  FileWarning,
  Loader2,
  Mail,
  RefreshCw,
  X,
} from "lucide-react";
import { LEGAL_DISCLAIMER } from "@clauzaguard/shared";

export type ActionDraftKind =
  | "NEGOTIATION_EMAIL"
  | "ANPC_COMPLAINT"
  | "WITHDRAWAL_NOTICE";

export interface SavedActionDraftItem {
  id: string;
  draftType: string;
  language: string;
  subjectLine: string;
  bodyText: string;
  createdAt: string;
}

interface ActionDraftModalProps {
  documentId: string;
  defaultLanguage: "ro" | "en";
  initialDraftType: ActionDraftKind | null;
  savedDrafts?: SavedActionDraftItem[];
  onDraftSaved?: (draft: SavedActionDraftItem) => void;
  onClose: () => void;
}

export function ActionDraftModal({
  documentId,
  defaultLanguage,
  initialDraftType,
  savedDrafts = [],
  onDraftSaved,
  onClose,
}: ActionDraftModalProps) {
  const [draftType, setDraftType] = useState<ActionDraftKind>(
    initialDraftType ?? "NEGOTIATION_EMAIL",
  );
  const [language, setLanguage] = useState<"ro" | "en">(defaultLanguage);
  const [tone, setTone] = useState<"polite" | "firm">("polite");
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [providerUsed, setProviderUsed] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const generateDraft = useCallback(
    async (
      nextType: ActionDraftKind,
      nextLang: "ro" | "en",
      nextTone: "polite" | "firm",
    ) => {
      setLoading(true);
      setError(null);
      try {
        const res = await fetch(`/api/documents/${documentId}/action`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            draftType: nextType,
            language: nextLang,
            tone: nextTone,
          }),
        });
        const data = (await res.json()) as {
          draft?: {
            id: string;
            draftType: string;
            language: string;
            subjectLine: string;
            bodyText: string;
            createdAt: string;
          };
          providerUsed?: string;
          error?: string;
        };
        if (!res.ok || !data.draft) {
          throw new Error(data.error ?? "Failed to generate draft.");
        }
        setSubject(data.draft.subjectLine);
        setBody(data.draft.bodyText);
        setProviderUsed(data.providerUsed ?? null);
        onDraftSaved?.(data.draft);
      } catch (err) {
        setError(
          err instanceof Error ? err.message : "Unable to generate draft.",
        );
      } finally {
        setLoading(false);
      }
    },
    [documentId, onDraftSaved],
  );

  useEffect(() => {
    if (!initialDraftType) return;
    setDraftType(initialDraftType);
    const existing = savedDrafts.find(
      (d) => d.draftType === initialDraftType && d.language === language,
    );
    if (existing) {
      setSubject(existing.subjectLine);
      setBody(existing.bodyText);
      setProviderUsed("saved draft");
      setError(null);
      return;
    }
    void generateDraft(initialDraftType, language, tone);
  }, [initialDraftType]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!initialDraftType) return null;

  async function handleCopyAll() {
    await navigator.clipboard.writeText(`Subject: ${subject}\n\n${body}`);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  }

  const mailtoHref = `mailto:?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4 backdrop-blur-xs"
      onClick={onClose}
      role="dialog"
      aria-modal="true"
    >
      <div
        className="flex max-h-[90vh] w-full max-w-2xl flex-col rounded-2xl border border-slate-200 bg-white shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between border-b border-slate-200 px-6 py-4">
          <div className="flex items-center gap-2.5">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-slate-900 text-emerald-400">
              {draftType === "NEGOTIATION_EMAIL" ? (
                <Mail className="h-4 w-4" />
              ) : (
                <FileWarning className="h-4 w-4" />
              )}
            </span>
            <div>
              <h3 className="text-base font-bold text-slate-900">
                Counter-Action Draft Generator
              </h3>
              <p className="text-xs text-slate-500">
                Grounded strictly in this contract&apos;s verified legal citations
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Controls */}
        <div className="flex flex-wrap items-center gap-3 border-b border-slate-100 bg-slate-50 px-6 py-3">
          <div className="flex rounded-lg border border-slate-200 bg-white p-0.5 text-xs font-medium">
            {(
              [
                ["NEGOTIATION_EMAIL", "Negotiation Email"],
                ["ANPC_COMPLAINT", "ANPC Complaint"],
                ["WITHDRAWAL_NOTICE", "14-Day Withdrawal"],
              ] as const
            ).map(([key, label]) => (
              <button
                key={key}
                type="button"
                onClick={() => {
                  setDraftType(key);
                  void generateDraft(key, language, tone);
                }}
                className={`rounded-md px-2.5 py-1 transition ${
                  draftType === key
                    ? "bg-slate-900 text-white"
                    : "text-slate-600 hover:bg-slate-100"
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          <div className="flex rounded-lg border border-slate-200 bg-white p-0.5 text-xs font-medium">
            {(["polite", "firm"] as const).map((t) => (
              <button
                key={t}
                type="button"
                onClick={() => {
                  setTone(t);
                  void generateDraft(draftType, language, t);
                }}
                className={`rounded-md px-2.5 py-1 capitalize transition ${
                  tone === t
                    ? "bg-emerald-600 text-white"
                    : "text-slate-600 hover:bg-slate-100"
                }`}
              >
                {t}
              </button>
            ))}
          </div>

          <div className="flex rounded-lg border border-slate-200 bg-white p-0.5 text-xs font-medium">
            {(["ro", "en"] as const).map((lang) => (
              <button
                key={lang}
                type="button"
                onClick={() => {
                  setLanguage(lang);
                  void generateDraft(draftType, lang, tone);
                }}
                className={`rounded-md px-2.5 py-1 uppercase transition ${
                  language === lang
                    ? "bg-slate-900 text-white"
                    : "text-slate-600 hover:bg-slate-100"
                }`}
              >
                {lang}
              </button>
            ))}
          </div>
        </div>

        {/* Body */}
        <div className="flex-1 space-y-4 overflow-y-auto px-6 py-4">
          {error && (
            <div className="rounded-xl border border-red-200 bg-red-50 p-3 text-sm text-red-700">
              {error}
            </div>
          )}

          {loading ? (
            <div className="flex h-64 flex-col items-center justify-center gap-3 text-slate-500">
              <Loader2 className="h-7 w-7 animate-spin text-slate-800" />
              <p className="text-sm font-medium">
                Drafting grounded response citing verified statutes...
              </p>
            </div>
          ) : (
            <>
              <div>
                <label className="block text-xs font-semibold uppercase tracking-wide text-slate-500">
                  Subject Line
                </label>
                <input
                  type="text"
                  value={subject}
                  onChange={(e) => setSubject(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-slate-300 px-3.5 py-2 text-sm font-medium text-slate-900 outline-none focus:border-slate-900"
                />
              </div>

              <div>
                <div className="flex items-center justify-between">
                  <label className="block text-xs font-semibold uppercase tracking-wide text-slate-500">
                    Message Body
                  </label>
                  {providerUsed && (
                    <span className="text-[11px] font-medium text-slate-400">
                      Generated via {providerUsed}
                    </span>
                  )}
                </div>
                <textarea
                  rows={12}
                  value={body}
                  onChange={(e) => setBody(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm leading-relaxed text-slate-800 outline-none focus:border-slate-900"
                />
              </div>
            </>
          )}

          <p className="text-[11px] text-slate-400">
            {language === "ro" ? LEGAL_DISCLAIMER.ro : LEGAL_DISCLAIMER.en}
          </p>
        </div>

        {/* Footer Actions */}
        <div className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-200 bg-slate-50 px-6 py-3.5 rounded-b-2xl">
          <button
            type="button"
            disabled={loading}
            onClick={() => void generateDraft(draftType, language, tone)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-100 disabled:opacity-50"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            Regenerate
          </button>

          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={loading || !body}
              onClick={() => void handleCopyAll()}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-4 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-100 disabled:opacity-50"
            >
              {copied ? (
                <>
                  <Check className="h-3.5 w-3.5 text-emerald-600" />
                  Copied!
                </>
              ) : (
                <>
                  <Copy className="h-3.5 w-3.5" />
                  Copy Draft
                </>
              )}
            </button>

            <a
              href={mailtoHref}
              className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-4 py-2 text-xs font-semibold text-white shadow-xs transition hover:bg-slate-800"
            >
              <Mail className="h-3.5 w-3.5" />
              Open in Email App
            </a>
          </div>
        </div>
      </div>
    </div>
  );
}
