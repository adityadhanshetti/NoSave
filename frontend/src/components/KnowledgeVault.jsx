import React, { useState, useRef } from 'react';
import { 
  UploadCloud, 
  FileText, 
  Image as ImageIcon, 
  Trash2, 
  Eye, 
  CheckCircle, 
  HardDrive, 
  X, 
  FileCode, 
  ShieldCheck, 
  Plus,
  Table,
  Loader2,
  Sparkles
} from 'lucide-react';

function formatBytes(bytes) {
  if (!bytes || bytes === 0) return '0 B';
  const k = 1024;
  const sizes = ['B', 'KB', 'MB', 'GB'];
  const i = Math.floor(Math.log(bytes) / Math.log(k));
  return `${(bytes / Math.pow(k, i)).toFixed(1)} ${sizes[i]}`;
}

export default function KnowledgeVault({ 
  documents = [], 
  isLoadingDocs, 
  onUploadFile, 
  isUploading, 
  uploadState,
  onDeleteDocument,
  onFetchDocDetails 
}) {
  const [dragOver, setDragOver] = useState(false);
  const [selectedDocDetails, setSelectedDocDetails] = useState(null);
  const [isLoadingDetails, setIsLoadingDetails] = useState(false);
  const fileInputRef = useRef(null);

  const handleDrop = async (e) => {
    e.preventDefault();
    setDragOver(false);
    const files = Array.from(e.dataTransfer.files);
    if (files.length > 0) {
      await onUploadFile(files[0]);
    }
  };

  const handleFileSelect = async (e) => {
    const file = e.target.files?.[0];
    if (file) {
      await onUploadFile(file);
      e.target.value = '';
    }
  };

  const handleViewChunks = async (docId) => {
    setIsLoadingDetails(true);
    try {
      const data = await onFetchDocDetails(docId);
      setSelectedDocDetails(data);
    } catch (err) {
      alert('Failed to load chunks: ' + err.message);
    } finally {
      setIsLoadingDetails(false);
    }
  };

  const getModalityIcon = (fileType) => {
    switch (fileType) {
      case 'image': return <ImageIcon className="w-4 h-4 text-[var(--accent)]" />;
      case 'spreadsheet': return <Table className="w-4 h-4 text-[var(--accent)]" />;
      default: return <FileText className="w-4 h-4 text-[var(--info)]" />;
    }
  };

  const progress = uploadState?.progress ?? (isUploading ? 50 : 0);
  const phase = uploadState?.phase || (isUploading ? 'processing' : 'idle');
  const fileName = uploadState?.fileName || 'media file';
  const loadedBytes = uploadState?.loadedBytes || 0;
  const totalBytes = uploadState?.totalBytes || 0;

  // SVG circular ring calculations (radius 22, circum ~138.2)
  const radius = 22;
  const circumference = 2 * Math.PI * radius;
  const strokeOffset = circumference - (Math.min(100, Math.max(0, progress)) / 100) * circumference;

  return (
    <div className="flex-1 flex overflow-hidden p-6 gap-6 bg-[var(--bg)]">
      <div className="flex-1 flex flex-col min-w-0 space-y-6 overflow-y-auto max-w-4xl mx-auto">
        {/* Dropzone Card */}
        <div
          onDragOver={(e) => { e.preventDefault(); setDragOver(true); }}
          onDragLeave={() => setDragOver(false)}
          onDrop={handleDrop}
          onClick={() => !isUploading && fileInputRef.current?.click()}
          className={`p-8 rounded-[var(--r-lg)] border-2 border-dashed transition-all relative overflow-hidden ${
            isUploading
              ? 'border-[var(--accent)] bg-[var(--surface-1)] cursor-default shadow-md'
              : dragOver
                ? 'border-[var(--accent)] bg-[var(--accent-soft)] cursor-pointer'
                : 'border-[var(--border)] bg-[var(--surface-1)] hover:border-[var(--border-strong)] hover:bg-[var(--surface-2)] cursor-pointer'
          }`}
        >
          <input
            type="file"
            ref={fileInputRef}
            onChange={handleFileSelect}
            className="hidden"
            disabled={isUploading}
            accept=".pdf,.docx,.doc,.txt,.md,.html,.png,.jpg,.jpeg,.webp,.xlsx,.xls,.xlsm,.csv,.tsv"
          />

          {isUploading ? (
            /* Percentage Loader State */
            <div className="flex flex-col items-center max-w-md mx-auto py-2">
              {/* Circular Gauge */}
              <div className="relative w-16 h-16 flex items-center justify-center mb-3">
                <svg className="w-16 h-16 transform -rotate-90">
                  <circle
                    cx="32"
                    cy="32"
                    r={radius}
                    stroke="var(--surface-3)"
                    strokeWidth="4"
                    fill="transparent"
                  />
                  <circle
                    cx="32"
                    cy="32"
                    r={radius}
                    stroke="var(--accent)"
                    strokeWidth="4"
                    fill="transparent"
                    strokeDasharray={circumference}
                    strokeDashoffset={strokeOffset}
                    strokeLinecap="round"
                    className="transition-all duration-300 ease-out"
                  />
                </svg>

                <div className="absolute inset-0 flex flex-col items-center justify-center">
                  <span className="text-xs font-bold font-mono text-[var(--accent)] tabular-nums">
                    {progress}%
                  </span>
                </div>
              </div>

              {/* Status Header */}
              <div className="text-center space-y-1 w-full">
                <div className="flex items-center justify-center gap-2">
                  {phase === 'processing' ? (
                    <Loader2 className="w-4 h-4 text-[var(--accent)] animate-spin" />
                  ) : (
                    <UploadCloud className="w-4 h-4 text-[var(--accent)] animate-bounce" />
                  )}
                  <h4 className="text-sm font-semibold text-[var(--text)] tracking-tight truncate max-w-xs">
                    {phase === 'processing'
                      ? `Ingesting & Vectorizing...`
                      : `Uploading ${fileName}`}
                  </h4>
                </div>

                <p className="text-[11px] text-[var(--text-muted)] font-mono">
                  {phase === 'processing'
                    ? 'Extracting chunks, parsing tables & embedding into pgvector'
                    : totalBytes > 0
                      ? `${formatBytes(loadedBytes)} of ${formatBytes(totalBytes)} transferred (${progress}%)`
                      : `Transferring media to local store...`}
                </p>
              </div>

              {/* Linear Progress Bar */}
              <div className="w-full max-w-sm h-2 bg-[var(--surface-3)] rounded-full overflow-hidden mt-4 border border-[var(--border)]">
                <div 
                  className={`h-full rounded-full transition-all duration-300 ease-out ${
                    phase === 'processing' 
                      ? 'bg-gradient-to-r from-[var(--accent)] via-[#e29330] to-[var(--accent)] animate-pulse' 
                      : 'bg-[var(--accent)]'
                  }`}
                  style={{ width: `${Math.max(6, progress)}%` }}
                />
              </div>

              {/* Step indicator badges */}
              <div className="flex items-center gap-2 mt-4 text-[10px] font-mono">
                <span className={`px-2 py-0.5 rounded-[var(--r-sm)] border flex items-center gap-1 ${
                  phase === 'uploading' 
                    ? 'bg-[var(--accent-soft)] text-[var(--accent)] border-[var(--accent)] font-semibold' 
                    : 'bg-[var(--surface-2)] text-[var(--success)] border-[var(--border)]'
                }`}>
                  {phase === 'processing' ? <CheckCircle className="w-3 h-3 text-[var(--success)]" /> : null}
                  1. Local Upload {progress >= 100 ? '✓' : `${progress}%`}
                </span>
                <span className="text-[var(--text-faint)]">──►</span>
                <span className={`px-2 py-0.5 rounded-[var(--r-sm)] border flex items-center gap-1 ${
                  phase === 'processing' 
                    ? 'bg-[var(--accent-soft)] text-[var(--accent)] border-[var(--accent)] font-semibold animate-pulse' 
                    : 'bg-[var(--surface-2)] text-[var(--text-muted)] border-[var(--border)]'
                }`}>
                  2. Ingest & Embed (qwen3-embedding)
                </span>
              </div>
            </div>
          ) : (
            /* Idle Dropzone State */
            <div className="flex flex-col items-center max-w-md mx-auto">
              <div className="w-10 h-10 rounded-[var(--r-md)] bg-[var(--surface-2)] border border-[var(--border)] flex items-center justify-center mb-3 text-[var(--accent)]">
                <UploadCloud className="w-5 h-5" />
              </div>

              <h4 className="text-sm font-semibold text-[var(--text)] tracking-tight mb-1">
                Drop files here or click to browse
              </h4>
              <p className="text-[11px] text-[var(--text-muted)] mb-4">
                Stored 100% locally on this device in PostgreSQL pgvector. Zero cloud telemetry.
              </p>

              <div className="flex flex-wrap items-center justify-center gap-2 text-[10px] font-mono">
                <span className="px-2 py-0.5 rounded-[var(--r-sm)] bg-[var(--surface-2)] text-[var(--text-muted)] border border-[var(--border)]">
                  PDF / DOCX ──► Docling
                </span>
                <span className="px-2 py-0.5 rounded-[var(--r-sm)] bg-[var(--surface-2)] text-[var(--text-muted)] border border-[var(--border)]">
                  XLSX / CSV ──► Tabular Engine
                </span>
                <span className="px-2 py-0.5 rounded-[var(--r-sm)] bg-[var(--surface-2)] text-[var(--text-muted)] border border-[var(--border)]">
                  Images ──► Qwen3-VL
                </span>
              </div>
            </div>
          )}
        </div>

        {/* Documents Table */}
        <div className="bg-[var(--surface-1)] rounded-[var(--r-lg)] p-5 border border-[var(--border)] space-y-4 shadow-sm">
          <div className="flex items-center justify-between pb-3 border-b border-[var(--border)]">
            <div>
              <h3 className="text-xs font-semibold text-[var(--text)] font-mono uppercase tracking-wider">
                Indexed Documents ({documents.length})
              </h3>
              <p className="text-[11px] text-[var(--text-muted)] mt-0.5">PostgreSQL pgvector tables and embeddings</p>
            </div>
          </div>

          {/* Active Upload Card inside Document List if Uploading */}
          {isUploading && uploadState && (
            <div className="p-3.5 rounded-[var(--r-md)] bg-[var(--surface-2)] border border-[var(--accent)] space-y-2.5 animate-fadeIn">
              <div className="flex items-center justify-between gap-3 text-xs">
                <div className="flex items-center gap-2.5 min-w-0">
                  <div className="w-7 h-7 rounded-[var(--r-sm)] bg-[var(--accent-soft)] text-[var(--accent)] flex items-center justify-center flex-shrink-0">
                    <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  </div>
                  <div className="min-w-0">
                    <div className="font-semibold text-[var(--text)] truncate max-w-sm">
                      {fileName}
                    </div>
                    <div className="text-[10px] font-mono text-[var(--text-muted)]">
                      {phase === 'processing' 
                        ? '100% Uploaded • Embedding with qwen3-embedding:4b' 
                        : `${formatBytes(loadedBytes)} / ${formatBytes(totalBytes)}`}
                    </div>
                  </div>
                </div>

                <span className="vault-badge vault-badge-accent !text-[10px] font-mono font-bold tabular-nums">
                  {progress}%
                </span>
              </div>

              {/* Mini linear progress bar */}
              <div className="w-full h-1.5 bg-[var(--surface-3)] rounded-full overflow-hidden">
                <div 
                  className={`h-full rounded-full transition-all duration-200 ${
                    phase === 'processing' ? 'bg-[var(--accent)] animate-pulse' : 'bg-[var(--accent)]'
                  }`}
                  style={{ width: `${Math.max(5, progress)}%` }}
                />
              </div>
            </div>
          )}

          {isLoadingDocs ? (
            <div className="text-center py-10 text-xs font-mono text-[var(--text-muted)]">Loading indexed documents...</div>
          ) : documents.length === 0 && !isUploading ? (
            <div className="text-center py-12 px-4 space-y-2 vault-ambient-glow">
              <h4 className="font-display text-2xl text-[var(--text)]">Nothing leaves this device.</h4>
              <p className="text-xs text-[var(--text-muted)] max-w-sm mx-auto">
                No files indexed yet. Upload a PDF, document, or image to store it in your air-gapped vector database.
              </p>
            </div>
          ) : (
            <div className="divide-y divide-[var(--border)]">
              {documents.map((doc) => (
                <div key={doc.id} className="py-3 flex items-center justify-between gap-4 text-xs hover:bg-[var(--surface-2)] -mx-2 px-2 rounded-[var(--r-md)] transition-colors">
                  <div className="flex items-center gap-3 min-w-0">
                    <div className="p-2 rounded-[var(--r-sm)] bg-[var(--surface-2)] border border-[var(--border)]">
                      {getModalityIcon(doc.file_type)}
                    </div>
                    <div className="min-w-0">
                      <div className="font-medium text-[var(--text)] truncate max-w-sm">{doc.filename}</div>
                      <div className="flex items-center gap-2 text-[10px] font-mono text-[var(--text-muted)] mt-0.5">
                        <span className="uppercase">{doc.file_type}</span>
                        <span>•</span>
                        <span className="tabular-nums">{doc.chunks_count || 0} chunks</span>
                        <span>•</span>
                        <span className="tabular-nums">{formatBytes(doc.file_size_bytes)}</span>
                      </div>
                    </div>
                  </div>

                  <div className="flex items-center gap-2 flex-shrink-0">
                    <span className="vault-badge vault-badge-success">
                      <CheckCircle className="w-3 h-3" /> Indexed
                    </span>

                    <button
                      onClick={() => handleViewChunks(doc.id)}
                      className="p-1.5 rounded-[var(--r-sm)] hover:bg-[var(--surface-3)] text-[var(--text-muted)] hover:text-[var(--text)] transition-colors"
                      title="Inspect Chunks"
                    >
                      <Eye className="w-4 h-4" />
                    </button>

                    <button
                      onClick={() => onDeleteDocument(doc.id)}
                      className="p-1.5 rounded-[var(--r-sm)] hover:bg-[rgba(242,107,91,0.15)] text-[var(--text-muted)] hover:text-[var(--danger)] transition-colors"
                      title="Delete from pgvector"
                    >
                      <Trash2 className="w-4 h-4" />
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Chunks Inspection Drawer */}
      {selectedDocDetails && (
        <div className="w-96 bg-[var(--surface-1)] border-l border-[var(--border)] p-5 flex flex-col justify-between overflow-y-auto">
          <div className="space-y-4">
            <div className="flex items-center justify-between pb-3 border-b border-[var(--border)]">
              <div>
                <div className="text-xs font-semibold text-[var(--text)] font-mono">Chunks Inspection</div>
                <div className="text-[10px] text-[var(--text-muted)] truncate max-w-[200px]">{selectedDocDetails.filename}</div>
              </div>
              <button 
                onClick={() => setSelectedDocDetails(null)} 
                className="text-[var(--text-muted)] hover:text-[var(--text)] p-1 rounded-[var(--r-sm)] hover:bg-[var(--surface-2)]"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="text-[11px] font-mono text-[var(--accent)] font-semibold tabular-nums">
              Total Chunks in pgvector: {selectedDocDetails.chunks?.length || 0}
            </div>

            <div className="space-y-2.5 overflow-y-auto max-h-[calc(100vh-220px)] pr-1">
              {selectedDocDetails.chunks?.map((chunk, cIdx) => (
                <div key={cIdx} className="p-3 rounded-[var(--r-md)] bg-[var(--surface-2)] border border-[var(--border)] space-y-1.5">
                  <div className="flex items-center justify-between text-[10px] font-mono text-[var(--text-muted)]">
                    <span className="text-[var(--accent)] font-semibold tabular-nums">Chunk #{chunk.chunk_index}</span>
                    <span className="uppercase px-1.5 py-0.2 rounded-[var(--r-sm)] bg-[var(--surface-3)]">{chunk.chunk_type}</span>
                  </div>
                  {chunk.page_number && (
                    <div className="text-[10px] font-mono text-[var(--text-faint)]">Page {chunk.page_number}</div>
                  )}
                  <div className="text-[11px] font-mono text-[var(--text)] line-clamp-4 whitespace-pre-wrap leading-relaxed">
                    {chunk.content}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
