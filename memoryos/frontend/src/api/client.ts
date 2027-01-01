/**
 * MemoryOS Frontend — API Client
 * Axios instance configured for the MemoryOS backend.
 * Timeout set to 60s for Railway cold starts + Gemini API calls.
 */

import axios from 'axios';

const API_BASE = import.meta.env.VITE_API_URL || 'https://memoryos-production-cf09.up.railway.app/api/v1';

const api = axios.create({
  baseURL: API_BASE,
  headers: { 'Content-Type': 'application/json' },
  timeout: 60000, // 60s — Railway cold starts + Gemini can take 15-30s
});

// Attach JWT token to every request
api.interceptors.request.use((config) => {
  const token = localStorage.getItem('memoryos_token');
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

// Handle 401 responses globally — but NOT on auth endpoints (login/register)
// Otherwise the interceptor eats the 401 error before authStore can read it
api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401) {
      const url = error.config?.url || '';
      const isPublicOrAuthEndpoint =
        url.includes('/auth/login') ||
        url.includes('/auth/register') ||
        url.includes('/feedback');
      if (!isPublicOrAuthEndpoint) {
        localStorage.removeItem('memoryos_token');
        localStorage.removeItem('memoryos_user');
        window.location.href = '/login';
      }
    }
    return Promise.reject(error);
  }
);

// --- Auth API ---
export const authApi = {
  register: (data: { email: string; name: string; password: string }) =>
    api.post('/auth/register', data),
  login: (data: { email: string; password: string }) =>
    api.post('/auth/login', data),
  me: () => api.get('/auth/me'),
  updateProfile: (data: { name?: string; email?: string }) =>
    api.patch('/auth/me', data),
  changePassword: (data: { current_password: string; new_password: string }) =>
    api.post('/auth/change-password', data),
  deleteAccount: () => api.delete('/auth/me'),
};

// --- Projects API ---
export interface ProjectSearchSnippet {
  source_type: string;
  label: string;
  snippet: string;
  timestamp?: string | null;
}

export interface ProjectSearchHit {
  project: {
    id: string;
    owner_id: string;
    name: string;
    description: string;
    tech_stack: string[];
    project_type: string;
    status: string;
    created_at: string;
    updated_at: string;
  };
  score: number;
  match_counts: Record<string, number>;
  matches: ProjectSearchSnippet[];
}

export interface ProjectSearchResponse {
  query: string;
  terms: string[];
  results: ProjectSearchHit[];
  total: number;
}

export interface CrossProjectMatch {
  project_id: string;
  project_name: string;
  match_sources: string[];
  snippet: string;
}

export const projectsApi = {
  list: () => api.get('/projects'),
  search: (q: string, params?: { limit?: number; semantic?: boolean }) =>
    api.get('/projects/search', { params: { q, ...params } }),
  get: (id: string) => api.get(`/projects/${id}`),
  create: (data: { name: string; description?: string; tech_stack?: string[]; project_type?: string }) =>
    api.post('/projects', data),
  update: (id: string, data: Record<string, unknown>) =>
    api.patch(`/projects/${id}`, data),
  delete: (id: string) => api.delete(`/projects/${id}`),
};

// --- Chat API ---
export interface ChatFileAttachment {
  id: string;
  filename: string;
  size_bytes: number;
  version: number;
  chunk_count: number;
  facts_extracted?: number;
  mime_type?: string;
}

export const chatApi = {
  send: (
    projectId: string,
    data: { message: string; session_id?: string; attachments?: ChatFileAttachment[] }
  ) => api.post(`/chat/${projectId}`, data),
  streamUrl: (projectId: string) => `${API_BASE}/chat/${projectId}/stream`,
};

export interface KnowledgeGapItem {
  topic: string;
  question: string;
  reason: string;
  severity: 'low' | 'medium' | 'high';
}

export interface ConflictFactSummary {
  id: string;
  fact_type: string;
  key: string;
  value: string;
  confidence: number;
  is_stale: boolean;
  updated_at: string;
}

export interface ConflictItem {
  id: string;
  project_id: string;
  conflict_type: string;
  description: string;
  resolution?: string | null;
  status: string;
  detected_at: string;
  resolved_at?: string | null;
  fact_a?: ConflictFactSummary | null;
  fact_b?: ConflictFactSummary | null;
}

export interface MemoryHealthData {
  project_id: string;
  health_score: number;
  coverage_score: number;
  freshness_percentage: number;
  total_facts: number;
  fresh_facts: number;
  stale_facts: number;
  unresolved_conflicts: number;
  total_episodes: number;
  compressed_episodes: number;
  knowledge_gaps: KnowledgeGapItem[];
  last_checked_at: string;
}

export interface SelfHealRunResult {
  project_id: string;
  conflicts_detected: number;
  facts_marked_stale: number;
  episodes_consolidated: number;
  gaps_found: number;
  health: MemoryHealthData;
}

// --- Memory API ---
export const memoryApi = {
  episodes: (projectId: string, params?: { limit?: number; session_id?: string }) =>
    api.get(`/memory/${projectId}/episodes`, { params }),
  sessions: (projectId: string) =>
    api.get(`/memory/${projectId}/sessions`),
  sessionDetail: (projectId: string, sessionId: string) =>
    api.get(`/memory/${projectId}/sessions/${sessionId}`),
  stats: (projectId: string) =>
    api.get(`/memory/${projectId}/stats`),
  overview: (projectId: string) =>
    api.get(`/memory/${projectId}/overview`),
  timeline: (projectId: string, params?: { limit?: number; event_type?: string }) =>
    api.get(`/memory/${projectId}/timeline`, { params }),
  health: (projectId: string) =>
    api.get<MemoryHealthData>(`/memory/${projectId}/health`),
  selfHeal: (projectId: string) =>
    api.post<SelfHealRunResult>(`/memory/${projectId}/self-heal`),
  conflicts: (projectId: string, statusFilter = 'unresolved') =>
    api.get<{ conflicts: ConflictItem[]; total: number }>(`/memory/${projectId}/conflicts`, {
      params: { status_filter: statusFilter },
    }),
  resolveConflict: (
    projectId: string,
    conflictId: string,
    data: { action: 'keep_a' | 'keep_b' | 'dismiss' | 'update'; merged_value?: string }
  ) => api.post<ConflictItem>(`/memory/${projectId}/conflicts/${conflictId}/resolve`, data),
  restoreFact: (projectId: string, factId: string) =>
    api.post(`/memory/${projectId}/facts/${factId}/restore`),
};

// --- Feedback API (Phase 3) ---
export type FeedbackType =
  | 'Bug / Technical Issue'
  | 'Feature Request'
  | 'UI / UX Suggestion'
  | 'General Feedback'
  | 'Other';

export type FeedbackSourcePage =
  | 'LoginPage'
  | 'RegisterPage'
  | 'ProjectsPage'
  | 'ChatPage'
  | 'FilesPage'
  | 'TimelinePage'
  | 'HealthPage'
  | 'FeedbackPage';

export interface FeedbackSubmitRequest {
  email: string;
  feedback_type: FeedbackType;
  subject: string;
  description: string;
  source_page: FeedbackSourcePage;
  project_id?: string | null;
  website?: string;
}

export interface FeedbackSubmitResponse {
  id: string;
  status: string;
  notification_status: 'Pending' | 'Sent' | 'Failed';
  email_sent: boolean;
  title: string;
  message: string;
  created_at: string;
}

export interface FeedbackUserItem {
  id: string;
  feedback_type: string;
  subject: string;
  source_page: string;
  project_name?: string | null;
  status: string;
  notification_status: string;
  created_at: string;
}

export const feedbackApi = {
  submit: (data: FeedbackSubmitRequest) =>
    api.post<FeedbackSubmitResponse>('/feedback', data),
  mine: (limit = 20) =>
    api.get<{ items: FeedbackUserItem[]; total: number }>('/feedback/mine', { params: { limit } }),
};

// --- Facts API (Phase 2) ---
export const factsApi = {
  list: (projectId: string, params?: { fact_type?: string; include_stale?: boolean; limit?: number }) =>
    api.get(`/memory/${projectId}/facts`, { params }),
  get: (projectId: string, factId: string) =>
    api.get(`/memory/${projectId}/facts/${factId}`),
};

// --- Files API (Phase 2) ---
export const filesApi = {
  upload: (projectId: string, file: File) => {
    const formData = new FormData();
    formData.append('file', file);
    return api.post(`/files/${projectId}/upload`, formData, {
      headers: { 'Content-Type': 'multipart/form-data' },
      timeout: 120000, // 2 min for large files + embedding
    });
  },
  list: (projectId: string) =>
    api.get(`/files/${projectId}`),
  get: (projectId: string, fileId: string) =>
    api.get(`/files/${projectId}/${fileId}`),
  download: (projectId: string, fileId: string) =>
    api.get(`/files/${projectId}/${fileId}/download`, { responseType: 'blob' }),
  delete: (projectId: string, fileId: string) =>
    api.delete(`/files/${projectId}/${fileId}`),
  versions: (projectId: string, fileId: string) =>
    api.get(`/files/${projectId}/${fileId}/versions`),
  supportedTypes: () =>
    api.get('/files/supported-types'),
};

export default api;
