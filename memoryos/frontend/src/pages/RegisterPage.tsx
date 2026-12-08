/**
 * MemoryOS — Register Page
 * Premium design matching the login page with animated backgrounds.
 */

import { useState } from 'react';
import type { FormEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { useAuthStore } from '../store/authStore';

export default function RegisterPage() {
  const [email, setEmail] = useState('');
  const [name, setName] = useState('');
  const [password, setPassword] = useState('');
  const { register, isLoading, error, clearError } = useAuthStore();
  const navigate = useNavigate();

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    await register(email, name, password);
    if (useAuthStore.getState().user) {
      navigate('/projects');
    }
  };

  const labelStyle: React.CSSProperties = {
    display: 'block',
    fontSize: '12px',
    fontWeight: 500,
    textTransform: 'uppercase',
    letterSpacing: '0.06em',
    color: 'var(--color-text-muted)',
    marginBottom: '8px',
  };

  const inputStyle: React.CSSProperties = {
    width: '100%',
    padding: '13px 16px',
    borderRadius: '12px',
    fontSize: '15px',
    lineHeight: '24px',
    fontFamily: 'var(--font-body)',
    background: 'var(--color-surface-raised)',
    color: 'var(--color-text-primary)',
    border: '1px solid rgba(108, 182, 255, 0.2)',
    outline: 'none',
    boxSizing: 'border-box' as const,
    transition: 'border-color 0.25s, box-shadow 0.25s',
  };

  return (
    <div style={{ minHeight: '100vh', display: 'flex', position: 'relative', overflow: 'hidden' }}>

      {/* Left hero panel */}
      <div style={{ flex: 1, display: 'flex', flexDirection: 'column', justifyContent: 'center', padding: '60px', position: 'relative', zIndex: 1 }}>
        <div style={{ maxWidth: '480px' }}>
          <div style={{ display: 'flex', alignItems: 'center', marginBottom: '32px' }}>
            <span style={{ fontFamily: 'var(--font-display)', fontSize: '24px', fontWeight: 700, color: '#f5f7ff', letterSpacing: '-0.02em' }}>MemoryOS</span>
          </div>
          <h1 style={{ fontFamily: 'var(--font-display)', fontSize: '44px', lineHeight: '52px', fontWeight: 700, color: 'var(--color-text-primary)', marginBottom: '20px' }}>
            Build with{' '}
            <span style={{ background: 'linear-gradient(135deg, #e0c4eb 0%, #86c1ff 55%, #1878d0 100%)', WebkitBackgroundClip: 'text', WebkitTextFillColor: 'transparent' }}>
              persistent
            </span>{' '}
            memory.
          </h1>
          <p style={{ fontSize: '17px', lineHeight: '28px', color: 'var(--color-text-muted)', marginBottom: '40px' }}>
            Create your workspace and give your AI partner the ability to remember everything — every decision, every conversation, forever.
          </p>
          <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
            {[
              { emoji: '✨', text: 'Free tier — no credit card required' },
              { emoji: '🔒', text: 'Your data stays yours, always encrypted' },
              { emoji: '⚡', text: 'Powered by Gemini + semantic vector search' },
            ].map((item) => (
              <div key={item.text} style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
                <span style={{ fontSize: '18px' }}>{item.emoji}</span>
                <span style={{ fontSize: '15px', color: 'var(--color-text-muted)' }}>{item.text}</span>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Right register form */}
      <div style={{ width: '480px', display: 'flex', alignItems: 'center', justifyContent: 'center', padding: '40px', position: 'relative', zIndex: 1 }}>
        <div
          style={{
            width: '100%',
            maxWidth: '380px',
            background: 'linear-gradient(160deg, rgba(12, 26, 62, 0.94) 0%, rgba(6, 15, 36, 0.98) 100%)',
            border: '1px solid rgba(108, 182, 255, 0.2)',
            borderRadius: '20px',
            padding: '40px 32px',
            boxShadow: '0 16px 64px rgba(2, 9, 22, 0.8), 0 0 0 1px rgba(214, 184, 224, 0.1)',
          }}
        >
          <h2 style={{ fontFamily: 'var(--font-display)', fontSize: '24px', fontWeight: 600, color: 'var(--color-text-primary)', marginBottom: '4px' }}>
            Create account
          </h2>
          <p style={{ fontSize: '14px', color: 'var(--color-text-muted)', marginBottom: '28px' }}>
            Get started with MemoryOS
          </p>

          {error && (
            <div style={{ marginBottom: '20px', padding: '12px 16px', borderRadius: '10px', fontSize: '13px', background: 'rgba(248, 165, 184, 0.12)', border: '1px solid rgba(248, 165, 184, 0.35)', color: 'var(--color-conflict)', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <span>{error}</span>
              <button onClick={clearError} style={{ background: 'none', border: 'none', color: 'inherit', cursor: 'pointer', opacity: 0.6, fontSize: '14px', padding: '0 0 0 8px' }}>✕</button>
            </div>
          )}

          <form onSubmit={handleSubmit} noValidate>
            <div style={{ marginBottom: '18px' }}>
              <label htmlFor="register-name" style={labelStyle}>Full Name</label>
              <input id="register-name" type="text" value={name} onChange={(e) => setName(e.target.value)} required placeholder="Pulkit Chugh" style={inputStyle}
                onFocus={(e) => { e.target.style.borderColor = 'var(--color-recall)'; e.target.style.boxShadow = '0 0 0 3px rgba(108, 182, 255, 0.18)'; }}
                onBlur={(e) => { e.target.style.borderColor = 'rgba(108, 182, 255, 0.2)'; e.target.style.boxShadow = 'none'; }}
              />
            </div>
            <div style={{ marginBottom: '18px' }}>
              <label htmlFor="register-email" style={labelStyle}>Email</label>
              <input id="register-email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required placeholder="you@example.com" style={inputStyle}
                onFocus={(e) => { e.target.style.borderColor = 'var(--color-recall)'; e.target.style.boxShadow = '0 0 0 3px rgba(108, 182, 255, 0.18)'; }}
                onBlur={(e) => { e.target.style.borderColor = 'rgba(108, 182, 255, 0.2)'; e.target.style.boxShadow = 'none'; }}
              />
            </div>
            <div style={{ marginBottom: '28px' }}>
              <label htmlFor="register-password" style={labelStyle}>Password</label>
              <input id="register-password" type="password" value={password} onChange={(e) => setPassword(e.target.value)} required minLength={8} placeholder="Min 8 characters" style={inputStyle}
                onFocus={(e) => { e.target.style.borderColor = 'var(--color-recall)'; e.target.style.boxShadow = '0 0 0 3px rgba(108, 182, 255, 0.18)'; }}
                onBlur={(e) => { e.target.style.borderColor = 'rgba(108, 182, 255, 0.2)'; e.target.style.boxShadow = 'none'; }}
              />
              <div style={{ marginTop: '6px', fontSize: '11px', color: 'var(--color-text-muted)', lineHeight: '16px' }}>
                Must be 8+ characters with uppercase, lowercase, and a number.
              </div>
            </div>
            <button id="register-submit" type="submit" disabled={isLoading} className="btn-primary" style={{ width: '100%', padding: '13px', fontSize: '15px' }}>
              {isLoading ? 'Creating account...' : 'Create Account'}
            </button>
          </form>

          <div style={{ height: '1px', margin: '24px 0', background: 'linear-gradient(90deg, transparent, rgba(214, 184, 224, 0.25), rgba(108, 182, 255, 0.3), transparent)' }} />

          <p style={{ textAlign: 'center', fontSize: '14px', color: 'var(--color-text-muted)' }}>
            Already have an account?{' '}
            <Link to="/login" style={{ color: 'var(--color-recall)', textDecoration: 'none', fontWeight: 500 }}>Sign in</Link>
          </p>
        </div>
      </div>
    </div>
  );
}
