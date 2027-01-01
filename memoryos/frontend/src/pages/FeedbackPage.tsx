/**
 * MemoryOS — Dedicated Feedback Portal Page (/feedback)
 * Reuses FeedbackFormContent so Registration / Help links redirect seamlessly
 * while keeping public access isolated (only showing the user's own history when signed in).
 */

import { useNavigate, useSearchParams } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  feedbackApi,
  projectsApi,
  type FeedbackSourcePage,
  type FeedbackUserItem,
} from '../api/client';
import FeedbackFormContent from '../components/FeedbackFormContent';
import { useAuthStore } from '../store/authStore';

const VALID_SOURCES: FeedbackSourcePage[] = [
  'LoginPage',
  'RegisterPage',
  'ProjectsPage',
  'ChatPage',
  'FilesPage',
  'TimelinePage',
  'HealthPage',
  'FeedbackPage',
];

export default function FeedbackPage() {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { user, token } = useAuthStore();

  const rawSource = searchParams.get('source') || 'FeedbackPage';
  const sourcePage: FeedbackSourcePage = VALID_SOURCES.includes(rawSource as FeedbackSourcePage)
    ? (rawSource as FeedbackSourcePage)
    : 'FeedbackPage';

  const isAuthenticated = Boolean(token && user);

  const { data: userProjects = [] } = useQuery<{ id: string; name: string }[]>({
    queryKey: ['projects'],
    queryFn: async () => (await projectsApi.list()).data.projects || [],
    enabled: isAuthenticated,
  });

  const { data: myFeedback = [] } = useQuery<FeedbackUserItem[]>({
    queryKey: ['my-feedback'],
    queryFn: async () => (await feedbackApi.mine()).data.items || [],
    enabled: isAuthenticated,
  });

  const handleBack = () => {
    if (sourcePage === 'RegisterPage') navigate('/register');
    else if (sourcePage === 'LoginPage') navigate('/login');
    else if (isAuthenticated) navigate('/projects');
    else navigate('/login');
  };

  return (
    <div style={{ minHeight: '100vh', position: 'relative' }}>
      <header className="app-header">
        <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
          <button
            type="button"
            onClick={handleBack}
            className="btn-ghost"
            style={{ padding: '7px 12px', fontSize: '13px', display: 'inline-flex', alignItems: 'center', gap: '6px' }}
          >
            <span>←</span>
            <span>{sourcePage === 'RegisterPage' ? 'Register' : isAuthenticated ? 'Projects' : 'Sign In'}</span>
          </button>
          <div className="hide-on-xs" style={{ width: '1px', height: '24px', background: 'rgba(108, 182, 255, 0.2)' }} />
          <span style={{ fontFamily: 'var(--font-display)', fontSize: '18px', fontWeight: 700, color: 'var(--color-text-primary)' }}>
            MemoryOS Feedback Center
          </span>
        </div>
        {!isAuthenticated && (
          <button
            type="button"
            onClick={() => navigate('/login')}
            className="btn-ghost"
            style={{ padding: '7px 14px', fontSize: '13px' }}
          >
            Sign In
          </button>
        )}
      </header>

      <main className="page-container--narrow" style={{ maxWidth: '720px' }}>
        <div className="card" style={{ padding: '28px', marginBottom: '24px' }}>
          <h1
            style={{
              fontFamily: 'var(--font-display)',
              fontSize: '26px',
              fontWeight: 700,
              color: 'var(--color-text-primary)',
              margin: '0 0 6px',
            }}
          >
            Feedback & Support
          </h1>
          <p style={{ fontSize: '14px', color: 'var(--color-text-muted)', margin: '0 0 20px', lineHeight: '22px' }}>
            Having trouble signing up, hit a bug, or want to suggest an improvement? Send us details directly and our team receives a notification at <strong style={{ color: 'var(--color-recall)' }}>support.memoryos@gmail.com</strong>.
          </p>

          <FeedbackFormContent
            sourcePage={sourcePage}
            allowProjectSelect={isAuthenticated}
            projects={userProjects}
            onClose={handleBack}
            closeLabel={sourcePage === 'RegisterPage' ? 'Back to Register' : 'Done'}
            onSubmitted={() => {
              if (isAuthenticated) {
                void queryClient.invalidateQueries({ queryKey: ['my-feedback'] });
              }
            }}
          />
        </div>

        {/* Authenticated users see only their own past submissions */}
        {isAuthenticated && myFeedback.length > 0 && (
          <div className="card" style={{ padding: '24px' }}>
            <h2 style={{ fontFamily: 'var(--font-display)', fontSize: '18px', fontWeight: 600, color: 'var(--color-text-primary)', margin: '0 0 14px' }}>
              Your Recent Submissions ({myFeedback.length})
            </h2>
            <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
              {myFeedback.map((item) => (
                <div
                  key={item.id}
                  style={{
                    padding: '12px 14px',
                    borderRadius: '12px',
                    background: 'rgba(14, 30, 72, 0.5)',
                    border: '1px solid rgba(108, 182, 255, 0.16)',
                    display: 'flex',
                    justifyContent: 'space-between',
                    alignItems: 'center',
                    flexWrap: 'wrap',
                    gap: '10px',
                  }}
                >
                  <div style={{ minWidth: 0, flex: '1 1 240px' }}>
                    <div style={{ fontSize: '14px', fontWeight: 600, color: 'var(--color-text-primary)' }}>
                      {item.subject}
                    </div>
                    <div style={{ fontSize: '12px', color: 'var(--color-text-muted)', marginTop: '3px' }}>
                      {item.feedback_type} · {item.source_page}
                      {item.project_name ? ` · ${item.project_name}` : ''}
                    </div>
                  </div>
                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexShrink: 0 }}>
                    <span className="badge badge--recall">{item.status}</span>
                    <span
                      style={{
                        fontSize: '11px',
                        padding: '3px 8px',
                        borderRadius: '6px',
                        background: item.notification_status === 'Sent' ? 'rgba(103, 213, 247, 0.12)' : 'rgba(235, 208, 167, 0.12)',
                        color: item.notification_status === 'Sent' ? 'var(--color-healthy)' : 'var(--color-stale)',
                      }}
                    >
                      Alert: {item.notification_status}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}
      </main>
    </div>
  );
}
