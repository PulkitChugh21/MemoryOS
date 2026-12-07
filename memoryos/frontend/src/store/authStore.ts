/**
 * MemoryOS Frontend — Auth Store (Zustand)
 * With client-side validation and clear error messages.
 */

import { create } from 'zustand';
import { authApi } from '../api/client';
import { queryClient } from '../lib/queryClient';
import { useChatStore } from './chatStore';

interface User {
  id: string;
  email: string;
  name: string;
  is_active: boolean;
  created_at: string;
}

function getCachedUser(): User | null {
  try {
    const raw = localStorage.getItem('memoryos_user');
    return raw ? (JSON.parse(raw) as User) : null;
  } catch {
    return null;
  }
}

interface AuthState {
  user: User | null;
  token: string | null;
  isLoading: boolean;
  error: string | null;
  login: (email: string, password: string) => Promise<void>;
  register: (email: string, name: string, password: string) => Promise<void>;
  logout: () => void;
  loadUser: () => Promise<void>;
  clearError: () => void;
}

/** Basic email format check */
function isValidEmail(email: string): boolean {
  return /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email);
}

/** Extract a human-readable error message from an API error */
function extractErrorMessage(err: any, fallback: string): string {
  // No response at all — network/CORS/timeout issue
  if (!err.response) {
    if (err.code === 'ECONNABORTED') return 'Request timed out. Please try again.';
    if (err.message?.includes('Network Error')) return 'Cannot reach the server. Please check your connection.';
    return err.message || fallback;
  }

  const status = err.response.status;
  const detail = err.response.data?.detail;

  // FastAPI validation error (422) — Pydantic rejects the input
  if (status === 422) {
    const errors = err.response.data?.detail;
    if (Array.isArray(errors) && errors.length > 0) {
      const field = errors[0]?.loc?.slice(-1)[0] || 'input';
      const rawMsg = String(errors[0]?.msg || 'Invalid value').replace(/^Value error,\s*/i, '');
      const fieldLabels: Record<string, string> = {
        email: 'Email', password: 'Password', name: 'Name', new_password: 'New Password',
      };
      // Avoid duplicate prefixes when our custom validator message already starts with the field label
      const label = fieldLabels[field] || String(field);
      if (rawMsg.toLowerCase().startsWith(label.toLowerCase())) {
        return rawMsg;
      }
      return `${label}: ${rawMsg}`;
    }
    return 'Invalid input. Please check your details.';
  }

  // Our structured error format: { detail: { error: { message: "..." } } }
  // Also handle legacy format: { error: { message: "..." } }
  if (typeof detail === 'object' && detail?.error?.message) {
    return detail.error.message;
  }
  const topLevelError = err.response.data?.error;
  if (typeof topLevelError === 'object' && topLevelError?.message) {
    return topLevelError.message;
  }

  // Plain string detail
  if (typeof detail === 'string') return detail;

  // HTTP status fallbacks
  if (status === 401) return 'Incorrect email or password.';
  if (status === 409) return 'An account with this email already exists.';
  if (status === 429) return 'Too many attempts. Please try again later.';
  if (status >= 500) return 'Server error. Please try again later.';

  return fallback;
}

export const useAuthStore = create<AuthState>((set) => ({
  user: getCachedUser(),
  token: localStorage.getItem('memoryos_token'),
  isLoading: false,
  error: null,

  login: async (email, password) => {
    // Client-side validation
    if (!email.trim()) {
      set({ error: 'Please enter your email address.' }); return;
    }
    if (!isValidEmail(email.trim())) {
      set({ error: 'Please enter a valid email address.' }); return;
    }
    if (!password) {
      set({ error: 'Please enter your password.' }); return;
    }

    set({ isLoading: true, error: null });
    try {
      const { data } = await authApi.login({ email: email.trim(), password });
      localStorage.setItem('memoryos_token', data.access_token);
      localStorage.setItem('memoryos_user', JSON.stringify(data.user));
      set({ user: data.user, token: data.access_token, isLoading: false });
    } catch (err: any) {
      set({ error: extractErrorMessage(err, 'Login failed. Please try again.'), isLoading: false });
    }
  },

  register: async (email, name, password) => {
    // Client-side validation
    if (!name.trim()) {
      set({ error: 'Please enter your name.' }); return;
    }
    if (name.trim().length < 2) {
      set({ error: 'Name must be at least 2 characters.' }); return;
    }
    if (!email.trim()) {
      set({ error: 'Please enter your email address.' }); return;
    }
    if (!isValidEmail(email.trim())) {
      set({ error: 'Please enter a valid email address (e.g. name@example.com).' }); return;
    }
    if (!password) {
      set({ error: 'Please enter a password.' }); return;
    }
    if (password.length < 8) {
      set({ error: 'Password must be at least 8 characters long.' }); return;
    }
    if (!/[A-Z]/.test(password)) {
      set({ error: 'Password must contain at least one uppercase letter.' }); return;
    }
    if (!/[a-z]/.test(password)) {
      set({ error: 'Password must contain at least one lowercase letter.' }); return;
    }
    if (!/[0-9]/.test(password)) {
      set({ error: 'Password must contain at least one number.' }); return;
    }

    set({ isLoading: true, error: null });
    try {
      const { data } = await authApi.register({ email: email.trim(), name: name.trim(), password });
      localStorage.setItem('memoryos_token', data.access_token);
      localStorage.setItem('memoryos_user', JSON.stringify(data.user));
      set({ user: data.user, token: data.access_token, isLoading: false });
    } catch (err: any) {
      set({ error: extractErrorMessage(err, 'Registration failed. Please try again.'), isLoading: false });
    }
  },

  logout: () => {
    localStorage.removeItem('memoryos_token');
    localStorage.removeItem('memoryos_user');
    queryClient.clear();
    useChatStore.getState().resetAll();
    set({ user: null, token: null });
  },

  loadUser: async () => {
    const token = localStorage.getItem('memoryos_token');
    if (!token) return;
    const hasCachedUser = Boolean(getCachedUser());
    if (!hasCachedUser) {
      set({ isLoading: true });
    }
    try {
      const { data } = await authApi.me();
      localStorage.setItem('memoryos_user', JSON.stringify(data));
      set({ user: data, isLoading: false });
    } catch {
      localStorage.removeItem('memoryos_token');
      localStorage.removeItem('memoryos_user');
      queryClient.clear();
      set({ user: null, token: null, isLoading: false });
    }
  },

  clearError: () => set({ error: null }),
}));
