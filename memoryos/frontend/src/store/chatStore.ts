/**
 * MemoryOS Frontend — Chat Store (Zustand)
 * Handles chat messaging with retry logic for Railway cold starts.
 */

import { create } from 'zustand';
import { chatApi, type ChatFileAttachment, type CrossProjectMatch } from '../api/client';

interface ChatMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  attachments?: ChatFileAttachment[];
  recalledProjects?: CrossProjectMatch[];
  knowledgeGapHint?: string | null;
  sourcesUsed?: number;
  timestamp: string;
  isStreaming?: boolean;
}

interface ProjectChatCache {
  messages: ChatMessage[];
  sessionId: string | null;
}

interface ChatState {
  activeProjectId: string | null;
  byProject: Record<string, ProjectChatCache>;
  messages: ChatMessage[];
  sessionId: string | null;
  isLoading: boolean;
  error: string | null;
  switchProject: (projectId: string) => void;
  sendMessage: (
    projectId: string,
    message: string,
    attachments?: ChatFileAttachment[]
  ) => Promise<void>;
  sendMessageStream: (projectId: string, message: string) => Promise<void>;
  removeAttachmentFromMessages: (projectId: string, fileId: string, filename?: string) => void;
  clearChat: () => void;
  setSessionId: (id: string | null) => void;
  loadSession: (messages: ChatMessage[]) => void;
  resetAll: () => void;
}

/** Retry wrapper: tries up to maxRetries times with exponential backoff */
async function withRetry<T>(
  fn: () => Promise<T>,
  maxRetries = 2,
  baseDelayMs = 2000
): Promise<T> {
  for (let attempt = 0; attempt <= maxRetries; attempt++) {
    try {
      return await fn();
    } catch (err: any) {
      const isRetryable =
        !err.response || // network error
        err.response?.status >= 500 || // server error
        err.code === 'ECONNABORTED'; // timeout

      if (attempt < maxRetries && isRetryable) {
        await new Promise((r) => setTimeout(r, baseDelayMs * (attempt + 1)));
        continue;
      }
      throw err;
    }
  }
  throw new Error('Max retries exceeded');
}

export const useChatStore = create<ChatState>((set, get) => ({
  activeProjectId: null,
  byProject: {},
  messages: [],
  sessionId: null,
  isLoading: false,
  error: null,

  switchProject: (projectId) => {
    const state = get();
    if (state.activeProjectId === projectId) return;

    const updatedByProject = { ...state.byProject };
    if (state.activeProjectId) {
      updatedByProject[state.activeProjectId] = {
        messages: state.messages,
        sessionId: state.sessionId,
      };
    }

    const restored = updatedByProject[projectId] || { messages: [], sessionId: null };
    set({
      activeProjectId: projectId,
      byProject: updatedByProject,
      messages: restored.messages,
      sessionId: restored.sessionId,
      error: null,
    });
  },

  sendMessage: async (projectId, message, attachments = []) => {
    const userMsg: ChatMessage = {
      id: crypto.randomUUID(),
      role: 'user',
      content: message,
      attachments: attachments.length > 0 ? attachments : undefined,
      timestamp: new Date().toISOString(),
    };

    set((state) => {
      const nextMessages = [...state.messages, userMsg];
      return {
        messages: nextMessages,
        byProject: {
          ...state.byProject,
          [projectId]: { messages: nextMessages, sessionId: state.sessionId },
        },
        isLoading: true,
        error: null,
      };
    });

    try {
      const { data } = await withRetry(() =>
        chatApi.send(projectId, {
          message,
          session_id: get().sessionId || undefined,
          attachments: attachments.length > 0 ? attachments : undefined,
        })
      );

      const assistantMsg: ChatMessage = {
        id: crypto.randomUUID(),
        role: 'assistant',
        content: data.response,
        sourcesUsed: data.sources_used,
        knowledgeGapHint: data.knowledge_gap_hint || undefined,
        recalledProjects:
          data.recalled_projects && data.recalled_projects.length > 0
            ? data.recalled_projects
            : undefined,
        timestamp: new Date().toISOString(),
      };

      set((state) => {
        const nextMessages = [...state.messages, assistantMsg];
        return {
          messages: nextMessages,
          sessionId: data.session_id,
          byProject: {
            ...state.byProject,
            [projectId]: { messages: nextMessages, sessionId: data.session_id },
          },
          isLoading: false,
        };
      });
    } catch (err: any) {
      const errorMsg =
        err.response?.data?.detail?.error?.message ||
        err.response?.data?.error?.message ||
        (!err.response ? 'Cannot reach the server. Please check your connection.' : 'Failed to send message. Please try again.');
      set({ error: errorMsg, isLoading: false });
    }
  },

  removeAttachmentFromMessages: (projectId, fileId, filename) => {
    const filterList = (msgs: ChatMessage[]) =>
      msgs
        .map((m) => {
          if (!m.attachments || m.attachments.length === 0) return m;
          const remaining = m.attachments.filter(
            (att) => att.id !== fileId && (!filename || att.filename !== filename)
          );
          return { ...m, attachments: remaining.length > 0 ? remaining : undefined };
        })
        .filter((m) => m.role !== 'user' || m.content.trim().length > 0 || (m.attachments && m.attachments.length > 0));

    set((state) => {
      const updatedCurrent = state.activeProjectId === projectId ? filterList(state.messages) : state.messages;
      const existingCache = state.byProject[projectId];
      const updatedCache = existingCache
        ? { ...existingCache, messages: filterList(existingCache.messages) }
        : existingCache;

      return {
        messages: updatedCurrent,
        byProject: updatedCache ? { ...state.byProject, [projectId]: updatedCache } : state.byProject,
      };
    });
  },

  sendMessageStream: async (projectId, message) => {
    const userMsg: ChatMessage = {
      id: crypto.randomUUID(),
      role: 'user',
      content: message,
      timestamp: new Date().toISOString(),
    };

    const assistantId = crypto.randomUUID();

    set((state) => ({
      messages: [
        ...state.messages,
        userMsg,
        { id: assistantId, role: 'assistant', content: '', timestamp: new Date().toISOString(), isStreaming: true },
      ],
      isLoading: true,
      error: null,
    }));

    try {
      const token = localStorage.getItem('memoryos_token');
      const url = chatApi.streamUrl(projectId);

      const response = await fetch(url, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({ message, session_id: get().sessionId }),
      });

      const reader = response.body?.getReader();
      const decoder = new TextDecoder();

      if (!reader) throw new Error('No response body');

      let buffer = '';
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n');
        buffer = lines.pop() || '';

        for (const line of lines) {
          if (line.startsWith('data: ')) {
            try {
              const payload = JSON.parse(line.slice(6));
              if (payload.text) {
                set((state) => ({
                  messages: state.messages.map((m) =>
                    m.id === assistantId ? { ...m, content: m.content + payload.text } : m
                  ),
                }));
              }
            } catch { /* skip non-JSON lines */ }
          }
          if (line.startsWith('event: metadata')) {
            // Next data line has session metadata
          }
          if (line.startsWith('event: done')) {
            set((state) => ({
              messages: state.messages.map((m) =>
                m.id === assistantId ? { ...m, isStreaming: false } : m
              ),
              isLoading: false,
            }));
          }
        }
      }

      set({ isLoading: false });
    } catch (err: any) {
      set({ error: 'Streaming failed. Please try again.', isLoading: false });
    }
  },

  clearChat: () =>
    set((state) => ({
      messages: [],
      sessionId: null,
      error: null,
      byProject: state.activeProjectId
        ? { ...state.byProject, [state.activeProjectId]: { messages: [], sessionId: null } }
        : state.byProject,
    })),
  setSessionId: (id) =>
    set((state) => ({
      sessionId: id,
      byProject: state.activeProjectId
        ? { ...state.byProject, [state.activeProjectId]: { messages: state.messages, sessionId: id } }
        : state.byProject,
    })),
  loadSession: (messages) =>
    set((state) => ({
      messages,
      error: null,
      byProject: state.activeProjectId
        ? { ...state.byProject, [state.activeProjectId]: { messages, sessionId: state.sessionId } }
        : state.byProject,
    })),
  resetAll: () =>
    set({
      activeProjectId: null,
      byProject: {},
      messages: [],
      sessionId: null,
      isLoading: false,
      error: null,
    }),
}));
