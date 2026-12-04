import React, { useState, useRef, useEffect } from 'react';
import { 
  ArrowUp, 
  Layers, 
  Copy, 
  Check, 
  X,
  User,
  Bot,
  ShieldCheck,
  Plus,
  Cpu,
  Zap,
  BarChart2,
  EyeOff,
  Flame,
  Paperclip,
  FileText,
  BookOpen,
  BookX,
  Globe,
  ExternalLink
} from 'lucide-react';
import { streamQueryText, streamTemporaryQueryText, uploadTemporaryFile } from '../services/api';
import MarkdownRenderer from './MarkdownRenderer';
import ThinkingBlock, { splitThinking } from './ThinkingBlock';
import { 
  STARTER_PROMPTS, 
  INPUT_PLACEHOLDER_PROMPT, 
  PRIVACY_PROMISE_NOTICE 
} from '../constants/prompts';

export default function QueryStudio({ 
  sessionId,
  sessionMessages = [],
  onConversationUpdated,
  documents = [],
  onNavigateToVault,
  isTemporary = false,
  temporarySession = null,
  temporaryData = null,
  onEndTemporaryChat,
  onTemporaryUpdated
}) {
  const [inputText, setInputText] = useState('');
  const [selectedDocId, setSelectedDocId] = useState('');
  const [useDocuments, setUseDocuments] = useState(true);
  const [useWeb, setUseWeb] = useState(false);
  const [copiedIdx, setCopiedIdx] = useState(null);
  const [tempUploadState, setTempUploadState] = useState(null); // { isUploading, progress, fileName, error }

  // Transient streaming state, kept per chat so a running answer survives leaving and revisiting the chat
  const [liveStreams, setLiveStreams] = useState({});
  const [aliases, setAliases] = useState({}); // real session id -> key the stream was started under (new chats start as '__new__')
  const viewKey = sessionId || '__new__';
  const liveKey = liveStreams[viewKey] ? viewKey : (aliases[viewKey] || viewKey);
  const liveStreamMsg = liveStreams[liveKey] || null;
  const isStreamingActive = !!liveStreamMsg;

  // Ephemeral document upload handler for temporary chats
  const handleTempFileUpload = async (e) => {
    const file = e.target.files?.[0];
    const tempId = temporarySession?.id || temporarySession?.session_id;
    const tempToken = temporarySession?.token || temporarySession?.session_token;
    if (!file || !tempId) return;
    setTempUploadState({ isUploading: true, progress: 0, fileName: file.name });
    try {
      await uploadTemporaryFile(
        tempId,
        file,
        tempToken,
        (percent) => {
          setTempUploadState(prev => prev ? { ...prev, progress: percent } : null);
        }
      );
      setTempUploadState(null);
      onTemporaryUpdated?.();
    } catch (err) {
      setTempUploadState({ isUploading: false, error: err.message, fileName: file.name });
      setTimeout(() => setTempUploadState(null), 3500);
    }
  };

  // Inspected source modal/drawer & Context Window Inspector
  const [inspectedSource, setInspectedSource] = useState(null);
  const [selectedContextWindow, setSelectedContextWindow] = useState(null);
  const messagesEndRef = useRef(null);
  const textareaRef = useRef(null);

  // Combine PostgreSQL messages with live transient streaming tokens
  const displayMessages = liveStreamMsg 
    ? [...sessionMessages, liveStreamMsg.user, liveStreamMsg.assistant]
    : sessionMessages;

  // Derive latest context window metrics for active chat session
  const latestContextWindow = [...displayMessages]
    .reverse()
    .find((m) => m?.context_window && m.context_window.used_tokens !== undefined)
    ?.context_window;

  // Real-time token estimation including user's live typing in the input box
  const typingEstimatedTokens = inputText ? Math.ceil(inputText.trim().length / 3.8) : 0;
  const maxTokens = latestContextWindow?.max_tokens || 8192;
  const baselineSystemTokens = 372;
  const currentBaseTokens = latestContextWindow 
    ? latestContextWindow.used_tokens 
    : (displayMessages.length > 0 
        ? baselineSystemTokens + Math.ceil(displayMessages.reduce((sum, m) => sum + (m.content?.length || 0), 0) / 3.8)
        : baselineSystemTokens);

  const liveContextTokens = Math.min(maxTokens, currentBaseTokens + typingEstimatedTokens);
  const liveUsagePercentage = Math.round((liveContextTokens / maxTokens) * 1000) / 10;
  const isCurrentlyCompacted = latestContextWindow?.was_compacted || false;

  const activeContextSnapshot = latestContextWindow ? {
    ...latestContextWindow,
    used_tokens: liveContextTokens,
    headroom_tokens: Math.max(0, maxTokens - liveContextTokens),
    usage_percentage: liveUsagePercentage,
    query_tokens: (latestContextWindow.query_tokens || 0) + typingEstimatedTokens
  } : {
    max_tokens: 8192,
    used_tokens: liveContextTokens,
    headroom_tokens: Math.max(0, 8192 - liveContextTokens),
    usage_percentage: liveUsagePercentage,
    system_tokens: baselineSystemTokens,
    retrieval_tokens: 0,
    history_tokens: Math.max(0, currentBaseTokens - baselineSystemTokens),
    query_tokens: typingEstimatedTokens,
    history_turns: displayMessages.length,
    sources_count: 0,
    was_compacted: false,
    threshold_tokens: 8192,
    compaction: {
      was_compacted: false,
      reason: null,
      tokens_saved: 0,
      turns_compacted: 0,
      chunks_pruned: 0
    }
  };

  // Reset input, attachments, transient state, and focus prompt on session change
  useEffect(() => {
    setInputText('');
    setInspectedSource(null);
    setSelectedContextWindow(null);
    setTimeout(() => textareaRef.current?.focus(), 50);
  }, [sessionId]);

  // Auto-scroll to bottom only when there are messages
  useEffect(() => {
    if (displayMessages.length > 0) {
      messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
    }
  }, [displayMessages.length, isStreamingActive, liveStreamMsg?.assistant?.content]);

  // Copy assistant response
  const handleCopy = (text, idx) => {
    navigator.clipboard.writeText(text);
    setCopiedIdx(idx);
    setTimeout(() => setCopiedIdx(null), 2000);
  };

  // Submit text query with streaming
  const handleTextSubmit = async (e) => {
    e?.preventDefault();
    if (isStreamingActive || !inputText.trim()) return;

    const currentText = inputText.trim();
    setInputText('');

    // Create transient optimistic messages during live generation
    const transientUser = {
      role: 'user',
      content: currentText,
      modality: 'text',
      timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
    };

    const transientAssistant = {
      role: 'assistant',
      content: '',
      sources: [],
      route: '',
      latency: 0,
      isStreaming: true,
      timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
    };

    const streamKey = sessionId || '__new__';
    const startedAsNewChat = !sessionId;
    const setLiveStreamMsg = (next) => setLiveStreams((all) => {
      const value = typeof next === 'function' ? next(all[streamKey] || null) : next;
      if (!value) {
        const rest = { ...all };
        delete rest[streamKey];
        setAliases((a) => Object.fromEntries(Object.entries(a).filter(([, v]) => v !== streamKey)));
        return rest;
      }
      return { ...all, [streamKey]: value };
    });
    setLiveStreamMsg({ user: transientUser, assistant: transientAssistant });

    let accumulatedContent = '';
    let currentActiveSessionId = sessionId;

    const activeUseDocs = useDocuments && selectedDocId !== 'none';
    const effectiveDocId = activeUseDocs ? (selectedDocId || null) : 'none';

    const tempId = temporarySession?.id || temporarySession?.session_id;
    const tempToken = temporarySession?.token || temporarySession?.session_token;

    if (isTemporary && tempId) {
      await streamTemporaryQueryText({
        sessionId: tempId,
        sessionToken: tempToken,
        query: currentText,
        documentId: effectiveDocId,
        useDocuments: activeUseDocs,
        onMeta: (meta) => {
          setLiveStreamMsg((prev) => prev ? {
            ...prev,
            assistant: {
              ...prev.assistant,
              sources: meta.sources || [],
              route: meta.route || '',
              confidence: meta.confidence || 0,
              context_window: meta.context_window || null
            }
          } : null);
        },
        onToken: (token) => {
          accumulatedContent += token;
          setLiveStreamMsg((prev) => prev ? {
            ...prev,
            assistant: {
              ...prev.assistant,
              content: accumulatedContent
            }
          } : null);
        },
        onDone: () => {
          setLiveStreamMsg(null);
          onTemporaryUpdated?.();
        },
        onError: (errMsg) => {
          setLiveStreamMsg(null);
          alert('Temporary query failed: ' + errMsg);
          onTemporaryUpdated?.();
        }
      });
      return;
    }

    await streamQueryText({
      query: currentText,
      sessionId: sessionId,
      documentId: effectiveDocId,
      useDocuments: activeUseDocs,
      useWeb: useWeb && !isTemporary,
      onMeta: (meta) => {
        if (meta?.session_id) {
          currentActiveSessionId = meta.session_id;
          if (startedAsNewChat) setAliases((a) => ({ ...a, [meta.session_id]: streamKey }));
        }
        setLiveStreamMsg((prev) => prev ? {
          ...prev,
          assistant: {
            ...prev.assistant,
            sources: meta.sources || [],
            route: meta.route || '',
            confidence: meta.confidence || 0,
            web: meta.web || null,
            context_window: meta.context_window || null
          }
        } : null);
      },
      onToken: (token) => {
        accumulatedContent += token;
        setLiveStreamMsg((prev) => prev ? {
          ...prev,
          assistant: {
            ...prev.assistant,
            content: accumulatedContent
          }
        } : null);
      },
      onDone: (done) => {
        setLiveStreamMsg((prev) => prev ? { ...prev, assistant: { ...prev.assistant, provider: done?.provider } } : null);
        setLiveStreamMsg(null);
        onConversationUpdated?.(currentActiveSessionId, startedAsNewChat);
      },
      onError: (errMsg) => {
        setLiveStreamMsg(null);
        alert('Query failed: ' + errMsg);
        onConversationUpdated?.(currentActiveSessionId, startedAsNewChat);
      }
    });
  };



  return (
    <div className="flex-1 flex overflow-hidden relative bg-[var(--bg)]">
      {/* Central Chat Arena */}
      <div className="flex-1 flex flex-col min-w-0 h-full">
        {/* Temporary Incognito Session Banner */}
        {isTemporary && (
          <div className="bg-amber-500/10 border-b border-amber-500/25 px-4 md:px-8 py-2.5 flex items-center justify-between text-xs text-amber-500 flex-shrink-0 animate-in fade-in duration-200">
            <div className="flex items-center gap-2.5 min-w-0">
              <div className="w-6 h-6 rounded-full bg-amber-500/20 flex items-center justify-center flex-shrink-0">
                <EyeOff className="w-3.5 h-3.5 text-amber-500" />
              </div>
              <div className="min-w-0">
                <div className="flex items-center gap-2">
                  <span className="font-bold tracking-tight">Temporary Chat Active</span>
                  <span className="text-[9px] font-mono px-1.5 py-0.2 rounded bg-amber-500/20 font-semibold uppercase">
                    Zero-Trace
                  </span>
                </div>
                <p className="text-[11px] text-amber-500/80 truncate hidden sm:block">
                  Completely isolated session. Messages, uploaded files, and embeddings are never permanently saved.
                </p>
              </div>
            </div>

            <div className="flex items-center gap-3 flex-shrink-0">
              {temporaryData?.expires_at && (
                <span className="text-[11px] font-mono text-amber-500/80 hidden md:inline">
                  TTL: {Math.max(1, Math.round((new Date(temporaryData.expires_at) - new Date()) / 60000))}m remaining
                </span>
              )}
              <button
                type="button"
                onClick={onEndTemporaryChat}
                className="px-3 py-1 bg-amber-500/20 hover:bg-amber-500/30 text-amber-300 hover:text-amber-200 font-semibold rounded-[var(--r-md)] text-xs flex items-center gap-1.5 border border-amber-500/35 transition-all cursor-pointer shadow-xs"
                title="End session and purge all temporary files & messages immediately"
              >
                <Flame className="w-3.5 h-3.5 text-amber-400" />
                <span>End & Purge Chat</span>
              </button>
            </div>
          </div>
        )}

        {/* Messages Feed */}
        <div className="flex-1 overflow-y-auto px-4 md:px-12 py-6 space-y-6">
          {displayMessages.length === 0 ? (
            isTemporary ? (
              <div className="h-full flex flex-col items-center justify-center text-center p-6 max-w-xl mx-auto vault-ambient-glow">
                <div className="w-14 h-14 rounded-full bg-amber-500/15 border border-amber-500/30 flex items-center justify-center mb-4 shadow-md text-amber-500">
                  <EyeOff className="w-7 h-7" />
                </div>

                <h2 className="font-display text-3xl md:text-4xl text-[var(--text)] tracking-tight mb-2">
                  Temporary Incognito Session
                </h2>
                <p className="text-xs text-[var(--text-muted)] leading-relaxed max-w-md mb-6">
                  Zero permanent traces. Supported documents and queries run in local isolated memory and are purged automatically when ended.
                </p>

                <div className="grid grid-cols-3 gap-2.5 w-full text-center mb-6">
                  <div className="p-3 rounded-[var(--r-md)] bg-[var(--surface-1)] border border-[var(--border)]">
                    <div className="text-[11px] font-semibold text-amber-500 mb-0.5">Zero Storage</div>
                    <div className="text-[10px] text-[var(--text-muted)]">No DB or disk traces</div>
                  </div>
                  <div className="p-3 rounded-[var(--r-md)] bg-[var(--surface-1)] border border-[var(--border)]">
                    <div className="text-[11px] font-semibold text-amber-500 mb-0.5">Isolated RAM</div>
                    <div className="text-[10px] text-[var(--text-muted)]">Ephemeral in-memory RAG</div>
                  </div>
                  <div className="p-3 rounded-[var(--r-md)] bg-[var(--surface-1)] border border-[var(--border)]">
                    <div className="text-[11px] font-semibold text-amber-500 mb-0.5">Auto-Purge</div>
                    <div className="text-[10px] text-[var(--text-muted)]">Wiped on Exit or TTL</div>
                  </div>
                </div>
              </div>
            ) : (
            <div className="h-full flex flex-col items-center justify-center text-center p-6 max-w-xl mx-auto vault-ambient-glow">
              <img 
                src="/logo/nosave-mark.svg" 
                alt="NoSave" 
                className="w-12 h-12 rounded-[var(--r-md)] mb-4 shadow-md object-contain" 
              />

              <h2 className="font-display text-3xl md:text-4xl text-[var(--text)] tracking-tight mb-2">
                Nothing leaves this device.
              </h2>
              <p className="text-xs text-[var(--text-muted)] leading-relaxed max-w-md mb-8">
                Your conversations, files, and vectors are embedded locally via Ollama and stored in an embedded SQLite file on this device.
              </p>

              <div className="grid grid-cols-2 gap-2.5 w-full text-left mb-6">
                {STARTER_PROMPTS.map((p, idx) => (
                  <button
                    key={idx}
                    onClick={() => {
                      setInputText(p.desc);
                      textareaRef.current?.focus();
                    }}
                    className="p-3.5 rounded-[var(--r-md)] bg-[var(--surface-1)] border border-[var(--border)] hover:border-[var(--border-strong)] hover:bg-[var(--surface-2)] text-left transition-all group"
                  >
                    <div className="text-xs font-semibold text-[var(--text)] group-hover:text-[var(--accent)] transition-colors">
                      {p.title}
                    </div>
                    <div className="text-[11px] text-[var(--text-muted)] mt-1 leading-snug line-clamp-2">
                      {p.desc}
                    </div>
                  </button>
                ))}
              </div>

              {documents.length === 0 && onNavigateToVault && (
                <button
                  onClick={onNavigateToVault}
                  className="btn-secondary !text-xs"
                >
                  <Plus className="w-3.5 h-3.5 text-[var(--accent)]" />
                  <span>Index your first document</span>
                </button>
              )}
            </div>
          )
          ) : (
            displayMessages.map((msg, idx) => {
              const isUser = msg.role === 'user';
              return (
                <div
                  key={msg.id || idx}
                  className={`flex gap-3 max-w-3xl mx-auto ${isUser ? 'justify-end' : 'justify-start'}`}
                >
                  {!isUser && (
                    <div className="w-7 h-7 rounded-[var(--r-sm)] bg-[var(--surface-2)] border border-[var(--border)] flex items-center justify-center flex-shrink-0 mt-0.5 text-[var(--accent)]">
                      <Bot className="w-3.5 h-3.5" />
                    </div>
                  )}

                  <div className={`space-y-1.5 max-w-[85%] ${isUser ? 'items-end' : 'items-start'}`}>
                    {/* Header info */}
                    <div className={`flex items-center gap-2 text-[10px] font-mono text-[var(--text-faint)] flex-wrap ${isUser ? 'justify-end' : 'justify-start'}`}>
                      <span>{isUser ? 'You' : (msg.provider === 'colibri' ? 'Colibri (Local)' : 'Ollama (Local)')}</span>
                      {msg.route && (
                        <span className={`vault-badge !text-[9px] ${
                          msg.route.includes('rag') ? 'vault-badge-accent' :
                          msg.route.includes('no_docs') ? 'bg-[var(--surface-3)] text-[var(--text-muted)] border border-[var(--border)]' :
                          'vault-badge-accent'
                        }`}>
                          {msg.route === 'rag_plus_web' ? 'Docs + Web' :
                           msg.route === 'web_search' ? 'Web Search' :
                           msg.route.includes('rag') ? 'Grounded RAG' : 
                           msg.route.includes('no_docs') ? 'Direct AI (No Docs)' : 
                           'Direct AI'}
                        </span>
                      )}
                      {msg.web && (msg.web.query_sent || msg.web.blocked || msg.web.error) && (
                        <span
                          className={`vault-badge !text-[9px] ${msg.web.used ? 'vault-badge-success' : 'bg-[rgba(235,160,50,0.15)] text-[#EBA032] border-[rgba(235,160,50,0.3)]'}`}
                          title={msg.web.reason || msg.web.error || `Only this sanitized query left your device: "${msg.web.query_sent}"`}
                        >
                          <Globe className="w-2.5 h-2.5 inline mr-1" />
                          {msg.web.used
                            ? `Web: ${msg.web.provider}${msg.web.cached ? ' (cached)' : ''}`
                            : (msg.web.blocked ? 'Web blocked (private data)' : 'Web unavailable')}
                          {msg.web.pii_removed && Object.keys(msg.web.pii_removed).length > 0 && ' · PII removed'}
                        </span>
                      )}
                      {msg.confidence !== undefined && msg.confidence > 0 && (
                        <span className={`vault-badge !text-[9px] ${
                          msg.confidence >= 0.65 ? 'vault-badge-success' : 
                          msg.confidence >= 0.40 ? 'bg-[rgba(235,160,50,0.15)] text-[#EBA032] border-[rgba(235,160,50,0.3)]' : 
                          'bg-[var(--surface-3)] text-[var(--text-muted)]'
                        }`}>
                          {msg.confidence >= 0.65 ? `High Confidence (${Math.round(msg.confidence * 100)}%)` :
                           msg.confidence >= 0.40 ? `Match (${Math.round(msg.confidence * 100)}%)` :
                           `General AI`}
                        </span>
                      )}
                      {/* Context Window Usage Badge */}
                      {!isUser && msg.context_window && msg.context_window.used_tokens !== undefined && (
                        <button
                          type="button"
                          onClick={() => {
                            setSelectedContextWindow(msg.context_window);
                            setInspectedSource(null);
                          }}
                          className={`flex items-center gap-1.5 px-2 py-0.5 rounded-[var(--r-sm)] border text-[9px] font-mono transition-all hover:scale-[1.02] cursor-pointer ${
                            msg.context_window.was_compacted
                              ? 'bg-[rgba(168,85,247,0.12)] text-purple-700 dark:text-purple-300 border-[rgba(168,85,247,0.35)]'
                              : msg.context_window.usage_percentage >= 75
                              ? 'bg-[rgba(239,68,68,0.12)] text-red-700 dark:text-red-300 border-[rgba(239,68,68,0.35)]'
                              : msg.context_window.usage_percentage >= 50
                              ? 'bg-[rgba(235,160,50,0.12)] text-amber-700 dark:text-amber-300 border-[rgba(235,160,50,0.35)]'
                              : 'bg-[rgba(34,197,94,0.12)] text-emerald-700 dark:text-emerald-300 border-[rgba(34,197,94,0.3)]'
                          }`}
                          title="Click to inspect Context Window and compaction breakdown"
                        >
                          <Cpu className="w-2.5 h-2.5" />
                          <span>
                            Ctx: {msg.context_window.used_tokens.toLocaleString()} / {msg.context_window.max_tokens.toLocaleString()} ({msg.context_window.usage_percentage}%)
                          </span>
                        </button>
                      )}
                      {/* Compaction status badge if compaction occurred */}
                      {!isUser && msg.context_window?.was_compacted && (
                        <button
                          type="button"
                          onClick={() => {
                            setSelectedContextWindow(msg.context_window);
                            setInspectedSource(null);
                          }}
                          className="flex items-center gap-1 px-1.5 py-0.5 rounded-[var(--r-sm)] bg-[rgba(168,85,247,0.15)] text-purple-700 dark:text-purple-200 border border-[rgba(168,85,247,0.4)] text-[9px] font-mono hover:scale-[1.02] cursor-pointer"
                          title={`Context Compaction Active: Saved ${msg.context_window.compaction?.tokens_saved?.toLocaleString() || 0} tokens`}
                        >
                          <Zap className="w-2.5 h-2.5 text-purple-600 dark:text-purple-400" />
                          <span>Compacted (-{msg.context_window.compaction?.tokens_saved?.toLocaleString() || 0} tok)</span>
                        </button>
                      )}
                      {msg.latency ? <span className="tabular-nums">• {msg.latency}s</span> : null}
                    </div>

                    {/* Bubble Content */}
                    <div className={`text-[13.5px] leading-relaxed relative group ${
                      isUser
                        ? 'px-4 py-2.5 bg-[var(--surface-2)] text-[var(--text)] border border-[var(--border)] rounded-[18px_18px_6px_18px]'
                        : 'py-1 text-[var(--text)]'
                    }`}>
                      {isUser ? (
                        <div className="whitespace-pre-wrap font-sans">
                          {msg.content}
                        </div>
                      ) : (
                        (() => {
                          const parts = splitThinking(msg.content, !!msg.isStreaming);
                          return (
                            <div>
                              <ThinkingBlock active={!!msg.isStreaming && !parts.answer} />
                              {parts.answer && <MarkdownRenderer content={parts.answer} />}
                              {msg.isStreaming && !parts.thinkingActive && (
                                <span className="stream-caret" />
                              )}
                            </div>
                          );
                        })()
                      )}

                      {/* Copy response action */}
                      {!isUser && msg.content && !msg.isStreaming && (
                        <button
                          onClick={() => handleCopy(splitThinking(msg.content).answer || msg.content, idx)}
                          className="absolute top-3 right-3 opacity-0 group-hover:opacity-100 p-1 rounded-[var(--r-sm)] hover:bg-[var(--surface-2)] text-[var(--text-muted)] hover:text-[var(--text)] transition-all"
                          title="Copy response"
                        >
                          {copiedIdx === idx ? <Check className="w-3.5 h-3.5 text-[var(--success)]" /> : <Copy className="w-3.5 h-3.5" />}
                        </button>
                      )}
                    </div>

                    {/* Source Citations for Grounded Responses */}
                    {!isUser && msg.sources && msg.sources.length > 0 && (
                      <div className="p-3 rounded-[var(--r-md)] bg-[var(--surface-2)] border border-[var(--border)] space-y-2 text-[11px] font-mono">
                        <div className="text-[var(--text-faint)] flex items-center gap-1.5 text-[10px] uppercase tracking-wider font-semibold">
                          <Layers className="w-3.5 h-3.5 text-[var(--accent)]" />
                          <span>Sources ({msg.sources.length})</span>
                        </div>
                        <div className="flex flex-wrap gap-1.5">
                          {msg.sources.map((src, sIdx) => (
                            src.chunk_type === 'web' ? (
                              <a
                                key={sIdx}
                                href={src.url || src.metadata?.url}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="px-2 py-1 rounded-[var(--r-sm)] bg-[var(--surface-1)] hover:bg-[var(--surface-3)] text-[10px] text-[var(--text)] flex items-center gap-1.5 transition-colors border border-[var(--border)]"
                                title={src.title || src.filename}
                              >
                                <span className="text-[var(--accent)] font-bold">{src.metadata?.web_id || 'W'}</span>
                                <span className="truncate max-w-[160px]">{src.filename}</span>
                                <ExternalLink className="w-3 h-3 text-[var(--text-muted)]" />
                              </a>
                            ) : (
                            <button
                              key={sIdx}
                              onClick={() => {
                                setInspectedSource(src);
                                setSelectedContextWindow(null);
                              }}
                              className="px-2 py-1 rounded-[var(--r-sm)] bg-[var(--surface-1)] hover:bg-[var(--surface-3)] text-[10px] text-[var(--text)] flex items-center gap-1.5 transition-colors border border-[var(--border)]"
                            >
                              <span className="text-[var(--accent)] font-bold">#{sIdx + 1}</span>
                              <span className="truncate max-w-[130px]">{src.filename}</span>
                              {(src.confidence_score !== undefined || src.cosine_score !== undefined) && (
                                <span className="text-[var(--text-muted)] tabular-nums">
                                  ({Math.round((src.confidence_score ?? src.cosine_score) * 100)}%)
                                </span>
                              )}
                            </button>
                            )
                          ))}
                        </div>
                      </div>
                    )}
                  </div>

                  {isUser && (
                    <div className="w-7 h-7 rounded-[var(--r-sm)] bg-[var(--surface-2)] border border-[var(--border)] flex items-center justify-center flex-shrink-0 mt-0.5 text-[var(--text-muted)]">
                      <User className="w-3.5 h-3.5" />
                    </div>
                  )}
                </div>
              );
            })
          )}
          <div ref={messagesEndRef} />
        </div>

        {/* Input Dock (Modern AI Chat bar) */}
        <div className="composer-wrap p-4 md:px-12 pb-5 w-full mx-auto" style={{ maxWidth: 'var(--composer-max)' }}>
          <div className="bg-[var(--surface-1)] rounded-[var(--r-lg)] border border-[var(--border-strong)] p-2 shadow-lg focus-within:border-[var(--accent)] transition-all overflow-hidden relative">
            {/* Live Context Window Meter Bar along top edge of chat bar */}
            <div className="h-1 w-full bg-[var(--surface-3)] overflow-hidden flex -mt-2 -mx-2 mb-2 rounded-t-[var(--r-lg)]" title={`Live context usage: ${liveContextTokens} / ${maxTokens} (${liveUsagePercentage}%)`}>
              <div 
                style={{ width: `${Math.min(100, liveUsagePercentage)}%` }} 
                className={`h-full transition-all duration-300 ${
                  isCurrentlyCompacted ? 'bg-purple-500' :
                  liveUsagePercentage >= 95 ? 'bg-red-500' :
                  liveUsagePercentage >= 75 ? 'bg-amber-500' :
                  'bg-[var(--accent)]'
                }`}
              />
            </div>

            {/* Ephemeral Document Upload / Active File Indicator */}
            {isTemporary && temporaryData?.documents && temporaryData.documents.length > 0 && (
              <div className="flex flex-wrap items-center gap-1.5 px-2 py-1 mb-1.5 rounded-[var(--r-sm)] bg-amber-500/10 border border-amber-500/20 text-[10px] font-mono text-amber-500">
                <span className="font-semibold flex items-center gap-1">
                  <FileText className="w-3 h-3" /> Ephemeral Docs:
                </span>
                {temporaryData.documents.map(d => (
                  <span key={d.id} className="bg-amber-500/20 px-1.5 py-0.5 rounded text-amber-400">
                    {d.filename} ({d.chunks_count} chunks)
                  </span>
                ))}
              </div>
            )}

            {/* Temporary upload in-progress or error bar */}
            {tempUploadState && (
              <div className="flex items-center justify-between px-2.5 py-1 mb-1.5 rounded-[var(--r-sm)] bg-[var(--surface-2)] border border-[var(--border)] text-[10px] font-mono">
                <div className="flex items-center gap-2 truncate">
                  <FileText className="w-3.5 h-3.5 text-[var(--accent)]" />
                  <span className="truncate">{tempUploadState.fileName}</span>
                  {tempUploadState.isUploading && (
                    <span className="text-[var(--accent)] font-semibold">{tempUploadState.progress}%</span>
                  )}
                  {tempUploadState.error && (
                    <span className="text-red-500 font-semibold">{tempUploadState.error}</span>
                  )}
                </div>
              </div>
            )}

            {/* Direct Model / Documents Disabled Indicator */}
            {(!useDocuments || selectedDocId === 'none') && (
              <div className="flex items-center justify-between px-2.5 py-1 mb-1.5 rounded-[var(--r-sm)] bg-[var(--surface-2)] text-[var(--text-muted)] border border-[var(--border)] text-[10px] font-mono">
                <div className="flex items-center gap-1.5 truncate">
                  <BookX className="w-3.5 h-3.5 text-amber-500/80 flex-shrink-0" />
                  <span className="truncate">
                    <strong>Direct Model Mode:</strong> Uploaded documents will not be searched or cited for this prompt.
                  </span>
                </div>
                <button
                  type="button"
                  onClick={() => {
                    setUseDocuments(true);
                    setSelectedDocId('');
                  }}
                  className="ml-2 text-[var(--accent)] hover:underline font-semibold flex-shrink-0 cursor-pointer"
                >
                  Enable Docs
                </button>
              </div>
            )}

            <form onSubmit={handleTextSubmit} className="flex flex-col gap-1.5">
              <textarea
                ref={textareaRef}
                value={inputText}
                onChange={(e) => setInputText(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !e.shiftKey) {
                    e.preventDefault();
                    handleTextSubmit(e);
                  }
                }}
                placeholder={INPUT_PLACEHOLDER_PROMPT}
                rows={1}
                disabled={isStreamingActive}
                className="w-full bg-transparent border-0 px-2.5 py-1 text-xs text-[var(--text)] placeholder-[var(--text-faint)] focus:outline-none resize-none max-h-32 leading-relaxed"
              />

              <div className="flex items-center justify-between pt-1 border-t border-[var(--border)]">
                {/* Left tools: Ephemeral Doc, Use Docs Toggle, Filter Document */}
                <div className="flex items-center gap-1.5 text-[var(--text-muted)]">
                  {/* Ephemeral Document Upload Button (Temporary Chat Only) */}
                  {isTemporary && (
                    <label 
                      className="p-1.5 rounded-[var(--r-sm)] hover:bg-amber-500/15 text-amber-500/90 hover:text-amber-400 cursor-pointer transition-colors relative" 
                      title="Upload ephemeral document (PDF, DOCX, TXT, Excel, CSV) - parsed & indexed in-memory only"
                    >
                      <Paperclip className="w-4 h-4" />
                      <input 
                        type="file" 
                        accept=".pdf,.docx,.txt,.csv,.xlsx,.xls,.json,.md" 
                        onChange={handleTempFileUpload} 
                        className="hidden" 
                        disabled={!!tempUploadState?.isUploading}
                      />
                    </label>
                  )}

                  {/* Toggle Option: Use Uploaded Documents or Direct Model */}
                  <button
                    type="button"
                    onClick={() => {
                      setUseDocuments((prev) => {
                        const next = !prev;
                        if (!next) {
                          setSelectedDocId('none');
                        } else if (selectedDocId === 'none') {
                          setSelectedDocId('');
                        }
                        return next;
                      });
                    }}
                    className={`flex items-center gap-1 px-2 py-0.5 rounded-[var(--r-sm)] border text-[10px] font-mono transition-all cursor-pointer shadow-xs ${
                      useDocuments && selectedDocId !== 'none'
                        ? 'bg-[var(--accent-soft)] text-[var(--accent)] border-[var(--accent)]/35 font-semibold'
                        : 'bg-[var(--surface-2)] text-[var(--text-muted)] hover:text-[var(--text)] border-[var(--border)]'
                    }`}
                    title={
                      useDocuments && selectedDocId !== 'none'
                        ? 'Uploaded Documents: Active (RAG queries knowledge base). Click to switch to Direct Model mode.'
                        : 'Uploaded Documents: Disabled (Direct AI model). Click to enable document retrieval.'
                    }
                  >
                    {useDocuments && selectedDocId !== 'none' ? (
                      <>
                        <BookOpen className="w-3 h-3 text-[var(--accent)]" />
                        <span>Docs: <strong className="text-[var(--accent)]">ON</strong></span>
                      </>
                    ) : (
                      <>
                        <BookX className="w-3 h-3 text-[var(--text-muted)]" />
                        <span>Docs: <strong className="text-[var(--text-faint)]">OFF</strong></span>
                      </>
                    )}
                  </button>

                  {/* Web search toggle (not available in temporary chats: nothing may leave the device) */}
                  <button
                    type="button"
                    disabled={isTemporary}
                    onClick={() => setUseWeb((v) => !v)}
                    className={`flex items-center gap-1 px-2 py-0.5 rounded-[var(--r-sm)] border text-[10px] font-mono transition-all shadow-xs ${
                      isTemporary ? 'opacity-40 cursor-not-allowed bg-[var(--surface-2)] text-[var(--text-faint)] border-[var(--border)]' :
                      useWeb
                        ? 'bg-[var(--accent-soft)] text-[var(--accent)] border-[var(--accent)]/35 font-semibold cursor-pointer'
                        : 'bg-[var(--surface-2)] text-[var(--text-muted)] hover:text-[var(--text)] border-[var(--border)] cursor-pointer'
                    }`}
                    title={isTemporary
                      ? 'Web search is disabled in temporary chats.'
                      : 'Web search: only a PII-scrubbed search query leaves your device (never your documents or chat).'}
                  >
                    <Globe className="w-3 h-3" />
                    <span>Web: <strong>{useWeb && !isTemporary ? 'ON' : 'OFF'}</strong></span>
                  </button>

                  {/* Optional Document constraint dropdown (Combined temporary + permanent documents) */}
                  {((documents && documents.length > 0) || (temporaryData?.documents && temporaryData.documents.length > 0)) && (
                    <select
                      value={selectedDocId}
                      onChange={(e) => {
                        const val = e.target.value;
                        setSelectedDocId(val);
                        if (val === 'none') {
                          setUseDocuments(false);
                        } else {
                          setUseDocuments(true);
                        }
                      }}
                      className={`bg-transparent border-0 text-[11px] font-mono focus:outline-none cursor-pointer pr-1 py-1 transition-colors ${
                        selectedDocId === 'none' || !useDocuments
                          ? 'text-[var(--text-faint)] line-through'
                          : 'text-[var(--text-muted)] hover:text-[var(--text)]'
                      }`}
                      title="Filter knowledge scope or choose not to use uploaded documents"
                    >
                      <option value="" className="bg-[var(--surface-1)] text-[var(--text)]">All Knowledge</option>
                      <option value="none" className="bg-[var(--surface-1)] text-amber-500 font-semibold">🚫 Don&apos;t use docs (Direct AI)</option>
                      {temporaryData?.documents?.map((d) => (
                        <option key={d.id} value={d.id} className="bg-[var(--surface-1)] text-amber-500 font-semibold">
                          [Temp] {d.filename}
                        </option>
                      ))}
                      {documents.map((d) => (
                        <option key={d.id} value={d.id} className="bg-[var(--surface-1)] text-[var(--text)]">
                          {d.filename}
                        </option>
                      ))}
                    </select>
                  )}
                </div>

                {/* Right tools: Always-Visible Context Usage Meter & Send Button */}
                <div className="flex items-center gap-2">
                  {/* Always-Visible Context Usage Meter Pill */}
                  <button
                    type="button"
                    onClick={() => {
                      setSelectedContextWindow(activeContextSnapshot);
                      setInspectedSource(null);
                    }}
                    className={`flex items-center gap-1.5 px-2.5 py-1 rounded-[var(--r-md)] border text-[10px] font-mono transition-all hover:scale-[1.02] cursor-pointer shadow-xs ${
                      isCurrentlyCompacted
                        ? 'bg-[rgba(168,85,247,0.12)] text-purple-700 dark:text-purple-300 border-[rgba(168,85,247,0.35)]'
                        : liveUsagePercentage >= 95
                        ? 'bg-[rgba(239,68,68,0.12)] text-red-700 dark:text-red-300 border-[rgba(239,68,68,0.35)]'
                        : liveUsagePercentage >= 75
                        ? 'bg-[rgba(235,160,50,0.12)] text-amber-700 dark:text-amber-300 border-[rgba(235,160,50,0.35)]'
                        : 'bg-[var(--surface-2)] text-[var(--text-muted)] hover:text-[var(--text)] border-[var(--border)]'
                    }`}
                    title="Live Context Window Usage: Click to inspect context capacity & breakdown"
                  >
                    <Cpu className={`w-3 h-3 ${isCurrentlyCompacted ? 'text-purple-600 dark:text-purple-400' : 'text-[var(--accent)]'}`} />
                    <span className="font-medium">
                      Context: <span className="text-[var(--text)] font-semibold">{liveContextTokens.toLocaleString()}</span> / {maxTokens.toLocaleString()}
                    </span>
                    <span className={`px-1 py-0.5 rounded text-[9px] font-bold ${
                      liveUsagePercentage >= 95 ? 'bg-red-500/20 text-red-600 dark:text-red-300' :
                      liveUsagePercentage >= 75 ? 'bg-amber-500/20 text-amber-600 dark:text-amber-300' :
                      'bg-[var(--surface-3)] text-[var(--text-faint)]'
                    }`}>
                      {liveUsagePercentage}%
                    </span>
                    {isCurrentlyCompacted && (
                      <span className="flex items-center text-[9px] text-purple-600 dark:text-purple-300 font-bold ml-0.5">
                        <Zap className="w-2.5 h-2.5 mr-0.5" /> Compacted
                      </span>
                    )}
                  </button>

                  {/* Send Button */}
                  <button
                    type="submit"
                    disabled={!inputText.trim() || isStreamingActive}
                    className="w-7 h-7 rounded-[var(--r-md)] bg-[var(--accent)] hover:bg-[var(--accent-hover)] text-[var(--accent-ink)] font-bold flex items-center justify-center transition-all disabled:opacity-20 disabled:cursor-not-allowed shadow-sm"
                    title="Send message"
                  >
                    <ArrowUp className="w-4 h-4" />
                  </button>
                </div>
              </div>
            </form>
          </div>

          <div className="text-[10px] text-center text-[var(--text-faint)] mt-2 font-mono">
            {PRIVACY_PROMISE_NOTICE}
          </div>
        </div>
      </div>

      {/* Side Inspector Drawer for Inspected Source */}
      {inspectedSource && (
        <div className="w-80 bg-[var(--surface-1)] border-l border-[var(--border)] p-5 flex flex-col justify-between overflow-y-auto">
          <div className="space-y-4">
            <div className="flex items-center justify-between pb-3 border-b border-[var(--border)]">
              <div className="flex items-center gap-2">
                <Layers className="w-4 h-4 text-[var(--accent)]" />
                <span className="text-xs font-semibold text-[var(--text)] font-mono">Source Inspector</span>
              </div>
              <button 
                onClick={() => setInspectedSource(null)} 
                className="text-[var(--text-muted)] hover:text-[var(--text)] p-1 rounded-[var(--r-sm)] hover:bg-[var(--surface-2)]"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            <div className="space-y-1">
              <div className="text-[10px] font-mono text-[var(--text-faint)] uppercase">Document</div>
              <div className="text-xs text-[var(--text)] font-medium truncate">{inspectedSource.filename}</div>
            </div>

            <div className="grid grid-cols-2 gap-2 text-[10px] font-mono">
              <div className="p-2.5 rounded-[var(--r-sm)] bg-[var(--surface-2)] border border-[var(--border)]">
                <div className="text-[var(--text-faint)]">TYPE</div>
                <div className="text-[var(--text)] font-semibold mt-0.5 uppercase">{inspectedSource.chunk_type}</div>
              </div>
              <div className="p-2.5 rounded-[var(--r-sm)] bg-[var(--surface-2)] border border-[var(--border)]">
                <div className="text-[var(--text-faint)]">SCORE</div>
                <div className="text-[var(--accent)] font-bold mt-0.5 tabular-nums">
                  {inspectedSource.cosine_score !== undefined ? `${Math.round(inspectedSource.cosine_score * 100)}%` : 'N/A'}
                </div>
              </div>
            </div>

            {inspectedSource.page_number && (
              <div className="text-[11px] font-mono text-[var(--text-muted)]">
                Page: <span className="text-[var(--text)] font-semibold tabular-nums">{inspectedSource.page_number}</span>
              </div>
            )}

            <div className="space-y-1.5 pt-2">
              <div className="text-[10px] font-mono uppercase tracking-wider text-[var(--text-faint)]">Raw Chunk Content</div>
              <div className="p-3 rounded-[var(--r-md)] bg-[var(--surface-2)] border border-[var(--border)] text-xs max-h-72 overflow-y-auto leading-relaxed">
                <MarkdownRenderer content={inspectedSource.content || ''} />
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Side Inspector Drawer for Context Window & Compaction */}
      {selectedContextWindow && (
        <div className="w-88 md:w-96 bg-[var(--surface-1)] border-l border-[var(--border)] p-5 flex flex-col justify-between overflow-y-auto animate-in slide-in-from-right duration-200">
          <div className="space-y-5">
            {/* Header */}
            <div className="flex items-center justify-between pb-3 border-b border-[var(--border)]">
              <div className="flex items-center gap-2">
                <Cpu className="w-4 h-4 text-[var(--accent)]" />
                <span className="text-xs font-semibold text-[var(--text)] font-mono">Context Window Inspector</span>
              </div>
              <button 
                onClick={() => setSelectedContextWindow(null)} 
                className="text-[var(--text-muted)] hover:text-[var(--text)] p-1 rounded-[var(--r-sm)] hover:bg-[var(--surface-2)] transition-colors"
              >
                <X className="w-4 h-4" />
              </button>
            </div>

            {/* Capacity Meter Visual */}
            <div className="p-3.5 rounded-[var(--r-md)] bg-[var(--surface-2)] border border-[var(--border)] space-y-3">
              <div className="flex items-center justify-between text-[11px] font-mono">
                <span className="text-[var(--text-faint)]">CAPACITY UTILIZATION</span>
                <span className={`font-bold ${
                  selectedContextWindow.was_compacted ? 'text-[#C084FC]' :
                  selectedContextWindow.usage_percentage >= 75 ? 'text-[#F87171]' :
                  selectedContextWindow.usage_percentage >= 50 ? 'text-[#FBBF24]' :
                  'text-[#4ADE80]'
                }`}>
                  {selectedContextWindow.usage_percentage}%
                </span>
              </div>

              {/* Multi-segment Progress Bar */}
              <div className="h-3 w-full bg-[var(--surface-3)] rounded-full overflow-hidden flex shadow-inner">
                {/* System Prompt segment */}
                <div 
                  style={{ width: `${Math.min(100, ((selectedContextWindow.system_tokens || 0) / selectedContextWindow.max_tokens) * 100)}%` }}
                  className="bg-blue-500 h-full transition-all"
                  title={`System Prompt: ${selectedContextWindow.system_tokens} tokens`}
                />
                {/* Retrieval Chunks segment */}
                <div 
                  style={{ width: `${Math.min(100, ((selectedContextWindow.retrieval_tokens || 0) / selectedContextWindow.max_tokens) * 100)}%` }}
                  className="bg-emerald-500 h-full transition-all"
                  title={`Context Chunks: ${selectedContextWindow.retrieval_tokens} tokens`}
                />
                {/* Chat History Memory segment */}
                <div 
                  style={{ width: `${Math.min(100, ((selectedContextWindow.history_tokens || 0) / selectedContextWindow.max_tokens) * 100)}%` }}
                  className="bg-amber-500 h-full transition-all"
                  title={`History Memory: ${selectedContextWindow.history_tokens} tokens`}
                />
                {/* Query segment */}
                <div 
                  style={{ width: `${Math.min(100, ((selectedContextWindow.query_tokens || 0) / selectedContextWindow.max_tokens) * 100)}%` }}
                  className="bg-purple-500 h-full transition-all"
                  title={`User Query: ${selectedContextWindow.query_tokens} tokens`}
                />
              </div>

              <div className="grid grid-cols-2 gap-2 text-[10px] font-mono pt-1">
                <div className="p-2 rounded-[var(--r-sm)] bg-[var(--surface-1)] border border-[var(--border)]">
                  <div className="text-[var(--text-faint)]">USED TOKENS</div>
                  <div className="text-[var(--text)] font-semibold mt-0.5 text-xs">
                    {selectedContextWindow.used_tokens?.toLocaleString()} / {selectedContextWindow.max_tokens?.toLocaleString()}
                  </div>
                </div>
                <div className="p-2 rounded-[var(--r-sm)] bg-[var(--surface-1)] border border-[var(--border)]">
                  <div className="text-[var(--text-faint)]">HEADROOM TOKENS</div>
                  <div className="text-[#4ADE80] font-semibold mt-0.5 text-xs">
                    {selectedContextWindow.headroom_tokens?.toLocaleString()} tok free
                  </div>
                </div>
              </div>
            </div>

            {/* Compaction Technique & Status Card */}
            <div className={`p-3.5 rounded-[var(--r-md)] border space-y-2.5 ${
              selectedContextWindow.was_compacted
                ? 'bg-[rgba(168,85,247,0.08)] border-[rgba(168,85,247,0.3)]'
                : 'bg-[var(--surface-2)] border-[var(--border)]'
            }`}>
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-1.5 text-[11px] font-mono font-semibold">
                  {selectedContextWindow.was_compacted ? (
                    <>
                      <Zap className="w-3.5 h-3.5 text-purple-600 dark:text-purple-400" />
                      <span className="text-purple-700 dark:text-purple-300 font-semibold">Context Compaction Applied</span>
                    </>
                  ) : (
                    <>
                      <ShieldCheck className="w-3.5 h-3.5 text-emerald-600 dark:text-emerald-400" />
                      <span className="text-[var(--text)] font-semibold">Capacity Within Bounds</span>
                    </>
                  )}
                </div>
                <span className="text-[9px] font-mono px-1.5 py-0.5 rounded bg-[var(--surface-1)] text-[var(--text-muted)] border border-[var(--border)]">
                  Threshold: 100% ({selectedContextWindow.threshold_tokens || 8192} tok)
                </span>
              </div>

              {selectedContextWindow.was_compacted ? (
                <div className="space-y-2">
                  <p className="text-[11px] text-[var(--text-muted)] leading-relaxed">
                    Threshold met ({selectedContextWindow.compaction?.reason || '>= 8,192 limit'}). Older conversational turns were distilled into an executive summary block and context chunks optimized to prevent context overflow.
                  </p>
                  <div className="grid grid-cols-3 gap-1.5 text-[10px] font-mono pt-1">
                    <div className="p-2 rounded-[var(--r-sm)] bg-[var(--surface-1)] border border-[rgba(168,85,247,0.2)] text-center">
                      <div className="text-[var(--text-faint)] text-[9px]">SAVED</div>
                      <div className="text-purple-700 dark:text-purple-300 font-bold text-xs mt-0.5">
                        +{selectedContextWindow.compaction?.tokens_saved?.toLocaleString() || 0}
                      </div>
                    </div>
                    <div className="p-2 rounded-[var(--r-sm)] bg-[var(--surface-1)] border border-[rgba(168,85,247,0.2)] text-center">
                      <div className="text-[var(--text-faint)] text-[9px]">TURNS</div>
                      <div className="text-[var(--text)] font-bold text-xs mt-0.5">
                        {selectedContextWindow.compaction?.turns_compacted || 0} compacted
                      </div>
                    </div>
                    <div className="p-2 rounded-[var(--r-sm)] bg-[var(--surface-1)] border border-[rgba(168,85,247,0.2)] text-center">
                      <div className="text-[var(--text-faint)] text-[9px]">CHUNKS</div>
                      <div className="text-[var(--text)] font-bold text-xs mt-0.5">
                        {selectedContextWindow.compaction?.chunks_pruned || 0} pruned
                      </div>
                    </div>
                  </div>
                </div>
              ) : (
                <p className="text-[11px] text-[var(--text-muted)] leading-relaxed">
                  Context window is healthy. Automatic compaction activates only when the context window is fully met (<span className="text-[var(--accent)] font-semibold">{selectedContextWindow.max_tokens || 8192} tokens</span>) to prevent model context overflow.
                </p>
              )}
            </div>

            {/* Token Distribution Breakdown */}
            <div className="space-y-2">
              <div className="text-[10px] font-mono uppercase tracking-wider text-[var(--text-faint)] flex items-center justify-between">
                <span>Context Component Breakdown</span>
                <span>Tokens</span>
              </div>
              <div className="divide-y divide-[var(--border)] border border-[var(--border)] rounded-[var(--r-md)] bg-[var(--surface-2)] text-[11px] font-mono overflow-hidden">
                <div className="flex items-center justify-between p-2.5">
                  <div className="flex items-center gap-2">
                    <span className="w-2.5 h-2.5 rounded-full bg-blue-500 inline-block" />
                    <span className="text-[var(--text)]">System Prompt</span>
                  </div>
                  <span className="text-[var(--text-muted)] tabular-nums font-semibold">
                    {selectedContextWindow.system_tokens?.toLocaleString() || 0}
                  </span>
                </div>
                <div className="flex items-center justify-between p-2.5">
                  <div className="flex items-center gap-2">
                    <span className="w-2.5 h-2.5 rounded-full bg-emerald-500 inline-block" />
                    <span className="text-[var(--text)]">Retrieved Chunks ({selectedContextWindow.sources_count || 0})</span>
                  </div>
                  <span className="text-[var(--text-muted)] tabular-nums font-semibold">
                    {selectedContextWindow.retrieval_tokens?.toLocaleString() || 0}
                  </span>
                </div>
                <div className="flex items-center justify-between p-2.5">
                  <div className="flex items-center gap-2">
                    <span className="w-2.5 h-2.5 rounded-full bg-amber-500 inline-block" />
                    <span className="text-[var(--text)]">Chat Memory ({selectedContextWindow.history_turns || 0} turns)</span>
                  </div>
                  <span className="text-[var(--text-muted)] tabular-nums font-semibold">
                    {selectedContextWindow.history_tokens?.toLocaleString() || 0}
                  </span>
                </div>
                <div className="flex items-center justify-between p-2.5">
                  <div className="flex items-center gap-2">
                    <span className="w-2.5 h-2.5 rounded-full bg-purple-500 inline-block" />
                    <span className="text-[var(--text)]">User Query</span>
                  </div>
                  <span className="text-[var(--text-muted)] tabular-nums font-semibold">
                    {selectedContextWindow.query_tokens?.toLocaleString() || 0}
                  </span>
                </div>
                <div className="flex items-center justify-between p-2.5 bg-[var(--surface-1)]">
                  <div className="flex items-center gap-2 font-bold text-[var(--text)]">
                    <BarChart2 className="w-3.5 h-3.5 text-[var(--accent)]" />
                    <span>Total Context Payload</span>
                  </div>
                  <span className="text-[var(--accent)] tabular-nums font-bold">
                    {selectedContextWindow.used_tokens?.toLocaleString() || 0} tok
                  </span>
                </div>
              </div>
            </div>

            {/* Architecture Explainer Footnote */}
            <div className="p-3 rounded-[var(--r-md)] bg-[var(--surface-3)] text-[10px] text-[var(--text-faint)] leading-relaxed space-y-1 font-mono">
              <div className="font-semibold text-[var(--text-muted)] uppercase tracking-wide">Compaction Architecture:</div>
              <div>• BPE token calibrated estimation on Ollama Qwen3:4b</div>
              <div>• Window Size: 8,192 tokens | Trigger Threshold: 100% (8,192 tokens - Full Window)</div>
              <div>• Compaction method: Multi-turn semantic distillation + chunk pruning</div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
