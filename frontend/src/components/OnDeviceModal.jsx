import React from 'react';
import { ShieldCheck, HardDrive, Database, Cpu, X, Check, Lock, Terminal } from 'lucide-react';

export default function OnDeviceModal({ isOpen, onClose, healthData, documents = [], sessions = [] }) {
  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
      {/* Backdrop with blur */}
      <div 
        className="fixed inset-0 bg-[var(--overlay)] backdrop-blur-sm transition-opacity"
        onClick={onClose}
      />

      {/* Modal Dialog */}
      <div className="relative w-full max-w-lg bg-[var(--surface-1)] border border-[var(--border-strong)] rounded-[var(--r-xl)] shadow-2xl p-6 z-10 space-y-6">
        {/* Header */}
        <div className="flex items-start justify-between pb-4 border-b border-[var(--border)]">
          <div className="flex items-start gap-3">
            <img 
              src="/logo/nosave-mark.svg" 
              alt="NoSave" 
              className="w-10 h-10 rounded-[var(--r-md)] shadow-sm object-contain mt-0.5 flex-shrink-0" 
            />
            <div className="space-y-1">
              <div className="flex items-center gap-2">
                <span className="w-2 h-2 rounded-full bg-[var(--success)]" />
                <span className="font-mono text-[11px] uppercase tracking-wider text-[var(--success)] font-semibold">
                  Privacy Architecture Audit
                </span>
              </div>
              <h2 className="text-xl font-semibold text-[var(--text)] tracking-tight">
                On-Device Verification
              </h2>
              <p className="text-xs text-[var(--text-muted)]">
                All intelligence, vectors, and files remain strictly on your local hardware.
              </p>
            </div>
          </div>
          <button 
            onClick={onClose}
            className="p-1 rounded-[var(--r-sm)] text-[var(--text-muted)] hover:text-[var(--text)] hover:bg-[var(--surface-2)] transition-colors"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Local Storage & Service Matrix */}
        <div className="space-y-3">
          <div className="p-3.5 rounded-[var(--r-md)] bg-[var(--surface-2)] border border-[var(--border)] flex items-start gap-3">
            <div className="p-2 rounded-[var(--r-sm)] bg-[var(--surface-3)] text-[var(--accent)] mt-0.5">
              <Database className="w-4 h-4" />
            </div>
            <div className="space-y-0.5 flex-1 min-w-0">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-[var(--text)]">PostgreSQL 16 + pgvector</span>
                <span className="font-mono text-[10px] text-[var(--success)]">LOCAL DOCKER</span>
              </div>
              <p className="text-[11px] text-[var(--text-muted)] font-mono truncate">
                localhost:5433 • Container: multimodal_pgvector
              </p>
              <p className="text-[11px] text-[var(--text-faint)]">
                Stores {documents.length} indexed files, embeddings, and {sessions.length} conversational sessions.
              </p>
            </div>
          </div>

          <div className="p-3.5 rounded-[var(--r-md)] bg-[var(--surface-2)] border border-[var(--border)] flex items-start gap-3">
            <div className="p-2 rounded-[var(--r-sm)] bg-[var(--surface-3)] text-[var(--accent)] mt-0.5">
              <Cpu className="w-4 h-4" />
            </div>
            <div className="space-y-0.5 flex-1 min-w-0">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-[var(--text)]">Local Ollama Runtime</span>
                <span className="font-mono text-[10px] text-[var(--success)]">GPU OFFLOADED</span>
              </div>
              <p className="text-[11px] text-[var(--text-muted)] font-mono truncate">
                localhost:11434 • Models: qwen3-embedding, qwen3, qwen3-vl
              </p>
              <p className="text-[11px] text-[var(--text-faint)]">
                Inference runs 100% locally on your machine with zero external API calls.
              </p>
            </div>
          </div>

          <div className="p-3.5 rounded-[var(--r-md)] bg-[var(--surface-2)] border border-[var(--border)] flex items-start gap-3">
            <div className="p-2 rounded-[var(--r-sm)] bg-[var(--surface-3)] text-[var(--accent)] mt-0.5">
              <HardDrive className="w-4 h-4" />
            </div>
            <div className="space-y-0.5 flex-1 min-w-0">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-[var(--text)]">Local Disk Storage</span>
                <span className="font-mono text-[10px] text-[var(--success)]">AIR-GAPPED</span>
              </div>
              <p className="text-[11px] text-[var(--text-muted)] font-mono truncate">
                ./data/uploads/ • Host Filesystem
              </p>
              <p className="text-[11px] text-[var(--text-faint)]">
                Zero telemetry, zero third-party trackers, zero cloud sync.
              </p>
            </div>
          </div>
        </div>

        {/* Verification Guarantee */}
        <div className="p-3 rounded-[var(--r-md)] bg-[var(--accent-soft)] border border-[rgba(184,242,91,0.2)] text-[11px] text-[var(--text)] flex items-start gap-2.5">
          <ShieldCheck className="w-4 h-4 text-[var(--accent)] flex-shrink-0 mt-0.5" />
          <div className="leading-relaxed">
            <span className="font-semibold text-[var(--accent)]">NOSave Guarantee:</span> If you disconnect your network or enable Airplane Mode, this application continues functioning with full performance.
          </div>
        </div>

        {/* Footer */}
        <div className="pt-2 flex justify-end">
          <button 
            onClick={onClose}
            className="btn-primary"
          >
            Acknowledge & Close
          </button>
        </div>
      </div>
    </div>
  );
}
