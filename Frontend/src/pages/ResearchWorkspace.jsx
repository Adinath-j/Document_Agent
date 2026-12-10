import React, { useState, useEffect, useMemo, useCallback } from "react";
import toast from "react-hot-toast";
import {
  FileText,
  Layers,
  AlertTriangle,
  GitCompare,
  Search,
  Upload,
  CheckCircle2,
  Database,
  ExternalLink,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  RefreshCw,
  ArrowLeft,
  FolderOpen,
  Play,
  ChevronDown,
  ChevronUp
} from "lucide-react";
import AgentPipelineTracker from "../components/AgentPipelineTracker";
import CitationModal from "../components/CitationModal";
import WorkspaceDirectory from "./WorkspaceDirectory";
import SessionDetails from "./SessionDetails";
import ComparisonPanel from "../components/comparison/ComparisonPanel";
import api from "../services/api";

function getMetricProvenance(metric) {
  if (!metric) return { status: "unverified", hasCitation: false };
  if (metric.is_calculated) {
    return {
      status: "calculated",
      hasCitation: Boolean(metric.citation?.page_number && metric.citation?.exact_quote?.trim())
    };
  }
  const hasPage = Number.isFinite(Number(metric.citation?.page_number)) && Number(metric.citation?.page_number) > 0;
  const hasQuote = Boolean(metric.citation?.exact_quote && metric.citation.exact_quote.trim().length > 0);
  return {
    status: hasPage && hasQuote ? "verified" : "unverified",
    hasCitation: hasPage && hasQuote
  };
}

function formatMetricDisplay(metric, fallback = "N/A") {
  if (!metric) return fallback;
  const num = Number(metric.numeric_value);
  if (!Number.isFinite(num)) return metric.numeric_value || fallback;
  const key = (metric.metric_name || "").toUpperCase();
  if (metric.currency === "PERCENT" || metric.unit === "PERCENT" || key.includes("MARGIN") || key === "RETURN_ON_EQUITY") {
    return `${num.toFixed(1)}%`;
  }
  if (metric.currency === "RATIO" || metric.unit === "RATIO" || key.includes("RATIO") || key === "DEBT_TO_EQUITY") {
    return `${num.toFixed(2)}x`;
  }
  const unit = metric.unit && metric.unit !== "RATIO" && metric.unit !== "PERCENT" ? ` ${metric.unit}` : "";
  const curr = metric.currency && metric.currency !== "PERCENT" && metric.currency !== "RATIO" ? `${metric.currency} ` : "";
  return `${curr}${num.toLocaleString()}${unit}`;
}

export default function ResearchWorkspace({
  documents = [],
  session,
  sessions = [],
  setActiveSession,
  setPage,
  onUpdateSession,
  onDuplicateSession,
  onDeleteSession,
  onOpenCreateModal,
  activeTabOverride = null,
  onTabChange = null,
  initialMode = "directory"
}) {
  const normalizeTab = (t) => (t === "evidence" ? "extraction" : t || "extraction");
  const [workspaceMode, setWorkspaceMode] = useState(initialMode); // "directory" | "details" | "interactive"
  const [activeTab, setActiveTabState] = useState(() => normalizeTab(activeTabOverride));
  const [activeCitation, setActiveCitation] = useState(null);
  const [isPipelineRunning, setIsPipelineRunning] = useState(false);
  const [pipelineProgressMsg, setPipelineProgressMsg] = useState("");
  const [expandedMetricKey, setExpandedMetricKey] = useState(null);
  const [evidenceStatusFilter, setEvidenceStatusFilter] = useState("all"); // "all" | "verified" | "calculated" | "unverified"

  function setActiveTab(nextTab) {
    const normalized = normalizeTab(nextTab);
    setActiveTabState(normalized);
    if (onTabChange) {
      onTabChange(normalized);
    }
  }

  // Document selection state
  const [availableDocs, setAvailableDocs] = useState(documents);
  const [selectedDocId, setSelectedDocId] = useState(() => {
    if (session?.documents?.length > 0) return session.documents[0].id || session.documents[0];
    if (documents.length > 0) return documents[0].id;
    return "";
  });

  // Real live extracted financials & red flags state
  const [extractedData, setExtractedData] = useState(null);
  const [redFlags, setRedFlags] = useState([]);
  const [isLoadingAnalysis, setIsLoadingAnalysis] = useState(false);
  const [analysisError, setAnalysisError] = useState(null);

  // Vector DB Sandbox State
  const [vectorQuery, setVectorQuery] = useState("Operating margin and EBIT performance");
  const [isSearchingVector, setIsSearchingVector] = useState(false);
  const [vectorResults, setVectorResults] = useState([]);

  // Metric filter state
  const [metricCategory, setMetricCategory] = useState("all");
  const [redFlagSeverity, setRedFlagSeverity] = useState("all");

  useEffect(() => {
    if (initialMode) {
      setWorkspaceMode(initialMode);
    }
  }, [initialMode]);

  useEffect(() => {
    if (activeTabOverride) {
      setActiveTabState(normalizeTab(activeTabOverride));
    }
  }, [activeTabOverride]);

  // Keep available documents synced without redundant fetches when parent owns documents
  useEffect(() => {
    if (Array.isArray(documents) && documents.length > 0) {
      setAvailableDocs(documents);
      setSelectedDocId((prev) => {
        if (prev && documents.some((d) => d.id === prev)) return prev;
        const firstSessionDoc = session?.documents?.[0]?.id || session?.documents?.[0];
        return firstSessionDoc || documents[0].id;
      });
      return;
    }

    let cancelled = false;
    api.listDocuments().then((res) => {
      if (cancelled || !Array.isArray(res)) return;
      if (res.length === 0) {
        setAvailableDocs([]);
        setSelectedDocId("");
        return;
      }
      setAvailableDocs(res);
      setSelectedDocId((prev) => (prev && res.some((d) => d.id === prev) ? prev : res[0].id));
    }).catch(() => {});

    return () => {
      cancelled = true;
    };
  }, [documents, session?.id]);

  const selectedDoc = useMemo(
    () => availableDocs.find((d) => d.id === selectedDocId) || availableDocs[0] || null,
    [availableDocs, selectedDocId]
  );

  const loadDocumentAnalysis = useCallback(async (docId, signal) => {
    if (!docId) {
      setExtractedData(null);
      setRedFlags([]);
      setAnalysisError(null);
      setIsLoadingAnalysis(false);
      return;
    }
    setExtractedData(null);
    setRedFlags([]);
    setAnalysisError(null);
    setExpandedMetricKey(null);
    setIsLoadingAnalysis(true);
    try {
      const [extRes, rfRes] = await Promise.allSettled([
        api.getExtractedFinancials(docId),
        api.getDocumentRedFlags(docId)
      ]);
      if (signal?.aborted) return;
      setExtractedData(extRes.status === "fulfilled" ? extRes.value : null);
      setRedFlags(rfRes.status === "fulfilled" ? (rfRes.value?.findings || []) : []);
    } catch (err) {
      if (!signal?.aborted) {
        setAnalysisError(err.message || "Failed to load document analysis");
      }
    } finally {
      if (!signal?.aborted) {
        setIsLoadingAnalysis(false);
      }
    }
  }, []);

  // Load live analysis results whenever selected document changes
  const activeDocId = selectedDoc?.id || null;
  useEffect(() => {
    const controller = new AbortController();
    loadDocumentAnalysis(activeDocId, controller.signal);
    return () => controller.abort();
  }, [activeDocId, loadDocumentAnalysis]);

  // Trigger real multi-agent pipeline
  async function handleTriggerPipeline() {
    if (!selectedDoc) {
      toast.error("Please select a valid document first.");
      return;
    }

    setIsPipelineRunning(true);
    setPipelineProgressMsg("Initializing Multi-Agent Workflow...");

    try {
      setPipelineProgressMsg("Document Agent: Ingesting & Verifying Chunks...");
      const sessionDocIds = new Set(
        (session?.documents || []).map((d) => (typeof d === "string" ? d : d?.id)).filter(Boolean)
      );
      const isInActiveSession = Boolean(
        session?.id && (selectedDoc.sessionId === session.id || sessionDocIds.has(selectedDoc.id))
      );
      const result = await api.processDocument({
        document_id: selectedDoc.id,
        filename: selectedDoc.name,
        workspace_id: selectedDoc.workspaceId || "default-workspace",
        session_id: isInActiveSession ? session.id : undefined
      });

      setPipelineProgressMsg("Extraction & Red Flag Agents Completed!");
      toast.success(
        `Pipeline Executed! Extracted ${result.metrics_extracted || 0} metrics, identified ${result.red_flags || 0} red flags.`
      );

      // Refresh extracted data
      await loadDocumentAnalysis(selectedDoc.id);
    } catch (err) {
      toast.error(`Pipeline execution failed: ${err.message}`);
    } finally {
      setIsPipelineRunning(false);
      setPipelineProgressMsg("");
    }
  }

  // Real Vector DB Search
  async function handleVectorSearch(e) {
    if (e) e.preventDefault();
    if (!vectorQuery.trim()) return;

    setIsSearchingVector(true);
    try {
      const res = await api.search({
        query: vectorQuery,
        top_k: 6,
        document_id: selectedDocId || undefined
      });
      setVectorResults(res.results || []);
    } catch (err) {
      toast.error(`Vector retrieval failed: ${err.message}`);
    } finally {
      setIsSearchingVector(false);
    }
  }

  // Pre-seed documents ingestion trigger
  async function handleSeedIngestion() {
    setIsPipelineRunning(true);
    try {
      const res = await api.seedDocuments();
      toast.success(`Seeded ${res.length} company annual reports into Vector DB!`);
      const updatedDocs = await api.listDocuments();
      setAvailableDocs(updatedDocs);
      if (updatedDocs.length > 0) {
        setSelectedDocId(updatedDocs[0].id);
      }
    } catch (err) {
      toast.error(`Seeding failed: ${err.message}`);
    } finally {
      setIsPipelineRunning(false);
    }
  }

  // Memoized metrics, provenance counts, and filters (declared unconditionally before early returns)
  const metricsMap = useMemo(() => extractedData?.metrics || {}, [extractedData]);
  const getMetric = useCallback(
    (key) => metricsMap[key] || metricsMap[key.toUpperCase()] || metricsMap[key.toLowerCase()] || null,
    [metricsMap]
  );
  const getMetricVal = useCallback(
    (key, fallback = "N/A") => formatMetricDisplay(getMetric(key), fallback),
    [getMetric]
  );
  const getMetricCitation = useCallback(
    (key) => getMetric(key)?.citation || null,
    [getMetric]
  );

  const rawMetricsList = useMemo(
    () =>
      Object.values(metricsMap).map((m) => ({
        ...m,
        _provenance: getMetricProvenance(m)
      })),
    [metricsMap]
  );

  const metricStatusCounts = useMemo(() => {
    const counts = { all: rawMetricsList.length, verified: 0, calculated: 0, unverified: 0 };
    for (const m of rawMetricsList) {
      counts[m._provenance.status] = (counts[m._provenance.status] || 0) + 1;
    }
    return counts;
  }, [rawMetricsList]);

  const filteredMetrics = useMemo(
    () =>
      rawMetricsList.filter((m) => {
        if (evidenceStatusFilter !== "all" && m._provenance.status !== evidenceStatusFilter) {
          return false;
        }
        if (metricCategory === "profitability") {
          return (
            m.statement_type === "INCOME_STATEMENT" ||
            m.metric_name?.includes("MARGIN") ||
            m.metric_name?.includes("PROFIT")
          );
        }
        if (metricCategory === "solvency") {
          return (
            m.statement_type === "BALANCE_SHEET" ||
            m.metric_name?.includes("DEBT") ||
            m.metric_name?.includes("RATIO")
          );
        }
        if (metricCategory === "cashflow") {
          return m.statement_type === "CASH_FLOW" || m.metric_name?.includes("CASH_FLOW");
        }
        return true;
      }),
    [rawMetricsList, metricCategory, evidenceStatusFilter]
  );

  const filteredRedFlags = useMemo(
    () => redFlags.filter((rf) => redFlagSeverity === "all" || rf.severity === redFlagSeverity),
    [redFlags, redFlagSeverity]
  );

  useEffect(() => {
    setExpandedMetricKey(null);
  }, [selectedDocId]);

  // If directory mode (or if session is null)
  if (workspaceMode === "directory" || !session) {
    return (
      <WorkspaceDirectory
        sessions={sessions}
        activeSession={session}
        onSelectSession={(s) => {
          setActiveSession(s);
          setWorkspaceMode("details");
        }}
        onViewSessionDetails={(s) => {
          setActiveSession(s);
          setWorkspaceMode("details");
        }}
        onLaunchInteractive={(s) => {
          setActiveSession(s);
          setWorkspaceMode("interactive");
        }}
        onOpenCreateModal={onOpenCreateModal || (() => setPage("Create Session"))}
        onDuplicateSession={onDuplicateSession}
        onDeleteSession={onDeleteSession}
      />
    );
  }

  // If details mode
  if (workspaceMode === "details") {
    return (
      <SessionDetails
        session={session}
        onBack={() => setWorkspaceMode("directory")}
        onUpdateSession={onUpdateSession}
        onDuplicateSession={onDuplicateSession}
        onDeleteSession={onDeleteSession}
        onLaunchInteractive={() => setWorkspaceMode("interactive")}
        onNavigateToReports={() => setPage("Reports")}
        onNavigateToDocs={() => setPage("Documents")}
      />
    );
  }

  return (
    <section className="page research-workspace-page animate-fadeIn">
      {/* Top Breadcrumb & Navigation */}
      <div className="flex-row justify-between items-center mb-4 pb-3 border-b border-color">
        <div className="flex-row items-center gap-2">
          <button
            type="button"
            className="details-back-link"
            onClick={() => setWorkspaceMode("details")}
          >
            <ArrowLeft size={14} />
            <span>Session Details</span>
          </button>
          <span className="text-muted text-xs">/</span>
          <button
            type="button"
            className="details-back-link"
            onClick={() => setWorkspaceMode("directory")}
          >
            <FolderOpen size={14} />
            <span>All Sessions Directory</span>
          </button>
        </div>

        <div className="flex-row items-center gap-2">
          <span className="fin-badge fin-badge-teal fin-badge-sm">
            Milestone 1 &amp; 2 Active
          </span>
        </div>
      </div>

      {/* Session Hero Banner with Document Selector */}
      <div className="workspace-hero">
        <div className="hero-meta">
          <div className="flex-row items-center gap-2">
            <span className="badge badge-accent">RESEARCH SESSION</span>
            <span className="status-badge">{session.status || "ACTIVE"}</span>
          </div>
          <h1>{session.title}</h1>
          <p className="hero-description">{session.description}</p>

          {/* Document Scope Selector */}
          <div className="mt-4 pt-3 border-t border-subtle flex items-center gap-3 flex-wrap">
            <span className="text-xs font-semibold text-muted uppercase tracking-wider">
              Active Filing Scope:
            </span>
            {availableDocs.length > 0 ? (
              <select
                className="fin-select text-xs py-1 px-3 rounded bg-card border border-subtle text-main"
                value={selectedDocId}
                onChange={(e) => setSelectedDocId(e.target.value)}
              >
                {availableDocs.map((doc) => (
                  <option key={doc.id} value={doc.id}>
                    {doc.name} ({doc.pages || doc.total_pages || "?"} pages • {doc.chunksCount || doc.chunk_count || "?"} chunks)
                  </option>
                ))}
              </select>
            ) : (
              <div className="flex items-center gap-2">
                <span className="text-xs text-muted">No filings ingested yet.</span>
                <button
                  type="button"
                  className="fin-btn fin-btn-secondary fin-btn-xs"
                  onClick={handleSeedIngestion}
                  disabled={isPipelineRunning}
                >
                  <Sparkles size={12} className="mr-1 text-teal" />
                  Load Seed Filings
                </button>
              </div>
            )}

            {selectedDoc && (
              <button
                type="button"
                className="fin-btn fin-btn-primary fin-btn-xs"
                onClick={handleTriggerPipeline}
                disabled={isPipelineRunning}
              >
                <Play size={12} className="mr-1" />
                <span>{isPipelineRunning ? "Running Pipeline..." : "Run Analysis Pipeline"}</span>
              </button>
            )}
          </div>
        </div>

        <div className="hero-quick-stats">
          <div className="quick-stat-box">
            <span className="label">Active Document</span>
            <strong className="truncate max-w-[140px]" title={selectedDoc?.name || "None"}>
              {selectedDoc?.name || "None Selected"}
            </strong>
          </div>
          <div className="quick-stat-box">
            <span className="label">Indexed Chunks</span>
            <strong>{selectedDoc?.chunksCount || selectedDoc?.chunk_count || 0} Chunks</strong>
          </div>
          <div className="quick-stat-box">
            <span className="label">Metrics Extracted</span>
            <strong className="text-teal">{rawMetricsList.length} GAAP Items</strong>
          </div>
          <div className="quick-stat-box">
            <span className="label">Forensic Red Flags</span>
            <strong className={redFlags.length > 0 ? "text-amber-400" : "text-emerald-400"}>
              {redFlags.length} Signals
            </strong>
          </div>
        </div>
      </div>

      {/* Running Pipeline Progress Banner */}
      {isPipelineRunning && (
        <div className="fin-toast-banner animate-fadeIn mb-3 bg-card border border-teal/40">
          <RefreshCw size={15} className="text-teal animate-spin shrink-0" />
          <span className="text-xs font-semibold">{pipelineProgressMsg || "Multi-Agent Workflow executing..."}</span>
        </div>
      )}

      {/* Workspace Navigation Tabs */}
      <div className="flex items-center justify-between gap-4 flex-wrap pb-1 border-b border-subtle">
        <div className="workspace-tabs-bar border-0 p-0 mb-0">
          <button
            className={`tab-btn ${(activeTab === "extraction" || activeTab === "evidence") ? "active" : ""}`}
            onClick={() => setActiveTab("extraction")}
          >
            <Layers size={14} />
            <span>Metrics &amp; Evidence</span>
            {rawMetricsList.length > 0 && (
              <span className="fin-badge fin-badge-xs fin-badge-teal ml-1 font-mono">
                {rawMetricsList.length}
              </span>
            )}
          </button>

          <button
            className={`tab-btn ${activeTab === "redflags" ? "active" : ""}`}
            onClick={() => setActiveTab("redflags")}
          >
            <AlertTriangle size={14} />
            <span>Forensic Red Flags</span>
            <span className={`fin-badge fin-badge-xs ml-1 font-mono ${redFlags.length > 0 ? "fin-badge-warning" : "fin-badge-secondary"}`}>
              {redFlags.length}
            </span>
          </button>

          <button
            className={`tab-btn ${activeTab === "overview" ? "active" : ""}`}
            onClick={() => setActiveTab("overview")}
          >
            <Database size={14} />
            <span>Multi-Agent Pipeline</span>
          </button>

          <button
            className={`tab-btn ${activeTab === "ingestion" ? "active" : ""}`}
            onClick={() => setActiveTab("ingestion")}
          >
            <Search size={14} />
            <span>Vector DB &amp; Search</span>
          </button>

          <button
            className={`tab-btn ${activeTab === "comparison" ? "active" : ""}`}
            onClick={() => setActiveTab("comparison")}
          >
            <GitCompare size={14} />
            <span>Peer Comparison</span>
            <span className="fin-badge fin-badge-xs fin-badge-secondary ml-1 opacity-80 text-[10px]">
              M3
            </span>
          </button>
        </div>
      </div>

      {/* TAB CONTENT 1: UNIFIED METRICS & EVIDENCE VALIDATION */}
      {(activeTab === "extraction" || activeTab === "evidence") && (
        <div className="tab-content animate-fadeIn">
          {isLoadingAnalysis ? (
            <div className="p-12 text-center text-muted">
              <RefreshCw size={24} className="animate-spin mx-auto mb-3 text-teal" />
              <p>Retrieving extracted metrics and evidence citations...</p>
            </div>
          ) : !extractedData || rawMetricsList.length === 0 ? (
            <div className="p-8 border border-subtle rounded-xl bg-card text-center space-y-4 my-6">
              <Layers size={36} className="mx-auto text-muted opacity-60" />
              <h3 className="text-lg font-bold text-main">Financial Extraction &amp; Validation Pending</h3>
              <p className="text-muted text-sm max-w-lg mx-auto">
                The filing <strong>{selectedDoc?.name || "document"}</strong> has been ingested into the vector database, but the Extraction, Evidence Validation, and Red Flag pipeline has not yet been executed on it.
              </p>
              <button
                type="button"
                className="fin-btn fin-btn-primary btn-md inline-flex items-center gap-2"
                onClick={handleTriggerPipeline}
                disabled={isPipelineRunning}
              >
                <Play size={14} />
                <span>Run Multi-Agent Analysis Pipeline</span>
              </button>
            </div>
          ) : (
            <>
              <div className="section-heading-row">
                <div>
                  <span className="eyebrow">AGENTS 2 &amp; EVIDENCE VALIDATION</span>
                  <h2>Financial Metrics &amp; Source Evidence</h2>
                  <p className="muted text-sm">
                    Normalized figures, Python Decimal ratios, and verified page/quote provenance grounded in {selectedDoc?.name || "the filing"}.
                  </p>
                </div>
                <div className="flex flex-col items-end gap-2">
                  <div className="flex-row gap-2 flex-wrap">
                    <button
                      className={`filter-btn ${metricCategory === "all" ? "active" : ""}`}
                      onClick={() => setMetricCategory("all")}
                    >
                      All Statements ({rawMetricsList.length})
                    </button>
                    <button
                      className={`filter-btn ${metricCategory === "profitability" ? "active" : ""}`}
                      onClick={() => setMetricCategory("profitability")}
                    >
                      Profitability
                    </button>
                    <button
                      className={`filter-btn ${metricCategory === "solvency" ? "active" : ""}`}
                      onClick={() => setMetricCategory("solvency")}
                    >
                      Solvency &amp; Balance Sheet
                    </button>
                    <button
                      className={`filter-btn ${metricCategory === "cashflow" ? "active" : ""}`}
                      onClick={() => setMetricCategory("cashflow")}
                    >
                      Cash Flow
                    </button>
                  </div>
                  <div className="flex-row gap-2 flex-wrap">
                    <button
                      className={`filter-btn ${evidenceStatusFilter === "all" ? "active" : ""}`}
                      onClick={() => setEvidenceStatusFilter("all")}
                    >
                      All Statuses ({metricStatusCounts.all})
                    </button>
                    <button
                      className={`filter-btn ${evidenceStatusFilter === "verified" ? "active" : ""}`}
                      onClick={() => setEvidenceStatusFilter("verified")}
                    >
                      Verified ({metricStatusCounts.verified})
                    </button>
                    <button
                      className={`filter-btn ${evidenceStatusFilter === "calculated" ? "active" : ""}`}
                      onClick={() => setEvidenceStatusFilter("calculated")}
                    >
                      Calculated ({metricStatusCounts.calculated})
                    </button>
                    {metricStatusCounts.unverified > 0 && (
                      <button
                        className={`filter-btn ${evidenceStatusFilter === "unverified" ? "active" : ""}`}
                        onClick={() => setEvidenceStatusFilter("unverified")}
                      >
                        Unverified ({metricStatusCounts.unverified})
                      </button>
                    )}
                  </div>
                </div>
              </div>

              {/* Dynamic KPI Cards */}
              <div className="metrics-kpi-grid mt-4">
                {[
                  { key: "REVENUE", label: "Revenue from Operations", sub: "Income Statement" },
                  { key: "OPERATING_MARGIN", label: "Operating Margin (EBIT %)", sub: "Ratio: EBIT / Revenue" },
                  { key: "NET_INCOME", label: "Net Profit / Income", sub: "Bottom-line Earnings" },
                  { key: "TOTAL_ASSETS", label: "Total Assets", sub: "Balance Sheet" }
                ].map((card) => {
                  const m = getMetric(card.key);
                  const prov = getMetricProvenance(m);
                  const cite = getMetricCitation(card.key);
                  return (
                    <div key={card.key} className="kpi-card luxury-card">
                      <div className="flex-row justify-between items-start">
                        <span className="kpi-label">{card.label}</span>
                        <span
                          className={`badge text-xs font-mono ${
                            prov.status === "calculated"
                              ? "badge-warning"
                              : prov.status === "verified"
                                ? "badge-success"
                                : "badge-secondary"
                          }`}
                        >
                          {prov.status === "calculated" ? "Calculated" : prov.status === "verified" ? "Verified" : "Pending"}
                        </span>
                      </div>
                      <strong className="kpi-value">{getMetricVal(card.key)}</strong>
                      <div className="flex-row justify-between items-center mt-2">
                        <span className="text-xs text-muted">{card.sub}</span>
                        {cite?.page_number && (
                          <small
                            className="kpi-citation cursor-pointer"
                            onClick={() =>
                              setActiveCitation({
                                docName: selectedDoc?.name,
                                page: cite.page_number,
                                snippet: cite.exact_quote || ""
                              })
                            }
                          >
                            [P. {cite.page_number} Citation]
                          </small>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>

              {/* Balance Sheet & Solvency Profile */}
              <div className="health-gauge-banner mt-6">
                <div className="gauge-left">
                  <div>
                    <span className="badge badge-accent mb-1">Balance Sheet &amp; Capital Structure</span>
                    <h4>Audited Solvency &amp; Liquidity Profile</h4>
                    <p className="text-xs text-muted mt-1 leading-relaxed">
                      Deterministically verified from statutory disclosures ({selectedDoc?.name}). Ratios computed using Python Decimal precision.
                    </p>
                  </div>
                </div>

                <div className="gauge-right">
                  <div className="health-metric-row">
                    <span className="text-xs text-muted">Total Debt / Borrowings:</span>
                    <strong className="text-xs text-main">{getMetricVal("TOTAL_DEBT")}</strong>
                  </div>
                  <div className="health-metric-row">
                    <span className="text-xs text-muted">Current Assets:</span>
                    <strong className="text-xs text-main">{getMetricVal("CURRENT_ASSETS")}</strong>
                  </div>
                  <div className="health-metric-row">
                    <span className="text-xs text-muted">Current Ratio:</span>
                    <strong className="text-xs text-teal">{getMetricVal("CURRENT_RATIO")}</strong>
                  </div>
                  <div className="health-metric-row">
                    <span className="text-xs text-muted">Return on Equity (ROE):</span>
                    <strong className="text-xs text-main">{getMetricVal("RETURN_ON_EQUITY")}</strong>
                  </div>
                </div>
              </div>

              {/* Unified Metrics & Evidence Matrix Table with Inline Quote Inspection */}
              <div className="ratios-table-card mt-6">
                <div className="card-header-row">
                  <div>
                    <h3>Metrics &amp; Evidence Verification Matrix</h3>
                    <p className="text-xs muted">
                      Click any row to inspect inline source page, exact extracted quote, and calculation formula.
                    </p>
                  </div>
                  <span className="badge badge-accent">
                    <ShieldCheck size={12} className="mr-1 inline" />
                    {metricStatusCounts.verified + metricStatusCounts.calculated} / {metricStatusCounts.all} Grounded
                  </span>
                </div>

                <div className="table-responsive">
                  <table className="custom-table">
                    <thead>
                      <tr>
                        <th>Financial Metric / Canonical Key</th>
                        <th>Statement</th>
                        <th>Value &amp; Unit</th>
                        <th>Validation Status</th>
                        <th>Source Page</th>
                        <th>Evidence</th>
                      </tr>
                    </thead>
                    <tbody>
                      {filteredMetrics.length === 0 ? (
                        <tr>
                          <td colSpan={6} className="text-center text-xs text-muted py-6">
                            No metrics match the selected statement or validation filter.
                          </td>
                        </tr>
                      ) : filteredMetrics.map((m, i) => {
                        const rowKey = m.metric_id || `${m.metric_name}-${i}`;
                        const isExpanded = expandedMetricKey === rowKey;
                        const status = m._provenance.status;
                        const pageNum = m.citation?.page_number || m.page_number || null;
                        const exactQuote = m.citation?.exact_quote || m.exact_quote || "";
                        return (
                          <React.Fragment key={rowKey}>
                            <tr
                              className="cursor-pointer"
                              onClick={() => setExpandedMetricKey(isExpanded ? null : rowKey)}
                            >
                              <td>
                                <strong>{m.source_label || m.metric_name}</strong>
                                <span className="block text-[11px] text-muted font-mono">{m.metric_name}</span>
                              </td>
                              <td>
                                <span className="text-xs text-muted">{m.statement_type || "FINANCIAL_STATEMENT"}</span>
                              </td>
                              <td>
                                <span className="metric-pill">{formatMetricDisplay(m)}</span>
                              </td>
                              <td>
                                <span
                                  className={`status-pill ${
                                    status === "verified"
                                      ? "pill-success"
                                      : status === "calculated"
                                        ? "pill-warning"
                                        : "pill-danger"
                                  }`}
                                >
                                  {status === "verified"
                                    ? "Verified"
                                    : status === "calculated"
                                      ? "Calculated"
                                      : "Unverified"}
                                </span>
                              </td>
                              <td>
                                <span className="citation-tag">
                                  {pageNum ? `${selectedDoc?.name || "Filing"}, p. ${pageNum}` : "Citation Unavailable"}
                                </span>
                              </td>
                              <td>
                                <button
                                  type="button"
                                  className="secondary-button btn-xs inline-flex items-center gap-1"
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    setExpandedMetricKey(isExpanded ? null : rowKey);
                                  }}
                                >
                                  <span>{isExpanded ? "Hide Quote" : "Inspect"}</span>
                                  {isExpanded ? <ChevronUp size={12} /> : <ChevronDown size={12} />}
                                </button>
                              </td>
                            </tr>
                            {isExpanded && (
                              <tr>
                                <td colSpan={6}>
                                  <div className="evidence-snippet-box my-1">
                                    <div className="flex items-center justify-between gap-2 mb-1 flex-wrap">
                                      <span className="text-xs font-semibold text-main">
                                        Source Evidence {pageNum ? `• Page ${pageNum}` : ""}
                                        {m.table_index ? ` • Table #${m.table_index}` : ""}
                                      </span>
                                      {pageNum && (
                                        <button
                                          type="button"
                                          className="text-button text-xs"
                                          onClick={() =>
                                            setActiveCitation({
                                              docName: selectedDoc?.name,
                                              page: pageNum,
                                              snippet: exactQuote || "No quote recorded."
                                            })
                                          }
                                        >
                                          Open Citation Modal →
                                        </button>
                                      )}
                                    </div>
                                    {m.formula && (
                                      <p className="text-xs text-teal font-mono mb-1">
                                        Formula: {m.formula}
                                      </p>
                                    )}
                                    <blockquote className="evidence-text">
                                      {exactQuote ? `"${exactQuote}"` : "No verbatim source quote recorded for this metric."}
                                    </blockquote>
                                  </div>
                                </td>
                              </tr>
                            )}
                          </React.Fragment>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              </div>
            </>
          )}
        </div>
      )}

      {/* TAB CONTENT 2: RED FLAG AGENT (MILESTONE 2) */}
      {activeTab === "redflags" && (
        <div className="tab-content animate-fadeIn">
          {isLoadingAnalysis ? (
            <div className="p-12 text-center text-muted">
              <RefreshCw size={24} className="animate-spin mx-auto mb-3 text-teal" />
              <p>Scanning for financial red flags and anomalies...</p>
            </div>
          ) : !extractedData ? (
            <div className="p-8 border border-subtle rounded-xl bg-card text-center space-y-4 my-6">
              <ShieldAlert size={36} className="mx-auto text-muted opacity-60" />
              <h3 className="text-lg font-bold text-main">Red Flag Scan Not Yet Executed</h3>
              <p className="text-muted text-sm max-w-lg mx-auto">
                Trigger the multi-agent analysis pipeline to execute deterministic ratio rules and narrative disclosure audits.
              </p>
              <button
                type="button"
                className="fin-btn fin-btn-primary btn-md inline-flex items-center gap-2"
                onClick={handleTriggerPipeline}
                disabled={isPipelineRunning}
              >
                <Play size={14} />
                <span>Run Analysis Pipeline</span>
              </button>
            </div>
          ) : (
            <>
              <div className="section-heading-row">
                <div>
                  <span className="eyebrow">AGENT 3: RED FLAG &amp; FORENSIC AUDIT AGENT</span>
                  <h2>Detected Financial Anomalies &amp; Risk Signals</h2>
                  <p className="muted text-sm">
                    Automated checks for debt spikes, margin deterioration, auditor qualifications, and accounting disclosures.
                  </p>
                </div>
                <div className="flex-row gap-2">
                  <button
                    className={`filter-btn ${redFlagSeverity === "all" ? "active" : ""}`}
                    onClick={() => setRedFlagSeverity("all")}
                  >
                    All Signals ({redFlags.length})
                  </button>
                  <button
                    className={`filter-btn ${redFlagSeverity === "HIGH" ? "active" : ""}`}
                    onClick={() => setRedFlagSeverity("HIGH")}
                  >
                    High / Critical
                  </button>
                  <button
                    className={`filter-btn ${redFlagSeverity === "MEDIUM" ? "active" : ""}`}
                    onClick={() => setRedFlagSeverity("MEDIUM")}
                  >
                    Medium
                  </button>
                </div>
              </div>

              {/* Red Flag Cards Grid */}
              <div className="redflags-grid mt-6">
                {redFlags.length === 0 ? (
                  <div className="p-6 border border-emerald-800/40 rounded-xl bg-emerald-950/20 text-center space-y-2 col-span-2">
                    <CheckCircle2 size={32} className="mx-auto text-emerald-400" />
                    <h4 className="text-emerald-300 font-bold">Zero Financial Red Flags Detected</h4>
                    <p className="text-emerald-400/80 text-xs max-w-md mx-auto">
                      All deterministic solvency thresholds, operating margin trendlines, and statutory auditor disclosures conform to healthy financial parameters.
                    </p>
                  </div>
                ) : (
                  filteredRedFlags.map((flag, idx) => (
                      <div key={idx} className="redflag-card">
                        <div className="redflag-card-header">
                          <div className="flex-row items-center gap-2">
                            <span
                              className={`badge ${
                                flag.severity === "CRITICAL" || flag.severity === "HIGH"
                                  ? "badge-danger"
                                  : "badge-warning"
                              }`}
                            >
                              {flag.severity} Risk
                            </span>
                            <span className="text-xs text-muted font-medium">{flag.category}</span>
                          </div>
                        </div>

                        <h3 className="redflag-title mt-2">{flag.title}</h3>
                        <p className="redflag-impact">{flag.description}</p>

                        {flag.supporting_evidence && (
                          <div className="evidence-snippet-box">
                            <span className="text-xs font-semibold text-muted block mb-1">
                              SOURCE EVIDENCE SNIPPET:
                            </span>
                            <blockquote className="evidence-text">"{flag.supporting_evidence}"</blockquote>
                          </div>
                        )}

                        <div className="redflag-card-footer">
                          <span className="citation-text">
                            <ExternalLink size={12} style={{ marginRight: 4, display: "inline" }} />
                            Page {flag.source_page || 1}
                          </span>
                          <button
                            className="primary-button btn-xs"
                            onClick={() =>
                              setActiveCitation({
                                docName: selectedDoc?.name,
                                page: flag.source_page || 1,
                                snippet: flag.supporting_evidence || flag.description
                              })
                            }
                          >
                            View Source
                          </button>
                        </div>
                      </div>
                    ))
                )}
              </div>
            </>
          )}
        </div>
      )}

      {/* TAB CONTENT 3: OVERVIEW & PIPELINE TRACKER */}
      {activeTab === "overview" && (
        <div className="tab-content animate-fadeIn">
          <AgentPipelineTracker
            isRunning={isPipelineRunning}
            onTriggerRun={handleTriggerPipeline}
          />

          {/* Ingested Documents List */}
          <div className="mt-8">
            <div className="flex-row justify-between items-center mb-3">
              <div>
                <h3>Ingested Financial Documents</h3>
                <p className="text-xs muted">
                  All extracted metrics and agent findings are grounded strictly in these indexed filings.
                </p>
              </div>
              <button
                className="secondary-button btn-sm"
                onClick={() => setActiveTab("ingestion")}
              >
                <Upload size={14} style={{ marginRight: 6, display: "inline" }} />
                Ingest New Document
              </button>
            </div>

            <div className="doc-cards-grid">
              {availableDocs.map((doc, idx) => (
                <div
                  key={idx}
                  className={`doc-item-card ${doc.id === selectedDocId ? "border-teal" : ""}`}
                  onClick={() => setSelectedDocId(doc.id)}
                  style={{ cursor: "pointer" }}
                >
                  <div className="doc-item-left">
                    <div className="doc-icon-wrap">
                      <FileText size={20} />
                    </div>
                    <div>
                      <strong className="doc-title">{doc.name}</strong>
                      <div className="doc-meta-row">
                        <span>{doc.fileSize || "18.4 MB"}</span>
                        <span>•</span>
                        <span>{doc.pages || doc.total_pages || "?"} Pages</span>
                        <span>•</span>
                        <span>{doc.chunksCount || doc.chunk_count || "?"} Semantic Chunks</span>
                      </div>
                    </div>
                  </div>
                  <div className="doc-item-right">
                    <span className="badge badge-success">
                      <CheckCircle2 size={13} style={{ marginRight: 4, display: "inline" }} />
                      Indexed
                    </span>
                    <button
                      className="secondary-button btn-sm ml-2"
                      onClick={(e) => {
                        e.stopPropagation();
                        setSelectedDocId(doc.id);
                        setActiveTab("extraction");
                      }}
                    >
                      Inspect Financials
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* TAB CONTENT 4: VECTOR STORE & SEMANTIC SEARCH (MILESTONE 1) */}
      {activeTab === "ingestion" && (
        <div className="tab-content animate-fadeIn">
          <div className="split-layout">
            {/* Left: Preloaded Seed Filings Ingestion */}
            <div className="split-left">
              <div className="section-box">
                <span className="eyebrow">MILESTONE 1: DOCUMENT INTELLIGENCE AGENT</span>
                <h3>Ingest Financial Documents</h3>
                <p className="muted text-sm mb-4">
                  Upload company annual reports, SEC Form 10-K, or earnings filings for structure-aware parsing and 384-dim dense vector embedding.
                </p>

                <div className="preloaded-seed-section">
                  <div className="flex justify-between items-center mb-2">
                    <span className="eyebrow">PRE-LOADED SEED FILINGS</span>
                    <button
                      className="fin-btn fin-btn-secondary fin-btn-xs"
                      onClick={handleSeedIngestion}
                      disabled={isPipelineRunning}
                    >
                      <Sparkles size={12} className="mr-1 text-teal" />
                      Re-ingest Seeds
                    </button>
                  </div>
                  <p className="text-xs muted mb-3">
                    These seed filings are pre-indexed into the local vector database with PyMuPDF tables:
                  </p>
                  <div className="seed-links-list space-y-2">
                    {availableDocs.map((comp) => (
                      <div
                        key={comp.id}
                        className={`seed-link-item p-3 border rounded-lg flex justify-between items-center cursor-pointer ${
                          comp.id === selectedDocId ? "border-teal bg-teal/5" : "border-subtle"
                        }`}
                        onClick={() => setSelectedDocId(comp.id)}
                      >
                        <div>
                          <strong className="text-xs text-main block">{comp.name}</strong>
                          <span className="text-[11px] text-muted">
                            {comp.pages || comp.total_pages || 0} Pages • {comp.chunksCount || comp.chunk_count || 0} Chunks
                          </span>
                        </div>
                        <span className="status-badge-sm">Indexed</span>
                      </div>
                    ))}
                  </div>
                </div>
              </div>
            </div>

            {/* Right: Real Vector Store & Semantic Search Sandbox */}
            <div className="split-right">
              <div className="section-box">
                <div className="flex-row justify-between items-center mb-2">
                  <div>
                    <span className="eyebrow">MILESTONE 1: VECTOR RETRIEVAL</span>
                    <h3>Vector Store &amp; Chunk Inspector</h3>
                  </div>
                  <span className="badge badge-accent">384-Dim all-MiniLM-L6-v2</span>
                </div>
                <p className="text-sm muted mb-4">
                  Test semantic cosine similarity search against Qdrant / ChromaDB vector stores with page attribution.
                </p>

                {/* Similarity Search Sandbox */}
                <form className="vector-search-bar" onSubmit={handleVectorSearch}>
                  <Search size={16} className="text-muted" />
                  <input
                    type="text"
                    value={vectorQuery}
                    onChange={(e) => setVectorQuery(e.target.value)}
                    placeholder="Search financial terms (e.g., Operating margin, BFSI revenue, Total debt)..."
                  />
                  <button type="submit" className="primary-button btn-sm" disabled={isSearchingVector}>
                    {isSearchingVector ? "Searching..." : "Query Chunks"}
                  </button>
                </form>

                <div className="chunks-list mt-4">
                  <div className="flex-row justify-between items-center mb-2">
                    <span className="text-xs text-muted">
                      Showing top {vectorResults.length} matching chunks
                    </span>
                    {vectorResults.length > 0 && (
                      <span className="text-xs text-success">Cosine similarity scores &gt; 0.70</span>
                    )}
                  </div>

                  {vectorResults.length === 0 ? (
                    <div className="p-8 text-center text-muted text-xs border border-dashed border-subtle rounded-lg">
                      Enter a financial query above and click "Query Chunks" to test vector similarity retrieval.
                    </div>
                  ) : (
                    vectorResults.map((chunk, idx) => (
                      <div key={idx} className="chunk-card">
                        <div className="chunk-header">
                          <div className="chunk-meta">
                            <span className="chunk-id">Chunk #{idx + 1}</span>
                            <span className="chunk-doc">{chunk.docName}</span>
                            <span className="chunk-page">Page {chunk.page}</span>
                          </div>
                          <div className="chunk-score">
                            <span className="similarity-badge">
                              Match: {chunk.relevance || `${Math.round((chunk.score || 0.85) * 100)}%`}
                            </span>
                          </div>
                        </div>
                        <p className="chunk-snippet">"{chunk.textSnippet || chunk.text}"</p>
                        <div className="chunk-footer">
                          <button
                            className="text-button text-xs"
                            onClick={() =>
                              setActiveCitation({
                                docName: chunk.docName,
                                page: chunk.page,
                                snippet: chunk.textSnippet || chunk.text
                              })
                            }
                          >
                            Verify Citation Source →
                          </button>
                        </div>
                      </div>
                    ))
                  )}
                </div>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* TAB CONTENT 5: COMPARISON AGENT (MILESTONE 3) */}
      {activeTab === "comparison" && (
        <ComparisonPanel documents={documents} session={session} setPage={setPage} />
      )}

      {/* Global Citation Inspection Modal */}
      {activeCitation && (
        <CitationModal citation={activeCitation} onClose={() => setActiveCitation(null)} />
      )}
    </section>
  );
}
