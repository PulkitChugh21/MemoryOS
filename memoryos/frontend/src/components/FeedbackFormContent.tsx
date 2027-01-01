/**
 * MemoryOS — Reusable Context-Aware Feedback Form Core (Phase 3)
 * Shared by FeedbackModal and FeedbackPage so validation, contextual capture,
 * and submission states stay identical everywhere.
 */

import { useEffect, useState } from 'react';
import type { FormEvent } from 'react';
import {
  feedbackApi,
  type FeedbackSourcePage,
  type FeedbackSubmitResponse,
  type FeedbackType,
} from '../api/client';
import { useAuthStore } from '../store/authStore';

export interface FeedbackContextProject {
  id: string;
  name: string;
}

export interface FeedbackFormContentProps {
  sourcePage: FeedbackSourcePage;
  projectId?: string | null;
  projectName?: string | null;
  allowProjectSelect?: boolean;
  projects?: FeedbackContextProject[];
  onClose?: () => void;
  onSubmitted?: (result: FeedbackSubmitResponse) => void;
  closeLabel?: string;
}

const FEEDBACK_TYPES: FeedbackType[] = [
  'Bug / Technical Issue',
  'Feature Request',
  'UI / UX Suggestion',
  'General Feedback',
  'Other',
];

const EMAIL_REGEX = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

type SubmitPhase = 'idle' | 'submitting' | 'saved_sent' | 'saved_email_failed' | 'error';

export default function FeedbackFormContent({
  sourcePage,
  projectId = null,
  projectName = null,
  allowProjectSelect = false,
  projects = [],
  onClose,
  onSubmitted,
  closeLabel = 'Close',
}: FeedbackFormContentProps) {
  const { user } = useAuthStore();

  const [feedbackType, setFeedbackType] = useState<FeedbackType>('Bug / Technical Issue');
  const [email, setEmail] = useState(user?.email || '');
  const [subject, setSubject] = useState('');
  const [description, setDescription] = useState('');
  const [selectedProjectId, setSelectedProjectId] = useState<string>(projectId || '');
  const [honeypot, setHoneypot] = useState('');

  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [phase, setPhase] = useState<SubmitPhase>('idle');
  const [resultInfo, setResultInfo] = useState<FeedbackSubmitResponse | null>(null);
  const [submitError, setSubmitError] = useState('');

  useEffect(() => {
    if (user?.email) {
      setEmail((prev) => prev || user.email);
    }
  }, [user?.email]);

  useEffect(() => {
    setSelectedProjectId(projectId || '');
  }, [projectId]);

  const effectiveProjectId = allowProjectSelect
    ? selectedProjectId || null
    : projectId || null;

  const effectiveProjectName = allowProjectSelect
    ? projects.find((p) => p.id === selectedProjectId)?.name || null
    : projectName || null;

  const validate = (): boolean => {
    const nextErrors: Record<string, string> = {};
    const trimmedEmail = email.trim();
    const trimmedSubject = subject.trim();
    const trimmedDescription = description.trim();

    if (!trimmedEmail || !EMAIL_REGEX.test(trimmedEmail)) {
      nextErrors.email = 'Please enter a valid email address.';
    }
    if (!trimmedSubject) {
      nextErrors.subject = 'Subject is required.';
    } else if (trimmedSubject.length < 3) {
      nextErrors.subject = 'Subject must be at least 3 characters.';
    } else if (trimmedSubject.length > 200) {
      nextErrors.subject = 'Subject cannot exceed 200 characters.';
    }
    if (!trimmedDescription) {
      nextErrors.description = 'Please describe your feedback.';
    } else if (trimmedDescription.length < 10) {
      nextErrors.description = 'Please provide at least 10 characters describing your feedback.';
    } else if (trimmedDescription.length > 4000) {
      nextErrors.description = 'Your description exceeds the allowed length.';
    }

    setFieldErrors(nextErrors);
    return Object.keys(nextErrors).length === 0;
  };

  const handleSubmit = async (e?: FormEvent) => {
    if (e) e.preventDefault();
    if (phase === 'submitting') return;
    if (!validate()) return;

    setPhase('submitting');
    setSubmitError('');

    try {
      const { data } = await feedbackApi.submit({
        email: email.trim(),
        feedback_type: feedbackType,
        subject: subject.trim(),
        description: description.trim(),
        source_page: sourcePage,
        project_id: effectiveProjectId,
        website: honeypot,
      });
      setResultInfo(data);
      setPhase(data.email_sent ? 'saved_sent' : 'saved_email_failed');
      onSubmitted?.(data);
    } catch (err: any) {
      const statusCode = err.response?.status;
      const apiMsg =
        err.response?.data?.detail?.error?.message ||
        err.response?.data?.error?.message;
      let friendly =
        'Something went wrong while submitting your feedback. Please check your connection and try again.';

      if (!err.response) {
        friendly = 'Cannot reach the server right now. Please check your internet connection and try again.';
      } else if (err.code === 'ECONNABORTED') {
        friendly = 'The request timed out. Please try again in a moment.';
      } else if (statusCode === 429) {
        friendly = apiMsg || 'Too many submissions. Please wait a few minutes before trying again.';
      } else if (statusCode === 422 && Array.isArray(err.response?.data?.detail)) {
        const firstMsg = err.response.data.detail[0]?.msg;
        if (firstMsg) friendly = String(firstMsg);
      } else if (apiMsg) {
        friendly = apiMsg;
      }

      setSubmitError(friendly);
      setPhase('error');
    }
  };

  const resetForAnother = () => {
    setSubject('');
    setDescription('');
    setFieldErrors({});
    setSubmitError('');
    setResultInfo(null);
    setPhase('idle');
  };

  const labelStyle: React.CSSProperties = {
    display: 'block',
    fontSize: '12px',
    fontWeight: 500,
    textTransform: 'uppercase',
    letterSpacing: '0.06em',
    color: 'var(--color-text-muted)',
    marginBottom: '6px',
  };

  const inputStyle: React.CSSProperties = {
    width: '100%',
    padding: '11px 14px',
    borderRadius: '11px',
    fontSize: '14px',
    lineHeight: '20px',
    fontFamily: 'var(--font-body)',
    background: 'var(--color-surface-raised)',
    color: 'var(--color-text-primary)',
    border: '1px solid rgba(108, 182, 255, 0.22)',
    outline: 'none',
    boxSizing: 'border-box',
  };

  // Terminal outcome screens (saved+sent vs saved+email-failed)
  if (phase === 'saved_sent' || phase === 'saved_email_failed') {
    const isFullSuccess = phase === 'saved_sent';
    return (
      <div style={{ padding: '8px 0 4px', textAlign: 'center', animation: 'fade-in 0.2s ease-out' }}>
        <div
          style={{
            width: '54px',
            height: '54px',
            margin: '0 auto 14px',
            borderRadius: '16px',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'center',
            fontSize: '26px',
            background: isFullSuccess ? 'rgba(103, 213, 247, 0.16)' : 'rgba(235, 208, 167, 0.16)',
            border: `1px solid ${isFullSuccess ? 'rgba(103, 213, 247, 0.35)' : 'rgba(235, 208, 167, 0.4)'}`,
          }}
        >
          {isFullSuccess ? '✓' : '📥'}
        </div>
        <h3
          style={{
            fontFamily: 'var(--font-display)',
            fontSize: '20px',
            fontWeight: 600,
            color: isFullSuccess ? 'var(--color-healthy)' : 'var(--color-stale)',
            margin: '0 0 10px',
          }}
        >
          {resultInfo?.title || (isFullSuccess ? 'Thank you for your feedback!' : 'Your feedback has been received!')}
        </h3>
        <p style={{ fontSize: '14px', color: 'var(--color-text-muted)', lineHeight: '22px', margin: '0 0 18px' }}>
          {resultInfo?.message}
        </p>
        {resultInfo?.id && (
          <div style={{ fontSize: '12px', color: 'var(--color-text-muted)', marginBottom: '20px', fontFamily: 'var(--font-mono)' }}>
            Ref: {resultInfo.id.slice(0, 8)} · Status: {resultInfo.status}
          </div>
        )}
        <div style={{ display: 'flex', gap: '10px', justifyContent: 'center', flexWrap: 'wrap' }}>
          <button type="button" onClick={resetForAnother} className="btn-ghost" style={{ padding: '10px 16px', fontSize: '13px' }}>
            Send Another
          </button>
          {onClose && (
            <button type="button" onClick={onClose} className="btn-primary" style={{ padding: '10px 20px', fontSize: '14px' }}>
              {closeLabel}
            </button>
          )}
        </div>
      </div>
    );
  }

  return (
    <form onSubmit={handleSubmit} noValidate>
      {/* Contextual indicator */}
      <div
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          alignItems: 'center',
          gap: '8px',
          marginBottom: '16px',
          padding: '8px 12px',
          borderRadius: '10px',
          background: 'rgba(14, 30, 72, 0.55)',
          border: '1px solid rgba(108, 182, 255, 0.18)',
          fontSize: '12px',
          color: 'var(--color-text-muted)',
        }}
      >
        <span>Context:</span>
        <span style={{ color: 'var(--color-recall)', fontWeight: 600 }}>{sourcePage}</span>
        {effectiveProjectName && (
          <>
            <span>·</span>
            <span>
              Project: <strong style={{ color: 'var(--color-text-primary)' }}>{effectiveProjectName}</strong>
            </span>
          </>
        )}
      </div>

      {/* Submission failure alert (preserves entered form fields) */}
      {phase === 'error' && submitError && (
        <div
          id="feedback-error-banner"
          style={{
            marginBottom: '16px',
            padding: '12px 14px',
            borderRadius: '10px',
            background: 'rgba(248, 165, 184, 0.12)',
            border: '1px solid rgba(248, 165, 184, 0.35)',
            color: 'var(--color-conflict)',
            fontSize: '13px',
            lineHeight: '20px',
          }}
        >
          <div style={{ fontWeight: 600, marginBottom: '4px' }}>Unable to submit feedback</div>
          <div>{submitError}</div>
        </div>
      )}

      {/* Optional Project Selector (ProjectsPage & authenticated FeedbackPage only) */}
      {allowProjectSelect && projects.length > 0 && (
        <div style={{ marginBottom: '14px' }}>
          <label htmlFor="feedback-project-select" style={labelStyle}>
            Related Project (Optional)
          </label>
          <select
            id="feedback-project-select"
            value={selectedProjectId}
            onChange={(e) => setSelectedProjectId(e.target.value)}
            disabled={phase === 'submitting'}
            style={inputStyle}
          >
            <option value="">General / No specific project</option>
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        </div>
      )}

      {/* Feedback Type */}
      <div style={{ marginBottom: '14px' }}>
        <label htmlFor="feedback-type-select" style={labelStyle}>
          Feedback Type
        </label>
        <select
          id="feedback-type-select"
          value={feedbackType}
          onChange={(e) => setFeedbackType(e.target.value as FeedbackType)}
          disabled={phase === 'submitting'}
          style={inputStyle}
        >
          {FEEDBACK_TYPES.map((t) => (
            <option key={t} value={t}>
              {t}
            </option>
          ))}
        </select>
      </div>

      {/* Email Address */}
      <div style={{ marginBottom: '14px' }}>
        <label htmlFor="feedback-email-input" style={labelStyle}>
          Email Address *
        </label>
        <input
          id="feedback-email-input"
          type="email"
          value={email}
          onChange={(e) => {
            setEmail(e.target.value);
            if (fieldErrors.email) setFieldErrors((prev) => ({ ...prev, email: '' }));
          }}
          disabled={phase === 'submitting'}
          placeholder="you@example.com"
          style={{
            ...inputStyle,
            borderColor: fieldErrors.email ? 'var(--color-conflict)' : 'rgba(108, 182, 255, 0.22)',
          }}
        />
        {fieldErrors.email && (
          <div style={{ marginTop: '5px', fontSize: '12px', color: 'var(--color-conflict)' }}>
            {fieldErrors.email}
          </div>
        )}
      </div>

      {/* Subject */}
      <div style={{ marginBottom: '14px' }}>
        <label htmlFor="feedback-subject-input" style={labelStyle}>
          Subject *
        </label>
        <input
          id="feedback-subject-input"
          type="text"
          maxLength={200}
          value={subject}
          onChange={(e) => {
            setSubject(e.target.value);
            if (fieldErrors.subject) setFieldErrors((prev) => ({ ...prev, subject: '' }));
          }}
          disabled={phase === 'submitting'}
          placeholder="Short summary of the bug, idea, or question"
          style={{
            ...inputStyle,
            borderColor: fieldErrors.subject ? 'var(--color-conflict)' : 'rgba(108, 182, 255, 0.22)',
          }}
        />
        {fieldErrors.subject && (
          <div style={{ marginTop: '5px', fontSize: '12px', color: 'var(--color-conflict)' }}>
            {fieldErrors.subject}
          </div>
        )}
      </div>

      {/* Description */}
      <div style={{ marginBottom: '18px' }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <label htmlFor="feedback-description-input" style={labelStyle}>
            Description *
          </label>
          <span style={{ fontSize: '11px', color: 'var(--color-text-muted)' }}>
            {description.length}/4000
          </span>
        </div>
        <textarea
          id="feedback-description-input"
          rows={4}
          maxLength={4000}
          value={description}
          onChange={(e) => {
            setDescription(e.target.value);
            if (fieldErrors.description) setFieldErrors((prev) => ({ ...prev, description: '' }));
          }}
          disabled={phase === 'submitting'}
          placeholder="Describe what happened, steps to reproduce, or what you'd like to see improved..."
          style={{
            ...inputStyle,
            resize: 'vertical',
            minHeight: '108px',
            borderColor: fieldErrors.description ? 'var(--color-conflict)' : 'rgba(108, 182, 255, 0.22)',
          }}
        />
        {fieldErrors.description && (
          <div style={{ marginTop: '5px', fontSize: '12px', color: 'var(--color-conflict)' }}>
            {fieldErrors.description}
          </div>
        )}
      </div>

      {/* Hidden Honeypot */}
      <div style={{ position: 'absolute', left: '-9999px', width: '1px', height: '1px', overflow: 'hidden' }} aria-hidden="true">
        <label htmlFor="feedback-website-hp">Website</label>
        <input
          id="feedback-website-hp"
          type="text"
          tabIndex={-1}
          autoComplete="off"
          value={honeypot}
          onChange={(e) => setHoneypot(e.target.value)}
        />
      </div>

      {/* Actions */}
      <div style={{ display: 'flex', gap: '10px', justifyContent: 'flex-end', flexWrap: 'wrap' }}>
        {onClose && (
          <button
            type="button"
            onClick={onClose}
            disabled={phase === 'submitting'}
            className="btn-ghost"
            style={{ padding: '11px 16px', fontSize: '14px' }}
          >
            Cancel
          </button>
        )}
        <button
          id="feedback-submit-button"
          type="submit"
          disabled={phase === 'submitting'}
          className="btn-primary"
          style={{ padding: '11px 22px', fontSize: '14px', display: 'inline-flex', alignItems: 'center', gap: '8px' }}
        >
          {phase === 'submitting' ? (
            <>
              <span className="loading-dots" style={{ transform: 'scale(0.8)' }}>
                <span /><span /><span />
              </span>
              Submitting your feedback...
            </>
          ) : phase === 'error' ? (
            'Try Again'
          ) : (
            'Submit Feedback'
          )}
        </button>
      </div>
    </form>
  );
}
