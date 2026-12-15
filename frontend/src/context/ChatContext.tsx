import React, { createContext, useContext, useEffect, useState } from 'react';
import { askKnowledgeBase, askKnowledgeBaseStream, checkOllamaHealth, fetchKnowledgeDomains } from '../api/rag';
import { deleteChatSession, fetchChatSessions, persistChatMessage, upsertChatSession } from '../api/chat';
import { useAuth } from './AuthContext';
import type { ConversationSession, KnowledgeDomain, Message, ModelTier, ResponseMode, SourceCitation } from '../types/chat';
import type { HealthStatus } from '../types/document';

interface ChatContextType {
  sessions: ConversationSession[];
  activeSessionId: string | null;
  activeSession: ConversationSession | null;
  isGenerating: boolean;
  health: HealthStatus;
  modelTier: ModelTier;
  setModelTier: (tier: ModelTier) => void;
  responseMode: ResponseMode;
  setResponseMode: (mode: ResponseMode) => void;
  selectedDomain: KnowledgeDomain | null;
  setSelectedDomain: (domain: KnowledgeDomain | null) => void;
  availableDomains: KnowledgeDomain[];
  activeCitation: SourceCitation | null;
  openCitation: (citation: SourceCitation) => void;
  closeCitation: () => void;
  createNewChat: () => void;
  selectSession: (id: string) => void;
  deleteSession: (id: string) => void;
  sendMessage: (
    content: string,
    customMode?: ResponseMode,
    referenceMessage?: { content: string; sources?: SourceCitation[] }
  ) => Promise<void>;
  refreshHealth: () => Promise<void>;
}

const STORAGE_KEY = 'skl_conversations_v1';
const ACTIVE_KEY = 'skl_active_conv_id';
const LEGACY_MIGRATED_PREFIX = 'skl_sessions_migrated_v1_';
const MODEL_TIER_KEY = 'skl_model_tier';

const ChatContext = createContext<ChatContextType | undefined>(undefined);

const INITIAL_DOMAINS: KnowledgeDomain[] = [
  { id: 1, name: 'Company Profile', slug: 'company-profile', description: 'Organization profile, practice areas, certifications, credentials', document_count: 0, is_active: true },
  { id: 2, name: 'Acoustics', slug: 'acoustics', description: 'Room acoustics, sound isolation, noise criteria, vibration control', document_count: 0, is_active: true },
  { id: 3, name: 'Airport Systems', slug: 'airport-systems', description: 'Airport technology, operational systems, BHS, AODB, and integration', document_count: 0, is_active: true },
  { id: 4, name: 'IT', slug: 'it', description: 'Structured cabling, data centers, network backbones, ELV architecture', document_count: 0, is_active: true },
  { id: 5, name: 'Lighting', slug: 'lighting', description: 'Architectural lighting design, lux calculations, control systems', document_count: 0, is_active: true },
  { id: 6, name: 'MEP', slug: 'mep', description: 'Mechanical, electrical, plumbing, HVAC sizing, and fire safety systems', document_count: 0, is_active: true },
  { id: 7, name: 'HR', slug: 'hr', description: 'Policies, employee handbook, benefits, organization charts', document_count: 0, is_active: true },
  { id: 8, name: 'Projects', slug: 'projects', description: 'Completed project transmittals, client deliverables, case studies', document_count: 0, is_active: true },
  { id: 9, name: 'Operations and Administration', slug: 'operations-and-administration', description: 'Standard operating procedures, office management, transmittal protocols', document_count: 0, is_active: true },
  { id: 10, name: 'Management', slug: 'management', description: 'Executive strategy, governance, legal agreements, compliance audit', document_count: 0, is_active: true },
];

export const ChatProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const { user, isAuthenticated } = useAuth();
  const userStorageKey = user ? `${STORAGE_KEY}_u_${user.id}` : null;
  const userActiveKey = user ? `${ACTIVE_KEY}_u_${user.id}` : null;

  const makeId = (prefix: string) =>
    typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
      ? `${prefix}_${crypto.randomUUID()}`
      : `${prefix}_${Date.now()}_${Math.random().toString(36).slice(2, 8)}`;

  const [modelTier, setModelTierState] = useState<ModelTier>(() => {
    try {
      const saved = localStorage.getItem(MODEL_TIER_KEY);
      return (saved === 'deep' || saved === 'fast') ? saved : 'fast';
    } catch {
      return 'fast';
    }
  });

  const setModelTier = (tier: ModelTier) => {
    setModelTierState(tier);
    try {
      localStorage.setItem(MODEL_TIER_KEY, tier);
    } catch (e) {
      console.error('Failed to save model tier to localStorage', e);
    }
  };

  const [responseMode, setResponseMode] = useState<ResponseMode>('auto');
  const [selectedDomain, setSelectedDomain] = useState<KnowledgeDomain | null>(null);
  const [availableDomains, setAvailableDomains] = useState<KnowledgeDomain[]>(INITIAL_DOMAINS);
  const [activeCitation, setActiveCitation] = useState<SourceCitation | null>(null);
  const [sessions, setSessions] = useState<ConversationSession[]>([]);
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);

  const [isGenerating, setIsGenerating] = useState<boolean>(false);
  const [health, setHealth] = useState<HealthStatus>({ status: 'checking' });

  // Load active knowledge taxonomy domains when authenticated
  useEffect(() => {
    if (!isAuthenticated) return;
    fetchKnowledgeDomains().then((domains) => {
      if (domains && domains.length > 0) {
        setAvailableDomains(domains);
      }
    });
  }, [isAuthenticated]);

  // Load user-scoped sessions from SQLite on login/refresh and clear on logout
  useEffect(() => {
    if (!isAuthenticated || !user || !userStorageKey || !userActiveKey) {
      setSessions([]);
      setActiveSessionId(null);
      return;
    }

    let cancelled = false;

    // Instant local cache hydration before authoritative server response arrives
    try {
      const cached = localStorage.getItem(userStorageKey);
      const cachedActive = localStorage.getItem(userActiveKey);
      if (cached) {
        const parsed: ConversationSession[] = JSON.parse(cached);
        setSessions(parsed);
        if (cachedActive && parsed.some((s) => s.id === cachedActive)) {
          setActiveSessionId(cachedActive);
        } else if (parsed.length > 0) {
          setActiveSessionId(parsed[0].id);
        }
      } else {
        setSessions([]);
        setActiveSessionId(null);
      }
    } catch {
      setSessions([]);
      setActiveSessionId(null);
    }

    const syncFromServer = async () => {
      try {
        let serverSessions = await fetchChatSessions();
        if (cancelled) return;

        // One-time migration from legacy unscoped localStorage if server is empty for this user
        const migratedKey = `${LEGACY_MIGRATED_PREFIX}${user.id}`;
        if (serverSessions.length === 0 && !localStorage.getItem(migratedKey)) {
          const legacyRaw = localStorage.getItem(STORAGE_KEY);
          if (legacyRaw) {
            try {
              const legacyParsed: ConversationSession[] = JSON.parse(legacyRaw);
              const nonEmpty = legacyParsed.filter((s) => s.messages && s.messages.length > 0);
              if (nonEmpty.length > 0) {
                const uploaded = await Promise.all(
                  nonEmpty.map((s) => upsertChatSession(s).catch(() => s))
                );
                serverSessions = uploaded;
              }
            } catch {
              // Ignore corrupt legacy storage
            }
          }
          localStorage.setItem(migratedKey, '1');
          localStorage.removeItem(STORAGE_KEY);
          localStorage.removeItem(ACTIVE_KEY);
        }

        if (cancelled) return;
        setSessions(serverSessions);
        const savedActive = localStorage.getItem(userActiveKey);
        if (savedActive && serverSessions.some((s) => s.id === savedActive)) {
          setActiveSessionId(savedActive);
        } else if (serverSessions.length > 0) {
          setActiveSessionId(serverSessions[0].id);
        } else {
          setActiveSessionId(null);
        }
      } catch (err) {
        console.error('Failed to load persistent sessions from SQLite', err);
      }
    };

    syncFromServer();
    return () => {
      cancelled = true;
    };
  }, [isAuthenticated, user?.id]);

  // Save user-scoped sessions cache to localStorage
  useEffect(() => {
    if (!isAuthenticated || !userStorageKey) return;
    try {
      localStorage.setItem(userStorageKey, JSON.stringify(sessions));
    } catch (e) {
      console.error('Failed to save sessions cache to localStorage', e);
    }
  }, [sessions, isAuthenticated, userStorageKey]);

  // Save activeSessionId per user
  useEffect(() => {
    if (!isAuthenticated || !userActiveKey) return;
    if (activeSessionId) {
      localStorage.setItem(userActiveKey, activeSessionId);
    } else {
      localStorage.removeItem(userActiveKey);
    }
  }, [activeSessionId, isAuthenticated, userActiveKey]);

  // Check Ollama health on mount and every 30s
  const refreshHealth = async () => {
    const status = await checkOllamaHealth();
    setHealth(status);
  };

  useEffect(() => {
    refreshHealth();
    const interval = setInterval(refreshHealth, 30000);
    return () => clearInterval(interval);
  }, []);

  const activeSession = sessions.find((s) => s.id === activeSessionId) || null;

  const openCitation = (citation: SourceCitation) => {
    setActiveCitation(citation);
  };

  const closeCitation = () => {
    setActiveCitation(null);
  };

  const createNewChat = () => {
    const newSession: ConversationSession = {
      id: makeId('session'),
      title: 'New conversation',
      createdAt: new Date().toISOString(),
      updatedAt: new Date().toISOString(),
      messages: [],
    };
    setSessions((prev) => [newSession, ...prev]);
    setActiveSessionId(newSession.id);
    if (isAuthenticated) {
      upsertChatSession(newSession).catch((err) =>
        console.error('Failed to persist new chat session', err)
      );
    }
  };

  const selectSession = (id: string) => {
    setActiveSessionId(id);
  };

  const deleteSession = (id: string) => {
    setSessions((prev) => prev.filter((s) => s.id !== id));
    if (activeSessionId === id) {
      const remaining = sessions.filter((s) => s.id !== id);
      setActiveSessionId(remaining.length > 0 ? remaining[0].id : null);
    }
    if (isAuthenticated) {
      deleteChatSession(id).catch((err) =>
        console.error('Failed to delete chat session from SQLite', err)
      );
    }
  };

  const sendMessage = async (
    questionText: string,
    customMode?: ResponseMode,
    referenceMessage?: { content: string; sources?: SourceCitation[] }
  ) => {
    const trimmed = questionText.trim();
    if (!trimmed || isGenerating) return;

    const activeMode = customMode || responseMode;
    const modeParam = activeMode === 'auto' ? undefined : activeMode;

    // If no active session, create one
    let targetSessionId = activeSessionId;
    let targetSession = activeSession;

    if (!targetSessionId || !targetSession) {
      const newId = makeId('session');
      const newSession: ConversationSession = {
        id: newId,
        title: trimmed.length > 36 ? `${trimmed.substring(0, 36)}...` : trimmed,
        createdAt: new Date().toISOString(),
        updatedAt: new Date().toISOString(),
        messages: [],
      };
      setSessions((prev) => [newSession, ...prev]);
      setActiveSessionId(newId);
      targetSessionId = newId;
      targetSession = newSession;
    }

    const userMessage: Message = {
      id: makeId('msg_u'),
      role: 'user',
      content: trimmed,
      timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
    };

    // Update session title if first message
    const isFirstMessage = targetSession.messages.length === 0;
    const sessionTitle = isFirstMessage
      ? (trimmed.length > 40 ? `${trimmed.substring(0, 40)}...` : trimmed)
      : targetSession.title;

    setSessions((prev) =>
      prev.map((s) => {
        if (s.id === targetSessionId) {
          return {
            ...s,
            title: sessionTitle,
            updatedAt: new Date().toISOString(),
            messages: [...s.messages, userMessage],
          };
        }
        return s;
      })
    );

    if (isAuthenticated && targetSessionId) {
      persistChatMessage(targetSessionId, userMessage, { session_title: sessionTitle }).catch(
        (err) => console.error('Failed to persist user message', err)
      );
    }

    // Capture extended conversation turns for rolling memory & context summarization
    const historyPayload = targetSession.messages
      .slice(-14)
      .filter((m) => !m.isError && m.content.trim().length > 0)
      .map((m) => ({
        role: m.role,
        content: m.content.length > 1000 ? `${m.content.slice(0, 1000)}...` : m.content,
      }));

    setIsGenerating(true);

    const assistantMsgId = makeId('msg_a');
    const initialAssistantMessage: Message = {
      id: assistantMsgId,
      role: 'assistant',
      content: '',
      timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
      sources: [],
      retrieval_status: 'generating',
    };

    // Pre-insert assistant message so typing/streaming starts immediately
    setSessions((prev) =>
      prev.map((s) => {
        if (s.id === targetSessionId) {
          return {
            ...s,
            updatedAt: new Date().toISOString(),
            messages: [...s.messages, initialAssistantMessage],
          };
        }
        return s;
      })
    );

    let persistedAssistantMsg: Message | null = null;
    let streamSummary: string | undefined = targetSession.summary;
    const streamMeta: Partial<Message> = {
      sources: [],
      retrieval_status: 'success',
      model_tier: modelTier,
    };

    try {
      let accumulatedText = '';
      let pendingUpdate = false;
      let lastFlushTime = 0;

      const flushText = () => {
        setSessions((prev) =>
          prev.map((s) => {
            if (s.id === targetSessionId) {
              return {
                ...s,
                updatedAt: new Date().toISOString(),
                messages: s.messages.map((m) =>
                  m.id === assistantMsgId
                    ? {
                        ...m,
                        content: accumulatedText,
                      }
                    : m
                ),
              };
            }
            return s;
          })
        );
      };

      await askKnowledgeBaseStream(
        trimmed,
        {
          onMetadata: (meta) => {
            if ((meta as any).session_summary) {
              streamSummary = (meta as any).session_summary;
            }
            streamMeta.sources = meta.sources || [];
            streamMeta.detected_domain = meta.detected_domain;
            streamMeta.retrieval_status = meta.retrieval_status || 'success';
            streamMeta.model = meta.model;
            streamMeta.model_tier = meta.model_tier || modelTier;

            setSessions((prev) =>
              prev.map((s) => {
                if (s.id === targetSessionId) {
                  return {
                    ...s,
                    summary: (meta as any).session_summary || s.summary,
                    updatedAt: new Date().toISOString(),
                    messages: s.messages.map((m) =>
                      m.id === assistantMsgId
                        ? {
                            ...m,
                            sources: meta.sources || [],
                            detected_domain: meta.detected_domain,
                            retrieval_status: meta.retrieval_status || 'success',
                            model: meta.model,
                            model_tier: meta.model_tier || modelTier,
                          }
                        : m
                    ),
                  };
                }
                return s;
              })
            );
          },
          onDelta: (token) => {
            accumulatedText += token;
            const now = performance.now();
            if (now - lastFlushTime > 40) {
              lastFlushTime = now;
              flushText();
            } else if (!pendingUpdate) {
              pendingUpdate = true;
              requestAnimationFrame(() => {
                pendingUpdate = false;
                lastFlushTime = performance.now();
                flushText();
              });
            }
          },
          onDone: (doneData) => {
            if (doneData?.final_text) {
              accumulatedText = doneData.final_text;
            }
            if (doneData?.retrieval_status) {
              streamMeta.retrieval_status = doneData.retrieval_status as Message['retrieval_status'];
            }
            flushText();
            if (doneData?.grounding) {
              streamMeta.grounding = doneData.grounding;
              setSessions((prev) =>
                prev.map((s) => {
                  if (s.id === targetSessionId) {
                    return {
                      ...s,
                      messages: s.messages.map((m) =>
                        m.id === assistantMsgId
                          ? {
                              ...m,
                              grounding: doneData.grounding,
                            }
                          : m
                      ),
                    };
                  }
                  return s;
                })
              );
            }
            persistedAssistantMsg = {
              ...initialAssistantMessage,
              ...streamMeta,
              content: accumulatedText,
            };
          },
          onError: (err) => {
            console.error('Streaming error callback:', err);
          },
        },
        historyPayload,
        5,
        0.25,
        modeParam,
        selectedDomain?.slug,
        selectedDomain?.id,
        modelTier,
        referenceMessage?.content,
        referenceMessage?.sources
      );
      if (!persistedAssistantMsg && accumulatedText) {
        persistedAssistantMsg = {
          ...initialAssistantMessage,
          ...streamMeta,
          content: accumulatedText,
        };
      }
    } catch (err: any) {
      // If streaming fails (e.g. proxy or old backend), fallback to non-streaming endpoint
      try {
        const response = await askKnowledgeBase(
          trimmed,
          historyPayload,
          5,
          0.25,
          modeParam,
          selectedDomain?.slug,
          selectedDomain?.id,
          modelTier,
          referenceMessage?.content,
          referenceMessage?.sources
        );
        streamSummary = response.session_summary || streamSummary;
        const completedFallback: Message = {
          ...initialAssistantMessage,
          content: response.answer,
          sources: response.sources || [],
          detected_domain: response.detected_domain || undefined,
          retrieval_status: response.retrieval_status || 'success',
          grounding: response.grounding,
          model: response.model,
          model_tier: (response as any).model_tier || modelTier,
        };
        persistedAssistantMsg = completedFallback;
        setSessions((prev) =>
          prev.map((s) => {
            if (s.id === targetSessionId) {
              return {
                ...s,
                summary: response.session_summary || s.summary,
                updatedAt: new Date().toISOString(),
                messages: s.messages.map((m) =>
                  m.id === assistantMsgId ? completedFallback : m
                ),
              };
            }
            return s;
          })
        );
      } catch (fallbackErr: any) {
        const errorContent = `Error: ${fallbackErr.message || err.message || 'Unable to retrieve answer.'}`;
        const failedMsg: Message = {
          ...initialAssistantMessage,
          content: errorContent,
          isError: true,
          retrieval_status: 'insufficient_context',
        };
        persistedAssistantMsg = failedMsg;
        setSessions((prev) =>
          prev.map((s) => {
            if (s.id === targetSessionId) {
              return {
                ...s,
                updatedAt: new Date().toISOString(),
                messages: s.messages.map((m) =>
                  m.id === assistantMsgId ? failedMsg : m
                ),
              };
            }
            return s;
          })
        );
      }
    } finally {
      if (isAuthenticated && targetSessionId && persistedAssistantMsg) {
        persistChatMessage(targetSessionId, persistedAssistantMsg, {
          session_title: sessionTitle,
          session_summary: streamSummary,
        }).catch((err) => console.error('Failed to persist assistant message', err));
      }
      setIsGenerating(false);
    }
  };

  return (
    <ChatContext.Provider
      value={{
        sessions,
        activeSessionId,
        activeSession,
        isGenerating,
        health,
        modelTier,
        setModelTier,
        responseMode,
        setResponseMode,
        selectedDomain,
        setSelectedDomain,
        availableDomains,
        activeCitation,
        openCitation,
        closeCitation,
        createNewChat,
        selectSession,
        deleteSession,
        sendMessage,
        refreshHealth,
      }}
    >
      {children}
    </ChatContext.Provider>
  );
};

export const useChat = () => {
  const context = useContext(ChatContext);
  if (!context) {
    throw new Error('useChat must be used within a ChatProvider');
  }
  return context;
};
