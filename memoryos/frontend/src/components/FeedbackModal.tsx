/**
 * MemoryOS — Reusable Context-Aware Feedback Modal (Phase 3)
 * Wraps FeedbackFormContent inside MemoryOS's viewport-safe modal pattern.
 */

import { useEffect } from 'react';
import FeedbackFormContent, { type FeedbackFormContentProps } from './FeedbackFormContent';

interface FeedbackModalProps extends FeedbackFormContentProps {
  isOpen: boolean;
  onClose: () => void;
  title?: string;
}

export default function FeedbackModal({
  isOpen,
  onClose,
  title = 'Share Feedback & Help',
  ...formProps
}: FeedbackModalProps) {
  useEffect(() => {
    if (!isOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [isOpen, onClose]);

  if (!isOpen) return null;

  return (
    <div
      className="modal-overlay"
      role="dialog"
      aria-modal="true"
      aria-labelledby="feedback-modal-title"
      onClick={onClose}
    >
      <div
        className="modal-card"
        style={{ maxWidth: '540px', padding: '26px 28px' }}
        onClick={(e) => e.stopPropagation()}
      >
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '16px', gap: '12px' }}>
          <div>
            <h2
              id="feedback-modal-title"
              style={{
                fontFamily: 'var(--font-display)',
                fontSize: '21px',
                fontWeight: 600,
                color: 'var(--color-text-primary)',
                margin: '0 0 4px',
              }}
            >
              {title}
            </h2>
            <p style={{ fontSize: '13px', color: 'var(--color-text-muted)', margin: 0 }}>
              Report a bug, request a feature, or ask for help with MemoryOS.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close feedback modal"
            className="btn-ghost"
            style={{ padding: '6px 10px', fontSize: '13px', lineHeight: 1, flexShrink: 0 }}
          >
            ✕
          </button>
        </div>

        <FeedbackFormContent {...formProps} onClose={onClose} />
      </div>
    </div>
  );
}
