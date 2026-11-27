"use client";

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  CheckCircle2,
  ClipboardPaste,
  FileText,
  FileUp,
  Loader2,
  Lock,
  Sparkles,
  UploadCloud,
} from "lucide-react";

const CONTRACT_TYPE_PILLS = [
  { value: "RENTAL_LEASE", label: "Chirie / Lease" },
  { value: "GYM_SUBSCRIPTION", label: "Abonament Sală" },
  { value: "TELECOM", label: "Telecom / Internet" },
  { value: "TERMS_OF_SERVICE", label: "Termeni Online" },
  { value: "EMPLOYMENT", label: "Muncă / Job" },
  { value: "OTHER", label: "Altele / Other" },
] as const;

const PROGRESS_STEPS = [
  "Extracting Layout & Romanian OCR",
  "Masking PII & Screening Clauses",
  "Checking Romanian & EU Law (RAG)",
  "Generating Grounded Audit Report",
];

const SAMPLE_ROMANIAN_LEASE = {
  title: "Model Contract Închiriere Apartament (Demo)",
  contractType: "RENTAL_LEASE",
  rawText: `CAPITOLUL I - PĂRȚILE CONTRACTANTE

1.1. Locatorul Ion Ionescu, identificat cu C.I. seria RX nr. 123456, CNP 1900515400013, telefon +40 721 234 567, email locator@exemplu.ro, închiriază apartamentul situat în București.

1.2. Chiria lunară de 550 EUR se achită prin transfer bancar în contul IBAN RO49AAAA1B31007593840000 până la data de 5 a fiecărei luni.

Art. 2 - Durata și reînnoirea

2.1. Contractul se prelungește automat pe o nouă perioadă de un an dacă locatarul nu trimite notificare scrisă cu 60 de zile înainte de expirare.

Art. 3 - Chiria și majorări

3.1. Proprietarul poate majora unilateral chiria oricând pe durata contractului, fără acordul scris prealabil al chiriașului.

Art. 4 - Garanția

4.1. Proprietarul își rezervă dreptul de a reține integral garanția pentru orice urmă de uzură normală a pereților sau mobilierului.

Art. 5 - Rezilierea

5.1. Proprietarul poate rezilia contractul oricând fără preaviz și fără intervenția instanței judecătorești, evacuând locatarul imediat.

5.2. În cazul denunțării anticipate de către chiriaș, acesta datorează penalități egale cu întreaga chirie rămasă până la finalul perioadei contractuale.`,
};

interface ContractUploadZoneProps {
  isAuthenticated: boolean;
}

export function ContractUploadZone({
  isAuthenticated,
}: ContractUploadZoneProps) {
  const router = useRouter();
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const [mode, setMode] = useState<"file" | "paste">("file");
  const [contractType, setContractType] = useState<string>("RENTAL_LEASE");
  const [languageHint, setLanguageHint] = useState<"auto" | "ro" | "en">("auto");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [pasteTitle, setPasteTitle] = useState("");
  const [pasteText, setPasteText] = useState("");
  const [dragActive, setDragActive] = useState(false);

  const [submitting, setSubmitting] = useState(false);
  const [activeStep, setActiveStep] = useState(0);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!submitting) {
      setActiveStep(0);
      return;
    }
    const timers = [
      setTimeout(() => setActiveStep(1), 900),
      setTimeout(() => setActiveStep(2), 2300),
      setTimeout(() => setActiveStep(3), 4200),
    ];
    return () => timers.forEach(clearTimeout);
  }, [submitting]);

  function handleFilePicked(file: File | undefined) {
    setError(null);
    if (!file) return;
    if (file.size > 15 * 1024 * 1024) {
      setError("File exceeds the 15 MB limit.");
      return;
    }
    setSelectedFile(file);
  }

  async function handleAnalyze() {
    if (!isAuthenticated) {
      router.push("/auth/login?next=/");
      return;
    }
    setError(null);
    setSubmitting(true);

    try {
      let res: Response;
      if (mode === "file") {
        if (!selectedFile) {
          throw new Error("Please select or drop a contract file first.");
        }
        const formData = new FormData();
        formData.append("file", selectedFile);
        formData.append("contractType", contractType);
        formData.append("languageHint", languageHint);
        res = await fetch("/api/documents", {
          method: "POST",
          body: formData,
        });
      } else {
        if (pasteText.trim().length < 20) {
          throw new Error("Please paste at least 20 characters of contract text.");
        }
        res = await fetch("/api/documents", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            title: pasteTitle.trim() || "Pasted Contract Audit",
            rawText: pasteText,
            contractType,
            languageHint,
          }),
        });
      }

      const data = (await res.json()) as { id?: string; error?: string };
      if (!res.ok || !data.id) {
        throw new Error(data.error ?? "Contract analysis failed.");
      }

      router.push(`/scan/${data.id}`);
      router.refresh();
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Could not analyze contract.",
      );
      setSubmitting(false);
    }
  }

  return (
    <section className="rounded-3xl border border-slate-200 bg-white p-6 shadow-sm sm:p-8">
      {/* Live Privacy Badge + Mode Toggle */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="inline-flex items-center gap-2 rounded-full border border-emerald-200 bg-emerald-50 px-3.5 py-1 text-xs font-semibold text-emerald-800">
          <Lock className="h-3.5 w-3.5 text-emerald-600" />
          PII Redaction Active: CNP &amp; IBAN masked locally
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={submitting}
            onClick={() => {
              setMode("paste");
              setContractType(SAMPLE_ROMANIAN_LEASE.contractType);
              setLanguageHint("ro");
              setPasteTitle(SAMPLE_ROMANIAN_LEASE.title);
              setPasteText(SAMPLE_ROMANIAN_LEASE.rawText);
              setError(null);
            }}
            className="inline-flex items-center gap-1.5 rounded-xl border border-indigo-200 bg-indigo-50 px-3 py-1.5 text-xs font-semibold text-indigo-800 transition hover:bg-indigo-100 disabled:opacity-50"
          >
            <Sparkles className="h-3.5 w-3.5 text-indigo-600" />
            Try Sample Romanian Lease
          </button>

          <div className="flex rounded-xl border border-slate-200 bg-slate-50 p-1 text-xs font-semibold">
            <button
              type="button"
              onClick={() => setMode("file")}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 transition ${
                mode === "file"
                  ? "bg-white text-slate-900 shadow-2xs"
                  : "text-slate-500 hover:text-slate-800"
              }`}
            >
              <FileUp className="h-3.5 w-3.5" />
              Upload File
            </button>
            <button
              type="button"
              onClick={() => setMode("paste")}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 transition ${
                mode === "paste"
                  ? "bg-white text-slate-900 shadow-2xs"
                  : "text-slate-500 hover:text-slate-800"
              }`}
            >
              <ClipboardPaste className="h-3.5 w-3.5" />
              Paste Text
            </button>
          </div>
        </div>
      </div>

      {/* Contract Type Pills */}
      <div className="mt-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <label className="text-xs font-bold uppercase tracking-wide text-slate-500">
            1. Select Contract Type
          </label>
          <div className="flex items-center gap-1.5 text-xs">
            <span className="text-slate-400">Language:</span>
            {(["auto", "ro", "en"] as const).map((lang) => (
              <button
                key={lang}
                type="button"
                onClick={() => setLanguageHint(lang)}
                className={`rounded-md px-2 py-0.5 font-semibold uppercase transition ${
                  languageHint === lang
                    ? "bg-slate-900 text-white"
                    : "bg-slate-100 text-slate-600 hover:bg-slate-200"
                }`}
              >
                {lang}
              </button>
            ))}
          </div>
        </div>

        <div className="mt-2.5 flex flex-wrap gap-2">
          {CONTRACT_TYPE_PILLS.map((pill) => (
            <button
              key={pill.value}
              type="button"
              disabled={submitting}
              onClick={() => setContractType(pill.value)}
              className={`rounded-xl px-3.5 py-2 text-xs font-semibold transition ${
                contractType === pill.value
                  ? "bg-slate-900 text-white shadow-xs"
                  : "border border-slate-200 bg-slate-50 text-slate-700 hover:bg-slate-100"
              }`}
            >
              {pill.label}
            </button>
          ))}
        </div>
      </div>

      {/* Dropzone or Paste Input */}
      <div className="mt-5">
        {mode === "file" ? (
          <div
            onDragOver={(e) => {
              e.preventDefault();
              setDragActive(true);
            }}
            onDragLeave={() => setDragActive(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragActive(false);
              handleFilePicked(e.dataTransfer.files?.[0]);
            }}
            onClick={() => !submitting && fileInputRef.current?.click()}
            className={`cursor-pointer rounded-2xl border-2 border-dashed p-8 text-center transition ${
              dragActive
                ? "border-emerald-500 bg-emerald-50/50"
                : selectedFile
                  ? "border-emerald-300 bg-emerald-50/30"
                  : "border-slate-300 bg-slate-50/60 hover:border-slate-400 hover:bg-slate-50"
            }`}
          >
            <input
              ref={fileInputRef}
              type="file"
              accept=".pdf,.docx,.png,.jpg,.jpeg,.webp"
              className="hidden"
              onChange={(e) => handleFilePicked(e.target.files?.[0])}
            />

            {selectedFile ? (
              <div className="flex flex-col items-center gap-2">
                <span className="flex h-12 w-12 items-center justify-center rounded-2xl bg-emerald-100 text-emerald-700">
                  <FileText className="h-6 w-6" />
                </span>
                <p className="text-sm font-bold text-slate-900">
                  {selectedFile.name}
                </p>
                <p className="text-xs text-slate-500">
                  {(selectedFile.size / (1024 * 1024)).toFixed(2)} MB — Click to
                  choose a different file
                </p>
              </div>
            ) : (
              <div className="flex flex-col items-center gap-2">
                <span className="flex h-12 w-12 items-center justify-center rounded-2xl bg-slate-900 text-emerald-400 shadow-xs">
                  <UploadCloud className="h-6 w-6" />
                </span>
                <p className="text-sm font-bold text-slate-900">
                  Drag &amp; drop your contract here, or click to browse
                </p>
                <p className="text-xs text-slate-500">
                  Supports digital or scanned .PDF, .DOCX, .PNG, .JPG up to 15 MB
                </p>
              </div>
            )}
          </div>
        ) : (
          <div className="space-y-3">
            <input
              type="text"
              value={pasteTitle}
              onChange={(e) => setPasteTitle(e.target.value)}
              placeholder="Contract title (e.g., Contract Închiriere Apartament Drumul Taberei)"
              className="w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm text-slate-900 outline-none focus:border-slate-900"
            />
            <textarea
              rows={7}
              value={pasteText}
              onChange={(e) => setPasteText(e.target.value)}
              placeholder="Paste Romanian or English contract clauses here (e.g. Art. 6 - Garanția: Proprietarul își rezervă dreptul de a reține integral garanția pentru uzură normală...)"
              className="w-full rounded-xl border border-slate-300 px-3.5 py-2.5 text-sm leading-relaxed text-slate-900 outline-none focus:border-slate-900"
            />
          </div>
        )}
      </div>

      {/* Live Progress Stepper while running */}
      {submitting && (
        <div className="mt-5 rounded-2xl border border-slate-200 bg-slate-50 p-4">
          <div className="grid gap-2.5 sm:grid-cols-4">
            {PROGRESS_STEPS.map((label, idx) => {
              const done = idx < activeStep;
              const current = idx === activeStep;
              return (
                <div
                  key={label}
                  className={`flex items-center gap-2 rounded-xl border px-3 py-2 text-xs font-medium transition ${
                    done
                      ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                      : current
                        ? "border-slate-900 bg-white text-slate-900 shadow-2xs"
                        : "border-slate-200 bg-white/60 text-slate-400"
                  }`}
                >
                  {done ? (
                    <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-600" />
                  ) : current ? (
                    <Loader2 className="h-4 w-4 shrink-0 animate-spin text-slate-900" />
                  ) : (
                    <span className="flex h-4 w-4 shrink-0 items-center justify-center rounded-full bg-slate-200 text-[10px] font-bold text-slate-500">
                      {idx + 1}
                    </span>
                  )}
                  <span className="leading-tight">{label}</span>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {error && (
        <div className="mt-4 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700">
          {error}
        </div>
      )}

      {/* Submit CTA */}
      <div className="mt-5 flex flex-wrap items-center justify-between gap-3">
        {isAuthenticated ? (
          <button
            type="button"
            disabled={
              submitting ||
              (mode === "file" ? !selectedFile : pasteText.trim().length < 20)
            }
            onClick={() => void handleAnalyze()}
            className="inline-flex items-center gap-2 rounded-xl bg-slate-900 px-6 py-3 text-sm font-semibold text-white shadow-sm transition hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {submitting ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" />
                Auditing Contract...
              </>
            ) : (
              <>
                <Sparkles className="h-4 w-4 text-emerald-400" />
                Run Full Legal Audit
              </>
            )}
          </button>
        ) : (
          <div className="flex flex-wrap items-center gap-3">
            <Link
              href="/auth/signup"
              className="inline-flex items-center gap-2 rounded-xl bg-slate-900 px-5 py-2.5 text-sm font-semibold text-white shadow-sm transition hover:bg-slate-800"
            >
              Sign Up Free to Audit This Contract
            </Link>
            <Link
              href="/auth/login"
              className="text-sm font-semibold text-slate-600 underline underline-offset-4 hover:text-slate-900"
            >
              Already have an account? Sign In
            </Link>
          </div>
        )}

        <span className="text-xs text-slate-400">
          Grounded in Legea 193/2000 • Codul Civil • OUG 34/2014 • GDPR
        </span>
      </div>
    </section>
  );
}
