import React, { useState } from 'react';
import { Moon, Sun, Laptop, ChevronDown } from 'lucide-react';
import { useTheme } from '../context/ThemeContext';

export default function Header({ activeTab }) {
  const { theme, setTheme } = useTheme();
  const [themeDropdownOpen, setThemeDropdownOpen] = useState(false);

  const title = { studio: 'Chat', vault: 'Documents', settings: 'Settings' }[activeTab] || 'NOSave';
  const themeOptions = [
    { id: 'dark', label: 'Dark', icon: Moon },
    { id: 'light', label: 'Light', icon: Sun },
    { id: 'system', label: 'System', icon: Laptop },
  ];
  const CurrentIcon = (themeOptions.find((t) => t.id === theme) || themeOptions[2]).icon;

  return (
    <header className="h-14 px-6 bg-[var(--surface-1)] border-b border-[var(--border)] flex items-center justify-between relative z-10">
      <h2 className="text-sm font-medium text-[var(--text)] tracking-tight">{title}</h2>

      <div className="relative">
        <button
          onClick={() => setThemeDropdownOpen(!themeDropdownOpen)}
          className="flex items-center gap-1.5 px-2.5 py-1 rounded-[var(--r-md)] bg-[var(--surface-2)] hover:bg-[var(--surface-3)] border border-[var(--border)] text-xs text-[var(--text-muted)] hover:text-[var(--text)] transition-colors"
          title="Theme"
        >
          <CurrentIcon className="w-3.5 h-3.5" />
          <span className="capitalize text-xs">{theme}</span>
          <ChevronDown className="w-3 h-3 text-[var(--text-faint)]" />
        </button>
        {themeDropdownOpen && (
          <>
            <div className="fixed inset-0 z-20" onClick={() => setThemeDropdownOpen(false)} />
            <div className="absolute right-0 mt-1 w-32 bg-[var(--surface-2)] border border-[var(--border-strong)] rounded-[var(--r-md)] shadow-xl p-1 z-30 space-y-0.5 text-xs">
              {themeOptions.map(({ id, label, icon: Icon }) => (
                <button
                  key={id}
                  onClick={() => { setTheme(id); setThemeDropdownOpen(false); }}
                  className={`w-full flex items-center gap-2 px-2.5 py-1.5 rounded-[var(--r-sm)] text-left ${theme === id ? 'bg-[var(--surface-3)] text-[var(--accent)] font-medium' : 'text-[var(--text-muted)] hover:text-[var(--text)] hover:bg-[var(--surface-3)]'}`}
                >
                  <Icon className="w-3.5 h-3.5" /> {label}
                </button>
              ))}
            </div>
          </>
        )}
      </div>
    </header>
  );
}
