/**
 * MemoryOS — Files Page (Phase 2)
 * File management with drag-and-drop upload, file list, and version history.
 * Follows the Synaptic Recall design system.
 */

import { useState, useEffect, useCallback, useRef } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { projectsApi, filesApi } from '../api/client';
import { useChatStore } from '../store/chatStore';
import FeedbackModal from '../components/FeedbackModal';
import {
  DEFAULT_SUPPORTED_CATEGORIES,
  formatBytes,
  getFileIcon,
} from '../lib/fileUtils';

interface FileItem {
  id: string;
  project_id: string;
  filename: string;
  mime_type: string;
  size_bytes: number;
  version: number;
  chunk_count: number;
  is_current: boolean;
  diff_summary: string | null;
  uploaded_at: string;
}

interface UploadResult {
  file: FileItem;
  facts_extracted: number;
  chunks_embedded: number;
  is_new_version: boolean;
  diff_summary: string | null;
}

interface FileVersion {
  id: string;
  version: number;
  size_bytes: number;
  chunk_count: number;
  diff_summary: string | null;
  uploaded_at: string;
}

function formatDate(iso: string): string {
  return new Date(iso).toLocaleDateString('en-US', {
    month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit',
  });
}

export default function FilesPage() {
  const { projectId } = useParams<{ projectId: string }>();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [isDragging, setIsDragging] = useState(false);
  const [isUploading, setIsUploading] = useState(false);
  const [uploadProgress, setUploadProgress] = useState('');
  const [uploadResult, setUploadResult] = useState<UploadResult | null>(null);
  const [error, setError] = useState('');
  const [deleteConfirm, setDeleteConfirm] = useState<string | null>(null);
  const [versionsTarget, setVersionsTarget] = useState<FileItem | null>(null);
  const [versions, setVersions] = useState<FileVersion[]>([]);
  const [loadingVersions, setLoadingVersions] = useState(false);
  const [showSupported, setShowSupported] = useState(false);
  const [showFeedback, setShowFeedback] = useState(false);

  const fileInputRef = useRef<HTMLInputElement>(null);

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

  const { data: files = [], isLoading, isError: filesError } = useQuery<FileItem[]>({
    queryKey: ['files', projectId],
    queryFn: async () => (await filesApi.list(projectId!)).data.files || [],
    enabled: Boolean(projectId),
  });

  const { data: supportedCategories = DEFAULT_SUPPORTED_CATEGORIES } = useQuery<Record<string, string[]>>({
    queryKey: ['supported-types'],
    queryFn: async () => {
      try {
        const res = await filesApi.supportedTypes();
        return res.data?.categories || DEFAULT_SUPPORTED_CATEGORIES;
      } catch {
        return DEFAULT_SUPPORTED_CATEGORIES;
      }
    },
    staleTime: Infinity,
    initialData: DEFAULT_SUPPORTED_CATEGORIES,
  });

  useEffect(() => {
    if (projectError) navigate('/projects');
  }, [projectError, navigate]);

  useEffect(() => {
    if (filesError) setError('Failed to load files');
  }, [filesError]);

  const handleUpload = async (file: File) => {
    setIsUploading(true);
    setUploadProgress(`Uploading & indexing ${file.name}...`);
    setUploadResult(null);
    setError('');

    try {
      const { data } = await filesApi.upload(projectId!, file);
      setUploadResult(data);
      setUploadProgress('');
      queryClient.setQueryData<FileItem[]>(['files', projectId], (prev = []) => [
        data.file,
        ...prev.filter((f) => f.filename !== data.file.filename),
      ]);
      queryClient.invalidateQueries({ queryKey: ['files', projectId] });
      queryClient.invalidateQueries({ queryKey: ['workspace', projectId] });
      queryClient.invalidateQueries({ queryKey: ['timeline', projectId] });
      queryClient.invalidateQueries({ queryKey: ['file-versions', projectId] });
    } catch (e: any) {
      const msg =
        e.response?.data?.detail?.error?.message ||
        e.response?.data?.error?.message ||
        'Upload failed';
      setError(msg);
      setUploadProgress('');
    } finally {
      if (fileInputRef.current) fileInputRef.current.value = '';
      setIsUploading(false);
    }
  };

  const handleDownload = async (fileId: string, filename: string) => {
    try {
      const res = await filesApi.download(projectId!, fileId);
      const blob = new Blob([res.data]);
      const url = window.URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.URL.revokeObjectURL(url);
    } catch (e: any) {
      setError(e.response?.data?.detail?.error?.message || 'Failed to download file');
    }
  };

  const handleViewVersions = async (file: FileItem) => {
    setVersionsTarget(file);
    const cached = queryClient.getQueryData<FileVersion[]>(['file-versions', projectId, file.id]);
    if (cached) {
      setVersions(cached);
      setLoadingVersions(false);
    } else {
      setLoadingVersions(true);
    }
    try {
      const data = await queryClient.fetchQuery<FileVersion[]>({
        queryKey: ['file-versions', projectId, file.id],
        queryFn: async () => (await filesApi.versions(projectId!, file.id)).data || [],
      });
      setVersions(data);
    } catch {
      if (!cached) setVersions([]);
      setError('Failed to load version history');
    } finally {
      setLoadingVersions(false);
    }
  };

  const handleDelete = async (fileId: string) => {
    const target = files.find((f) => f.id === fileId);
    try {
      await filesApi.delete(projectId!, fileId);
      setDeleteConfirm(null);
      if (projectId) {
        useChatStore.getState().removeAttachmentFromMessages(projectId, fileId, target?.filename);
      }
      queryClient.setQueryData<FileItem[]>(['files', projectId], (prev = []) =>
        prev.filter((f) => f.id !== fileId)
      );
      queryClient.invalidateQueries({ queryKey: ['files', projectId] });
      queryClient.invalidateQueries({ queryKey: ['workspace', projectId] });
      queryClient.invalidateQueries({ queryKey: ['timeline', projectId] });
      queryClient.invalidateQueries({ queryKey: ['session-detail', projectId] });
    } catch {
      setError('Failed to delete file');
    }
  };

  const onDrop = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(false);
    const file = e.dataTransfer.files[0];
    if (file) handleUpload(file);
  }, [projectId]);

  const onDragOver = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(true);
  }, []);

  const onDragLeave = useCallback(() => setIsDragging(false), []);

  return (
    <div style={{ minHeight: '100vh' }}>
      {/* Header */}
      <header className="app-header">
        <div style={{ display: 'flex', alignItems: 'center', gap: '12px', minWidth: 0, flex: 1 }}>
          <button onClick={() => navigate(`/chat/${projectId}`)} className="btn-ghost"
            style={{ padding: '7px 12px', fontSize: '13px', display: 'flex', alignItems: 'center', gap: '6px', flexShrink: 0 }}>
            <span style={{ fontSize: '16px' }}>←</span> <span className="hide-on-xs">Chat</span>
          </button>
          <div className="hide-on-xs" style={{ width: '1px', height: '24px', background: 'rgba(108, 182, 255, 0.2)', flexShrink: 0 }} />
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', minWidth: 0 }}>
            <span style={{ fontSize: '18px', flexShrink: 0 }}>📁</span>
            <span style={{ fontFamily: 'var(--font-display)', fontSize: '17px', fontWeight: 600, color: 'var(--color-text-primary)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
              {project?.name || 'Loading...'} — Files
            </span>
          </div>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexShrink: 0 }}>
          <button onClick={() => navigate(`/timeline/${projectId}`)} className="btn-ghost"
            style={{ padding: '7px 12px', fontSize: '13px' }}>📅 <span className="hide-on-xs">Timeline</span></button>
          <button onClick={() => navigate(`/health/${projectId}`)} className="btn-ghost"
            style={{ padding: '7px 12px', fontSize: '13px' }}>🩹 <span className="hide-on-xs">Health</span></button>
          <button onClick={() => navigate(`/chat/${projectId}`)} className="btn-ghost"
            style={{ padding: '7px 12px', fontSize: '13px' }}>💬 <span className="hide-on-xs">Chat</span></button>
          <button
            id="workspace-feedback-button"
            type="button"
            onClick={() => setShowFeedback(true)}
            className="btn-ghost"
            style={{ padding: '7px 12px', fontSize: '13px' }}
            title="Share project feedback"
          >
            🛟 <span className="hide-on-xs">Feedback</span>
          </button>
        </div>
      </header>

      <div className="page-container--medium">
        {/* Upload Zone */}
        <div
          onDrop={onDrop}
          onDragOver={onDragOver}
          onDragLeave={onDragLeave}
          onClick={() => !isUploading && fileInputRef.current?.click()}
          className="upload-zone upload-dropzone"
          style={{
            border: `2px dashed ${isDragging ? 'var(--color-recall)' : 'rgba(108, 182, 255, 0.35)'}`,
            borderRadius: '16px',
            padding: '40px',
            textAlign: 'center',
            cursor: isUploading ? 'wait' : 'pointer',
            background: isDragging ? 'rgba(13, 104, 185, 0.14)' : 'var(--color-surface)',
            transition: 'all 0.3s ease',
            marginBottom: '28px',
            animation: isDragging ? 'border-pulse 1.5s ease-in-out infinite' : 'none',
          }}
        >
          <input
            ref={fileInputRef}
            type="file"
            style={{ display: 'none' }}
            onChange={(e) => e.target.files?.[0] && handleUpload(e.target.files[0])}
          />
          {isUploading ? (
            <>
              <div style={{ fontSize: '36px', marginBottom: '12px' }}>⏳</div>
              <div style={{ fontSize: '15px', color: 'var(--color-recall)', fontWeight: 500 }}>{uploadProgress}</div>
              <div className="loading-dots" style={{ marginTop: '8px' }}><span /><span /><span /></div>
            </>
          ) : (
            <>
              <div style={{ fontSize: '36px', marginBottom: '12px' }}>{isDragging ? '📥' : '📤'}</div>
              <div style={{ fontSize: '16px', fontWeight: 600, color: 'var(--color-text-primary)', marginBottom: '6px' }}>
                {isDragging ? 'Drop file here' : 'Drag & drop or click to upload'}
              </div>
              <div style={{ fontSize: '13px', color: 'var(--color-text-muted)' }}>
                Text, code, PDF (.pdf), Word (.docx), and PowerPoint (.pptx) files up to 10MB. Re-uploading the same filename creates a new version.
              </div>
              <button
                type="button"
                onClick={(e) => { e.stopPropagation(); setShowSupported((prev) => !prev); }}
                style={{
                  marginTop: '10px', background: 'none', border: 'none',
                  color: 'var(--color-recall)', fontSize: '12px', cursor: 'pointer',
                  textDecoration: 'underline', fontFamily: 'var(--font-body)',
                }}
              >
                {showSupported ? 'Hide supported formats' : 'View all supported file types'}
              </button>
              {showSupported && (
                <div
                  onClick={(e) => e.stopPropagation()}
                  style={{
                    marginTop: '14px', padding: '14px 16px', borderRadius: '12px',
                    background: 'rgba(2, 9, 22, 0.88)', border: '1px solid rgba(108, 182, 255, 0.24)',
                    textAlign: 'left', fontSize: '12px', color: 'var(--color-text-muted)',
                    lineHeight: '20px',
                  }}
                >
                  <div><strong style={{ color: 'var(--color-text-primary)' }}>Documents:</strong> {(supportedCategories.documents || []).join(', ')}</div>
                  <div><strong style={{ color: 'var(--color-text-primary)' }}>Code:</strong> {(supportedCategories.code || []).join(', ')}</div>
                  <div><strong style={{ color: 'var(--color-text-primary)' }}>Web & Data:</strong> {(supportedCategories.web_and_data || []).join(', ')}</div>
                  <div><strong style={{ color: 'var(--color-text-primary)' }}>Config & Logs:</strong> {(supportedCategories.config_and_logs || []).join(', ')}</div>
                </div>
              )}
            </>
          )}
        </div>

        {/* Upload Result */}
        {uploadResult && (
          <div style={{
            padding: '16px 20px', borderRadius: '12px', marginBottom: '20px',
            background: 'rgba(108, 182, 255, 0.14)', border: '1px solid rgba(108, 182, 255, 0.35)',
            animation: 'slide-up 0.3s ease-out',
          }}>
            <div style={{ display: 'flex', alignItems: 'center', marginBottom: '8px' }}>
              <span style={{ fontSize: '14px', fontWeight: 600, color: 'var(--color-healthy)' }}>
                {uploadResult.is_new_version ? 'File Updated' : 'File Uploaded'} — {uploadResult.file.filename}
              </span>
            </div>
            <div style={{ fontSize: '13px', color: 'var(--color-text-muted)', display: 'flex', gap: '16px', flexWrap: 'wrap' }}>
              <span>📦 {uploadResult.chunks_embedded} chunks embedded</span>
              <span>🧠 {uploadResult.facts_extracted} facts extracted</span>
              {uploadResult.is_new_version && <span>📋 v{uploadResult.file.version}</span>}
            </div>
            {uploadResult.diff_summary && (
              <div style={{ fontSize: '13px', color: 'var(--color-text-muted)', marginTop: '8px', fontStyle: 'italic' }}>
                {uploadResult.diff_summary}
              </div>
            )}
          </div>
        )}

        {/* Error */}
        {error && (
          <div style={{
            padding: '12px 18px', borderRadius: '12px', marginBottom: '20px',
            background: 'rgba(248, 165, 184, 0.12)', border: '1px solid rgba(248, 165, 184, 0.35)',
            color: 'var(--color-conflict)', fontSize: '13px',
          }}>
            ⚠️ {error}
            <button onClick={() => setError('')} style={{ marginLeft: '12px', background: 'none', border: 'none', color: 'var(--color-conflict)', cursor: 'pointer', fontWeight: 600 }}>✕</button>
          </div>
        )}

        {/* File List */}
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '16px' }}>
          <h2 style={{ fontFamily: 'var(--font-display)', fontSize: '16px', fontWeight: 600, color: 'var(--color-text-primary)' }}>
            Project Files ({files.length})
          </h2>
        </div>

        {isLoading ? (
          <div style={{ textAlign: 'center', padding: '40px' }}>
            <div className="loading-dots"><span /><span /><span /></div>
          </div>
        ) : files.length === 0 ? (
          <div style={{ textAlign: 'center', padding: '60px 20px', color: 'var(--color-text-muted)' }}>
            <div style={{ fontSize: '48px', marginBottom: '16px' }}>📂</div>
            <div style={{ fontSize: '16px', fontWeight: 500, marginBottom: '8px' }}>No files yet</div>
            <div style={{ fontSize: '13px' }}>Upload files to add them to your project's memory</div>
          </div>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '8px' }}>
            {files.map((file) => (
              <div
                key={file.id}
                className="glass-card file-row"
                style={{
                  display: 'flex', alignItems: 'center', justifyContent: 'space-between',
                  padding: '14px 18px', borderRadius: '12px',
                  background: 'var(--color-surface)', border: '1px solid rgba(108, 182, 255, 0.14)',
                  transition: 'border-color 0.2s ease',
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: '12px', minWidth: 0, flex: '1 1 200px' }}>
                  <span style={{ fontSize: '22px', flexShrink: 0 }}>{getFileIcon(file.filename)}</span>
                  <div style={{ minWidth: 0 }}>
                    <div style={{ fontSize: '14px', fontWeight: 600, color: 'var(--color-text-primary)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                      {file.filename}
                    </div>
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: '4px 12px', fontSize: '12px', color: 'var(--color-text-muted)', marginTop: '3px' }}>
                      <span>{formatBytes(file.size_bytes)}</span>
                      <span>{file.chunk_count} chunks</span>
                      <span>v{file.version}</span>
                      <span>{formatDate(file.uploaded_at)}</span>
                    </div>
                    {file.diff_summary && (
                      <div style={{ fontSize: '12px', color: 'var(--color-recall)', marginTop: '5px', opacity: 0.9 }}>
                        {file.diff_summary}
                      </div>
                    )}
                  </div>
                </div>

                <div style={{ display: 'flex', alignItems: 'center', gap: '6px', flexShrink: 0 }}>
                  <button
                    onClick={() => handleViewVersions(file)}
                    className="btn-ghost"
                    title="View version history"
                    style={{
                      padding: '4px 9px', fontSize: '11px', fontWeight: 600,
                      color: file.version > 1 ? 'var(--color-purple)' : 'var(--color-text-muted)',
                      borderColor: file.version > 1 ? 'rgba(214, 184, 224, 0.4)' : undefined,
                    }}
                  >
                    📋 v{file.version}
                  </button>
                  <button
                    onClick={() => handleDownload(file.id, file.filename)}
                    className="btn-ghost"
                    title="Download file"
                    style={{ padding: '4px 8px', fontSize: '13px' }}
                  >
                    ⬇️
                  </button>
                  {deleteConfirm === file.id ? (
                    <div style={{ display: 'flex', gap: '4px' }}>
                      <button onClick={() => handleDelete(file.id)} className="btn-ghost"
                        style={{ padding: '4px 10px', fontSize: '12px', color: 'var(--color-conflict)' }}>Delete</button>
                      <button onClick={() => setDeleteConfirm(null)} className="btn-ghost"
                        style={{ padding: '4px 10px', fontSize: '12px' }}>Cancel</button>
                    </div>
                  ) : (
                    <button onClick={() => setDeleteConfirm(file.id)} className="btn-ghost"
                      title="Delete file"
                      style={{ padding: '4px 8px', fontSize: '14px', opacity: 0.6 }}>🗑️</button>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Version History Modal */}
      {versionsTarget && (
        <div className="modal-overlay" onClick={() => setVersionsTarget(null)}>
          <div className="modal-card" style={{ maxWidth: '540px' }} onClick={(e) => e.stopPropagation()}>
            <h2 style={{ fontFamily: 'var(--font-display)', fontSize: '20px', fontWeight: 600, color: 'var(--color-text-primary)', marginBottom: '6px' }}>
              Version History
            </h2>
            <p style={{ fontSize: '13px', color: 'var(--color-text-muted)', marginBottom: '20px' }}>
              {versionsTarget.filename}
            </p>

            {loadingVersions ? (
              <div style={{ textAlign: 'center', padding: '24px' }}>
                <div className="loading-dots"><span /><span /><span /></div>
              </div>
            ) : versions.length === 0 ? (
              <p style={{ fontSize: '13px', color: 'var(--color-text-muted)' }}>No version history available.</p>
            ) : (
              <div style={{ display: 'flex', flexDirection: 'column', gap: '10px', maxHeight: '360px', overflowY: 'auto' }}>
                {versions.map((ver) => (
                  <div
                    key={ver.id}
                    style={{
                      padding: '12px 14px', borderRadius: '10px',
                      background: 'var(--color-surface-raised)',
                      border: '1px solid rgba(108, 182, 255, 0.22)',
                    }}
                  >
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '4px' }}>
                      <span className="version-badge">v{ver.version}</span>
                      <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                        <span style={{ fontSize: '12px', color: 'var(--color-text-muted)' }}>
                          {formatBytes(ver.size_bytes)} · {ver.chunk_count} chunks · {formatDate(ver.uploaded_at)}
                        </span>
                        <button
                          onClick={() => handleDownload(ver.id, `v${ver.version}_${versionsTarget.filename}`)}
                          className="btn-ghost"
                          style={{ padding: '2px 8px', fontSize: '12px' }}
                          title="Download this version"
                        >
                          ⬇️
                        </button>
                      </div>
                    </div>
                    {ver.diff_summary && (
                      <div style={{ fontSize: '12px', color: 'var(--color-text-primary)', lineHeight: '18px', marginTop: '6px' }}>
                        {ver.diff_summary}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            )}

            <div style={{ marginTop: '20px' }}>
              <button onClick={() => setVersionsTarget(null)} className="btn-ghost" style={{ width: '100%', padding: '10px', fontSize: '14px' }}>
                Close
              </button>
            </div>
          </div>
        </div>
      )}

      <FeedbackModal
        isOpen={showFeedback}
        onClose={() => setShowFeedback(false)}
        sourcePage="FilesPage"
        projectId={projectId || null}
        projectName={project?.name || null}
        allowProjectSelect={false}
      />
    </div>
  );
}
