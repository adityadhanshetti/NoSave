import { useState } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { CheckCircle2, Download, Cpu, MemoryStick, HardDrive, RefreshCw, AlertTriangle } from 'lucide-react';
import { startSetupDownload } from '../services/api';

const fmtGb = (n) => (n == null ? '?' : `${n} GB`);

export default function SetupScreen({ status, isChecking, onRecheck }) {
  const queryClient = useQueryClient();
  const [startError, setStartError] = useState('');
  const start = useMutation({
    mutationFn: startSetupDownload,
    onMutate: () => setStartError(''),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['setup'] }),
    onError: (e) => setStartError(e.message),
  });

  const { hardware, profile, models = [], ollama, download = {}, download_gb, free_disk_gb } = status;
  const running = download.state === 'running';
  const failed = download.state === 'error';
  const lowDisk = free_disk_gb != null && free_disk_gb < download_gb * 1.5;

  return (
    <div className="min-h-screen w-screen flex items-center justify-center vault-bg text-[var(--text)] font-sans p-6">
      <div className="w-full max-w-xl rounded-[var(--r-lg)] border border-[var(--border)] bg-[var(--surface-1)] shadow-xl p-7 space-y-6">
        <header className="space-y-1">
          <h1 className="text-xl font-medium tracking-tight">Set up NOSave</h1>
          <p className="text-[13px] text-[var(--text-muted)]">
            NOSave runs entirely on this computer. We checked your device and picked the AI models that fit it.
            Nothing is downloaded until you confirm.
          </p>
        </header>

        <section className="grid grid-cols-3 gap-3 text-xs">
          <div className="rounded-[var(--r-md)] bg-[var(--surface-2)] border border-[var(--border)] p-3">
            <MemoryStick className="w-4 h-4 mb-1 text-[var(--accent)]" />
            <div className="font-medium">{hardware?.ram_gb ? `${hardware.ram_gb} GB` : 'Unknown'}</div>
            <div className="text-[var(--text-faint)]">Memory (RAM)</div>
          </div>
          <div className="rounded-[var(--r-md)] bg-[var(--surface-2)] border border-[var(--border)] p-3">
            <Cpu className="w-4 h-4 mb-1 text-[var(--accent)]" />
            <div className="font-medium">{hardware?.cpu_threads} threads</div>
            <div className="text-[var(--text-faint)]">Processor</div>
          </div>
          <div className="rounded-[var(--r-md)] bg-[var(--surface-2)] border border-[var(--border)] p-3">
            <HardDrive className="w-4 h-4 mb-1 text-[var(--accent)]" />
            <div className="font-medium">{fmtGb(free_disk_gb)}</div>
            <div className="text-[var(--text-faint)]">Free disk space</div>
          </div>
        </section>

        {!ollama?.installed ? (
          <section className="rounded-[var(--r-md)] border border-[var(--warning)] p-4 space-y-3 text-[13px]">
            <div className="flex items-center gap-2 font-medium">
              <AlertTriangle className="w-4 h-4 text-[var(--warning)]" /> Ollama (the local AI engine) is needed
            </div>
            <p className="text-[var(--text-muted)]">
              Install it once from the official site, then come back and press “Check again”.
            </p>
            <div className="flex gap-2">
              <a className="btn-primary" href="https://ollama.com/download" target="_blank" rel="noopener noreferrer">
                <Download className="w-4 h-4" /> Get Ollama
              </a>
              <button className="btn-secondary" onClick={onRecheck} disabled={isChecking}>
                <RefreshCw className={`w-4 h-4 ${isChecking ? 'animate-spin' : ''}`} /> Check again
              </button>
            </div>
          </section>
        ) : (
          <>
            <section className="space-y-2">
              <div className="text-xs text-[var(--text-faint)]">
                Recommended for this device ({profile?.name})
              </div>
              {models.map((m) => (
                <div key={m.name} className="flex items-center justify-between rounded-[var(--r-md)] bg-[var(--surface-2)] border border-[var(--border)] px-3 py-2.5 text-[13px]">
                  <div>
                    <div className="font-medium">{m.role}</div>
                    <div className="text-xs text-[var(--text-faint)]">{m.name}</div>
                  </div>
                  {m.installed ? (
                    <span className="flex items-center gap-1 text-xs text-[var(--success)]"><CheckCircle2 className="w-4 h-4" /> Installed</span>
                  ) : (
                    <span className="text-xs text-[var(--text-muted)]">{fmtGb(m.size_gb)}</span>
                  )}
                </div>
              ))}
            </section>

            {running ? (
              <section className="space-y-2" aria-live="polite">
                <div className="flex justify-between text-xs text-[var(--text-muted)]">
                  <span>Downloading {download.current}…</span>
                  <span className="tabular-nums">{Math.round(download.percent || 0)}%</span>
                </div>
                <div className="h-2 rounded-full bg-[var(--surface-3)] overflow-hidden">
                  <div className="h-full bg-[var(--accent)] transition-all duration-500" style={{ width: `${download.percent || 0}%` }} />
                </div>
                <p className="text-xs text-[var(--text-faint)]">{download.detail} — keep this window open.</p>
              </section>
            ) : (
              <section className="space-y-3">
                {lowDisk && (
                  <p className="text-xs text-[var(--warning)]">
                    Only {fmtGb(free_disk_gb)} free; the download needs about {fmtGb(download_gb)}. Free some space first.
                  </p>
                )}
                {(failed || startError) && (
                  <p className="text-xs text-[var(--danger)]">{startError || download.error}</p>
                )}
                <button className="btn-primary w-full" onClick={() => start.mutate()} disabled={start.isPending || lowDisk}>
                  <Download className="w-4 h-4" />
                  {failed ? 'Retry download' : `Download ${fmtGb(download_gb)} and continue`}
                </button>
              </section>
            )}
          </>
        )}
      </div>
    </div>
  );
}
