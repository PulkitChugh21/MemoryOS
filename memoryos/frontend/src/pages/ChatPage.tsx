/**
 * MemoryOS — Chat Page
 * Premium design with markdown rendering, animated backgrounds, and memory stats.
 * Phase 2: File upload button, facts sidebar section, navigation to Files/Timeline.
 */

import { useState, useEffect, useRef } from 'react';
import type { FormEvent } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import remarkMath from 'remark-math';
import rehypeKatex from 'rehype-katex';
import 'katex/dist/katex.min.css';
import { useChatStore } from '../store/chatStore';
import { useAuthStore } from '../store/authStore';
import { memoryApi, filesApi, type ChatFileAttachment } from '../api/client';
import FeedbackModal from '../components/FeedbackModal';
import {
  DEFAULT_SUPPORTED_EXTENSIONS,
  formatBytes,
  getFileIcon,
  validateClientFile,
} from '../lib/fileUtils';

interface Project {
  id: string;
  name: string;
  description: string;
  tech_stack: string[];
  project_type: string;
}

interface Fact {
  id: string;
  fact_type: string;
  key: string;
  value: string;
  confidence: number;
  is_stale: boolean;
}

interface SessionSummary {
  session_id: string;
  first_message: string;
  started_at: string;
  last_activity: string;
  turn_count: number;
}

/** Cycling status messages shown while the AI is generating */
const THINKING_PHRASES = [
  { icon: '🔍', text: 'Searching memory...' },
  { icon: '🧠', text: 'Recalling relevant context...' },
  { icon: '⚡', text: 'Connecting the dots...' },
  { icon: '✨', text: 'Crafting response...' },
  { icon: '📡', text: 'Retrieving knowledge...' },
  { icon: '🔗', text: 'Cross-referencing sessions...' },
  { icon: '💭', text: 'Thinking deeply...' },
  { icon: '🧬', text: 'Weaving memories together...' },
];

const FACT_TYPE_ICONS: Record<string, string> = {
  decision: '⚖️',
  preference: '💡',
  entity: '🏷️',
  tech_stack: '🔧',
  goal: '🎯',
  milestone: '🏁',
  open_question: '❓',
  file_fact: '📄',
};

function ThinkingIndicator() {
  const [phraseIndex, setPhraseIndex] = useState(0);

  useEffect(() => {
    const interval = setInterval(() => {
      setPhraseIndex((prev) => (prev + 1) % THINKING_PHRASES.length);
    }, 2500);
    return () => clearInterval(interval);
  }, []);

  const phrase = THINKING_PHRASES[phraseIndex];

  return (
    <div style={{ display: 'flex', justifyContent: 'flex-start', marginBottom: '18px', animation: 'slide-up 0.3s ease-out' }}>
      {/* Avatar */}
      <div className="chat-avatar" style={{ width: '32px', height: '32px', borderRadius: '10px', background: 'var(--color-surface)', border: '1px solid rgba(108, 182, 255, 0.18)', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: '16px', flexShrink: 0, marginRight: '10px', marginTop: '2px' }}>
        🧠
      </div>
      {/* Bubble */}
      <div
        style={{
          background: 'var(--color-surface)',
          border: '1px solid rgba(108, 182, 255, 0.18)',
          borderRadius: '18px',
          borderBottomLeftRadius: '4px',
          padding: '14px 20px',
          display: 'flex',
          alignItems: 'center',
          minWidth: '220px',
        }}
      >
        <span
          key={phraseIndex}
          style={{
            fontSize: '14px',
            color: 'var(--color-text-muted)',
            fontWeight: 500,
            fontStyle: 'italic',
            animation: 'fade-in 0.4s ease-out',
          }}
        >
          {phrase.icon} {phrase.text}
        </span>
      </div>
    </div>
  );
}

interface WorkspaceOverview {
  project: Project;
  stats: any;
  facts: { facts: Fact[]; total: number };
  sessions: { sessions: SessionSummary[]; total: number };
  health_summary?: { unresolved_conflicts: number; stale_facts: number };
}

export default function ChatPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const [input, setInput] = useState('');
  const [pendingFiles, setPendingFiles] = useState<File[]>([]);
  const [isDraggingOver, setIsDraggingOver] = useState(false);
  const [isUploadingFile, setIsUploadingFile] = useState(false);
  const [removingFileId, setRemovingFileId] = useState<string | null>(null);
  const [uploadStatus, setUploadStatus] = useState('');
  const [showSidebar, setShowSidebar] = useState(false);
  const [showFeedback, setShowFeedback] = useState(false);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const {
    messages,
    sessionId,
    isLoading,
    error,
    sendMessage,
    removeAttachmentFromMessages,
    clearChat,
    setSessionId,
    loadSession,
    switchProject,
  } = useChatStore();
  const { user } = useAuthStore();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const { data: overview, isError: overviewError } = useQuery<WorkspaceOverview>({
    queryKey: ['workspace', projectId],
    queryFn: async () => {
      const { data } = await memoryApi.overview(projectId!);
      return data;
    },
    enabled: Boolean(projectId),
  });

  const { data: supportedExtensions = DEFAULT_SUPPORTED_EXTENSIONS } = useQuery<string[]>({
    queryKey: ['supported-extensions'],
    queryFn: async () => {
      try {
        const res = await filesApi.supportedTypes();
        return res.data?.extensions || DEFAULT_SUPPORTED_EXTENSIONS;
      } catch {
        return DEFAULT_SUPPORTED_EXTENSIONS;
      }
    },
    staleTime: Infinity,
    initialData: DEFAULT_SUPPORTED_EXTENSIONS,
  });

  const cachedProject = projectId ? queryClient.getQueryData<Project>(['project', projectId]) : undefined;
  const project = overview?.project || cachedProject || null;
  const stats = overview?.stats || null;
  const facts = overview?.facts?.facts || [];
  const sessions = overview?.sessions?.sessions || [];
  const unresolvedConflicts = overview?.health_summary?.unresolved_conflicts ?? 0;
  const staleFactsCount = overview?.health_summary?.stale_facts ?? 0;

  useEffect(() => {
    if (projectId) {
      switchProject(projectId);
      setPendingFiles([]);
      setUploadStatus('');
      setShowSidebar(false);
    }
  }, [projectId, switchProject]);

  useEffect(() => {
    if (overviewError) {
      navigate('/projects');
    }
  }, [overviewError, navigate]);

  useEffect(() => {
    if (!projectId || !overview) return;
    queryClient.setQueryData(['project', projectId], overview.project);
    // Warm sibling views in background so section switches are instant
    void queryClient.prefetchQuery({
      queryKey: ['files', projectId],
      queryFn: async () => (await filesApi.list(projectId)).data.files || [],
    });
    void queryClient.prefetchQuery({
      queryKey: ['timeline', projectId, ''],
      queryFn: async () => (await memoryApi.timeline(projectId, { limit: 100 })).data.events || [],
    });
    void queryClient.prefetchQuery({
      queryKey: ['memory-health', projectId],
      queryFn: async () => (await memoryApi.health(projectId)).data,
    });
  }, [projectId, overview, queryClient]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, isLoading]);

  const handleOpenSession = async (targetSessionId: string) => {
    try {
      const data = await queryClient.fetchQuery({
        queryKey: ['session-detail', projectId, targetSessionId],
        queryFn: async () => (await memoryApi.sessionDetail(projectId!, targetSessionId)).data,
      });
      const loaded = (data.episodes || []).map((ep: any) => ({
        id: ep.id,
        role: ep.role as 'user' | 'assistant',
        content: ep.content,
        attachments: ep.attachments && ep.attachments.length > 0 ? ep.attachments : undefined,
        recalledProjects:
          ep.recalled_projects && ep.recalled_projects.length > 0
            ? ep.recalled_projects
            : undefined,
        timestamp: ep.created_at,
      }));
      setSessionId(targetSessionId);
      loadSession(loaded);
      setShowSidebar(false);
    } catch { /* silent */ }
  };

  const handleAttachFiles = (fileList: FileList | null) => {
    if (!fileList || fileList.length === 0) return;
    const nextValid: File[] = [];
    const errors: string[] = [];

    Array.from(fileList).forEach((file) => {
      const errMsg = validateClientFile(file, supportedExtensions);
      if (errMsg) {
        errors.push(errMsg);
      } else {
        nextValid.push(file);
      }
    });

    if (nextValid.length > 0) {
      setPendingFiles((prev) => {
        const seen = new Set(prev.map((f) => `${f.name}:${f.size}`));
        const additions = nextValid.filter((f) => !seen.has(`${f.name}:${f.size}`));
        return [...prev, ...additions];
      });
    }

    if (errors.length > 0) {
      setUploadStatus(`❌ ${errors[0]}`);
      setTimeout(() => setUploadStatus(''), 6000);
    } else {
      setUploadStatus('');
    }

    if (fileInputRef.current) fileInputRef.current.value = '';
  };

  const handleRemovePendingFile = (index: number) => {
    setPendingFiles((prev) => prev.filter((_, i) => i !== index));
  };

  const handleSend = async (e: FormEvent) => {
    e.preventDefault();
    if ((!input.trim() && pendingFiles.length === 0) || isLoading || isUploadingFile || !projectId) {
      return;
    }

    const msg = input;
    const filesToUpload = [...pendingFiles];
    setInput('');
    setPendingFiles([]);

    let uploadedAttachments: ChatFileAttachment[] = [];
    if (filesToUpload.length > 0) {
      setIsUploadingFile(true);
      setUploadStatus(
        filesToUpload.length === 1
          ? `Uploading & indexing ${filesToUpload[0].name}...`
          : `Uploading & indexing ${filesToUpload.length} files...`
      );
      try {
        const responses = await Promise.all(
          filesToUpload.map((file) => filesApi.upload(projectId, file))
        );
        uploadedAttachments = responses.map(({ data }) => ({
          id: data.file.id,
          filename: data.file.filename,
          size_bytes: data.file.size_bytes,
          version: data.file.version,
          chunk_count: data.chunks_embedded ?? data.file.chunk_count ?? 0,
          facts_extracted: data.facts_extracted ?? 0,
          mime_type: data.file.mime_type,
        }));
        setUploadStatus('');
        queryClient.invalidateQueries({ queryKey: ['files', projectId] });
      } catch (err: any) {
        const errMsg =
          err.response?.data?.detail?.error?.message ||
          err.response?.data?.error?.message ||
          'File upload failed';
        setUploadStatus(`❌ ${errMsg}`);
        setInput(msg);
        setPendingFiles(filesToUpload);
        setIsUploadingFile(false);
        return;
      } finally {
        setIsUploadingFile(false);
      }
    }

    await sendMessage(projectId, msg, uploadedAttachments);
    queryClient.invalidateQueries({ queryKey: ['workspace', projectId] });
    queryClient.invalidateQueries({ queryKey: ['timeline', projectId] });
    if (sessionId) {
      queryClient.invalidateQueries({ queryKey: ['session-detail', projectId, sessionId] });
    }
    setTimeout(() => {
      queryClient.invalidateQueries({ queryKey: ['workspace', projectId] });
      queryClient.invalidateQueries({ queryKey: ['timeline', projectId] });
    }, 2500);
  };

  const handleDownloadChatFile = async (att: ChatFileAttachment) => {
    if (!projectId) return;
    try {
      const res = await filesApi.download(projectId, att.id);
      const blob = new Blob([res.data]);
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = att.filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.URL.revokeObjectURL(url);
    } catch (err: any) {
      setUploadStatus(
        `❌ ${err.response?.data?.detail?.error?.message || `Failed to download ${att.filename}`}`
      );
      setTimeout(() => setUploadStatus(''), 5000);
    }
  };

  const handleRemoveChatFile = async (att: ChatFileAttachment) => {
    if (!projectId || removingFileId) return;
    setRemovingFileId(att.id);
    try {
      await filesApi.delete(projectId, att.id);
      removeAttachmentFromMessages(projectId, att.id, att.filename);
      queryClient.invalidateQueries({ queryKey: ['files', projectId] });
      queryClient.invalidateQueries({ queryKey: ['workspace', projectId] });
      queryClient.invalidateQueries({ queryKey: ['timeline', projectId] });
      queryClient.invalidateQueries({ queryKey: ['session-detail', projectId] });
      setUploadStatus(`Removed ${att.filename} from chat and project files.`);
      setTimeout(() => setUploadStatus(''), 3500);
    } catch (err: any) {
      setUploadStatus(
        `❌ ${err.response?.data?.detail?.error?.message || `Failed to remove ${att.filename}`}`
      );
      setTimeout(() => setUploadStatus(''), 5000);
    } finally {
      setRemovingFileId(null);
    }
  };

  return (
    <div className="chat-shell">
      {/* Top Bar */}
      <header className="app-header">
        <div style={{ display: 'flex', alignItems: 'center', gap: '12px', minWidth: 0, flex: 1 }}>
          <button
            onClick={() => navigate('/projects')}
            className="btn-ghost"
            style={{ padding: '7px 12px', fontSize: '13px', display: 'flex', alignItems: 'center', gap: '6px', flexShrink: 0 }}
          >
            <span style={{ fontSize: '16px' }}>←</span> <span className="hide-on-xs">Projects</span>
          </button>
          <div className="hide-on-xs" style={{ width: '1px', height: '24px', background: 'rgba(108, 182, 255, 0.18)', flexShrink: 0 }} />
          <div style={{ display: 'flex', alignItems: 'center', minWidth: 0 }}>
            <span style={{ fontFamily: 'var(--font-display)', fontSize: '17px', fontWeight: 600, color: 'var(--color-text-primary)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
              {project?.name || 'Loading...'}
            </span>
          </div>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexShrink: 0 }}>
          {/* Phase 2: Navigation links */}
          <button onClick={() => navigate(`/files/${projectId}`)} className="btn-ghost"
            style={{ padding: '6px 10px', fontSize: '12px' }} title="Project Files">
            📁 <span className="hide-on-xs">Files</span>
          </button>
          <button onClick={() => navigate(`/timeline/${projectId}`)} className="btn-ghost"
            style={{ padding: '6px 10px', fontSize: '12px' }} title="Memory Timeline">
            📅 <span className="hide-on-xs">Timeline</span>
          </button>
          <button
            id="chat-health-button"
            onClick={() => navigate(`/health/${projectId}`)}
            className="btn-ghost"
            style={{ padding: '6px 10px', fontSize: '12px', display: 'inline-flex', alignItems: 'center', gap: '5px' }}
            title="Memory Health Dashboard"
          >
            🩹 <span className="hide-on-xs">Health</span>
            {unresolvedConflicts > 0 && (
              <span style={{ padding: '1px 6px', borderRadius: '999px', fontSize: '10px', fontWeight: 700, background: 'rgba(248, 165, 184, 0.2)', color: 'var(--color-conflict)' }}>
                {unresolvedConflicts}
              </span>
            )}
          </button>
          <button
            id="workspace-feedback-button"
            type="button"
            onClick={() => setShowFeedback(true)}
            className="btn-ghost"
            style={{ padding: '6px 10px', fontSize: '12px' }}
            title="Share project feedback"
          >
            💬 <span className="hide-on-xs">Feedback</span>
          </button>
          <button
            type="button"
            onClick={() => setShowSidebar(true)}
            className="btn-ghost chat-sidebar-toggle"
            style={{ padding: '6px 10px', fontSize: '12px', alignItems: 'center', gap: '4px' }}
            title="Open Memory Stats & Sessions"
          >
            🧠 <span className="hide-on-xs">Memory</span>
          </button>
          <div className="hide-on-sm" style={{ width: '1px', height: '24px', background: 'rgba(108, 182, 255, 0.18)' }} />
          <div className="hide-on-sm" style={{ width: '28px', height: '28px', borderRadius: '8px', background: 'linear-gradient(135deg, #53457d 0%, #2e3e91 52%, #0d68b9 100%)', display: 'flex', alignItems: 'center', justifyContent: 'center', fontWeight: 700, fontSize: '12px', color: '#ffffff' }}>
            {user?.name?.charAt(0).toUpperCase() || '?'}
          </div>
          <span className="hide-on-sm" style={{ fontSize: '13px', color: 'var(--color-text-muted)' }}>{user?.name}</span>
        </div>
      </header>

      {/* Main Content */}
      <div style={{ display: 'flex', flex: 1, overflow: 'hidden' }}>
        {/* Chat Area (supports drag-and-drop file attachment) */}
        <div
          style={{
            flex: 1, display: 'flex', flexDirection: 'column', minWidth: 0, position: 'relative',
            outline: isDraggingOver ? '2px dashed var(--color-recall)' : 'none',
            outlineOffset: '-6px',
          }}
          onDragOver={(e) => { e.preventDefault(); setIsDraggingOver(true); }}
          onDragLeave={() => setIsDraggingOver(false)}
          onDrop={(e) => {
            e.preventDefault();
            setIsDraggingOver(false);
            handleAttachFiles(e.dataTransfer.files);
          }}
        >
          {/* Messages */}
          <div className="chat-messages">
            {messages.length === 0 ? (
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', height: '100%' }}>
                <div style={{ textAlign: 'center', maxWidth: '500px', padding: '0 16px' }}>
                  <div style={{ fontSize: '48px', marginBottom: '20px' }}>🧠</div>
                  <h2 style={{ fontFamily: 'var(--font-display)', fontSize: '28px', fontWeight: 700, color: 'var(--color-text-primary)', margin: '0 0 12px' }}>
                    Start a Conversation
                  </h2>
                  <p style={{ fontSize: '15px', lineHeight: '24px', color: 'var(--color-text-muted)', margin: '0 0 24px' }}>
                    Ask anything about your project or search details of an earlier project by keyword or topic. MemoryOS keeps context scoped to what you ask for.
                  </p>
                  {project?.tech_stack && project.tech_stack.length > 0 && (
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px', justifyContent: 'center' }}>
                      {project.tech_stack.map((tech) => (
                        <span key={tech} className="tech-tag">{tech}</span>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            ) : (
              <div style={{ maxWidth: '760px', margin: '0 auto' }}>
                {messages.map((msg, i) => (
                  <div
                    key={msg.id}
                    style={{
                      display: 'flex',
                      justifyContent: msg.role === 'user' ? 'flex-end' : 'flex-start',
                      marginBottom: '18px',
                      animation: `slide-up 0.3s ease-out ${i * 0.02}s both`,
                    }}
                  >
                    {/* Assistant avatar */}
                    {msg.role === 'assistant' && (
                      <div className="chat-avatar" style={{ width: '32px', height: '32px', borderRadius: '10px', background: 'var(--color-surface)', border: '1px solid rgba(108, 182, 255, 0.18)', display: 'flex', alignItems: 'center', justifyContent: 'center', fontSize: '16px', flexShrink: 0, marginRight: '10px', marginTop: '2px' }}>
                        🧠
                      </div>
                    )}

                    <div
                      className="chat-bubble-wrap"
                      style={{
                        padding: msg.role === 'user' ? '12px 16px' : '15px 18px',
                        borderRadius: '18px',
                        ...(msg.role === 'user'
                          ? {
                              background: 'linear-gradient(135deg, #3c3473 0%, #1d4294 52%, #0d68b9 100%)',
                              color: '#ffffff',
                              border: '1px solid rgba(214, 184, 224, 0.26)',
                              borderBottomRightRadius: '4px',
                            }
                          : {
                              background: 'linear-gradient(160deg, rgba(12, 26, 62, 0.94) 0%, rgba(6, 15, 36, 0.98) 100%)',
                              color: 'var(--color-text-primary)',
                              border: '1px solid rgba(108, 182, 255, 0.16)',
                              borderBottomLeftRadius: '4px',
                            }),
                      }}
                    >
                      {msg.role === 'user' ? (
                        <div>
                          {msg.attachments && msg.attachments.length > 0 && (
                            <div style={{ display: 'flex', flexDirection: 'column', gap: '6px', marginBottom: msg.content ? '8px' : 0 }}>
                              {msg.attachments.map((att) => (
                                <div
                                  key={`${msg.id}-${att.id}`}
                                  style={{
                                    display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '10px',
                                    padding: '8px 10px', borderRadius: '10px',
                                    background: 'rgba(2, 9, 22, 0.58)',
                                    border: '1px solid rgba(214, 184, 224, 0.26)',
                                  }}
                                >
                                  <div style={{ display: 'flex', alignItems: 'center', gap: '8px', minWidth: 0 }}>
                                    <span style={{ fontSize: '18px', flexShrink: 0 }}>{getFileIcon(att.filename)}</span>
                                    <div style={{ minWidth: 0 }}>
                                      <div style={{ fontSize: '13px', fontWeight: 600, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                                        {att.filename}
                                      </div>
                                      <div style={{ fontSize: '11px', opacity: 0.8 }}>
                                        v{att.version} · {formatBytes(att.size_bytes)} · {att.chunk_count} chunk{att.chunk_count === 1 ? '' : 's'}
                                      </div>
                                    </div>
                                  </div>
                                  <div style={{ display: 'flex', alignItems: 'center', gap: '4px', flexShrink: 0 }}>
                                    <button
                                      type="button"
                                      onClick={() => handleDownloadChatFile(att)}
                                      title={`Download ${att.filename}`}
                                      style={{
                                        background: 'rgba(255, 255, 255, 0.14)', border: 'none', borderRadius: '6px',
                                        padding: '4px 7px', fontSize: '12px', cursor: 'pointer', color: 'inherit',
                                      }}
                                    >
                                      ⬇️
                                    </button>
                                    <button
                                      type="button"
                                      onClick={() => handleRemoveChatFile(att)}
                                      disabled={removingFileId === att.id}
                                      title={`Remove ${att.filename} from chat and project files`}
                                      style={{
                                        background: 'rgba(108, 182, 255, 0.18)', border: 'none', borderRadius: '6px',
                                        padding: '4px 8px', fontSize: '11px', fontWeight: 600,
                                        cursor: removingFileId === att.id ? 'wait' : 'pointer',
                                        color: 'inherit',
                                      }}
                                    >
                                      {removingFileId === att.id ? 'Removing...' : '🗑️ Remove'}
                                    </button>
                                  </div>
                                </div>
                              ))}
                            </div>
                          )}
                          {msg.content && (
                            <div style={{ fontSize: '15px', lineHeight: '24px', whiteSpace: 'pre-wrap', wordBreak: 'break-word' }}>
                              {msg.content}
                            </div>
                          )}
                        </div>
                      ) : (
                        <div className="markdown-content">
                          <ReactMarkdown remarkPlugins={[remarkGfm, remarkMath]} rehypePlugins={[rehypeKatex]}>
                            {msg.content}
                          </ReactMarkdown>
                        </div>
                      )}

                      {/* Memory sources & matched project jump links */}
                      {msg.role === 'assistant' && ((msg.sourcesUsed !== undefined && msg.sourcesUsed > 0) || (msg.recalledProjects && msg.recalledProjects.length > 0)) && (
                        <div style={{ display: 'flex', flexDirection: 'column', gap: '8px', marginTop: '10px', paddingTop: '10px', borderTop: '1px solid rgba(108, 182, 255, 0.18)' }}>
                          {msg.sourcesUsed !== undefined && msg.sourcesUsed > 0 && (
                            <span style={{ fontSize: '12px', color: 'var(--color-text-muted)', fontWeight: 500 }}>
                              {msg.sourcesUsed} memory source{msg.sourcesUsed > 1 ? 's' : ''} recalled
                            </span>
                          )}
                          {msg.recalledProjects && msg.recalledProjects.length > 0 && (
                            <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', gap: '6px' }}>
                              <span style={{ fontSize: '11px', color: 'var(--color-text-muted)' }}>Matched project:</span>
                              {msg.recalledProjects.map((rp) => (
                                <button
                                  key={rp.project_id}
                                  type="button"
                                  onClick={() => {
                                    void queryClient.prefetchQuery({
                                      queryKey: ['workspace', rp.project_id],
                                      queryFn: async () => (await memoryApi.overview(rp.project_id)).data,
                                    });
                                    navigate(`/chat/${rp.project_id}`);
                                  }}
                                  className="btn-ghost"
                                  style={{
                                    padding: '4px 10px',
                                    fontSize: '11px',
                                    borderRadius: '8px',
                                    color: 'var(--color-recall-bright)',
                                    borderColor: 'rgba(108, 182, 255, 0.35)',
                                  }}
                                  title={rp.snippet || `Open ${rp.project_name}`}
                                >
                                  Open {rp.project_name} →
                                </button>
                              ))}
                            </div>
                          )}
                          {msg.knowledgeGapHint && (
                            <div style={{ fontSize: '12px', color: 'var(--color-stale)', lineHeight: '18px' }}>
                              🔍 {msg.knowledgeGapHint}
                            </div>
                          )}
                        </div>
                      )}

                      {/* Loading */}
                      {msg.isStreaming && (
                        <div className="loading-dots" style={{ marginTop: '10px' }}>
                          <span /><span /><span />
                        </div>
                      )}
                    </div>

                    {/* User avatar */}
                    {msg.role === 'user' && (
                      <div className="chat-avatar" style={{ width: '32px', height: '32px', borderRadius: '10px', background: 'linear-gradient(135deg, #53457d 0%, #2e3e91 52%, #0d68b9 100%)', display: 'flex', alignItems: 'center', justifyContent: 'center', fontWeight: 700, fontSize: '13px', color: '#ffffff', flexShrink: 0, marginLeft: '10px', marginTop: '2px' }}>
                        {user?.name?.charAt(0).toUpperCase() || '?'}
                      </div>
                    )}
                  </div>
                ))}
                {isLoading && <ThinkingIndicator />}
                <div ref={messagesEndRef} />
              </div>
            )}
          </div>

          {/* Upload status banner */}
          {uploadStatus && (
            <div className="chat-status-banner" style={{
              padding: '10px 16px', borderRadius: '12px', fontSize: '13px',
              background: uploadStatus.startsWith('❌') ? 'rgba(248, 165, 184, 0.12)' : 'rgba(13, 104, 185, 0.18)',
              border: `1px solid ${uploadStatus.startsWith('❌') ? 'rgba(248, 165, 184, 0.35)' : 'rgba(108, 182, 255, 0.3)'}`,
              color: uploadStatus.startsWith('❌') ? 'var(--color-conflict)' : 'var(--color-recall)',
              animation: 'slide-up 0.2s ease-out',
            }}>
              {uploadStatus}
            </div>
          )}

          {/* Error */}
          {error && (
            <div className="chat-status-banner" style={{ padding: '12px 16px', borderRadius: '12px', fontSize: '13px', background: 'rgba(248, 165, 184, 0.12)', border: '1px solid rgba(248, 165, 184, 0.35)', color: 'var(--color-conflict)' }}>
              ⚠️ {error}
            </div>
          )}

          {/* Input */}
          <form onSubmit={handleSend} className="chat-composer">
            <div style={{ maxWidth: '760px', margin: '0 auto', background: 'var(--color-surface)', border: '1px solid rgba(108, 182, 255, 0.18)', borderRadius: '18px', padding: '6px 6px 6px 14px' }}>
              {/* Staged file attachment pills */}
              {pendingFiles.length > 0 && (
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px', padding: '6px 6px 10px 0', borderBottom: '1px solid rgba(108, 182, 255, 0.18)', marginBottom: '6px' }}>
                  {pendingFiles.map((pf, idx) => (
                    <div
                      key={`${pf.name}-${pf.size}-${idx}`}
                      style={{
                        display: 'inline-flex', alignItems: 'center', gap: '7px',
                        padding: '5px 10px', borderRadius: '10px',
                        background: 'rgba(83, 69, 125, 0.28)',
                        border: '1px solid rgba(214, 184, 224, 0.32)',
                        fontSize: '12px', color: 'var(--color-text-primary)',
                      }}
                    >
                      <span>{getFileIcon(pf.name)}</span>
                      <span style={{ fontWeight: 500, maxWidth: '180px', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                        {pf.name}
                      </span>
                      <span style={{ fontSize: '11px', color: 'var(--color-text-muted)' }}>
                        {formatBytes(pf.size)}
                      </span>
                      <button
                        type="button"
                        onClick={() => handleRemovePendingFile(idx)}
                        disabled={isUploadingFile || isLoading}
                        title={`Remove ${pf.name}`}
                        style={{
                          background: 'none', border: 'none', cursor: 'pointer',
                          color: 'var(--color-text-muted)', fontSize: '13px', fontWeight: 700,
                          padding: '0 2px', lineHeight: 1,
                        }}
                      >
                        ✕
                      </button>
                    </div>
                  ))}
                </div>
              )}

              <div style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
                {/* File attach button */}
                <input
                  ref={fileInputRef}
                  type="file"
                  multiple
                  style={{ display: 'none' }}
                  onChange={(e) => handleAttachFiles(e.target.files)}
                />
                <button
                  type="button"
                  onClick={() => fileInputRef.current?.click()}
                  disabled={isUploadingFile || isLoading}
                  title="Attach text, code, PDF (.pdf), Word (.docx), or PowerPoint (.pptx) files"
                  style={{
                    background: 'none', border: 'none', cursor: 'pointer', fontSize: '18px',
                    padding: '4px 6px', borderRadius: '8px', opacity: isUploadingFile ? 0.4 : 0.7,
                    transition: 'opacity 0.2s',
                    flexShrink: 0,
                  }}
                  onMouseEnter={(e) => (e.currentTarget.style.opacity = '1')}
                  onMouseLeave={(e) => (e.currentTarget.style.opacity = '0.7')}
                >
                  {isUploadingFile ? '⏳' : '📎'}
                </button>

                <input
                  id="chat-input"
                  type="text"
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  placeholder={pendingFiles.length > 0 ? 'Add a message or send attached file(s)...' : 'Ask about your project...'}
                  disabled={isLoading || isUploadingFile}
                  autoFocus
                  style={{
                    flex: 1, padding: '10px 0', fontSize: '15px', fontFamily: 'var(--font-body)',
                    background: 'transparent', color: 'var(--color-text-primary)',
                    border: 'none', outline: 'none', minWidth: 0,
                  }}
                />
                <button
                  id="chat-send-button"
                  type="submit"
                  disabled={isLoading || isUploadingFile || (!input.trim() && pendingFiles.length === 0)}
                  className="btn-primary"
                  style={{ padding: '10px 22px', fontSize: '14px', borderRadius: '14px', flexShrink: 0, fontWeight: 600 }}
                >
                  {isLoading || isUploadingFile ? (
                    <span className="loading-dots"><span /><span /><span /></span>
                  ) : pendingFiles.length > 0 && !input.trim() ? 'Share' : 'Send'}
                </button>
              </div>
            </div>
          </form>
        </div>

        {/* Mobile/Tablet Sidebar Backdrop */}
        {showSidebar && (
          <div className="chat-sidebar-backdrop" onClick={() => setShowSidebar(false)} />
        )}

        {/* Right Sidebar — Memory Stats + Facts */}
        <aside className={`chat-sidebar ${showSidebar ? 'chat-sidebar--open' : ''}`}>
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '18px' }}>
            <h3 style={{ fontSize: '11px', fontWeight: 600, textTransform: 'uppercase', letterSpacing: '0.08em', color: 'var(--color-text-muted)', margin: 0 }}>
              Memory Stats
            </h3>
            <button
              type="button"
              onClick={() => setShowSidebar(false)}
              aria-label="Close memory panel"
              className="btn-ghost chat-sidebar-close"
              style={{ padding: '4px 8px', fontSize: '12px', lineHeight: 1 }}
            >
              ✕
            </button>
          </div>

          {stats ? (
            <div>
              {[
                { label: 'Episodes', value: stats.episodic?.total_episodes ?? 0, icon: '📝' },
                { label: 'Sessions', value: stats.episodic?.total_sessions ?? 0, icon: '🔗' },
                { label: 'Vectors', value: stats.semantic?.points_count ?? 0, icon: '🧮' },
                { label: 'Facts', value: stats.structured?.total_facts ?? 0, icon: '🧠' },
                { label: 'Files', value: stats.files?.total_files ?? 0, icon: '📁' },
              ].map((s) => (
                <div key={s.label} className="stat-card" style={{ marginBottom: '10px' }}>
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                    <div>
                      <div style={{ fontSize: '11px', fontWeight: 600, textTransform: 'uppercase', letterSpacing: '0.06em', color: 'var(--color-text-muted)', marginBottom: '4px' }}>
                        {s.icon} {s.label}
                      </div>
                      <div style={{ fontFamily: 'var(--font-display)', fontSize: '26px', fontWeight: 700, color: 'var(--color-text-primary)' }}>
                        {s.value}
                      </div>
                    </div>
                  </div>
                </div>
              ))}

              <div className="divider" style={{ margin: '18px 0' }} />

              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '8px', flexWrap: 'wrap' }}>
                <span style={{ fontSize: '13px', color: unresolvedConflicts > 0 ? 'var(--color-conflict)' : 'var(--color-healthy)', fontWeight: 500 }}>
                  {unresolvedConflicts > 0 ? `${unresolvedConflicts} conflict(s)` : staleFactsCount > 0 ? `${staleFactsCount} stale fact(s)` : 'Memory Healthy'}
                </span>
                <button
                  type="button"
                  onClick={() => navigate(`/health/${projectId}`)}
                  className="btn-ghost"
                  style={{ padding: '4px 10px', fontSize: '11px' }}
                >
                  Health Dashboard →
                </button>
              </div>
            </div>
          ) : (
            <div style={{ textAlign: 'center', padding: '20px 0' }}>
              <div className="loading-dots"><span /><span /><span /></div>
            </div>
          )}

          {/* Recent Sessions */}
          <div style={{ marginTop: '28px' }}>
            <div className="divider" style={{ marginBottom: '18px' }} />
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '12px' }}>
              <h3 style={{ fontSize: '11px', fontWeight: 600, textTransform: 'uppercase', letterSpacing: '0.08em', color: 'var(--color-text-muted)', margin: 0 }}>
                💬 Sessions ({sessions.length})
              </h3>
              <button
                type="button"
                onClick={() => { clearChat(); setShowSidebar(false); }}
                className="btn-ghost"
                style={{ padding: '3px 8px', fontSize: '11px' }}
                title="Start a new conversation session"
              >
                + New
              </button>
            </div>
            {sessions.length > 0 && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
                {sessions.slice(0, 6).map((s) => {
                  const isActive = s.session_id === sessionId;
                  return (
                    <button
                      key={s.session_id}
                      type="button"
                      onClick={() => handleOpenSession(s.session_id)}
                      style={{
                        textAlign: 'left',
                        padding: '8px 10px',
                        borderRadius: '8px',
                        cursor: 'pointer',
                        background: isActive ? 'linear-gradient(135deg, rgba(83, 69, 125, 0.26), rgba(13, 104, 185, 0.24))' : 'rgba(14, 30, 72, 0.42)',
                        border: `1px solid ${isActive ? 'var(--color-recall)' : 'rgba(108, 182, 255, 0.14)'}`,
                        color: 'var(--color-text-primary)',
                        fontFamily: 'var(--font-body)',
                      }}
                    >
                      <div style={{ fontSize: '12px', fontWeight: 500, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                        {s.first_message || 'Untitled session'}
                      </div>
                      <div style={{ fontSize: '10px', color: 'var(--color-text-muted)', marginTop: '2px' }}>
                        {s.turn_count} messages
                      </div>
                    </button>
                  );
                })}
              </div>
            )}
          </div>

          {/* Phase 2: Structured Facts */}
          {facts.length > 0 && (
            <div style={{ marginTop: '28px' }}>
              <div className="divider" style={{ marginBottom: '18px' }} />
              <h3 style={{ fontSize: '11px', fontWeight: 600, textTransform: 'uppercase', letterSpacing: '0.08em', color: 'var(--color-text-muted)', margin: '0 0 12px' }}>
                🧠 Known Facts ({facts.length})
              </h3>
              <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
                {facts.slice(0, 10).map((fact) => (
                  <div
                    key={fact.id}
                    style={{
                      padding: '8px 12px', borderRadius: '8px',
                      background: 'rgba(14, 30, 72, 0.42)',
                      border: '1px solid rgba(108, 182, 255, 0.14)',
                    }}
                  >
                    <div style={{ display: 'flex', alignItems: 'center', gap: '5px', marginBottom: '3px' }}>
                      <span style={{ fontSize: '12px' }}>{FACT_TYPE_ICONS[fact.fact_type] || '📌'}</span>
                      <span style={{ fontSize: '11px', fontWeight: 600, color: 'var(--color-recall)', textTransform: 'uppercase', letterSpacing: '0.04em' }}>
                        {fact.fact_type.replace('_', ' ')}
                      </span>
                      {fact.is_stale && (
                        <span style={{ fontSize: '10px', color: 'var(--color-stale)', fontWeight: 600, marginLeft: '4px' }}>(Stale)</span>
                      )}
                    </div>
                    <div style={{ fontSize: '12px', fontWeight: 600, color: 'var(--color-text-primary)', lineHeight: '16px' }}>
                      {fact.key}
                    </div>
                    <div style={{ fontSize: '11px', color: 'var(--color-text-muted)', lineHeight: '16px', marginTop: '2px', overflow: 'hidden', textOverflow: 'ellipsis', display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical' as const }}>
                      {fact.value}
                    </div>
                  </div>
                ))}
              </div>
              {facts.length > 10 && (
                <div style={{ fontSize: '12px', color: 'var(--color-text-muted)', marginTop: '8px', textAlign: 'center' }}>
                  +{facts.length - 10} more facts
                </div>
              )}
            </div>
          )}

          {project?.description && (
            <div style={{ marginTop: '28px' }}>
              <div className="divider" style={{ marginBottom: '18px' }} />
              <h3 style={{ fontSize: '11px', fontWeight: 600, textTransform: 'uppercase', letterSpacing: '0.08em', color: 'var(--color-text-muted)', margin: '0 0 10px' }}>About</h3>
              <p style={{ fontSize: '13px', lineHeight: '20px', color: 'var(--color-text-primary)', margin: 0, wordBreak: 'break-word' }}>
                {project.description}
              </p>
            </div>
          )}

          {project?.tech_stack && project.tech_stack.length > 0 && (
            <div style={{ marginTop: '18px' }}>
              <h3 style={{ fontSize: '11px', fontWeight: 600, textTransform: 'uppercase', letterSpacing: '0.08em', color: 'var(--color-text-muted)', margin: '0 0 10px' }}>Stack</h3>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px' }}>
                {project.tech_stack.map((tech) => (
                  <span key={tech} className="tech-tag">{tech}</span>
                ))}
              </div>
            </div>
          )}
        </aside>
      </div>

      <FeedbackModal
        isOpen={showFeedback}
        onClose={() => setShowFeedback(false)}
        sourcePage="ChatPage"
        projectId={projectId || null}
        projectName={project?.name || null}
        allowProjectSelect={false}
      />
    </div>
  );
}
