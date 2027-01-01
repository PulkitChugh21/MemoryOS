/**
 * MemoryOS — Memory Health Dashboard (Phase 3)
 * Coverage score, freshness percentage, unresolved conflicts resolution,
 * knowledge gaps, stale facts restoration, and on-demand self-healing scan.
 */

import { useEffect, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  factsApi,
  memoryApi,
  projectsApi,
  type ConflictItem,
  type MemoryHealthData,
  type SelfHealRunResult,
} from '../api/client';
import FeedbackModal from '../components/FeedbackModal';

interface StaleFact {
  id: string;
  fact_type: string;
  key: string;
  value: string;
  is_stale: boolean;
  confidence: number;
  updated_at: string;
}

const SEVERITY_COLOR: Record<string, string> = {
  high: 'var(--color-conflict)',
  medium: 'var(--color-stale)',
  low: 'var(--color-recall)',
};

export default function HealthPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [isScanning, setIsScanning] = useState(false);
  const [scanSummary, setScanSummary] = useState<SelfHealRunResult | null>(null);
  const [actionError, setActionError] = useState('');
  const [resolvingId, setResolvingId] = useState<string | null>(null);
  const [editingConflictId, setEditingConflictId] = useState<string | null>(null);
  const [mergedValue, setMergedValue] = useState('');
  const [restoringFactId, setRestoringFactId] = useState<string | null>(null);
  const [showFeedback, setShowFeedback] = useState(false);

  const { data: project, isError: projectError } = useQuery<any>({
    queryKey: ['project', projectId],
    queryFn: async () => (await projectsApi.get(projectId!)).data,
    enabled: Boolean(projectId),
    initialData: () => {
      if (!projectId) return undefined;
      return (
        queryClient.getQueryData(['project', projectId]) ||
        (queryClient.getQueryData(['workspace', projectId]) as any)?.project
      );
    },
  });

  const { data: health, isLoading: loadingHealth } = useQuery<MemoryHealthData>({
    queryKey: ['memory-health', projectId],
    queryFn: async () => (await memoryApi.health(projectId!)).data,
    enabled: Boolean(projectId),
  });

  const { data: conflicts = [], isLoading: loadingConflicts } = useQuery<ConflictItem[]>({
    queryKey: ['memory-conflicts', projectId],
    queryFn: async () => (await memoryApi.conflicts(projectId!, 'unresolved')).data.conflicts || [],
    enabled: Boolean(projectId),
  });

  const { data: staleFacts = [] } = useQuery<StaleFact[]>({
    queryKey: ['stale-facts', projectId],
    queryFn: async () => {
      const all: StaleFact[] = (await factsApi.list(projectId!, { include_stale: true, limit: 200 })).data.facts || [];
      return all.filter((f) => f.is_stale);
    },
    enabled: Boolean(projectId),
  });

  useEffect(() => {
    if (projectError) navigate('/projects');
  }, [projectError, navigate]);

  const invalidateHealthBundle = () => {
    queryClient.invalidateQueries({ queryKey: ['memory-health', projectId] });
    queryClient.invalidateQueries({ queryKey: ['memory-conflicts', projectId] });
    queryClient.invalidateQueries({ queryKey: ['stale-facts', projectId] });
    queryClient.invalidateQueries({ queryKey: ['workspace', projectId] });
  };

  const handleRunScan = async () => {
    if (!projectId || isScanning) return;
    setIsScanning(true);
    setActionError('');
    try {
      const { data } = await memoryApi.selfHeal(projectId);
      setScanSummary(data);
      queryClient.setQueryData(['memory-health', projectId], data.health);
      invalidateHealthBundle();
    } catch (err: any) {
      setActionError(
        err.response?.data?.detail?.error?.message || 'Failed to run self-healing scan.'
      );
    } finally {
      setIsScanning(false);
    }
  };

  const handleResolveConflict = async (
    conflictId: string,
    action: 'keep_a' | 'keep_b' | 'dismiss' | 'update'
  ) => {
    if (!projectId || resolvingId) return;
    setResolvingId(conflictId);
    setActionError('');
    try {
      await memoryApi.resolveConflict(projectId, conflictId, {
        action,
        merged_value: action === 'update' ? mergedValue.trim() : undefined,
      });
      setEditingConflictId(null);
      setMergedValue('');
      invalidateHealthBundle();
    } catch (err: any) {
      setActionError(
        err.response?.data?.detail?.error?.message || 'Could not resolve conflict.'
      );
    } finally {
      setResolvingId(null);
    }
  };

  const handleRestoreFact = async (factId: string) => {
    if (!projectId || restoringFactId) return;
    setRestoringFactId(factId);
    setActionError('');
    try {
      await memoryApi.restoreFact(projectId, factId);
      invalidateHealthBundle();
    } catch (err: any) {
      setActionError(
        err.response?.data?.detail?.error?.message || 'Could not restore fact.'
      );
    } finally {
      setRestoringFactId(null);
    }
  };

  const healthColor =
    (health?.health_score ?? 100) >= 80
      ? 'var(--color-healthy)'
      : (health?.health_score ?? 100) >= 55
        ? 'var(--color-stale)'
        : 'var(--color-conflict)';

  return (
    <div style={{ minHeight: '100vh' }}>
      <header className="app-header">
        <div style={{ display: 'flex', alignItems: 'center', gap: '12px', minWidth: 0, flex: 1 }}>
          <button
            onClick={() => navigate(`/chat/${projectId}`)}
            className="btn-ghost"
            style={{ padding: '7px 12px', fontSize: '13px', display: 'flex', alignItems: 'center', gap: '6px', flexShrink: 0 }}
          >
            <span style={{ fontSize: '16px' }}>←</span> <span className="hide-on-xs">Chat</span>
          </button>
          <div className="hide-on-xs" style={{ width: '1px', height: '24px', background: 'rgba(108, 182, 255, 0.2)', flexShrink: 0 }} />
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', minWidth: 0 }}>
            <span style={{ fontSize: '18px', flexShrink: 0 }}>🩹</span>
            <span style={{ fontFamily: 'var(--font-display)', fontSize: '17px', fontWeight: 600, color: 'var(--color-text-primary)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
              {project?.name || 'Loading...'} — Memory Health
            </span>
          </div>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexShrink: 0 }}>
          <button onClick={() => navigate(`/files/${projectId}`)} className="btn-ghost" style={{ padding: '7px 12px', fontSize: '13px' }}>
            📁 <span className="hide-on-xs">Files</span>
          </button>
          <button onClick={() => navigate(`/timeline/${projectId}`)} className="btn-ghost" style={{ padding: '7px 12px', fontSize: '13px' }}>
            📅 <span className="hide-on-xs">Timeline</span>
          </button>
          <button
            type="button"
            onClick={() => setShowFeedback(true)}
            className="btn-ghost"
            style={{ padding: '7px 12px', fontSize: '13px' }}
            title="Share project feedback"
          >
            💬 <span className="hide-on-xs">Feedback</span>
          </button>
        </div>
      </header>

      <main className="page-container--medium">
        {/* Title & Scan Action */}
        <div className="page-title-row" style={{ marginBottom: '24px' }}>
          <div>
            <h1 style={{ fontFamily: 'var(--font-display)', fontSize: '28px', fontWeight: 700, color: 'var(--color-text-primary)', margin: '0 0 6px' }}>
              Memory Health Dashboard
            </h1>
            <p style={{ fontSize: '14px', color: 'var(--color-text-muted)', margin: 0 }}>
              Phase 3 self-healing sweeps detect contradictions, stale TTL facts, old episode summaries, and missing context.
            </p>
          </div>
          <button
            id="run-self-heal-button"
            type="button"
            onClick={handleRunScan}
            disabled={isScanning}
            className="btn-primary"
            style={{ padding: '11px 20px', fontSize: '14px', flexShrink: 0 }}
          >
            {isScanning ? 'Scanning Memory...' : 'Run Self-Healing Scan'}
          </button>
        </div>

        {actionError && (
          <div style={{ marginBottom: '18px', padding: '12px 16px', borderRadius: '10px', fontSize: '13px', background: 'rgba(248, 165, 184, 0.12)', border: '1px solid rgba(248, 165, 184, 0.35)', color: 'var(--color-conflict)' }}>
            {actionError}
          </div>
        )}

        {scanSummary && (
          <div style={{ marginBottom: '20px', padding: '12px 16px', borderRadius: '12px', fontSize: '13px', background: 'rgba(103, 213, 247, 0.1)', border: '1px solid rgba(103, 213, 247, 0.28)', color: 'var(--color-healthy)' }}>
            Self-healing scan finished: <strong>{scanSummary.conflicts_detected}</strong> conflict(s) flagged,{' '}
            <strong>{scanSummary.facts_marked_stale}</strong> stale fact(s) swept,{' '}
            <strong>{scanSummary.episodes_consolidated}</strong> old episode(s) consolidated, and{' '}
            <strong>{scanSummary.gaps_found}</strong> gap(s) surfaced.
          </div>
        )}

        {/* Metrics Grid */}
        {loadingHealth ? (
          <div style={{ textAlign: 'center', padding: '40px' }}>
            <div className="loading-dots"><span /><span /><span /></div>
          </div>
        ) : health && (
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(170px, 1fr))', gap: '14px', marginBottom: '28px' }}>
            <div className="stat-card">
              <div className="text-caption" style={{ color: 'var(--color-text-muted)', marginBottom: '6px' }}>Overall Health</div>
              <div style={{ fontFamily: 'var(--font-display)', fontSize: '30px', fontWeight: 700, color: healthColor }}>
                {health.health_score}%
              </div>
            </div>
            <div className="stat-card">
              <div className="text-caption" style={{ color: 'var(--color-text-muted)', marginBottom: '6px' }}>Coverage Score</div>
              <div style={{ fontFamily: 'var(--font-display)', fontSize: '30px', fontWeight: 700, color: 'var(--color-recall)' }}>
                {health.coverage_score}%
              </div>
            </div>
            <div className="stat-card">
              <div className="text-caption" style={{ color: 'var(--color-text-muted)', marginBottom: '6px' }}>Freshness</div>
              <div style={{ fontFamily: 'var(--font-display)', fontSize: '30px', fontWeight: 700, color: 'var(--color-healthy)' }}>
                {health.freshness_percentage}%
              </div>
              <div style={{ fontSize: '12px', color: 'var(--color-text-muted)' }}>
                {health.fresh_facts}/{health.total_facts} fresh facts
              </div>
            </div>
            <div className="stat-card">
              <div className="text-caption" style={{ color: 'var(--color-text-muted)', marginBottom: '6px' }}>Conflicts</div>
              <div style={{ fontFamily: 'var(--font-display)', fontSize: '30px', fontWeight: 700, color: health.unresolved_conflicts > 0 ? 'var(--color-conflict)' : 'var(--color-healthy)' }}>
                {health.unresolved_conflicts}
              </div>
              <div style={{ fontSize: '12px', color: 'var(--color-text-muted)' }}>
                {health.compressed_episodes}/{health.total_episodes} turns compressed
              </div>
            </div>
          </div>
        )}

        {/* Unresolved Conflicts */}
        <section style={{ marginBottom: '28px' }}>
          <h2 style={{ fontFamily: 'var(--font-display)', fontSize: '19px', fontWeight: 600, color: 'var(--color-text-primary)', margin: '0 0 12px' }}>
            ⚖️ Unresolved Conflicts ({conflicts.length})
          </h2>
          {loadingConflicts ? (
            <div className="loading-dots"><span /><span /><span /></div>
          ) : conflicts.length === 0 ? (
            <div className="card" style={{ padding: '20px', color: 'var(--color-text-muted)', fontSize: '14px' }}>
              No unresolved conflicts detected. Stored project facts are consistent.
            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
              {conflicts.map((c) => (
                <div key={c.id} className="card" style={{ padding: '20px' }}>
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '8px', marginBottom: '12px' }}>
                    <span className="badge" style={{ background: 'rgba(248, 165, 184, 0.14)', color: 'var(--color-conflict)', border: '1px solid rgba(248, 165, 184, 0.35)' }}>
                      {c.conflict_type.replace('_', ' ')}
                    </span>
                    <span style={{ fontSize: '12px', color: 'var(--color-text-muted)' }}>{c.description}</span>
                  </div>

                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(220px, 1fr))', gap: '12px', marginBottom: '14px' }}>
                    {[
                      { label: 'Fact A', fact: c.fact_a },
                      { label: 'Fact B', fact: c.fact_b },
                    ].map(({ label, fact }) => (
                      <div key={label} style={{ padding: '12px 14px', borderRadius: '10px', background: 'rgba(14, 30, 72, 0.65)', border: '1px solid rgba(108, 182, 255, 0.18)' }}>
                        <div style={{ fontSize: '11px', fontWeight: 600, color: 'var(--color-recall)', textTransform: 'uppercase', marginBottom: '4px' }}>
                          {label} · {fact?.fact_type || 'fact'}
                        </div>
                        <div style={{ fontSize: '13px', fontWeight: 600, color: 'var(--color-text-primary)', marginBottom: '4px' }}>
                          {fact?.key || 'Removed fact'}
                        </div>
                        <div style={{ fontSize: '13px', color: 'var(--color-text-muted)', lineHeight: '19px' }}>
                          {fact?.value || '—'}
                        </div>
                      </div>
                    ))}
                  </div>

                  {editingConflictId === c.id && (
                    <div style={{ marginBottom: '14px' }}>
                      <input
                        type="text"
                        value={mergedValue}
                        onChange={(e) => setMergedValue(e.target.value)}
                        placeholder="Enter reconciled fact value..."
                        className="input-field"
                        style={{ width: '100%', padding: '10px 14px', fontSize: '14px', marginBottom: '8px' }}
                      />
                      <div style={{ display: 'flex', gap: '8px' }}>
                        <button
                          type="button"
                          onClick={() => handleResolveConflict(c.id, 'update')}
                          disabled={resolvingId === c.id || !mergedValue.trim()}
                          className="btn-primary"
                          style={{ padding: '8px 14px', fontSize: '13px' }}
                        >
                          Save Updated Fact
                        </button>
                        <button
                          type="button"
                          onClick={() => { setEditingConflictId(null); setMergedValue(''); }}
                          className="btn-ghost"
                          style={{ padding: '8px 14px', fontSize: '13px' }}
                        >
                          Cancel
                        </button>
                      </div>
                    </div>
                  )}

                  <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
                    <button
                      type="button"
                      disabled={resolvingId === c.id}
                      onClick={() => handleResolveConflict(c.id, 'keep_a')}
                      className="btn-ghost"
                      style={{ padding: '7px 12px', fontSize: '12px', color: 'var(--color-healthy)' }}
                    >
                      Keep Fact A
                    </button>
                    <button
                      type="button"
                      disabled={resolvingId === c.id}
                      onClick={() => handleResolveConflict(c.id, 'keep_b')}
                      className="btn-ghost"
                      style={{ padding: '7px 12px', fontSize: '12px', color: 'var(--color-recall-bright)' }}
                    >
                      Keep Fact B
                    </button>
                    <button
                      type="button"
                      disabled={resolvingId === c.id}
                      onClick={() => {
                        setEditingConflictId(c.id);
                        setMergedValue(c.fact_a?.value || c.fact_b?.value || '');
                      }}
                      className="btn-ghost"
                      style={{ padding: '7px 12px', fontSize: '12px' }}
                    >
                      Update Value
                    </button>
                    <button
                      type="button"
                      disabled={resolvingId === c.id}
                      onClick={() => handleResolveConflict(c.id, 'dismiss')}
                      className="btn-ghost"
                      style={{ padding: '7px 12px', fontSize: '12px' }}
                    >
                      Dismiss
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>

        {/* Knowledge Gaps */}
        <section style={{ marginBottom: '28px' }}>
          <h2 style={{ fontFamily: 'var(--font-display)', fontSize: '19px', fontWeight: 600, color: 'var(--color-text-primary)', margin: '0 0 12px' }}>
            🔍 Knowledge Gaps ({health?.knowledge_gaps?.length ?? 0})
          </h2>
          {!health?.knowledge_gaps || health.knowledge_gaps.length === 0 ? (
            <div className="card" style={{ padding: '20px', color: 'var(--color-text-muted)', fontSize: '14px' }}>
              No active knowledge gaps flagged for this workspace.
            </div>
          ) : (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
              {health.knowledge_gaps.map((gap, idx) => (
                <div key={idx} className="card" style={{ padding: '16px 18px', display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '12px' }}>
                  <div style={{ minWidth: 0, flex: '1 1 280px' }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: '8px', marginBottom: '4px' }}>
                      <span style={{ fontSize: '11px', fontWeight: 700, textTransform: 'uppercase', color: SEVERITY_COLOR[gap.severity] || 'var(--color-recall)' }}>
                        {gap.severity}
                      </span>
                      <span style={{ fontSize: '14px', fontWeight: 600, color: 'var(--color-text-primary)' }}>{gap.topic}</span>
                    </div>
                    <div style={{ fontSize: '13px', color: 'var(--color-text-primary)', marginBottom: '2px' }}>{gap.question}</div>
                    <div style={{ fontSize: '12px', color: 'var(--color-text-muted)' }}>{gap.reason}</div>
                  </div>
                  <button
                    type="button"
                    onClick={() => navigate(`/chat/${projectId}`)}
                    className="btn-ghost"
                    style={{ padding: '7px 12px', fontSize: '12px', flexShrink: 0 }}
                  >
                    Clarify in Chat →
                  </button>
                </div>
              ))}
            </div>
          )}
        </section>

        {/* Stale Facts */}
        {staleFacts.length > 0 && (
          <section>
            <h2 style={{ fontFamily: 'var(--font-display)', fontSize: '19px', fontWeight: 600, color: 'var(--color-stale)', margin: '0 0 12px' }}>
              ⏳ Stale Facts ({staleFacts.length})
            </h2>
            <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
              {staleFacts.map((fact) => (
                <div key={fact.id} className="card" style={{ padding: '14px 18px', display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: '12px' }}>
                  <div style={{ minWidth: 0, flex: '1 1 260px' }}>
                    <div style={{ fontSize: '11px', fontWeight: 600, color: 'var(--color-stale)', textTransform: 'uppercase', marginBottom: '3px' }}>
                      {fact.fact_type.replace('_', ' ')} · Marked Stale
                    </div>
                    <div style={{ fontSize: '14px', fontWeight: 600, color: 'var(--color-text-primary)' }}>{fact.key}</div>
                    <div style={{ fontSize: '13px', color: 'var(--color-text-muted)' }}>{fact.value}</div>
                  </div>
                  <button
                    type="button"
                    disabled={restoringFactId === fact.id}
                    onClick={() => handleRestoreFact(fact.id)}
                    className="btn-ghost"
                    style={{ padding: '7px 12px', fontSize: '12px', color: 'var(--color-healthy)', flexShrink: 0 }}
                  >
                    {restoringFactId === fact.id ? 'Restoring...' : 'Mark Fresh'}
                  </button>
                </div>
              ))}
            </div>
          </section>
        )}
      </main>

      <FeedbackModal
        isOpen={showFeedback}
        onClose={() => setShowFeedback(false)}
        sourcePage="HealthPage"
        projectId={projectId || null}
        projectName={project?.name || null}
        allowProjectSelect={false}
      />
    </div>
  );
}
