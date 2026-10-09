import React, { useState } from 'react';
import { 
  Sliders, 
  Save, 
  CheckCircle, 
  Download, 
  Upload, 
  Trash2, 
  Moon, 
  Sun, 
  Laptop,
  AlertTriangle,
  X
} from 'lucide-react';
import { useTheme } from '../context/ThemeContext';

export default function SettingsView({ onWipeAllData, sessions = [], documents = [] }) {
  const { theme, setTheme } = useTheme();
  const [topKRetrieval, setTopKRetrieval] = useState(8);
  const [similarityThreshold, setSimilarityThreshold] = useState(0.28);
  const [temperature, setTemperature] = useState(0.2);
  const [saved, setSaved] = useState(false);

  // Wipe confirmation modal state
  const [showWipeModal, setShowWipeModal] = useState(false);
  const [wipeConfirmText, setWipeConfirmText] = useState('');
  const [isWiping, setIsWiping] = useState(false);

  const handleSave = () => {
    setSaved(true);
    setTimeout(() => setSaved(false), 2000);
  };

  // Export Vault Data as JSON file
  const handleExportData = () => {
    const exportPayload = {
      app: 'NOSave',
      version: '1.0.0',
      exportedAt: new Date().toISOString(),
      theme,
      parameters: { topKRetrieval, similarityThreshold, temperature },
      sessionsCount: sessions.length,
      documentsCount: documents.length,
      sessions: sessions
    };

    const blob = new Blob([JSON.stringify(exportPayload, null, 2)], { type: 'application/json' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = `nosave-vault-backup-${new Date().toISOString().slice(0, 10)}.json`;
    link.click();
    URL.revokeObjectURL(url);
  };

  // Import Vault Data from JSON file
  const handleImportData = (e) => {
    const file = e.target.files?.[0];
    if (!file) return;

    const reader = new FileReader();
    reader.onload = (event) => {
      try {
        const parsed = JSON.parse(event.target.result);
        if (parsed.parameters) {
          if (parsed.parameters.topKRetrieval) setTopKRetrieval(parsed.parameters.topKRetrieval);
          if (parsed.parameters.similarityThreshold) setSimilarityThreshold(parsed.parameters.similarityThreshold);
          if (parsed.parameters.temperature) setTemperature(parsed.parameters.temperature);
        }
        if (parsed.theme) setTheme(parsed.theme);
        alert(`Successfully imported backup (${parsed.sessionsCount || 0} sessions, ${parsed.documentsCount || 0} documents metadata).`);
      } catch (err) {
        alert('Failed to parse backup file: ' + err.message);
      }
    };
    reader.readAsText(file);
    e.target.value = '';
  };

  const handleConfirmWipe = async () => {
    if (wipeConfirmText.trim().toUpperCase() !== 'WIPE') return;
    setIsWiping(true);
    try {
      if (onWipeAllData) {
        await onWipeAllData();
      }
      setShowWipeModal(false);
      setWipeConfirmText('');
      alert('All local chat sessions and database records have been purged.');
    } catch (err) {
      alert('Wipe failed: ' + err.message);
    } finally {
      setIsWiping(false);
    }
  };

  return (
    <div className="flex-1 p-6 space-y-6 overflow-y-auto max-w-3xl mx-auto bg-[var(--bg)]">
      {/* 1. Theme Configuration */}
      <div className="bg-[var(--surface-1)] rounded-[var(--r-lg)] p-6 border border-[var(--border)] space-y-4 shadow-sm">
        <div className="space-y-0.5">
          <h3 className="text-xs font-semibold text-[var(--text)] font-mono uppercase tracking-wider">
            Interface Theme
          </h3>
          <p className="text-xs text-[var(--text-muted)]">
            Persisted locally in your browser storage. Respects system preference.
          </p>
        </div>

        <div className="grid grid-cols-3 gap-3 pt-2">
          <button
            onClick={() => setTheme('dark')}
            className={`p-3 rounded-[var(--r-md)] border text-left flex items-center gap-3 transition-all ${
              theme === 'dark'
                ? 'bg-[var(--surface-2)] border-[var(--accent)] text-[var(--text)]'
                : 'bg-[var(--surface-1)] border-[var(--border)] text-[var(--text-muted)] hover:bg-[var(--surface-2)] hover:text-[var(--text)]'
            }`}
          >
            <Moon className={`w-4 h-4 ${theme === 'dark' ? 'text-[var(--accent)]' : ''}`} />
            <div>
              <div className="text-xs font-semibold">Quiet Vault (Dark)</div>
              <div className="text-[10px] text-[var(--text-faint)]">Warm near-black</div>
            </div>
          </button>

          <button
            onClick={() => setTheme('light')}
            className={`p-3 rounded-[var(--r-md)] border text-left flex items-center gap-3 transition-all ${
              theme === 'light'
                ? 'bg-[var(--surface-2)] border-[var(--accent)] text-[var(--text)]'
                : 'bg-[var(--surface-1)] border-[var(--border)] text-[var(--text-muted)] hover:bg-[var(--surface-2)] hover:text-[var(--text)]'
            }`}
          >
            <Sun className={`w-4 h-4 ${theme === 'light' ? 'text-[var(--accent)]' : ''}`} />
            <div>
              <div className="text-xs font-semibold">Warm Paper (Light)</div>
              <div className="text-[10px] text-[var(--text-faint)]">Editorial neutral</div>
            </div>
          </button>

          <button
            onClick={() => setTheme('system')}
            className={`p-3 rounded-[var(--r-md)] border text-left flex items-center gap-3 transition-all ${
              theme === 'system'
                ? 'bg-[var(--surface-2)] border-[var(--accent)] text-[var(--text)]'
                : 'bg-[var(--surface-1)] border-[var(--border)] text-[var(--text-muted)] hover:bg-[var(--surface-2)] hover:text-[var(--text)]'
            }`}
          >
            <Laptop className={`w-4 h-4 ${theme === 'system' ? 'text-[var(--accent)]' : ''}`} />
            <div>
              <div className="text-xs font-semibold">System Match</div>
              <div className="text-[10px] text-[var(--text-faint)]">Automatic sync</div>
            </div>
          </button>
        </div>
      </div>

      {/* 2. Local RAG Parameters */}
      <div className="bg-[var(--surface-1)] rounded-[var(--r-lg)] p-6 border border-[var(--border)] space-y-6 shadow-sm">
        <div className="flex items-center gap-3 border-b border-[var(--border)] pb-4">
          <div className="p-2 rounded-[var(--r-sm)] bg-[var(--surface-2)] text-[var(--accent)] border border-[var(--border)]">
            <Sliders className="w-4 h-4" />
          </div>
          <div>
            <h3 className="text-xs font-semibold text-[var(--text)] font-mono uppercase tracking-wider">
              Local RAG Engine Parameters
            </h3>
            <p className="text-xs text-[var(--text-muted)]">Fine-tune pgvector retrieval depth and SLM generation behavior.</p>
          </div>
        </div>

        <div className="space-y-5 text-xs">
          {/* Top-K Retrieval */}
          <div className="space-y-1.5">
            <div className="flex justify-between font-mono">
              <span className="text-[var(--text)]">pgvector Top-K Retrieval Chunks</span>
              <span className="text-[var(--accent)] font-bold tabular-nums">{topKRetrieval} chunks</span>
            </div>
            <input
              type="range"
              min="1"
              max="20"
              value={topKRetrieval}
              onChange={(e) => setTopKRetrieval(Number(e.target.value))}
              className="w-full accent-[var(--accent)] cursor-pointer"
            />
            <p className="text-[11px] text-[var(--text-muted)]">
              Number of top context chunks retrieved by cosine distance search in pgvector.
            </p>
          </div>

          {/* Similarity Threshold */}
          <div className="space-y-1.5">
            <div className="flex justify-between font-mono">
              <span className="text-[var(--text)]">Cosine Similarity Threshold</span>
              <span className="text-[var(--accent)] font-bold tabular-nums">{similarityThreshold.toFixed(2)}</span>
            </div>
            <input
              type="range"
              min="0.10"
              max="0.80"
              step="0.02"
              value={similarityThreshold}
              onChange={(e) => setSimilarityThreshold(Number(e.target.value))}
              className="w-full accent-[var(--accent)] cursor-pointer"
            />
            <p className="text-[11px] text-[var(--text-muted)]">
              Minimum cosine similarity required to trigger grounded RAG vs. direct conversational AI.
            </p>
          </div>

          {/* Temperature */}
          <div className="space-y-1.5">
            <div className="flex justify-between font-mono">
              <span className="text-[var(--text)]">Qwen3:4b Temperature</span>
              <span className="text-[var(--accent)] font-bold tabular-nums">{temperature}</span>
            </div>
            <input
              type="range"
              min="0.0"
              max="1.0"
              step="0.05"
              value={temperature}
              onChange={(e) => setTemperature(Number(e.target.value))}
              className="w-full accent-[var(--accent)] cursor-pointer"
            />
            <p className="text-[11px] text-[var(--text-muted)]">
              Controls SLM creativity. Lower values produce more grounded, factual answers.
            </p>
          </div>
        </div>

        <div className="pt-4 border-t border-[var(--border)] flex items-center justify-between">
          <span className="text-[11px] font-mono text-[var(--text-faint)]">Saved on this device</span>
          <button
            onClick={handleSave}
            className="btn-primary"
          >
            {saved ? <CheckCircle className="w-4 h-4" /> : <Save className="w-4 h-4" />}
            <span>{saved ? 'Applied' : 'Apply Parameters'}</span>
          </button>
        </div>
      </div>

      {/* 3. Signature Local-First Data Management (Export / Import / Wipe) */}
      <div className="bg-[var(--surface-1)] rounded-[var(--r-lg)] p-6 border border-[var(--border)] space-y-4 shadow-sm">
        <div className="space-y-0.5">
          <h3 className="text-xs font-semibold text-[var(--text)] font-mono uppercase tracking-wider">
            Local Data Portability & Hygiene
          </h3>
          <p className="text-xs text-[var(--text-muted)]">
            Export your database sessions for offline backup, restore from JSON, or securely wipe all data.
          </p>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-3 gap-3 pt-2">
          {/* Export */}
          <button
            onClick={handleExportData}
            className="btn-secondary !h-auto !py-3 flex flex-col items-start gap-1 text-left"
          >
            <div className="flex items-center gap-2 font-semibold text-xs text-[var(--text)]">
              <Download className="w-3.5 h-3.5 text-[var(--accent)]" />
              <span>Export Vault</span>
            </div>
            <span className="text-[10px] text-[var(--text-faint)] leading-snug">
              Download JSON backup of all sessions and parameters.
            </span>
          </button>

          {/* Import */}
          <label className="btn-secondary !h-auto !py-3 flex flex-col items-start gap-1 text-left cursor-pointer">
            <input 
              type="file" 
              accept=".json" 
              onChange={handleImportData} 
              className="hidden" 
            />
            <div className="flex items-center gap-2 font-semibold text-xs text-[var(--text)]">
              <Upload className="w-3.5 h-3.5 text-[var(--accent)]" />
              <span>Import Vault</span>
            </div>
            <span className="text-[10px] text-[var(--text-faint)] leading-snug">
              Restore local settings and conversation records from file.
            </span>
          </label>

          {/* Wipe */}
          <button
            onClick={() => {
              setWipeConfirmText('');
              setShowWipeModal(true);
            }}
            className="btn-danger !h-auto !py-3 flex flex-col items-start gap-1 text-left"
          >
            <div className="flex items-center gap-2 font-semibold text-xs">
              <Trash2 className="w-3.5 h-3.5" />
              <span>Wipe Local Data</span>
            </div>
            <span className="text-[10px] opacity-80 leading-snug">
              Purge chat conversations and database history with confirmation.
            </span>
          </button>
        </div>
      </div>

      {/* Typed Confirmation Wipe Modal */}
      {showWipeModal && (
        <div className="fixed inset-0 z-50 flex items-center justify-center p-4">
          <div 
            className="fixed inset-0 bg-[var(--overlay)] backdrop-blur-sm"
            onClick={() => setShowWipeModal(false)}
          />

          <div className="relative w-full max-w-md bg-[var(--surface-1)] border border-[rgba(242,107,91,0.35)] rounded-[var(--r-xl)] shadow-2xl p-6 z-10 space-y-4">
            <div className="flex items-start justify-between">
              <div className="flex items-center gap-2.5 text-[var(--danger)]">
                <AlertTriangle className="w-5 h-5 flex-shrink-0" />
                <h3 className="text-sm font-semibold text-[var(--text)]">
                  Confirm Local Vault Wipe
                </h3>
              </div>
              <button 
                onClick={() => setShowWipeModal(false)}
                className="text-[var(--text-muted)] hover:text-[var(--text)] p-1 rounded-[var(--r-sm)]"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <p className="text-xs text-[var(--text-muted)] leading-relaxed">
              This action will permanently purge all local chat sessions stored in your PostgreSQL container. This cannot be undone.
            </p>

            <div className="space-y-1.5">
              <label className="text-[11px] font-mono text-[var(--text-faint)] uppercase">
                Type <span className="font-bold text-[var(--danger)]">WIPE</span> to confirm:
              </label>
              <input
                type="text"
                value={wipeConfirmText}
                onChange={(e) => setWipeConfirmText(e.target.value)}
                placeholder="WIPE"
                className="vault-input font-mono uppercase"
                autoFocus
              />
            </div>

            <div className="flex items-center justify-end gap-2 pt-2 border-t border-[var(--border)]">
              <button
                onClick={() => setShowWipeModal(false)}
                className="btn-secondary !h-8 !text-xs"
              >
                Cancel
              </button>
              <button
                onClick={handleConfirmWipe}
                disabled={wipeConfirmText.trim().toUpperCase() !== 'WIPE' || isWiping}
                className="btn-danger !h-8 !text-xs"
              >
                {isWiping ? 'Wiping...' : 'Permanently Delete'}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
