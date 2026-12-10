import React, { useState, useEffect } from "react";
import { Dialog } from "./ui/Dialog";
import Button from "./ui/Button";
import Badge from "./ui/Badge";
import { UploadCloud, FileText, CheckCircle2, ShieldCheck } from "lucide-react";
import { SEED_COMPANIES } from "../data/seedData";
import toast from "react-hot-toast";
import api from "../services/api";
import { findMatchingSessionId } from "../lib/sessionMatch";

export default function UploadDocumentModal({
  open,
  onClose,
  onUploadSuccess,
  sessions = [],
  activeSession = null
}) {
  const [file, setFile] = useState(null);
  const [selectedTicker, setSelectedTicker] = useState("INFY");
  const [docType, setDocType] = useState("Annual Report");
  const [selectedSessionId, setSelectedSessionId] = useState(
    activeSession?.id || sessions[0]?.id || ""
  );
  const [hasManualSessionSelection, setHasManualSessionSelection] = useState(false);
  const [isUploading, setIsUploading] = useState(false);
  const [uploadComplete, setUploadComplete] = useState(false);

  useEffect(() => {
    if (hasManualSessionSelection) return;
    if (file?.name) {
      const matched = findMatchingSessionId(file.name, sessions, activeSession?.id);
      if (matched) {
        setSelectedSessionId(matched);
        return;
      }
    }
    if (!selectedSessionId) {
      const fallbackId = activeSession?.id || sessions[0]?.id || "";
      if (fallbackId) setSelectedSessionId(fallbackId);
    }
  }, [open, sessions, activeSession?.id, file?.name, selectedSessionId, hasManualSessionSelection]);

  function applySelectedFile(pickedFile) {
    if (!pickedFile) return;
    setFile(pickedFile);
    const fname = pickedFile.name.toLowerCase();
    if (fname.includes("apple") || fname.includes("aapl")) setSelectedTicker("AAPL");
    else if (fname.includes("microsoft") || fname.includes("msft")) setSelectedTicker("MSFT");
    else if (fname.includes("tcs") || fname.includes("tata")) setSelectedTicker("TCS");
    else if (fname.includes("infosys") || fname.includes("infy")) setSelectedTicker("INFY");

    if (!hasManualSessionSelection) {
      const matched = findMatchingSessionId(pickedFile.name, sessions, activeSession?.id);
      if (matched) {
        setSelectedSessionId(matched);
      }
    }
  }

  function handleFileDrop(e) {
    e.preventDefault();
    if (e.dataTransfer?.files && e.dataTransfer.files[0]) {
      applySelectedFile(e.dataTransfer.files[0]);
    }
  }

  function handleFileSelect(e) {
    if (e.target.files && e.target.files[0]) {
      applySelectedFile(e.target.files[0]);
    }
  }

  async function handleUpload() {
    if (!file) {
      toast.error("Please select a PDF filing to upload.");
      return;
    }

    setIsUploading(true);

    try {
      const backendResult = await api.uploadDocument(file, null, selectedSessionId || null);
      setIsUploading(false);
      setUploadComplete(true);

      const comp = SEED_COMPANIES[selectedTicker] || SEED_COMPANIES.INFY;

      const newDoc = api.adaptDocument({
        document_id: backendResult.document_id,
        filename: file.name,
        company: comp.name,
        ticker: selectedTicker,
        doc_type: docType,
        total_pages: backendResult.total_pages || 0,
        chunk_count: backendResult.chunk_count || 0,
        indexed: Boolean(backendResult.indexed),
        created_at: new Date().toISOString(),
        metadata: {
          file_size_bytes: file.size,
          ocr_engine: "PyMuPDF High-Fidelity Extraction"
        }
      });

      if (onUploadSuccess) {
        onUploadSuccess(newDoc);
        toast.success(`Filing "${newDoc.name}" uploaded & indexed into vector store!`);
      }
    } catch (err) {
      setIsUploading(false);
      toast.error(`Upload failed: ${err.message}`);
    }
  }

  function handleReset() {
    setFile(null);
    setHasManualSessionSelection(false);
    setSelectedSessionId(activeSession?.id || sessions[0]?.id || "");
    setIsUploading(false);
    setUploadComplete(false);
    onClose();
  }

  return (
    <Dialog
      open={open}
      onClose={handleReset}
      title="Upload Financial Document"
      description="Ingest corporate 10-K, 10-Q, or audited Annual Reports into the vector index with strict citation grounding."
      size="md"
      footer={
        <div className="flex-row justify-end gap-2 w-full">
          <Button variant="ghost" size="sm" onClick={handleReset}>
            {uploadComplete ? "Close" : "Cancel"}
          </Button>
          {!uploadComplete ? (
            <Button
              variant="teal"
              size="sm"
              loading={isUploading}
              icon={UploadCloud}
              onClick={handleUpload}
            >
              {isUploading ? "Indexing Chunks..." : "Upload & Index Document"}
            </Button>
          ) : (
            <Button variant="teal" size="sm" onClick={handleReset}>
              Done
            </Button>
          )}
        </div>
      }
    >
      {uploadComplete ? (
        <div className="fin-upload-success animate-fadeIn">
          <div className="success-icon-wrap">
            <CheckCircle2 size={42} className="text-success" />
          </div>
          <h4>Filing Ingested & Vector Indexed</h4>
          <p className="text-muted text-sm mt-1">
            Semantic chunking completed. All page references and table grids are indexed into vector storage for grounded citations.
          </p>
          <div className="doc-summary-pill mt-4">
            <FileText size={16} className="text-accent" />
            <span className="font-semibold">{file?.name}</span>
            <Badge variant="success" size="sm">Indexed</Badge>
          </div>
        </div>
      ) : (
        <div className="space-y-4">
          <div
            className="fin-dropzone"
            onDragOver={(e) => e.preventDefault()}
            onDrop={handleFileDrop}
            onClick={() => document.getElementById("file-input-elem")?.click()}
          >
            <input
              type="file"
              id="file-input-elem"
              accept=".pdf,.doc,.docx,.xlsx"
              style={{ display: "none" }}
              onChange={handleFileSelect}
            />
            <div className="dropzone-icon-wrap">
              <UploadCloud size={32} />
            </div>
            {file ? (
              <div className="file-picked-info">
                <strong>{file.name}</strong>
                <span className="text-xs text-muted block mt-1">
                  {(file.size / (1024 * 1024)).toFixed(2)} MB • Ready for ingestion
                </span>
              </div>
            ) : (
              <>
                <p className="dropzone-title">Click to upload or drag & drop</p>
                <p className="dropzone-hint">
                  PDF filings, Form 10-K, Form 10-Q, or Audited Financial Statements (Max 100MB)
                </p>
              </>
            )}
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="fin-form-label">Corporate Entity / Ticker</label>
              <select
                className="fin-select"
                value={selectedTicker}
                onChange={(e) => setSelectedTicker(e.target.value)}
              >
                {Object.values(SEED_COMPANIES).map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.id} - {c.name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="fin-form-label">Filing Classification</label>
              <select
                className="fin-select"
                value={docType}
                onChange={(e) => setDocType(e.target.value)}
              >
                <option value="Annual Report (Integrated)">Annual Report (Integrated)</option>
                <option value="SEC Form 10-K">SEC Form 10-K (Annual)</option>
                <option value="SEC Form 10-Q">SEC Form 10-Q (Quarterly)</option>
                <option value="Investor Presentation">Investor Presentation</option>
                <option value="Earnings Call Transcript">Earnings Call Transcript</option>
              </select>
            </div>
          </div>

          <div>
            <label className="fin-form-label">Associate with Research Session</label>
            <select
              className="fin-select"
              value={selectedSessionId}
              onChange={(e) => {
                setHasManualSessionSelection(true);
                setSelectedSessionId(e.target.value);
              }}
            >
              {sessions.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.title}
                </option>
              ))}
              <option value="">General Library (No Session Linkage)</option>
            </select>
          </div>

          <div className="fin-info-banner">
            <ShieldCheck size={16} className="text-teal" />
            <span className="text-xs leading-relaxed">
              <strong>Grounding Protocol:</strong> OCR parser preserves page boundaries and balance sheet tables so agents never fabricate disclosures.
            </span>
          </div>
        </div>
      )}
    </Dialog>
  );
}
