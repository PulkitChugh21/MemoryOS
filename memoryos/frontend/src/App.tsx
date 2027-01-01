/**
 * MemoryOS Frontend — App Root
 * React Router setup with auth-protected routes.
 * Phase 2: Added Files and Timeline routes.
 */

import { useEffect } from 'react';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { QueryClientProvider } from '@tanstack/react-query';
import { queryClient } from './lib/queryClient';
import { useAuthStore } from './store/authStore';
import LoginPage from './pages/LoginPage';
import RegisterPage from './pages/RegisterPage';
import ProjectsPage from './pages/ProjectsPage';
import ChatPage from './pages/ChatPage';
import FilesPage from './pages/FilesPage';
import TimelinePage from './pages/TimelinePage';
import HealthPage from './pages/HealthPage';
import FeedbackPage from './pages/FeedbackPage';

function ProtectedRoute({ children }: { children: React.ReactNode }) {
  const { token, user, isLoading } = useAuthStore();
  if (!token) return <Navigate to="/login" replace />;
  if (isLoading && !user) {
    return (
      <div className="min-h-screen flex items-center justify-center">
        <span style={{ fontSize: '14px', color: 'var(--color-text-muted)' }}>Loading...</span>
      </div>
    );
  }
  return <>{children}</>;
}

function AppRoutes() {
  const { loadUser, token } = useAuthStore();

  useEffect(() => {
    if (token) loadUser();
  }, []);

  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/register" element={<RegisterPage />} />
      <Route path="/feedback" element={<FeedbackPage />} />
      <Route path="/projects" element={<ProtectedRoute><ProjectsPage /></ProtectedRoute>} />
      <Route path="/chat/:projectId" element={<ProtectedRoute><ChatPage /></ProtectedRoute>} />
      <Route path="/files/:projectId" element={<ProtectedRoute><FilesPage /></ProtectedRoute>} />
      <Route path="/timeline/:projectId" element={<ProtectedRoute><TimelinePage /></ProtectedRoute>} />
      <Route path="/health/:projectId" element={<ProtectedRoute><HealthPage /></ProtectedRoute>} />
      <Route path="*" element={<Navigate to="/projects" replace />} />
    </Routes>
  );
}

export default function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <AppRoutes />
      </BrowserRouter>
    </QueryClientProvider>
  );
}
