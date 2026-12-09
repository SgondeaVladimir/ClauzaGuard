import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  BookOpen,
  Building2,
  CalendarClock,
  Check,
  Copy,
  Download,
  Eraser,
  ExternalLink,
  Loader2,
  Lock,
  LogIn,
  ScanSearch,
  Settings,
  ShieldAlert,
  ShieldCheck,
  User,
} from "lucide-react";
import {
  BUSINESS_AUDIT_DISCLAIMER,
  formatIsoDateUtc,
  generateIcsCalendar,
  getRiskBand,
  LEGAL_DISCLAIMER,
  resolveDeadlineDates,
  type ComplianceFramework,
} from "@clauzaguard/shared";
import type {
  ExtensionAnalyzeResponse,
  ExtensionBusinessAnalyzeResponse,
  ExtensionFinding,
  ExtensionMessage,
  ExtensionMode,
  ExtractedPagePayload,
  HighlightRequestItem,
} from "../types";
import { BusinessModePanel } from "./BusinessModePanel";

const DEFAULT_API_BASE = "http://localhost:3000";

interface SessionState {
  loading: boolean;
  authenticated: boolean;
  user: { id: string; email: string; name: string | null } | null;
}

export function App() {
  const [apiBaseUrl, setApiBaseUrl] = useState(DEFAULT_API_BASE);
  const [showSettings, setShowSettings] = useState(false);
  const [mode, setMode] = useState<ExtensionMode>("consumer");
  const [hasStoredMode, setHasStoredMode] = useState(false);
  const [session, setSession] = useState<SessionState>({
    loading: true,
    authenticated: false,
    user: null,
  });

  // Personal (Consumer) Mode state
  const [contractType, setContractType] = useState<string>("TERMS_OF_SERVICE");
  const [scanning, setScanning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<ExtensionAnalyzeResponse | null>(null);
  const [highlightedCount, setHighlightedCount] = useState<number>(0);

  // Business Mode state (Notion / Confluence / SharePoint wiki auditing)
  const [policyCategory, setPolicyCategory] = useState<string>("AUTO");
  const [selectedFrameworks, setSelectedFrameworks] = useState<
    ComplianceFramework[]
  >(["SOP_QUALITY"]);
  const [businessScanning, setBusinessScanning] = useState(false);
  const [businessError, setBusinessError] = useState<string | null>(null);
  const [businessResult, setBusinessResult] =
    useState<ExtensionBusinessAnalyzeResponse | null>(null);
  const [businessHighlightedCount, setBusinessHighlightedCount] =
    useState<number>(0);

  const [copiedIdx, setCopiedIdx] = useState<number | null>(null);
  const [copiedOmissionCode, setCopiedOmissionCode] = useState<string | null>(
    null,
  );
  const [filter, setFilter] = useState<
    "FLAGGED" | "MISSING" | "DEADLINES" | "ALL"
  >("FLAGGED");
  const todayIso = useMemo(() => formatIsoDateUtc(new Date()), []);
  const [deadlineStartDate, setDeadlineStartDate] = useState<string>(todayIso);
  const [icsDownloaded, setIcsDownloaded] = useState(false);

  // Load saved API base URL & mode preference from chrome.storage.local
  useEffect(() => {
    chrome.storage?.local.get(["apiBaseUrl", "extensionMode"], (stored) => {
      if (typeof stored.apiBaseUrl === "string" && stored.apiBaseUrl.trim()) {
        setApiBaseUrl(stored.apiBaseUrl.trim().replace(/\/$/, ""));
      }
      if (
        stored.extensionMode === "consumer" ||
        stored.extensionMode === "business"
      ) {
        setMode(stored.extensionMode);
        setHasStoredMode(true);
      }
    });
  }, []);

  function handleModeSwitch(next: ExtensionMode) {
    setMode(next);
    setHasStoredMode(true);
    chrome.storage?.local.set({ extensionMode: next });
  }

  function handleToggleFramework(fw: ComplianceFramework) {
    setSelectedFrameworks((prev) => {
      if (prev.includes(fw)) {
        return prev.length > 1 ? prev.filter((item) => item !== fw) : prev;
      }
      return [...prev, fw];
    });
  }

  const checkSession = useCallback(
    async (baseUrl: string) => {
      setSession((prev) => ({ ...prev, loading: true }));
      try {
        const res = await fetch(`${baseUrl}/api/extension/session`, {
          method: "GET",
          credentials: "include",
        });
        if (!res.ok) {
          setSession({ loading: false, authenticated: false, user: null });
          return;
        }
        const data = (await res.json()) as {
          authenticated: boolean;
          user: { id: string; email: string; name: string | null } | null;
          mode?: ExtensionMode;
        };
        setSession({
          loading: false,
          authenticated: Boolean(data.authenticated),
          user: data.user ?? null,
        });
        if (
          !hasStoredMode &&
          (data.mode === "consumer" || data.mode === "business")
        ) {
          setMode(data.mode);
        }
      } catch {
        setSession({ loading: false, authenticated: false, user: null });
      }
    },
    [hasStoredMode],
  );

  useEffect(() => {
    void checkSession(apiBaseUrl);
  }, [apiBaseUrl, checkSession]);

  async function getActiveTab(): Promise<chrome.tabs.Tab | null> {
    const [tab] = await chrome.tabs.query({
      active: true,
      currentWindow: true,
    });
    return tab ?? null;
  }

  async function handleScanCurrentPage() {
    setError(null);
    setScanning(true);

    try {
      const tab = await getActiveTab();
      if (!tab?.id) {
        throw new Error(
          "No active browser tab found. Click on the webpage you want to scan and try again.",
        );
      }
      if (tab.url && !/^https?:\/\//i.test(tab.url)) {
        throw new Error(
          "Open any http:// or https:// webpage (e.g., Terms of Service) to scan.",
        );
      }

      let extracted: ExtractedPagePayload | undefined;
      try {
        extracted = (await chrome.tabs.sendMessage(tab.id, {
          type: "EXTRACT_PAGE_TEXT",
        } satisfies ExtensionMessage)) as ExtractedPagePayload | undefined;
      } catch {
        throw new Error(
          "Please refresh this webpage tab (F5) once after loading/reloading the extension, then click Scan This Page again.",
        );
      }

      if (!extracted || extracted.rawText.trim().length < 30) {
        throw new Error(
          "Could not extract enough legal text from this page. Try reloading the tab and scanning again.",
        );
      }

      const selectedType =
        contractType === "AUTO" ? extracted.detectedContractType : contractType;

      const response = await fetch(`${apiBaseUrl}/api/extension/analyze`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          url: extracted.url,
          title: extracted.title,
          rawText: extracted.rawText,
          contractType: selectedType,
          languageHint: "auto",
        }),
      });

      const payload = (await response.json()) as
        | ExtensionAnalyzeResponse
        | { error?: string };

      if (!response.ok || !("findings" in payload)) {
        if (response.status === 401) {
          setSession({ loading: false, authenticated: false, user: null });
        }
        throw new Error(
          ("error" in payload && payload.error) ||
            `Scan failed with HTTP ${response.status}`,
        );
      }

      setResult(payload);
      setDeadlineStartDate(
        payload.deadline_radar?.detected_start_date ?? todayIso,
      );

      // Inject red/amber <mark> highlights directly onto the active webpage DOM
      const highlightItems: HighlightRequestItem[] = payload.findings
        .filter((f) => f.severity === "ABUSIVE" || f.severity === "CAUTION")
        .map((f) => ({
          clauseIndex: f.clause_index,
          severity: f.severity as "ABUSIVE" | "CAUTION",
          originalText: f.original_text,
          plainExplanation: f.plain_explanation,
        }));

      if (highlightItems.length > 0) {
        const hlResp = (await chrome.tabs.sendMessage(tab.id, {
          type: "APPLY_HIGHLIGHTS",
          items: highlightItems,
        } satisfies ExtensionMessage)) as { highlightedCount?: number };
        setHighlightedCount(hlResp?.highlightedCount ?? 0);
      } else {
        setHighlightedCount(0);
      }
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Unable to scan this webpage. Ensure the ClauzaGuard app is running.",
      );
    } finally {
      setScanning(false);
    }
  }

  async function handleBusinessScanCurrentPage() {
    setBusinessError(null);
    setBusinessScanning(true);

    try {
      const tab = await getActiveTab();
      if (!tab?.id) {
        throw new Error(
          "No active browser tab found. Click on the wiki or policy tab you want to audit.",
        );
      }
      if (tab.url && !/^https?:\/\//i.test(tab.url)) {
        throw new Error(
          "Open any http:// or https:// wiki page (Notion, Confluence, SharePoint, or internal portal) to audit.",
        );
      }

      let extracted: ExtractedPagePayload | undefined;
      try {
        extracted = (await chrome.tabs.sendMessage(tab.id, {
          type: "EXTRACT_PAGE_TEXT",
        } satisfies ExtensionMessage)) as ExtractedPagePayload | undefined;
      } catch {
        throw new Error(
          "Please refresh this webpage tab (F5) once after loading/reloading the extension, then click Audit This Wiki Page again.",
        );
      }

      if (!extracted || extracted.rawText.trim().length < 30) {
        throw new Error(
          "Could not extract enough policy or SOP text from this page. Try scrolling or reloading the tab.",
        );
      }

      const resolvedCategory =
        policyCategory === "AUTO"
          ? extracted.detectedPolicyCategory
          : policyCategory;

      const response = await fetch(
        `${apiBaseUrl}/api/extension/business/analyze`,
        {
          method: "POST",
          credentials: "include",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            url: extracted.url,
            title: extracted.title,
            rawText: extracted.rawText,
            category: resolvedCategory,
            targetFrameworks: selectedFrameworks,
            languageHint: "auto",
            checkCrossDocContradictions: true,
          }),
        },
      );

      const payload = (await response.json()) as
        | ExtensionBusinessAnalyzeResponse
        | { error?: string };

      if (!response.ok || !("policyId" in payload)) {
        if (response.status === 401) {
          setSession({ loading: false, authenticated: false, user: null });
        }
        throw new Error(
          ("error" in payload && payload.error) ||
            `Business wiki audit failed with HTTP ${response.status}`,
        );
      }

      setBusinessResult(payload);

      // Inject severity-colored DOM highlights for findings linked to extracted statements
      const highlightItems: HighlightRequestItem[] = payload.findings
        .filter(
          (f) =>
            typeof f.statement_index === "number" &&
            typeof f.original_text === "string" &&
            f.original_text.trim().length >= 15,
        )
        .map((f) => ({
          clauseIndex: f.statement_index as number,
          severity: f.severity,
          originalText: f.original_text as string,
          plainExplanation: `${f.issue_title}: ${f.explanation}`,
        }));

      if (highlightItems.length > 0) {
        const hlResp = (await chrome.tabs.sendMessage(tab.id, {
          type: "APPLY_HIGHLIGHTS",
          items: highlightItems,
        } satisfies ExtensionMessage)) as { highlightedCount?: number };
        setBusinessHighlightedCount(hlResp?.highlightedCount ?? 0);
      } else {
        setBusinessHighlightedCount(0);
      }
    } catch (err) {
      setBusinessError(
        err instanceof Error
          ? err.message
          : "Unable to audit this wiki page. Ensure the ClauzaGuard app is running.",
      );
    } finally {
      setBusinessScanning(false);
    }
  }

  async function handleClearHighlights() {
    const tab = await getActiveTab();
    if (!tab?.id) return;
    try {
      await chrome.tabs.sendMessage(tab.id, {
        type: "CLEAR_HIGHLIGHTS",
      } satisfies ExtensionMessage);
      setHighlightedCount(0);
      setBusinessHighlightedCount(0);
    } catch {
      // Ignore if tab has no content script
    }
  }

  async function handleScrollToClause(clauseIndex: number) {
    const tab = await getActiveTab();
    if (!tab?.id) return;
    try {
      await chrome.tabs.sendMessage(tab.id, {
        type: "SCROLL_TO_CLAUSE",
        clauseIndex,
      } satisfies ExtensionMessage);
    } catch {
      // Ignore if tab reloaded
    }
  }

  async function handleCopyRewrite(finding: ExtensionFinding) {
    if (!finding.suggested_rewrite) return;
    await navigator.clipboard.writeText(finding.suggested_rewrite);
    setCopiedIdx(finding.clause_index);
    setTimeout(() => setCopiedIdx(null), 1600);
  }

  function handleSaveSettings(nextUrl: string) {
    const cleaned = nextUrl.trim().replace(/\/$/, "") || DEFAULT_API_BASE;
    setApiBaseUrl(cleaned);
    chrome.storage?.local.set({ apiBaseUrl: cleaned });
    setShowSettings(false);
    void checkSession(cleaned);
  }

  const visibleFindings = result
    ? result.findings
        .filter((f) => (filter === "FLAGGED" ? f.severity !== "SAFE" : true))
        .sort((a, b) => {
          const rank = { ABUSIVE: 0, CAUTION: 1, SAFE: 2 };
          return rank[a.severity] - rank[b.severity];
        })
    : [];

  const resolvedDeadlines = useMemo(() => {
    if (!result?.deadline_radar) return null;
    return resolveDeadlineDates(
      result.deadline_radar,
      deadlineStartDate,
      todayIso,
    );
  }, [result, deadlineStartDate, todayIso]);

  function handleDownloadExtensionIcs() {
    if (!result || !resolvedDeadlines) return;
    const exportable = resolvedDeadlines.events.filter((ev) =>
      Boolean(ev.computed_date),
    );
    if (exportable.length === 0) return;
    const ics = generateIcsCalendar({
      documentTitle: result.title,
      events: exportable,
      language: result.detected_language,
    });
    const blob = new Blob([ics], { type: "text/calendar;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `clauzaguard-${result.title.toLowerCase().replace(/[^a-z0-9]+/g, "-").slice(0, 36) || "page"}-reminders.ics`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
    setIcsDownloaded(true);
    setTimeout(() => setIcsDownloaded(false), 2500);
  }

  const riskBand = result ? getRiskBand(result.risk_score) : null;

  return (
    <div className="flex min-h-screen flex-col bg-slate-50 text-slate-900">
      {/* Header + Personal | Business Mode Toggle */}
      <header className="sticky top-0 z-20 border-b border-slate-200 bg-white px-4 py-3 space-y-2.5">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <span
              className={`flex h-8 w-8 items-center justify-center rounded-lg ${
                mode === "business"
                  ? "bg-slate-900 text-sky-400"
                  : "bg-slate-900 text-emerald-400"
              }`}
            >
              {mode === "business" ? (
                <Building2 className="h-4 w-4" />
              ) : (
                <ShieldCheck className="h-4 w-4" />
              )}
            </span>
            <div>
              <h1 className="text-sm font-bold leading-tight text-slate-900">
                ClauzaGuard{" "}
                {mode === "business" && (
                  <span className="rounded bg-sky-100 px-1.5 py-0.5 text-[10px] font-extrabold text-sky-800">
                    BUSINESS
                  </span>
                )}
              </h1>
              <p className="text-[10px] font-medium text-slate-500">
                {mode === "business"
                  ? "Internal Wiki & SOP Policy Auditor"
                  : "Live Webpage Fine-Print Scanner"}
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={() => setShowSettings((prev) => !prev)}
            className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 hover:text-slate-900"
            title="Extension Settings"
          >
            <Settings className="h-4 w-4" />
          </button>
        </div>

        {/* Segmented Personal | Business Workspace Toggle */}
        <div
          role="tablist"
          aria-label="ClauzaGuard Mode"
          className="grid grid-cols-2 rounded-xl border border-slate-200 bg-slate-100 p-0.5 text-xs font-bold"
        >
          <button
            type="button"
            role="tab"
            aria-selected={mode === "consumer"}
            onClick={() => handleModeSwitch("consumer")}
            className={`inline-flex items-center justify-center gap-1.5 rounded-lg py-1.5 transition ${
              mode === "consumer"
                ? "bg-white text-slate-900 shadow-2xs"
                : "text-slate-500 hover:text-slate-800"
            }`}
          >
            <User className="h-3.5 w-3.5 text-emerald-600" />
            Personal
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mode === "business"}
            onClick={() => handleModeSwitch("business")}
            className={`inline-flex items-center justify-center gap-1.5 rounded-lg py-1.5 transition ${
              mode === "business"
                ? "bg-slate-900 text-sky-300 shadow-2xs"
                : "text-slate-500 hover:text-slate-800"
            }`}
          >
            <Building2 className="h-3.5 w-3.5 text-sky-500" />
            Business
          </button>
        </div>
      </header>

      {/* Optional Server URL Settings */}
      {showSettings && (
        <div className="border-b border-slate-200 bg-slate-100 px-4 py-3 text-xs">
          <label className="block font-semibold text-slate-700">
            ClauzaGuard Web App URL
          </label>
          <div className="mt-1.5 flex gap-1.5">
            <input
              type="url"
              defaultValue={apiBaseUrl}
              id="api-base-input"
              className="flex-1 rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs text-slate-900"
            />
            <button
              type="button"
              onClick={() => {
                const input = document.getElementById(
                  "api-base-input",
                ) as HTMLInputElement | null;
                handleSaveSettings(input?.value ?? DEFAULT_API_BASE);
              }}
              className="rounded-lg bg-slate-900 px-3 py-1.5 font-semibold text-white"
            >
              Save
            </button>
          </div>
        </div>
      )}

      {/* Main Content */}
      <main className="flex-1 space-y-4 p-4">
        {/* Auth Status Banner */}
        {session.loading ? (
          <div className="flex items-center gap-2 rounded-xl border border-slate-200 bg-white p-3 text-xs text-slate-500">
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
            Checking ClauzaGuard session...
          </div>
        ) : !session.authenticated ? (
          <div className="rounded-2xl border border-amber-200 bg-amber-50 p-4 space-y-2.5">
            <p className="text-xs font-bold text-amber-900">
              Sign in required to scan pages
            </p>
            <p className="text-[11px] leading-relaxed text-amber-800">
              Sign in to your local ClauzaGuard account so scans are authenticated
              and saved to your Dashboard history.
            </p>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() =>
                  chrome.tabs.create({ url: `${apiBaseUrl}/auth/login` })
                }
                className="inline-flex items-center gap-1.5 rounded-lg bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white"
              >
                <LogIn className="h-3.5 w-3.5" />
                Open Sign In
              </button>
              <button
                type="button"
                onClick={() => void checkSession(apiBaseUrl)}
                className="rounded-lg border border-amber-300 bg-white px-3 py-1.5 text-xs font-semibold text-amber-900"
              >
                Refresh Status
              </button>
            </div>
          </div>
        ) : (
          <div className="flex items-center justify-between rounded-xl border border-emerald-200 bg-emerald-50/70 px-3 py-2 text-[11px] text-emerald-800">
            <span className="inline-flex items-center gap-1.5 font-semibold">
              <Lock className="h-3.5 w-3.5 text-emerald-600" />
              Signed in as {session.user?.email}
            </span>
          </div>
        )}

        {/* Mode-Specific Audit Workspace */}
        {mode === "business" ? (
          <BusinessModePanel
            apiBaseUrl={apiBaseUrl}
            authenticated={session.authenticated}
            scanning={businessScanning}
            error={businessError}
            result={businessResult}
            highlightedCount={businessHighlightedCount}
            category={policyCategory}
            onCategoryChange={setPolicyCategory}
            selectedFrameworks={selectedFrameworks}
            onToggleFramework={handleToggleFramework}
            onScan={() => void handleBusinessScanCurrentPage()}
            onClearHighlights={() => void handleClearHighlights()}
            onScrollToClause={(idx) => void handleScrollToClause(idx)}
          />
        ) : (
          <>
        {/* Scan Controls */}
        <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-2xs space-y-3">
          <div>
            <label className="block text-[11px] font-bold uppercase tracking-wide text-slate-500">
              Page Contract Type
            </label>
            <select
              value={contractType}
              onChange={(e) => setContractType(e.target.value)}
              className="mt-1 w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-800"
            >
              <option value="TERMS_OF_SERVICE">Terms of Service / Online Shop</option>
              <option value="TELECOM">Telecom / Internet Portal</option>
              <option value="GYM_SUBSCRIPTION">Gym / Subscription Signup</option>
              <option value="RENTAL_LEASE">Rental / Lease Agreement</option>
              <option value="AUTO">Auto-Detect from Page</option>
            </select>
          </div>

          <div className="flex gap-2">
            <button
              type="button"
              disabled={scanning || !session.authenticated}
              onClick={() => void handleScanCurrentPage()}
              className="inline-flex flex-1 items-center justify-center gap-2 rounded-xl bg-slate-900 px-4 py-2.5 text-xs font-semibold text-white shadow-xs transition hover:bg-slate-800 disabled:opacity-50"
            >
              {scanning ? (
                <>
                  <Loader2 className="h-4 w-4 animate-spin" />
                  Scanning Page...
                </>
              ) : (
                <>
                  <ScanSearch className="h-4 w-4 text-emerald-400" />
                  Scan This Page
                </>
              )}
            </button>

            {highlightedCount > 0 && (
              <button
                type="button"
                onClick={() => void handleClearHighlights()}
                className="inline-flex items-center gap-1 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2.5 text-xs font-semibold text-slate-700 hover:bg-slate-100"
                title="Remove DOM highlights"
              >
                <Eraser className="h-3.5 w-3.5" />
                Clear
              </button>
            )}
          </div>
        </section>

        {error && (
          <div className="rounded-xl border border-red-200 bg-red-50 p-3 text-xs text-red-700">
            {error}
          </div>
        )}

        {/* Results */}
        {result && (
          <div className="space-y-3">
            {/* Compact Risk Gauge Card */}
            <section className="rounded-2xl border border-slate-200 bg-white p-4 shadow-2xs space-y-3">
              <div className="flex items-center justify-between gap-3">
                <div>
                  <p className="text-[11px] font-bold uppercase tracking-wide text-slate-400">
                    Page Risk Score
                  </p>
                  <div className="mt-0.5 flex items-baseline gap-1.5">
                    <span className="text-3xl font-extrabold text-slate-900">
                      {result.risk_score}
                    </span>
                    <span className="text-xs font-medium text-slate-400">
                      / 100
                    </span>
                  </div>
                </div>

                <span
                  className={`rounded-full px-3 py-1 text-xs font-bold ring-1 ${
                    riskBand === "HIGH"
                      ? "bg-red-50 text-red-700 ring-red-200"
                      : riskBand === "MODERATE"
                        ? "bg-amber-50 text-amber-800 ring-amber-200"
                        : "bg-emerald-50 text-emerald-700 ring-emerald-200"
                  }`}
                >
                  {riskBand === "HIGH"
                    ? "High Risk"
                    : riskBand === "MODERATE"
                      ? "Moderate Risk"
                      : "Low Risk"}
                </span>
              </div>

              <p className="text-xs leading-relaxed text-slate-700">
                {result.executive_summary}
              </p>

              <div className="flex flex-wrap items-center gap-2 text-[11px]">
                <span className="rounded-md bg-red-100 px-2 py-0.5 font-bold text-red-700">
                  {result.metrics.abusive_count} Red Flags
                </span>
                <span className="rounded-md bg-amber-100 px-2 py-0.5 font-bold text-amber-800">
                  {result.metrics.caution_count} Cautions
                </span>
                {result.omission_audit && (
                  <span className="rounded-md bg-indigo-100 px-2 py-0.5 font-bold text-indigo-800">
                    {result.omission_audit.missing_count} Missing
                  </span>
                )}
                {result.deadline_radar &&
                  result.deadline_radar.deadlines.length > 0 && (
                    <span className="rounded-md bg-sky-100 px-2 py-0.5 font-bold text-sky-800">
                      {result.deadline_radar.deadlines.length} Deadlines
                    </span>
                  )}
                <span className="rounded-md bg-slate-100 px-2 py-0.5 font-medium text-slate-600">
                  {highlightedCount} highlighted
                </span>
              </div>

              <button
                type="button"
                onClick={() =>
                  chrome.tabs.create({
                    url: `${apiBaseUrl}/scan/${result.documentId}`,
                  })
                }
                className="inline-flex w-full items-center justify-center gap-1.5 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-100"
              >
                Open Full Report &amp; Negotiation Drafts
                <ExternalLink className="h-3.5 w-3.5" />
              </button>
            </section>

            {/* Filter Switch */}
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-xs font-bold text-slate-700">
                {filter === "MISSING"
                  ? "Missing Protections"
                  : filter === "DEADLINES"
                    ? "Deadline & Auto-Renewal Radar"
                    : "Clauses (click to jump)"}
              </p>
              <div className="flex flex-wrap rounded-lg border border-slate-200 bg-white p-0.5 text-[11px] font-semibold">
                <button
                  type="button"
                  onClick={() => setFilter("FLAGGED")}
                  className={`rounded-md px-2 py-0.5 ${
                    filter === "FLAGGED"
                      ? "bg-slate-900 text-white"
                      : "text-slate-600"
                  }`}
                >
                  Flagged
                </button>
                {result.omission_audit && (
                  <button
                    type="button"
                    onClick={() => setFilter("MISSING")}
                    className={`rounded-md px-2 py-0.5 ${
                      filter === "MISSING"
                        ? "bg-indigo-700 text-white"
                        : "text-indigo-700"
                    }`}
                  >
                    Missing ({result.omission_audit.missing_count})
                  </button>
                )}
                {result.deadline_radar && (
                  <button
                    type="button"
                    onClick={() => setFilter("DEADLINES")}
                    className={`rounded-md px-2 py-0.5 ${
                      filter === "DEADLINES"
                        ? "bg-sky-700 text-white"
                        : "text-sky-700"
                    }`}
                  >
                    Dates ({result.deadline_radar.deadlines.length})
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => setFilter("ALL")}
                  className={`rounded-md px-2 py-0.5 ${
                    filter === "ALL"
                      ? "bg-slate-900 text-white"
                      : "text-slate-600"
                  }`}
                >
                  All ({result.metrics.total_clauses})
                </button>
              </div>
            </div>

            {/* Clause Cards, Missing Protections, or Deadline Radar */}
            <div className="space-y-2.5">
              {filter === "DEADLINES" &&
              result.deadline_radar &&
              resolvedDeadlines ? (
                <div className="space-y-2.5">
                  {resolvedDeadlines.events.length === 0 ? (
                    <div className="rounded-xl border border-slate-200 bg-white p-4 text-center text-xs text-slate-500">
                      No critical deadlines or auto-renewal windows detected on
                      this page.
                    </div>
                  ) : (
                    <>
                      <div className="rounded-xl border border-sky-200 bg-white p-3 space-y-2">
                        {result.deadline_radar.needs_start_date_input && (
                          <p className="rounded-lg bg-amber-50 px-2.5 py-1.5 text-[11px] text-amber-900">
                            No signing date found — pick your Start Date below:
                          </p>
                        )}
                        <div className="flex items-center justify-between gap-2">
                          <label className="text-[11px] font-bold text-slate-700">
                            Start Date
                          </label>
                          <input
                            type="date"
                            value={deadlineStartDate}
                            onChange={(e) => {
                              if (e.target.value)
                                setDeadlineStartDate(e.target.value);
                            }}
                            className="rounded-lg border border-slate-300 bg-white px-2 py-1 text-[11px] font-semibold text-slate-800"
                          />
                        </div>
                        <button
                          type="button"
                          onClick={handleDownloadExtensionIcs}
                          className="inline-flex w-full items-center justify-center gap-1.5 rounded-lg bg-slate-900 px-3 py-2 text-xs font-bold text-emerald-400 hover:bg-slate-800"
                        >
                          {icsDownloaded ? (
                            <>
                              <Check className="h-3.5 w-3.5" />
                              Downloaded .ics!
                            </>
                          ) : (
                            <>
                              <Download className="h-3.5 w-3.5" />
                              Download Calendar Reminders (.ics)
                            </>
                          )}
                        </button>
                      </div>

                      {resolvedDeadlines.events.map((ev) => (
                        <article
                          key={ev.id}
                          className={`rounded-xl border bg-white p-3 space-y-1.5 ${
                            ev.urgency === "CRITICAL"
                              ? "border-red-200"
                              : "border-sky-200"
                          }`}
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span
                              className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-bold ${
                                ev.urgency === "CRITICAL"
                                  ? "bg-red-100 text-red-700"
                                  : "bg-sky-100 text-sky-800"
                              }`}
                            >
                              <CalendarClock className="h-2.5 w-2.5" />
                              {ev.urgency}
                            </span>
                            <span className="text-xs font-extrabold text-slate-900">
                              {ev.computed_date ?? "Pick date"}
                            </span>
                          </div>
                          <h4 className="text-xs font-bold text-slate-900">
                            {ev.title}
                          </h4>
                          <p className="text-[11px] leading-relaxed text-slate-600">
                            {ev.description}
                          </p>
                          <p className="text-[10px] font-medium text-slate-400">
                            {ev.relative_label}
                          </p>
                        </article>
                      ))}
                    </>
                  )}
                </div>
              ) : filter === "MISSING" && result.omission_audit ? (
                <>
                  {result.omission_audit.is_short_excerpt &&
                    result.omission_audit.short_excerpt_note && (
                      <div className="rounded-xl border border-slate-200 bg-slate-100 p-2.5 text-[11px] text-slate-600">
                        {result.omission_audit.short_excerpt_note}
                      </div>
                    )}
                  {result.omission_audit.missing_protections.length === 0 ? (
                    <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-center text-xs text-emerald-800">
                      All key protections checked for this contract type were
                      found on this page.
                    </div>
                  ) : (
                    result.omission_audit.missing_protections.map((item) => (
                      <article
                        key={item.code}
                        className="rounded-xl border border-indigo-200 bg-white p-3.5 space-y-2"
                      >
                        <span className="inline-block rounded-full bg-indigo-50 px-2 py-0.5 text-[10px] font-bold text-indigo-800">
                          {item.framing_note}
                        </span>
                        <h4 className="text-xs font-bold text-slate-900">
                          {item.title}
                        </h4>
                        <p className="text-[11px] leading-relaxed text-slate-600">
                          {item.why_it_matters}
                        </p>
                        <div className="rounded-lg bg-emerald-50/70 p-2">
                          <div className="flex items-center justify-between">
                            <span className="text-[10px] font-bold text-emerald-800">
                              Suggested Clause
                            </span>
                            <button
                              type="button"
                              onClick={() => {
                                void navigator.clipboard.writeText(
                                  item.suggested_clause,
                                );
                                setCopiedOmissionCode(item.code);
                                setTimeout(
                                  () => setCopiedOmissionCode(null),
                                  1600,
                                );
                              }}
                              className="inline-flex items-center gap-1 text-[10px] font-semibold text-emerald-700"
                            >
                              {copiedOmissionCode === item.code ? (
                                <>
                                  <Check className="h-3 w-3" /> Copied
                                </>
                              ) : (
                                <>
                                  <Copy className="h-3 w-3" /> Copy
                                </>
                              )}
                            </button>
                          </div>
                          <p className="mt-1 text-[11px] leading-snug text-slate-700">
                            {item.suggested_clause}
                          </p>
                        </div>
                      </article>
                    ))
                  )}
                </>
              ) : visibleFindings.length === 0 ? (
                <div className="rounded-xl border border-emerald-200 bg-emerald-50 p-4 text-center text-xs text-emerald-800">
                  No abusive or caution clauses found on this page!
                </div>
              ) : (
                visibleFindings.map((finding) => {
                  const isAbusive = finding.severity === "ABUSIVE";
                  const isCaution = finding.severity === "CAUTION";
                  return (
                    <article
                      key={finding.clause_index}
                      onClick={() =>
                        void handleScrollToClause(finding.clause_index)
                      }
                      className={`cursor-pointer rounded-xl border p-3.5 transition ${
                        isAbusive
                          ? "border-red-200 bg-white hover:border-red-400"
                          : isCaution
                            ? "border-amber-200 bg-white hover:border-amber-400"
                            : "border-slate-200 bg-white hover:border-slate-300"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span
                          className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-bold ${
                            isAbusive
                              ? "bg-red-100 text-red-700"
                              : isCaution
                                ? "bg-amber-100 text-amber-800"
                                : "bg-emerald-100 text-emerald-700"
                          }`}
                        >
                          {isAbusive ? (
                            <ShieldAlert className="h-3 w-3" />
                          ) : (
                            <AlertTriangle className="h-3 w-3" />
                          )}
                          {finding.severity}
                        </span>
                        <span className="text-[10px] text-slate-400">
                          {Math.round(finding.classifier_confidence * 100)}%
                          conf.
                        </span>
                      </div>

                      {finding.plain_explanation && (
                        <p className="mt-2 text-xs leading-relaxed text-slate-800">
                          {finding.plain_explanation}
                        </p>
                      )}

                      {finding.cited_laws.length > 0 && (
                        <div className="mt-2 flex flex-wrap gap-1">
                          {finding.cited_laws.map((law, idx) => (
                            <span
                              key={`${law.statute_code}-${idx}`}
                              className="inline-flex items-center gap-1 rounded-md bg-indigo-50 px-2 py-0.5 text-[10px] font-semibold text-indigo-800"
                              title={law.snippet}
                            >
                              <BookOpen className="h-2.5 w-2.5" />
                              {law.statute_code.replaceAll("_", " ")} —{" "}
                              {law.article_number}
                            </span>
                          ))}
                        </div>
                      )}

                      {finding.suggested_rewrite && (
                        <div className="mt-2 rounded-lg bg-emerald-50/70 p-2">
                          <div className="flex items-center justify-between">
                            <span className="text-[10px] font-bold text-emerald-800">
                              Fair Rewrite
                            </span>
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                void handleCopyRewrite(finding);
                              }}
                              className="inline-flex items-center gap-1 text-[10px] font-semibold text-emerald-700"
                            >
                              {copiedIdx === finding.clause_index ? (
                                <>
                                  <Check className="h-3 w-3" /> Copied
                                </>
                              ) : (
                                <>
                                  <Copy className="h-3 w-3" /> Copy
                                </>
                              )}
                            </button>
                          </div>
                          <p className="mt-1 text-[11px] leading-snug text-slate-700">
                            {finding.suggested_rewrite}
                          </p>
                        </div>
                      )}

                      <p className="mt-2 line-clamp-2 text-[10px] italic text-slate-400">
                        &ldquo;{finding.original_text}&rdquo;
                      </p>
                    </article>
                  );
                })
              )}
            </div>
          </div>
        )}
          </>
        )}
      </main>

      {/* Mandatory Section 10 Legal Disclaimer (Consumer vs Business) */}
      <footer className="border-t border-slate-200 bg-white px-4 py-3 text-[10px] leading-snug text-slate-500">
        {mode === "business" ? (
          <>
            <p>{BUSINESS_AUDIT_DISCLAIMER.ro}</p>
            <p className="mt-1 text-slate-400">{BUSINESS_AUDIT_DISCLAIMER.en}</p>
          </>
        ) : (
          <>
            <p>{LEGAL_DISCLAIMER.ro}</p>
            <p className="mt-1 text-slate-400">{LEGAL_DISCLAIMER.en}</p>
          </>
        )}
      </footer>
    </div>
  );
}
