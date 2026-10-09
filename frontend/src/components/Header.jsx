import React, { useState } from 'react';
import { 
  RefreshCw, 
  Search, 
  Moon, 
  Sun, 
  Laptop, 
  ShieldCheck, 
  ChevronDown 
} from 'lucide-react';
import { useTheme } from '../context/ThemeContext';

export default function Header({ 
  activeTab, 
  healthData, 
  isRefetching, 
  onRefresh, 
  onOpenCommandPalette,
  onOpenAudit 
}) {
  const { theme, effectiveTheme, setTheme } = useTheme();
  const [themeDropdownOpen, setThemeDropdownOpen] = useState(false);

  const getTabTitle = () => {
    switch (activeTab) {
      case 'studio': return 'Chat Studio';
      case 'vault': return 'Knowledge Vault';
      case 'telemetry': return 'Model Telemetry';
      case 'settings': return 'Configuration & Settings';
      default: return 'Quiet Vault';
    }
  };

  const isMac = typeof window !== 'undefined' && navigator.platform.toUpperCase().indexOf('MAC') >= 0;

  return (
    <header className="h-14 px-6 bg-[var(--surface-1)] border-b border-[var(--border)] flex items-center justify-between relative z-10">
      {/* Left: Tab Title & Breadcrumb */}
      <div className="flex items-center gap-3">
        <div className="flex items-center gap-2 text-xs font-mono text-[var(--text-muted)]">
          <span className="text-[var(--text-faint)]">vault</span>
          <span className="text-[var(--text-faint)]">/</span>
          <span className="text-[var(--text)] font-medium capitalize">{activeTab}</span>
        </div>
        <div className="h-3.5 w-px bg-[var(--border)]" />
        <h2 className="text-sm font-semibold text-[var(--text)] tracking-tight">
          {getTabTitle()}
        </h2>
      </div>

      {/* Right Controls */}
      <div className="flex items-center gap-2.5">
        {/* On-Device Status Chip (Signature Local-First Element) */}
        <button
          onClick={onOpenAudit}
          className="flex items-center gap-2 px-2.5 py-1 rounded-[var(--r-pill)] bg-[var(--surface-2)] hover:bg-[var(--surface-3)] border border-[var(--border)] text-[11px] font-mono text-[var(--text)] transition-colors cursor-pointer group"
          title="Click to view privacy architecture audit"
        >
          <span className="w-1.5 h-1.5 rounded-full bg-[var(--success)] flex-shrink-0" />
          <span className="font-semibold tracking-wider text-[10px]">ON DEVICE · 0 NETWORK CALLS</span>
        </button>

        {/* Command Palette Trigger */}
        <button
          onClick={onOpenCommandPalette}
          className="flex items-center gap-2 px-2.5 py-1 rounded-[var(--r-md)] bg-[var(--surface-2)] hover:bg-[var(--surface-3)] border border-[var(--border)] text-xs text-[var(--text-muted)] hover:text-[var(--text)] transition-colors"
          title="Open Command Palette"
        >
          <Search className="w-3.5 h-3.5 text-[var(--accent)]" />
          <span className="hidden md:inline text-[11px] font-mono text-[var(--text-faint)]">Search</span>
          <kbd className="hidden sm:inline-block px-1 py-0.2 rounded text-[10px] font-mono bg-[var(--surface-3)] text-[var(--text-muted)] border border-[var(--border)]">
            {isMac ? '⌘K' : 'Ctrl+K'}
          </kbd>
        </button>

        {/* Theme Selector Popover */}
        <div className="relative">
          <button
            onClick={() => setThemeDropdownOpen(!themeDropdownOpen)}
            className="flex items-center gap-1.5 px-2.5 py-1 rounded-[var(--r-md)] bg-[var(--surface-2)] hover:bg-[var(--surface-3)] border border-[var(--border)] text-xs text-[var(--text-muted)] hover:text-[var(--text)] transition-colors"
            title="Theme Selection"
          >
            {theme === 'dark' ? <Moon className="w-3.5 h-3.5" /> : theme === 'light' ? <Sun className="w-3.5 h-3.5" /> : <Laptop className="w-3.5 h-3.5" />}
            <span className="capitalize font-mono text-[11px]">{theme}</span>
            <ChevronDown className="w-3 h-3 text-[var(--text-faint)]" />
          </button>

          {themeDropdownOpen && (
            <>
              <div 
                className="fixed inset-0 z-20" 
                onClick={() => setThemeDropdownOpen(false)} 
              />
              <div className="absolute right-0 mt-1 w-32 bg-[var(--surface-2)] border border-[var(--border-strong)] rounded-[var(--r-md)] shadow-xl p-1 z-30 space-y-0.5 text-xs">
                <button
                  onClick={() => { setTheme('dark'); setThemeDropdownOpen(false); }}
                  className={`w-full flex items-center gap-2 px-2.5 py-1.5 rounded-[var(--r-sm)] text-left ${theme === 'dark' ? 'bg-[var(--surface-3)] text-[var(--accent)] font-semibold' : 'text-[var(--text-muted)] hover:text-[var(--text)] hover:bg-[var(--surface-3)]'}`}
                >
                  <Moon className="w-3.5 h-3.5" /> Dark
                </button>
                <button
                  onClick={() => { setTheme('light'); setThemeDropdownOpen(false); }}
                  className={`w-full flex items-center gap-2 px-2.5 py-1.5 rounded-[var(--r-sm)] text-left ${theme === 'light' ? 'bg-[var(--surface-3)] text-[var(--accent)] font-semibold' : 'text-[var(--text-muted)] hover:text-[var(--text)] hover:bg-[var(--surface-3)]'}`}
                >
                  <Sun className="w-3.5 h-3.5" /> Light
                </button>
                <button
                  onClick={() => { setTheme('system'); setThemeDropdownOpen(false); }}
                  className={`w-full flex items-center gap-2 px-2.5 py-1.5 rounded-[var(--r-sm)] text-left ${theme === 'system' ? 'bg-[var(--surface-3)] text-[var(--accent)] font-semibold' : 'text-[var(--text-muted)] hover:text-[var(--text)] hover:bg-[var(--surface-3)]'}`}
                >
                  <Laptop className="w-3.5 h-3.5" /> System
                </button>
              </div>
            </>
          )}
        </div>

        {/* Sync Button */}
        <button
          onClick={onRefresh}
          disabled={isRefetching}
          className="flex items-center gap-1.5 px-2.5 py-1 rounded-[var(--r-md)] bg-[var(--surface-2)] hover:bg-[var(--surface-3)] border border-[var(--border)] text-xs text-[var(--text-muted)] hover:text-[var(--text)] transition-colors disabled:opacity-50"
          title="Sync local database state"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${isRefetching ? 'animate-spin text-[var(--accent)]' : ''}`} />
          <span className="font-mono text-[11px]">Sync</span>
        </button>
      </div>
    </header>
  );
}
