import React, { useState, useEffect, useRef } from 'react';
import { 
  Search, 
  Sparkles, 
  Database, 
  Cpu, 
  Settings, 
  Plus, 
  Moon, 
  Sun, 
  ShieldCheck, 
  MessageSquare,
  X,
  ArrowRight
} from 'lucide-react';
import { useTheme } from '../context/ThemeContext';

export default function CommandPalette({ 
  isOpen, 
  onClose, 
  onNavigate, 
  onNewChat, 
  sessions = [], 
  onSelectSession,
  onOpenAudit
}) {
  const [query, setQuery] = useState('');
  const [selectedIndex, setSelectedIndex] = useState(0);
  const inputRef = useRef(null);
  const { theme, setTheme } = useTheme();

  // Focus input when opened
  useEffect(() => {
    if (isOpen) {
      setQuery('');
      setSelectedIndex(0);
      setTimeout(() => inputRef.current?.focus(), 50);
    }
  }, [isOpen]);

  const navigationItems = [
    { id: 'studio', title: 'Go to Chat Studio', category: 'Navigation', icon: Sparkles, action: () => onNavigate('studio') },
    { id: 'vault', title: 'Go to Knowledge Vault', category: 'Navigation', icon: Database, action: () => onNavigate('vault') },
    { id: 'telemetry', title: 'Go to Model Telemetry', category: 'Navigation', icon: Cpu, action: () => onNavigate('telemetry') },
    { id: 'settings', title: 'Go to Configuration & Settings', category: 'Navigation', icon: Settings, action: () => onNavigate('settings') },
  ];

  const actionItems = [
    { id: 'new-chat', title: 'Start New Chat', category: 'Action', icon: Plus, action: () => { onNewChat(); onNavigate('studio'); } },
    { id: 'theme-toggle', title: `Switch Theme (Current: ${theme})`, category: 'Action', icon: theme === 'dark' ? Sun : Moon, action: () => setTheme(theme === 'dark' ? 'light' : theme === 'light' ? 'system' : 'dark') },
    { id: 'audit', title: 'Verify On-Device Privacy Architecture', category: 'Action', icon: ShieldCheck, action: () => onOpenAudit() },
  ];

  const sessionItems = sessions.map(s => ({
    id: `session-${s.id}`,
    title: s.title || 'Untitled Chat',
    category: 'Recent Chats',
    icon: MessageSquare,
    action: () => { onSelectSession(s.id); onNavigate('studio'); }
  }));

  const allItems = [...navigationItems, ...actionItems, ...sessionItems];

  const filteredItems = query.trim() === ''
    ? allItems
    : allItems.filter(item => 
        item.title.toLowerCase().includes(query.toLowerCase()) || 
        item.category.toLowerCase().includes(query.toLowerCase())
      );

  // Keyboard navigation
  useEffect(() => {
    const handleKeyDown = (e) => {
      if (!isOpen) return;

      if (e.key === 'ArrowDown') {
        e.preventDefault();
        setSelectedIndex(prev => (prev + 1) % (filteredItems.length || 1));
      } else if (e.key === 'ArrowUp') {
        e.preventDefault();
        setSelectedIndex(prev => (prev - 1 + (filteredItems.length || 1)) % (filteredItems.length || 1));
      } else if (e.key === 'Enter') {
        e.preventDefault();
        if (filteredItems[selectedIndex]) {
          filteredItems[selectedIndex].action();
          onClose();
        }
      } else if (e.key === 'Escape') {
        e.preventDefault();
        onClose();
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isOpen, filteredItems, selectedIndex, onClose]);

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center pt-24 p-4">
      {/* Backdrop */}
      <div 
        className="fixed inset-0 bg-[var(--overlay)] backdrop-blur-sm transition-opacity"
        onClick={onClose}
      />

      {/* Palette Container */}
      <div className="relative w-full max-w-xl bg-[var(--surface-1)] border border-[var(--border-strong)] rounded-[var(--r-xl)] shadow-2xl overflow-hidden z-10 flex flex-col max-h-[480px]">
        {/* Search Bar */}
        <div className="flex items-center gap-3 px-4 py-3.5 border-b border-[var(--border)]">
          <Search className="w-4 h-4 text-[var(--accent)] flex-shrink-0" />
          <input
            ref={inputRef}
            type="text"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setSelectedIndex(0);
            }}
            placeholder="Type a command or search recent chats..."
            className="flex-1 bg-transparent border-0 text-sm text-[var(--text)] placeholder-[var(--text-faint)] focus:outline-none"
          />
          <kbd className="hidden sm:inline-block px-1.5 py-0.5 rounded text-[10px] font-mono bg-[var(--surface-2)] text-[var(--text-muted)] border border-[var(--border)]">
            ESC
          </kbd>
        </div>

        {/* Results List */}
        <div className="flex-1 overflow-y-auto p-2 space-y-1">
          {filteredItems.length === 0 ? (
            <div className="py-8 text-center text-xs text-[var(--text-faint)] font-mono">
              No matching commands found.
            </div>
          ) : (
            filteredItems.map((item, idx) => {
              const isSelected = idx === selectedIndex;
              const Icon = item.icon;
              return (
                <div
                  key={item.id}
                  onClick={() => {
                    item.action();
                    onClose();
                  }}
                  onMouseEnter={() => setSelectedIndex(idx)}
                  className={`flex items-center justify-between px-3 py-2.5 rounded-[var(--r-md)] text-xs cursor-pointer transition-all ${
                    isSelected
                      ? 'bg-[var(--surface-2)] text-[var(--text)] border border-[var(--border-strong)]'
                      : 'text-[var(--text-muted)] hover:bg-[var(--surface-2)] hover:text-[var(--text)] border border-transparent'
                  }`}
                >
                  <div className="flex items-center gap-3 min-w-0">
                    <Icon className={`w-4 h-4 flex-shrink-0 ${isSelected ? 'text-[var(--accent)]' : 'text-[var(--text-muted)]'}`} />
                    <span className="truncate font-medium">{item.title}</span>
                  </div>
                  <div className="flex items-center gap-2 flex-shrink-0">
                    <span className="font-mono text-[10px] text-[var(--text-faint)] uppercase">
                      {item.category}
                    </span>
                    {isSelected && (
                      <ArrowRight className="w-3 h-3 text-[var(--accent)]" />
                    )}
                  </div>
                </div>
              );
            })
          )}
        </div>

        {/* Palette Footer */}
        <div className="px-4 py-2 border-t border-[var(--border)] bg-[var(--surface-2)] flex items-center justify-between text-[11px] font-mono text-[var(--text-faint)]">
          <div className="flex items-center gap-3">
            <span>↑↓ to navigate</span>
            <span>↵ to select</span>
          </div>
          <span>Local Only • 0 Network Calls</span>
        </div>
      </div>
    </div>
  );
}
