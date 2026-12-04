import React from 'react';
import { Cpu, Database, CheckCircle, ShieldCheck, HardDrive } from 'lucide-react';

export default function TelemetryView({ healthData }) {
  const present = healthData?.ollama?.required_models_present;
  const profile = healthData?.profile;
  const hw = healthData?.hardware;
  const models = [
    {
      name: healthData?.configured_models?.embedding || 'embedding model',
      role: 'Text Embedding (retrieval)',
      runtime: 'Local Ollama',
      dimension: 'auto',
      active: present?.embed ?? false,
    },
    {
      name: healthData?.configured_models?.slm || 'chat model',
      role: 'Answer Generation',
      runtime: 'Local Ollama',
      dimension: profile ? `${profile.context_window.toLocaleString()} ctx` : '',
      active: present?.chat ?? false,
    },
  ];

  const pgvectorActive = healthData?.database?.status === 'connected';

  return (
    <div className="flex-1 p-6 space-y-6 overflow-y-auto max-w-4xl mx-auto bg-[var(--bg)]">
      {/* Infrastructure Telemetry Overview */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        <div className="bg-[var(--surface-1)] rounded-[var(--r-lg)] p-5 border border-[var(--border)] space-y-3 shadow-sm">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2.5">
              <Database className="w-4 h-4 text-[var(--accent)]" />
              <h3 className="text-xs font-semibold text-[var(--text)] font-mono uppercase tracking-wider">
                Embedded SQLite + FTS5
              </h3>
            </div>
            <span className={`vault-badge ${pgvectorActive ? 'vault-badge-success' : 'vault-badge-neutral'}`}>
              {pgvectorActive ? 'ONLINE' : 'CONNECTING'}
            </span>
          </div>

          <div className="text-xs text-[var(--text-muted)] space-y-1 font-mono">
            <div>Hardware profile: <span className="text-[var(--text)]">{profile?.name || '—'}</span></div>
            <div>RAM: <span className="text-[var(--text)] tabular-nums">{hw?.ram_gb ? `${hw.ram_gb} GB` : '—'}</span></div>
            <div>CPU threads: <span className="text-[var(--text)] tabular-nums">{hw?.cpu_threads ?? '—'}</span></div>
            <div>Search: <span className="text-[var(--text)]">Cosine (numpy) + FTS5 keyword, fused (RRF)</span></div>
          </div>
        </div>

        <div className="bg-[var(--surface-1)] rounded-[var(--r-lg)] p-5 border border-[var(--border)] space-y-3 shadow-sm">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2.5">
              <HardDrive className="w-4 h-4 text-[var(--accent)]" />
              <h3 className="text-xs font-semibold text-[var(--text)] font-mono uppercase tracking-wider">
                Local Storage Vault
              </h3>
            </div>
            <span className="vault-badge vault-badge-accent">
              ISOLATED
            </span>
          </div>

          <div className="text-xs text-[var(--text-muted)] space-y-1 font-mono">
            <div>Upload Path: <span className="text-[var(--text)]">./data/uploads/</span></div>
            <div>Database File: <span className="text-[var(--text)]">./data/nosave.db</span></div>
            <div>Cloud Telemetry: <span className="text-[var(--success)]">0 Network Calls</span></div>
            <div>Authentication: <span className="text-[var(--text)]">None (Direct Workspace Access)</span></div>
          </div>
        </div>
      </div>

      {/* Model Roster */}
      <div className="bg-[var(--surface-1)] rounded-[var(--r-lg)] p-6 border border-[var(--border)] space-y-4 shadow-sm">
        <div className="flex items-center justify-between border-b border-[var(--border)] pb-3">
          <div className="flex items-center gap-2">
            <Cpu className="w-4 h-4 text-[var(--accent)]" />
            <h3 className="text-xs font-semibold text-[var(--text)] font-mono uppercase tracking-wider">
              Configured Local AI Models
            </h3>
          </div>
          <span className="text-[11px] font-mono text-[var(--text-muted)]">100% On-Device Ollama</span>
        </div>

        <div className="divide-y divide-[var(--border)]">
          {models.map((m, idx) => (
            <div key={idx} className="py-3.5 flex items-center justify-between text-xs">
              <div className="space-y-0.5">
                <div className="flex items-center gap-2">
                  <span className="font-mono font-semibold text-[var(--text)]">{m.name}</span>
                  <span className="px-1.5 py-0.5 rounded-[var(--r-sm)] bg-[var(--surface-2)] text-[10px] font-mono text-[var(--text-muted)] border border-[var(--border)]">
                    {m.runtime}
                  </span>
                </div>
                <div className="text-[var(--text-muted)] text-[11px]">{m.role}</div>
              </div>

              <div className="flex items-center gap-4">
                <span className="font-mono text-[11px] text-[var(--text-faint)] tabular-nums">{m.dimension}</span>
                <span className={`flex items-center gap-1 font-mono text-[11px] font-medium ${m.active ? 'text-[var(--success)]' : 'text-[var(--warning)]'}`}>
                  <CheckCircle className="w-3.5 h-3.5" /> {m.active ? 'Ready' : 'Not installed'}
                </span>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
