import React, { useState, useEffect, useRef } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import Sidebar from './components/Sidebar';
import Header from './components/Header';
import QueryStudio from './components/QueryStudio';
import KnowledgeVault from './components/KnowledgeVault';
import TelemetryView from './components/TelemetryView';
import SettingsView from './components/SettingsView';
import CommandPalette from './components/CommandPalette';
import OnDeviceModal from './components/OnDeviceModal';
import { ThemeProvider } from './context/ThemeContext';
import { 
  getHealth, 
  getDocuments, 
  getDocumentDetails, 
  deleteDocument, 
  ingestFile, 
  getChatSessions, 
  createChatSession, 
  getChatSession, 
  deleteChatSession,
  updateChatSession,
  createTemporaryChatSession,
  getTemporaryChatSession,
  deleteTemporaryChatSession
} from './services/api';

function AppContent() {
  const [activeTab, setActiveTab] = useState('studio');
  const [activeSessionId, setActiveSessionId] = useState(() => {
    try {
      return localStorage.getItem('nosave_active_session_id') || null;
    } catch {
      return null;
    }
  });
  const activeSessionIdRef = useRef(null);
  activeSessionIdRef.current = activeSessionId;
  const [activeTemporarySession, setActiveTemporarySession] = useState(null);
  const [isTemporaryMode, setIsTemporaryMode] = useState(false);
  const [isSidebarCollapsed, setIsSidebarCollapsed] = useState(false);
  const [isCommandPaletteOpen, setIsCommandPaletteOpen] = useState(false);
  const [isOnDeviceModalOpen, setIsOnDeviceModalOpen] = useState(false);
  const queryClient = useQueryClient();

  // Persist active session in localStorage
  useEffect(() => {
    try {
      if (activeSessionId) {
        localStorage.setItem('nosave_active_session_id', activeSessionId);
      } else {
        localStorage.removeItem('nosave_active_session_id');
      }
    } catch {
      // Ignore in private browsing mode
    }
  }, [activeSessionId]);

  // Global Shortcuts: Cmd+K / Ctrl+K (Command Palette), Cmd+N / Ctrl+N (New Chat)
  useEffect(() => {
    const handleKeyDown = (e) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setIsCommandPaletteOpen(prev => !prev);
      }
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'n' && !e.shiftKey) {
        e.preventDefault();
        createChatMutation.mutate();
        setActiveTab('studio');
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, []);

  // 1. PostgreSQL Chat Sessions Query
  const { 
    data: sessions = [], 
    isSuccess: isSessionsSuccess,
    refetch: refetchSessions 
  } = useQuery({
    queryKey: ['chats'],
    queryFn: getChatSessions,
  });

  // Synchronize active session once sessions are loaded from database (NEVER auto-create on reload)
  useEffect(() => {
    if (!isSessionsSuccess) return;

    if (sessions.length > 0) {
      // Validate that saved activeSessionId exists in database
      const sessionExists = sessions.some(s => s.id === activeSessionId);
      if (!activeSessionId || !sessionExists) {
        setActiveSessionId(sessions[0].id);
      }
    } else {
      setActiveSessionId(null);
    }
  }, [isSessionsSuccess, sessions]);

  // 2. Active Session Messages Query
  const { 
    data: activeSessionData,
    refetch: refetchActiveSession 
  } = useQuery({
    queryKey: ['chat', activeSessionId],
    queryFn: () => getChatSession(activeSessionId),
    enabled: !!activeSessionId && !isTemporaryMode,
  });

  const tempSessId = activeTemporarySession?.id || activeTemporarySession?.session_id || null;
  const tempSessToken = activeTemporarySession?.token || activeTemporarySession?.session_token || null;

  const isValidTempSess = Boolean(tempSessId && tempSessId !== 'undefined' && tempSessId !== 'null' && isTemporaryMode);

  // 2b. Temporary Chat Session Query (Zero Permanent Storage)
  const { 
    data: tempChatData,
    refetch: refetchTempChat 
  } = useQuery({
    queryKey: ['temp-chat', tempSessId],
    queryFn: () => {
      if (!tempSessId || tempSessId === 'undefined' || tempSessId === 'null') {
        return Promise.resolve(null);
      }
      return getTemporaryChatSession(tempSessId, tempSessToken);
    },
    enabled: isValidTempSess,
    refetchInterval: isValidTempSess ? 12000 : false,
  });

  // Temporary Chat Handlers
  const handleStartTemporaryChat = async () => {
    try {
      const session = await createTemporaryChatSession(30);
      const normalized = {
        ...session,
        id: session.id || session.session_id,
        session_id: session.id || session.session_id,
        token: session.token || session.session_token,
        session_token: session.token || session.session_token
      };
      setActiveTemporarySession(normalized);
      setIsTemporaryMode(true);
      setActiveTab('studio');
    } catch (err) {
      alert('Failed to start temporary chat: ' + err.message);
    }
  };

  const handleEndTemporaryChat = async () => {
    if (!activeTemporarySession) return;
    const sessId = activeTemporarySession.id || activeTemporarySession.session_id;
    const token = activeTemporarySession.token || activeTemporarySession.session_token;
    try {
      if (sessId) {
        await deleteTemporaryChatSession(sessId, token);
      }
    } catch (err) {
      console.warn('Error deleting temporary session:', err);
    } finally {
      setActiveTemporarySession(null);
      setIsTemporaryMode(false);
      if (sessId) {
        queryClient.removeQueries({ queryKey: ['temp-chat', sessId] });
      }
      if (!activeSessionId && sessions.length > 0) {
        setActiveSessionId(sessions[0].id);
      }
    }
  };

  const handleToggleTemporaryMode = () => {
    if (activeTemporarySession) {
      setIsTemporaryMode(true);
      setActiveTab('studio');
    } else {
      handleStartTemporaryChat();
    }
  };

  // 3. Create Session Mutation (Optimistic cache update to prevent race conditions)
  const createChatMutation = useMutation({
    mutationFn: () => createChatSession('New Chat'),
    onSuccess: (newSession) => {
      // Optimistically insert new session at top of list
      queryClient.setQueryData(['chats'], (old = []) => [newSession, ...old.filter(s => s.id !== newSession.id)]);
      // Pre-seed empty messages list for the new session
      queryClient.setQueryData(['chat', newSession.id], { ...newSession, messages: [] });
      setIsTemporaryMode(false);
      setActiveSessionId(newSession.id);
      setActiveTab('studio');
      // Invalidate to synchronize with PostgreSQL database
      queryClient.invalidateQueries({ queryKey: ['chats'] });
    },
    onError: (err) => {
      alert('Failed to create chat in database: ' + err.message);
    }
  });

  // 4. Delete Session Mutation
  const deleteChatMutation = useMutation({
    mutationFn: (id) => deleteChatSession(id),
    onSuccess: (_, deletedId) => {
      queryClient.setQueryData(['chats'], (old = []) => old.filter(s => s.id !== deletedId));
      if (activeSessionId === deletedId) {
        const remaining = sessions.filter(s => s.id !== deletedId);
        setActiveSessionId(remaining[0]?.id || null);
      }
      queryClient.invalidateQueries({ queryKey: ['chats'] });
    },
    onError: (err) => {
      alert('Failed to delete chat from database: ' + err.message);
    }
  });

  // 5. Rename Session Mutation
  const renameChatMutation = useMutation({
    mutationFn: ({ id, title }) => updateChatSession(id, title),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['chats'] });
    },
    onError: (err) => {
      alert('Failed to rename chat in database: ' + err.message);
    }
  });

  const handleNewChat = () => {
    setIsTemporaryMode(false);
    createChatMutation.mutate();
  };

  const handleSelectSession = (id) => {
    setIsTemporaryMode(false);
    setActiveSessionId(id);
    setActiveTab('studio');
  };

  const handleDeleteSession = (id) => {
    deleteChatMutation.mutate(id);
  };

  const handleRenameSession = (id, newTitle) => {
    if (!newTitle || !newTitle.trim()) return;
    renameChatMutation.mutate({ id, title: newTitle.trim() });
  };

  const handleConversationUpdated = (newSessionId, wasNewChat = false) => {
    // Never yank the user away from the chat they are looking at when a background answer finishes.
    if (newSessionId && wasNewChat && activeSessionIdRef.current == null) {
      setActiveSessionId(newSessionId);
    }
    queryClient.invalidateQueries({ queryKey: ['chats'] });
    const targetId = newSessionId || activeSessionIdRef.current;
    if (targetId) {
      queryClient.invalidateQueries({ queryKey: ['chat', targetId] });
    }
  };

  // 5. Health Telemetry Query (Auto-refetches every 10s)
  const { 
    data: healthData, 
    refetch: refetchHealth, 
    isFetching: isFetchingHealth 
  } = useQuery({
    queryKey: ['health'],
    queryFn: getHealth,
    refetchInterval: 10000,
  });

  // 6. Documents Query
  const { 
    data: documents = [], 
    isLoading: isLoadingDocs, 
    refetch: refetchDocs,
    isFetching: isFetchingDocs 
  } = useQuery({
    queryKey: ['documents'],
    queryFn: getDocuments,
  });

  // 7. Ingestion State & Handler with Real-Time Percentage Tracking
  const [uploadState, setUploadState] = useState(null);

  const handleUploadFile = async (file) => {
    if (!file) return;
    setUploadState({
      isUploading: true,
      progress: 0,
      loadedBytes: 0,
      totalBytes: file.size,
      fileName: file.name,
      fileSize: file.size,
      phase: 'uploading'
    });

    try {
      const result = await ingestFile(file, (percent, loaded, total) => {
        setUploadState(prev => {
          if (!prev) return prev;
          return {
            ...prev,
            progress: percent,
            loadedBytes: loaded || 0,
            totalBytes: total || file.size,
            phase: percent >= 100 ? 'processing' : 'uploading'
          };
        });
      });

      setUploadState(prev => prev ? { ...prev, progress: 100, phase: 'done' } : null);
      queryClient.invalidateQueries({ queryKey: ['documents'] });
      queryClient.invalidateQueries({ queryKey: ['health'] });
      setTimeout(() => {
        setUploadState(null);
      }, 1600);
      return result;
    } catch (err) {
      setUploadState(prev => prev ? { ...prev, phase: 'error', error: err.message } : null);
      alert('File ingestion failed: ' + err.message);
      setTimeout(() => {
        setUploadState(null);
      }, 3000);
      throw err;
    }
  };

  // 8. Delete Document Mutation
  const deleteMutation = useMutation({
    mutationFn: deleteDocument,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['documents'] });
    },
    onError: (err) => {
      alert('Delete failed: ' + err.message);
    },
  });

  // Wipe All Data Handler
  const handleWipeAllData = async () => {
    for (const session of sessions) {
      await deleteChatSession(session.id);
    }
    queryClient.invalidateQueries({ queryKey: ['chats'] });
    createChatMutation.mutate();
  };

  const handleRefreshAll = () => {
    refetchHealth();
    refetchDocs();
    refetchSessions();
    if (activeSessionId) refetchActiveSession();
  };

  return (
    <div className="flex h-screen w-screen overflow-hidden vault-bg text-[var(--text)] font-sans select-none">
      {/* Slim Sidebar with Collapsible State */}
      <Sidebar 
        activeTab={activeTab} 
        setActiveTab={setActiveTab} 
        healthData={healthData}
        sessions={sessions}
        activeSessionId={activeSessionId}
        onSelectSession={handleSelectSession}
        onNewChat={handleNewChat}
        onDeleteSession={handleDeleteSession}
        onRenameSession={handleRenameSession}
        documents={documents}
        isCollapsed={isSidebarCollapsed}
        onToggleCollapse={() => setIsSidebarCollapsed(!isSidebarCollapsed)}
        onOpenAudit={() => setIsOnDeviceModalOpen(true)}
        isTemporaryActive={isTemporaryMode}
        hasActiveTemporarySession={!!activeTemporarySession}
        onStartTemporaryChat={handleToggleTemporaryMode}
        onEndTemporaryChat={handleEndTemporaryChat}
      />

      {/* Main Content Arena */}
      <div className="flex-1 flex flex-col min-w-0 relative z-10 h-full">
        <Header 
          activeTab={activeTab} 
          healthData={healthData}
          isRefetching={isFetchingHealth || isFetchingDocs}
          onRefresh={handleRefreshAll}
          onOpenCommandPalette={() => setIsCommandPaletteOpen(true)}
          onOpenAudit={() => setIsOnDeviceModalOpen(true)}
        />

        {/* View Switcher */}
        <main className="flex-1 flex overflow-hidden">
          {/* Kept mounted (just hidden) so a running answer and the draft survive tab switches */}
          <div className={activeTab === 'studio' ? 'flex flex-1 min-w-0 overflow-hidden' : 'hidden'}>
            <QueryStudio
              sessionId={isTemporaryMode ? tempSessId : activeSessionId}
              sessionMessages={isTemporaryMode ? (tempChatData?.messages || []) : (activeSessionData?.messages || [])}
              onConversationUpdated={handleConversationUpdated}
              documents={documents}
              onNavigateToVault={() => setActiveTab('vault')}
              isTemporary={isTemporaryMode}
              temporarySession={activeTemporarySession}
              temporaryData={tempChatData}
              onEndTemporaryChat={handleEndTemporaryChat}
              onTemporaryUpdated={refetchTempChat}
            />
          </div>

          {activeTab === 'vault' && (
            <KnowledgeVault 
              documents={documents}
              isLoadingDocs={isLoadingDocs}
              onUploadFile={handleUploadFile}
              isUploading={!!uploadState?.isUploading}
              uploadState={uploadState}
              onDeleteDocument={deleteMutation.mutateAsync}
              onFetchDocDetails={getDocumentDetails}
            />
          )}

          {activeTab === 'telemetry' && (
            <TelemetryView healthData={healthData} />
          )}

          {activeTab === 'settings' && (
            <SettingsView 
              onWipeAllData={handleWipeAllData}
              sessions={sessions}
              documents={documents}
            />
          )}
        </main>
      </div>

      {/* Command Palette (Cmd/Ctrl + K) */}
      <CommandPalette
        isOpen={isCommandPaletteOpen}
        onClose={() => setIsCommandPaletteOpen(false)}
        onNavigate={(tab) => setActiveTab(tab)}
        onNewChat={handleNewChat}
        sessions={sessions}
        onSelectSession={handleSelectSession}
        onOpenAudit={() => setIsOnDeviceModalOpen(true)}
      />

      {/* On-Device Architecture Verification Modal */}
      <OnDeviceModal
        isOpen={isOnDeviceModalOpen}
        onClose={() => setIsOnDeviceModalOpen(false)}
        healthData={healthData}
        documents={documents}
        sessions={sessions}
      />
    </div>
  );
}

export default function App() {
  return (
    <ThemeProvider>
      <AppContent />
    </ThemeProvider>
  );
}