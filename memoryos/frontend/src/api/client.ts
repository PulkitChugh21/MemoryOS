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
      const isAuthEndpoint = url.includes('/auth/login') || url.includes('/auth/register');
      if (!isAuthEndpoint) {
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
