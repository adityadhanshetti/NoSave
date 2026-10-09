import React, { useState, useRef, useEffect } from 'react';
import { 
  Sparkles, 
  Database, 
  Cpu, 
  Settings, 
  Plus,
  MessageSquare,
  Trash2,
  HardDrive,
  PanelLeftClose,
  PanelLeftOpen,
  ShieldCheck,
  Search,
  X,
  Pencil,
  Check,
  MoreVertical,
  Clock,
  EyeOff,
  Flame
} from 'lucide-react';
import { useTheme } from '../context/ThemeContext';

function formatRelativeTime(dateString) {
  if (!dateString) return '';
  const date = new Date(dateString);
  const now = new Date();
  const diffMs = now - date;
  const diffMins = Math.floor(diffMs / 60000);
  const diffHours = Math.floor(diffMs / 3600000);
  const diffDays = Math.floor(diffMs / 86400000);

  if (diffMins < 1) return 'now';
  if (diffMins < 60) return `${diffMins}m`;
  if (diffHours < 24) return `${diffHours}h`;
  if (diffDays === 1) return '1d';
  if (diffDays < 7) return `${diffDays}d`;
  return date.toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
}

function groupSessionsByDate(sessions) {
  const groups = {
    today: [],
    yesterday: [],
    last7Days: [],
    older: []
  };

  const now = new Date();
  const todayStart = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const yesterdayStart = todayStart - 86400000;
  const last7DaysStart = todayStart - 7 * 86400000;

  sessions.forEach(session => {
    const time = session.updated_at ? new Date(session.updated_at).getTime() : 
                 (session.created_at ? new Date(session.created_at).getTime() : 0);

    if (time >= todayStart) {
      groups.today.push(session);
    } else if (time >= yesterdayStart) {
      groups.yesterday.push(session);
    } else if (time >= last7DaysStart) {
      groups.last7Days.push(session);
    } else {
      groups.older.push(session);
    }
  });

  return [
    { label: 'Today', key: 'today', items: groups.today },
    { label: 'Yesterday', key: 'yesterday', items: groups.yesterday },
    { label: 'Previous 7 Days', key: 'last7Days', items: groups.last7Days },
    { label: 'Older', key: 'older', items: groups.older },
  ].filter(g => g.items.length > 0);
}

export default function Sidebar({ 
  activeTab, 
  setActiveTab, 
  healthData,
  sessions = [],
  activeSessionId,
  onSelectSession,
  onNewChat,
  onDeleteSession,
  onRenameSession,
  documents = [],
  isCollapsed,
  onToggleCollapse,
  onOpenAudit,
  isTemporaryActive = false,
  hasActiveTemporarySession = false,
  onStartTemporaryChat,
  onEndTemporaryChat
}) {
  const { effectiveTheme } = useTheme();
  const fullLogoSrc = effectiveTheme === 'light' ? '/logo/nosave-logo-light.svg' : '/logo/nosave-logo-dark.svg';
  const markLogoSrc = '/logo/nosave-mark.svg';

  const [searchFilter, setSearchFilter] = useState('');
  const [editingSessionId, setEditingSessionId] = useState(null);
  const [editTitleValue, setEditTitleValue] = useState('');
  const [confirmDeleteId, setConfirmDeleteId] = useState(null);
  const editInputRef = useRef(null);

  const navItems = [
    { id: 'studio', label: 'Chat Studio', icon: Sparkles },
    { id: 'vault', label: 'Knowledge Vault', icon: Database, badge: 'pgvector' },
    { id: 'telemetry', label: 'Model Telemetry', icon: Cpu },
    { id: 'settings', label: 'Configuration', icon: Settings },
  ];

  const isPgvectorReady = healthData?.database?.pgvector_extension;
  const isOllamaConnected = healthData?.ollama?.status === 'connected';
  const isMac = typeof window !== 'undefined' && navigator.platform.toUpperCase().indexOf('MAC') >= 0;

  // Calculate local storage telemetry metrics
  const totalChunks = documents.reduce((sum, doc) => sum + (doc.chunks_count || 0), 0);
  const totalBytes = documents.reduce((sum, doc) => sum + (doc.file_size_bytes || 0), 0);
  const storageKB = (totalBytes / 1024).toFixed(1);

  // Focus rename input on start
  useEffect(() => {
    if (editingSessionId) {
      editInputRef.current?.focus();
      editInputRef.current?.select();
    }
  }, [editingSessionId]);

  const handleStartRename = (session, e) => {
    e?.stopPropagation();
    setConfirmDeleteId(null);
    setEditingSessionId(session.id);
    setEditTitleValue(session.title || '');
  };

  const handleSaveRename = (sessionId) => {
    if (editTitleValue.trim()) {
      onRenameSession?.(sessionId, editTitleValue.trim());
    }
    setEditingSessionId(null);
  };

  const handleCancelRename = () => {
    setEditingSessionId(null);
  };

  // Filter sessions
  const filteredSessions = searchFilter.trim() === ''
    ? sessions
    : sessions.filter(s => (s.title || 'Untitled Chat').toLowerCase().includes(searchFilter.toLowerCase()));

  const groupedSessions = groupSessionsByDate(filteredSessions);

  return (
    <aside 
      className={`${
        isCollapsed ? 'w-16' : 'w-64'
      } flex-shrink-0 flex flex-col bg-[var(--surface-1)] border-r border-[var(--border)] relative z-20 h-full transition-all duration-200 ease-in-out select-none`}
    >
      {/* Brand & Collapse Header */}
      <div className="h-14 px-3 border-b border-[var(--border)] flex items-center justify-between">
        {!isCollapsed ? (
          <div className="flex items-center gap-2 min-w-0">
            <img 
              src={fullLogoSrc} 
              alt="NoSave" 
              className="h-7 w-auto max-w-[125px] object-contain" 
            />
            <span className="px-1.5 py-0.5 text-[9px] font-mono bg-[var(--accent-soft)] text-[var(--accent)] rounded-[var(--r-sm)] font-bold tracking-wider">
              LOCAL
            </span>
          </div>
        ) : (
          <div className="flex items-center justify-center mx-auto">
            <img 
              src={markLogoSrc} 
              alt="NoSave" 
              className="w-7 h-7 rounded-[var(--r-sm)] shadow-sm object-contain" 
            />
          </div>
        )}

        {/* Toggle Collapse Button */}
        <button
          onClick={onToggleCollapse}
          className="p-1 rounded-[var(--r-sm)] text-[var(--text-muted)] hover:text-[var(--text)] hover:bg-[var(--surface-2)] transition-colors"
          title={isCollapsed ? 'Expand Sidebar' : 'Collapse Sidebar'}
        >
          {isCollapsed ? <PanelLeftOpen className="w-4 h-4" /> : <PanelLeftClose className="w-4 h-4" />}
        </button>
      </div>

      {/* New Chat Primary Action Button */}
      <div className="p-2.5 space-y-2">
        <button
          onClick={onNewChat}
          className={`w-full btn-primary ${isCollapsed ? '!px-0 !w-11 !h-9 mx-auto' : 'justify-between'}`}
          title={isCollapsed ? `New Chat (${isMac ? '⌘N' : 'Ctrl+N'})` : 'Start a new chat'}
        >
          <div className="flex items-center gap-2">
            <Plus className="w-4 h-4 flex-shrink-0" />
            {!isCollapsed && <span>New Chat</span>}
          </div>
          {!isCollapsed && (
            <kbd className="px-1.5 py-0.2 rounded text-[10px] font-mono bg-[var(--accent-ink)]/15 text-[var(--accent-ink)] font-normal border border-[var(--accent-ink)]/20">
              {isMac ? '⌘N' : 'Ctrl+N'}
            </kbd>
          )}
        </button>

        {/* Temporary Incognito Chat Button */}
        <button
          onClick={onStartTemporaryChat}
          className={`w-full flex items-center justify-between px-2.5 py-1.5 rounded-[var(--r-md)] text-xs transition-all ${
            isTemporaryActive
              ? 'bg-amber-500/15 text-amber-500 border border-amber-500/40 font-semibold shadow-xs'
              : hasActiveTemporarySession
              ? 'bg-amber-500/10 text-amber-500/90 hover:bg-amber-500/15 border border-amber-500/25'
              : 'text-[var(--text-muted)] hover:text-[var(--text)] hover:bg-[var(--surface-2)] border border-dashed border-[var(--border)]'
          } ${isCollapsed ? '!px-0 !w-11 !h-9 mx-auto justify-center' : ''}`}
          title={isCollapsed ? 'Temporary Chat (Incognito)' : 'Start an isolated zero-trace temporary session'}
        >
          <div className="flex items-center gap-2 min-w-0">
            <EyeOff className={`w-4 h-4 flex-shrink-0 ${isTemporaryActive || hasActiveTemporarySession ? 'text-amber-500' : 'text-[var(--text-muted)]'}`} />
            {!isCollapsed && (
              <span className="truncate">
                {hasActiveTemporarySession ? (isTemporaryActive ? 'Temporary Chat' : 'Resume Temp Chat') : 'Temporary Chat'}
              </span>
            )}
          </div>
          {!isCollapsed && (
            <div className="flex items-center gap-1.5 flex-shrink-0">
              {hasActiveTemporarySession ? (
                <>
                  <span className="w-1.5 h-1.5 rounded-full bg-amber-500 animate-pulse" title="Temporary session active" />
                  <span
                    onClick={(e) => {
                      e.stopPropagation();
                      onEndTemporaryChat?.();
                    }}
                    className="p-0.5 text-amber-500 hover:text-red-500 hover:bg-red-500/15 rounded cursor-pointer transition-colors"
                    title="End & Purge Temporary Chat"
                  >
                    <Flame className="w-3.5 h-3.5" />
                  </span>
                </>
              ) : (
                <span className="px-1.5 py-0.5 rounded text-[9px] font-mono font-bold bg-[var(--surface-2)] text-[var(--text-faint)] border border-[var(--border)]">
                  0-trace
                </span>
              )}
            </div>
          )}
        </button>

        {/* Search Conversations Input */}
        {!isCollapsed && sessions.length > 3 && (
          <div className="relative">
            <Search className="w-3.5 h-3.5 text-[var(--text-faint)] absolute left-2.5 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              type="text"
              value={searchFilter}
              onChange={(e) => setSearchFilter(e.target.value)}
              placeholder="Filter chats..."
              className="w-full bg-[var(--surface-2)] border border-[var(--border)] rounded-[var(--r-md)] pl-8 pr-7 py-1.5 text-[11px] font-sans text-[var(--text)] placeholder-[var(--text-faint)] focus:outline-none focus:border-[var(--accent)] focus:ring-1 focus:ring-[var(--accent-ring)] transition-all"
            />
            {searchFilter && (
              <button
                onClick={() => setSearchFilter('')}
                className="absolute right-2 top-1/2 -translate-y-1/2 text-[var(--text-faint)] hover:text-[var(--text)] p-0.5"
                title="Clear filter"
              >
                <X className="w-3 h-3" />
              </button>
            )}
          </div>
        )}
      </div>

      {/* Conversations Section (Categorized / Interactive) */}
      {!isCollapsed ? (
        <div className="flex-1 overflow-y-auto px-2 py-1 space-y-3">
          {sessions.length === 0 ? (
            <div className="px-3 py-8 text-center text-[11px] text-[var(--text-faint)] leading-relaxed">
              No local conversations.<br />Click New Chat to begin.
            </div>
          ) : filteredSessions.length === 0 ? (
            <div className="px-3 py-8 text-center space-y-2">
              <p className="text-[11px] text-[var(--text-faint)]">
                No chats matching &quot;{searchFilter}&quot;
              </p>
              <button
                onClick={() => setSearchFilter('')}
                className="text-[10px] font-mono text-[var(--accent)] hover:underline"
              >
                Clear filter
              </button>
            </div>
          ) : (
            groupedSessions.map(group => (
              <div key={group.key} className="space-y-1">
                {/* Temporal Group Header */}
                <div className="px-2 py-0.5 text-[10px] font-mono uppercase tracking-wider text-[var(--text-faint)] flex items-center justify-between font-semibold">
                  <span>{group.label}</span>
                  <span className="text-[var(--text-muted)] tabular-nums">{group.items.length}</span>
                </div>

                {/* Session Items in Group */}
                <div className="space-y-0.5">
                  {group.items.map(session => {
                    const isActive = activeTab === 'studio' && activeSessionId === session.id;
                    const isEditing = editingSessionId === session.id;
                    const isConfirmingDelete = confirmDeleteId === session.id;

                    return (
                      <div
                        key={session.id}
                        onClick={() => {
                          if (!isEditing && !isConfirmingDelete) {
                            onSelectSession(session.id);
                          }
                        }}
                        onDoubleClick={(e) => handleStartRename(session, e)}
                        className={`group relative flex items-center justify-between h-9 px-2 rounded-[var(--r-md)] text-xs cursor-pointer transition-all ${
                          isActive
                            ? 'bg-[var(--accent-soft)] text-[var(--text)] font-medium border-l-2 border-[var(--accent)] pl-2.5 shadow-sm'
                            : 'text-[var(--text-muted)] hover:text-[var(--text)] hover:bg-[var(--surface-2)]'
                        }`}
                        title={session.title || 'Untitled Chat'}
                      >
                        {isEditing ? (
                          /* Inline Rename Input */
                          <div 
                            className="flex items-center gap-1.5 w-full pr-1"
                            onClick={(e) => e.stopPropagation()}
                          >
                            <input
                              ref={editInputRef}
                              type="text"
                              value={editTitleValue}
                              onChange={(e) => setEditTitleValue(e.target.value)}
                              onKeyDown={(e) => {
                                if (e.key === 'Enter') handleSaveRename(session.id);
                                if (e.key === 'Escape') handleCancelRename();
                              }}
                              className="flex-1 bg-[var(--surface-1)] border border-[var(--accent)] rounded-[var(--r-sm)] px-2 py-0.5 text-xs text-[var(--text)] focus:outline-none focus:ring-1 focus:ring-[var(--accent)]"
                            />
                            <button
                              onClick={() => handleSaveRename(session.id)}
                              className="p-1 rounded text-[var(--accent)] hover:bg-[var(--surface-3)]"
                              title="Save title"
                            >
                              <Check className="w-3.5 h-3.5" />
                            </button>
                            <button
                              onClick={handleCancelRename}
                              className="p-1 rounded text-[var(--text-faint)] hover:text-[var(--text)] hover:bg-[var(--surface-3)]"
                              title="Cancel"
                            >
                              <X className="w-3.5 h-3.5" />
                            </button>
                          </div>
                        ) : isConfirmingDelete ? (
                          /* Inline Delete Confirmation */
                          <div 
                            className="flex items-center justify-between w-full px-1"
                            onClick={(e) => e.stopPropagation()}
                          >
                            <span className="text-[10px] font-mono text-[var(--danger)] font-semibold">
                              Delete chat?
                            </span>
                            <div className="flex items-center gap-1">
                              <button
                                onClick={() => {
                                  onDeleteSession(session.id);
                                  setConfirmDeleteId(null);
                                }}
                                className="px-1.5 py-0.5 rounded bg-[rgba(242,107,91,0.18)] text-[var(--danger)] hover:bg-[rgba(242,107,91,0.3)] text-[10px] font-mono font-bold"
                              >
                                Yes
                              </button>
                              <button
                                onClick={() => setConfirmDeleteId(null)}
                                className="px-1.5 py-0.5 rounded bg-[var(--surface-3)] text-[var(--text-muted)] hover:text-[var(--text)] text-[10px] font-mono"
                              >
                                No
                              </button>
                            </div>
                          </div>
                        ) : (
                          /* Standard Item View */
                          <>
                            <div className="flex items-center gap-2 min-w-0 flex-1 pr-1">
                              <MessageSquare className={`w-3.5 h-3.5 flex-shrink-0 ${isActive ? 'text-[var(--accent)]' : 'text-[var(--text-faint)]'}`} />
                              <span className="truncate text-xs">{session.title || 'Untitled Chat'}</span>
                            </div>

                            {/* Right Info & Actions on Hover */}
                            <div className="flex items-center gap-1 flex-shrink-0">
                              {/* Relative time indicator (hidden on hover) */}
                              <span className="group-hover:hidden text-[10px] font-mono text-[var(--text-faint)] tabular-nums">
                                {formatRelativeTime(session.updated_at || session.created_at)}
                              </span>

                              {/* Hover Action Buttons */}
                              <div className="hidden group-hover:flex items-center gap-0.5">
                                <button
                                  onClick={(e) => handleStartRename(session, e)}
                                  className="p-1 rounded text-[var(--text-faint)] hover:text-[var(--text)] hover:bg-[var(--surface-3)] transition-colors"
                                  title="Rename chat (Double click)"
                                >
                                  <Pencil className="w-3 h-3" />
                                </button>
                                <button
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    setConfirmDeleteId(session.id);
                                  }}
                                  className="p-1 rounded text-[var(--text-faint)] hover:text-[var(--danger)] hover:bg-[rgba(242,107,91,0.15)] transition-colors"
                                  title="Delete chat"
                                >
                                  <Trash2 className="w-3 h-3" />
                                </button>
                              </div>
                            </div>
                          </>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>
            ))
          )}
        </div>
      ) : (
        /* Collapsed Sidebar Rail with Floating Tooltips */
        <div className="flex-1 overflow-y-auto px-1 py-1 space-y-1">
          {sessions.slice(0, 7).map((session) => {
            const isActive = activeTab === 'studio' && activeSessionId === session.id;
            return (
              <div key={session.id} className="relative group flex justify-center">
                <button
                  onClick={() => onSelectSession(session.id)}
                  className={`w-11 h-9 rounded-[var(--r-md)] flex items-center justify-center transition-colors ${
                    isActive
                      ? 'bg-[var(--accent-soft)] text-[var(--accent)] border border-[rgba(184,242,91,0.3)]'
                      : 'text-[var(--text-muted)] hover:bg-[var(--surface-2)] hover:text-[var(--text)]'
                  }`}
                >
                  <MessageSquare className="w-4 h-4" />
                </button>

                {/* Floating Tooltip */}
                <div className="absolute left-14 top-1/2 -translate-y-1/2 z-50 pointer-events-none opacity-0 group-hover:opacity-100 transition-opacity bg-[var(--surface-2)] text-[var(--text)] text-[11px] font-sans px-2.5 py-1.5 rounded-[var(--r-md)] border border-[var(--border-strong)] shadow-xl whitespace-nowrap">
                  <div className="font-medium">{session.title || 'Untitled Chat'}</div>
                  <div className="text-[10px] font-mono text-[var(--text-faint)]">
                    {formatRelativeTime(session.updated_at || session.created_at)}
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Local Storage Meter (Signature Local-First Element) */}
      {!isCollapsed && (
        <div className="p-3 mx-2 mb-2 rounded-[var(--r-md)] bg-[var(--surface-2)] border border-[var(--border)] space-y-2 shadow-sm">
          <div className="flex items-center justify-between text-[11px] font-mono">
            <span className="text-[var(--text-muted)] flex items-center gap-1.5">
              <HardDrive className="w-3 h-3 text-[var(--accent)]" />
              <span>Local Storage</span>
            </span>
            <span className="text-[var(--text)] font-semibold tabular-nums">{storageKB} KB</span>
          </div>
          <div className="w-full h-1.5 rounded-full bg-[var(--surface-3)] overflow-hidden">
            <div 
              className="h-full bg-[var(--accent)] transition-all duration-300"
              style={{ width: `${Math.min(100, Math.max(8, documents.length * 15))}%` }}
            />
          </div>
          <div className="flex items-center justify-between text-[10px] font-mono text-[var(--text-faint)]">
            <span>{documents.length} docs indexed</span>
            <span>{totalChunks} chunks</span>
          </div>
        </div>
      )}

      {/* Navigation Links */}
      <div className="p-2 border-t border-[var(--border)] space-y-0.5">
        {navItems.map((item) => {
          const Icon = item.icon;
          const isActive = activeTab === item.id;
          return (
            <button
              key={item.id}
              onClick={() => setActiveTab(item.id)}
              className={`w-full flex items-center ${isCollapsed ? 'justify-center !px-0 h-9' : 'justify-between px-2.5 h-9'} rounded-[var(--r-md)] text-xs font-medium transition-all ${
                isActive
                  ? 'bg-[var(--surface-2)] text-[var(--accent)] font-semibold border border-[var(--border-strong)]'
                  : 'text-[var(--text-muted)] hover:text-[var(--text)] hover:bg-[var(--surface-2)]'
              }`}
              title={item.label}
            >
              <div className="flex items-center gap-2.5">
                <Icon className={`w-4 h-4 flex-shrink-0 ${isActive ? 'text-[var(--accent)]' : 'text-[var(--text-muted)]'}`} />
                {!isCollapsed && <span>{item.label}</span>}
              </div>
              {!isCollapsed && item.badge && (
                <span className="text-[9px] font-mono px-1.5 py-0.2 rounded bg-[var(--surface-3)] text-[var(--text-faint)]">
                  {item.badge}
                </span>
              )}
            </button>
          );
        })}
      </div>

      {/* Local Health Status Footer */}
      {!isCollapsed ? (
        <div className="p-3 border-t border-[var(--border)] bg-[var(--surface-2)] text-[11px] space-y-1.5">
          <div className="flex items-center justify-between font-mono text-[10px]">
            <span className="text-[var(--text-muted)]">PostgreSQL Vector</span>
            <span className="flex items-center gap-1.5">
              <span className={`w-1.5 h-1.5 rounded-full ${isPgvectorReady ? 'bg-[var(--success)]' : 'bg-[var(--warning)]'}`} />
              <span className={isPgvectorReady ? 'text-[var(--success)] font-medium' : 'text-[var(--warning)]'}>
                {isPgvectorReady ? 'READY' : 'WAITING'}
              </span>
            </span>
          </div>
          <div className="flex items-center justify-between font-mono text-[10px]">
            <span className="text-[var(--text-muted)]">Ollama Local</span>
            <span className="flex items-center gap-1.5">
              <span className={`w-1.5 h-1.5 rounded-full ${isOllamaConnected ? 'bg-[var(--success)]' : 'bg-[var(--danger)]'}`} />
              <span className={isOllamaConnected ? 'text-[var(--success)] font-medium' : 'text-[var(--danger)]'}>
                {isOllamaConnected ? 'ONLINE' : 'OFFLINE'}
              </span>
            </span>
          </div>
          <button 
            onClick={onOpenAudit}
            className="w-full pt-1 flex items-center justify-center gap-1 text-[10px] font-mono text-[var(--accent)] hover:underline cursor-pointer"
          >
            <ShieldCheck className="w-3 h-3" />
            <span>0 Cloud Calls • Audit</span>
          </button>
        </div>
      ) : (
        <div className="p-2 border-t border-[var(--border)] flex justify-center">
          <span 
            className={`w-2 h-2 rounded-full ${isPgvectorReady && isOllamaConnected ? 'bg-[var(--success)]' : 'bg-[var(--warning)]'}`} 
            title="System Ready"
          />
        </div>
      )}
    </aside>
  );
}
