/**
 * MemoryOS — Projects List Page
 * Premium design with project management (delete, rename) + user profile dropdown.
 */

import { useState, useEffect, useRef } from 'react';
import type { FormEvent } from 'react';
import { useNavigate } from 'react-router-dom';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useAuthStore } from '../store/authStore';
import { projectsApi, authApi, memoryApi, type ProjectSearchHit, type ProjectSearchResponse } from '../api/client';
import FeedbackModal from '../components/FeedbackModal';

interface Project {
  id: string;
  name: string;
  description: string;
  tech_stack: string[];
  project_type: string;
  status: string;
  created_at: string;
  updated_at: string;
}

export default function ProjectsPage() {
  const [showCreate, setShowCreate] = useState(false);
  const [searchInput, setSearchInput] = useState('');
  const [debouncedSearch, setDebouncedSearch] = useState('');
  const [newName, setNewName] = useState('');
  const [newDesc, setNewDesc] = useState('');
  const [newType, setNewType] = useState('software_dev');
  const [showUserMenu, setShowUserMenu] = useState(false);
  const [showProfile, setShowProfile] = useState(false);
  const [showFeedback, setShowFeedback] = useState(false);
  const [showDeleteConfirm, setShowDeleteConfirm] = useState<string | null>(null);
  const [editingProject, setEditingProject] = useState<Project | null>(null);
  const [editName, setEditName] = useState('');
  const [editDesc, setEditDesc] = useState('');
  const [modalError, setModalError] = useState('');
  const [profileName, setProfileName] = useState('');
  const [profileEmail, setProfileEmail] = useState('');
  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [profileMsg, setProfileMsg] = useState('');
  const [showDeleteAccount, setShowDeleteAccount] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);
  const { user, logout } = useAuthStore();
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const { data: projects = [], isLoading } = useQuery<Project[]>({
    queryKey: ['projects'],
    queryFn: async () => {
      const { data } = await projectsApi.list();
      return data.projects || [];
    },
  });

  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedSearch(searchInput.trim());
    }, 300);
    return () => clearTimeout(timer);
  }, [searchInput]);

  const isSearchMode = debouncedSearch.length > 0;

  const { data: searchResult, isFetching: isSearching } = useQuery<ProjectSearchResponse>({
    queryKey: ['projects-search', debouncedSearch],
    queryFn: async () => {
      const { data } = await projectsApi.search(debouncedSearch, { limit: 50, semantic: true });
      return data;
    },
    enabled: isSearchMode,
  });

  const handleSearchSubmit = (e: FormEvent) => {
    e.preventDefault();
    setDebouncedSearch(searchInput.trim());
  };

  useEffect(() => {
    if (user) { setProfileName(user.name); setProfileEmail(user.email); }
  }, [user]);

  // Close user menu on outside click
  useEffect(() => {
    const handler = (e: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) setShowUserMenu(false);
    };
    document.addEventListener('mousedown', handler);
    return () => document.removeEventListener('mousedown', handler);
  }, []);

  const handleOpenProject = (project: Project) => {
    queryClient.setQueryData(['project', project.id], project);
    void queryClient.prefetchQuery({
      queryKey: ['workspace', project.id],
      queryFn: async () => (await memoryApi.overview(project.id)).data,
    });
    navigate(`/chat/${project.id}`);
  };

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault();
    setModalError('');
    try {
      const { data } = await projectsApi.create({ name: newName.trim(), description: newDesc.trim(), project_type: newType });
      setShowCreate(false); setNewName(''); setNewDesc('');
      queryClient.setQueryData<Project[]>(['projects'], (prev = []) => [data, ...prev]);
      queryClient.invalidateQueries({ queryKey: ['projects'] });
    } catch (err: any) {
      setModalError(err.response?.data?.detail?.error?.message || 'Failed to create project.');
    }
  };

  const handleDelete = async (id: string) => {
    try {
      await projectsApi.delete(id);
      setShowDeleteConfirm(null);
      queryClient.setQueryData<Project[]>(['projects'], (prev = []) => prev.filter((p) => p.id !== id));
      queryClient.removeQueries({ queryKey: ['project', id] });
      queryClient.removeQueries({ queryKey: ['workspace', id] });
      queryClient.invalidateQueries({ queryKey: ['projects'] });
    } catch (err) { console.error('Failed to delete project', err); }
  };

  const handleRename = async (e: FormEvent) => {
    e.preventDefault();
    if (!editingProject) return;
    setModalError('');
    try {
      const { data } = await projectsApi.update(editingProject.id, { name: editName.trim(), description: editDesc.trim() });
      queryClient.setQueryData<Project[]>(['projects'], (prev = []) =>
        prev.map((p) => (p.id === editingProject.id ? data : p))
      );
      queryClient.setQueryData(['project', editingProject.id], data);
      setEditingProject(null);
      queryClient.invalidateQueries({ queryKey: ['projects'] });
    } catch (err: any) {
      setModalError(err.response?.data?.detail?.error?.message || 'Failed to update project.');
    }
  };

  const extractApiError = (err: any, fallback: string) => {
    const detail = err.response?.data?.detail;
    if (Array.isArray(detail) && detail.length > 0) {
      return String(detail[0]?.msg || fallback).replace(/^Value error,\s*/i, '');
    }
    return detail?.error?.message || err.response?.data?.error?.message || fallback;
  };

  const handleUpdateProfile = async (e: FormEvent) => {
    e.preventDefault();
    try {
      await authApi.updateProfile({ name: profileName, email: profileEmail });
      setProfileMsg('Profile updated!');
      // Refresh user data
      const { data } = await authApi.me();
      localStorage.setItem('memoryos_user', JSON.stringify(data));
      useAuthStore.setState({ user: data });
      setTimeout(() => setProfileMsg(''), 3000);
    } catch (err: any) {
      setProfileMsg(extractApiError(err, 'Update failed'));
    }
  };

  const handleChangePassword = async (e: FormEvent) => {
    e.preventDefault();
    try {
      await authApi.changePassword({ current_password: currentPassword, new_password: newPassword });
      setProfileMsg('Password changed!');
      setCurrentPassword(''); setNewPassword('');
      setTimeout(() => setProfileMsg(''), 3000);
    } catch (err: any) {
      setProfileMsg(extractApiError(err, 'Password change failed'));
    }
  };

  const handleDeleteAccount = async () => {
    try {
      await authApi.deleteAccount();
      logout();
    } catch (err) { console.error('Failed to delete account', err); }
  };

  const projectTypeLabel: Record<string, string> = {
    software_dev: '💻 Software',
    research: '🔬 Research',
    business: '📊 Business',
  };

  const labelStyle: React.CSSProperties = { display: 'block', fontSize: '12px', fontWeight: 500, textTransform: 'uppercase', letterSpacing: '0.06em', color: 'var(--color-text-muted)', marginBottom: '8px' };
  const inputStyle: React.CSSProperties = { width: '100%', padding: '13px 16px', borderRadius: '12px', fontSize: '15px', fontFamily: 'var(--font-body)', background: 'var(--color-surface-raised)', color: 'var(--color-text-primary)', border: '1px solid rgba(108, 182, 255, 0.2)', outline: 'none', boxSizing: 'border-box' as const };

  return (
    <div style={{ minHeight: '100vh', position: 'relative' }}>

      {/* Header */}
      <header className="app-header">
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px', minWidth: 0 }}>
          <span style={{ fontFamily: 'var(--font-display)', fontSize: '20px', fontWeight: 700, color: '#f5f7ff', letterSpacing: '-0.02em' }}>MemoryOS</span>
          <span className="badge badge--recall hide-on-xs" style={{ marginLeft: '6px' }}>Phase 3</span>
        </div>
        <div style={{ display: 'flex', alignItems: 'center', gap: '12px', position: 'relative' }} ref={menuRef}>
          <button
            onClick={() => setShowUserMenu(!showUserMenu)}
            style={{
              display: 'flex', alignItems: 'center', gap: '10px', padding: '7px 12px',
              background: showUserMenu ? 'var(--color-surface-raised)' : 'transparent',
              border: '1px solid rgba(108, 182, 255, 0.2)', borderRadius: '12px', cursor: 'pointer', transition: 'all 0.2s',
            }}
          >
            <div style={{ width: '32px', height: '32px', borderRadius: '10px', background: 'linear-gradient(135deg, #53457d 0%, #2e3e91 52%, #0d68b9 100%)', display: 'flex', alignItems: 'center', justifyContent: 'center', fontWeight: 700, fontSize: '14px', color: '#ffffff', flexShrink: 0 }}>
              {user?.name?.charAt(0).toUpperCase() || '?'}
            </div>
            <span className="user-pill-name" style={{ fontSize: '14px', color: 'var(--color-text-primary)', fontWeight: 500 }}>{user?.name}</span>
            <span style={{ fontSize: '10px', color: 'var(--color-text-muted)', transform: showUserMenu ? 'rotate(180deg)' : 'none', transition: 'transform 0.2s' }}>▼</span>
          </button>

          {showUserMenu && (
            <div style={{ position: 'absolute', top: '100%', right: 0, marginTop: '8px', width: '220px', background: 'var(--color-surface)', border: '1px solid rgba(108, 182, 255, 0.22)', borderRadius: '14px', padding: '6px', boxShadow: '0 16px 48px rgba(2, 9, 22, 0.8)', zIndex: 50, animation: 'slide-up 0.2s ease-out' }}>
              <button onClick={() => { setShowProfile(true); setShowUserMenu(false); }} style={{ width: '100%', textAlign: 'left', padding: '10px 14px', background: 'transparent', border: 'none', color: 'var(--color-text-primary)', fontSize: '14px', cursor: 'pointer', borderRadius: '10px', transition: 'background 0.15s' }}
                onMouseEnter={(e) => e.currentTarget.style.background = 'var(--color-surface-raised)'}
                onMouseLeave={(e) => e.currentTarget.style.background = 'transparent'}>
                👤 Profile Settings
              </button>
              <button
                id="projects-feedback-menu-item"
                onClick={() => { setShowFeedback(true); setShowUserMenu(false); }}
                style={{ width: '100%', textAlign: 'left', padding: '10px 14px', background: 'transparent', border: 'none', color: 'var(--color-text-primary)', fontSize: '14px', cursor: 'pointer', borderRadius: '10px', transition: 'background 0.15s' }}
                onMouseEnter={(e) => e.currentTarget.style.background = 'var(--color-surface-raised)'}
                onMouseLeave={(e) => e.currentTarget.style.background = 'transparent'}>
                💬 Feedback / Help
              </button>
              <div style={{ height: '1px', margin: '4px 10px', background: 'rgba(108, 182, 255, 0.14)' }} />
              <button onClick={() => { logout(); setShowUserMenu(false); }} style={{ width: '100%', textAlign: 'left', padding: '10px 14px', background: 'transparent', border: 'none', color: 'var(--color-conflict)', fontSize: '14px', cursor: 'pointer', borderRadius: '10px', transition: 'background 0.15s' }}
                onMouseEnter={(e) => e.currentTarget.style.background = 'rgba(248, 165, 184, 0.12)'}
                onMouseLeave={(e) => e.currentTarget.style.background = 'transparent'}>
                🚪 Sign Out
              </button>
            </div>
          )}
        </div>
      </header>

      <main className="page-container">
        {/* Title Row */}
        <div className="page-title-row" style={{ marginBottom: '20px' }}>
          <div>
            <h1 style={{ fontFamily: 'var(--font-display)', fontSize: '32px', fontWeight: 700, color: 'var(--color-text-primary)', margin: '0 0 6px 0' }}>Projects</h1>
            <p style={{ fontSize: '14px', color: 'var(--color-text-muted)', margin: 0 }}>
              {isSearchMode
                ? isSearching
                  ? `Searching across ${projects.length} project${projects.length !== 1 ? 's' : ''} for "${debouncedSearch}"...`
                  : `Found ${searchResult?.total ?? 0} matching project${(searchResult?.total ?? 0) !== 1 ? 's' : ''} for "${debouncedSearch}"`
                : `${projects.length} workspace${projects.length !== 1 ? 's' : ''} with persistent AI memory`}
            </p>
          </div>
          <button id="create-project-button" onClick={() => { setModalError(''); setShowCreate(true); }} className="btn-primary" style={{ padding: '12px 24px', fontSize: '15px', flexShrink: 0 }}>
            + New Project
          </button>
        </div>

        {/* Search Projects Bar */}
        <form
          onSubmit={handleSearchSubmit}
          style={{
            display: 'flex',
            alignItems: 'center',
            gap: '10px',
            flexWrap: 'wrap',
            marginBottom: '26px',
            padding: '8px 10px 8px 16px',
            borderRadius: '14px',
            background: 'var(--color-surface)',
            border: '1px solid rgba(108, 182, 255, 0.22)',
          }}
        >
          <span style={{ fontSize: '16px', opacity: 0.85, flexShrink: 0 }}>🔍</span>
          <input
            id="project-search-input"
            type="text"
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            placeholder="Search across all projects by keyword, tech stack (e.g. Python), chat, fact, or file..."
            aria-label="Search projects"
            style={{
              flex: 1,
              minWidth: '200px',
              background: 'transparent',
              border: 'none',
              outline: 'none',
              color: 'var(--color-text-primary)',
              fontSize: '14px',
              fontFamily: 'var(--font-body)',
              padding: '6px 0',
            }}
          />
          {searchInput && (
            <button
              id="project-search-clear"
              type="button"
              onClick={() => { setSearchInput(''); setDebouncedSearch(''); }}
              className="btn-ghost"
              style={{ padding: '7px 12px', fontSize: '12px', flexShrink: 0 }}
            >
              Clear
            </button>
          )}
          <button
            id="project-search-submit"
            type="submit"
            className="btn-primary"
            style={{ padding: '8px 18px', fontSize: '13px', borderRadius: '10px', flexShrink: 0 }}
          >
            Search
          </button>
        </form>

        {/* Project Grid */}
        {isLoading || (isSearchMode && isSearching && !searchResult) ? (
          <div style={{ textAlign: 'center', padding: '80px 0' }}>
            <div className="loading-dots"><span /><span /><span /></div>
            <p style={{ marginTop: '16px', color: 'var(--color-text-muted)', fontSize: '14px' }}>
              {isSearchMode ? 'Searching across your project memories...' : 'Loading projects...'}
            </p>
          </div>
        ) : isSearchMode && (searchResult?.results?.length ?? 0) === 0 ? (
          <div style={{ textAlign: 'center', padding: '56px 20px', background: 'var(--color-surface)', border: '1px solid rgba(108, 182, 255, 0.16)', borderRadius: '20px' }}>
            <div style={{ fontSize: '42px', marginBottom: '12px' }}>🔎</div>
            <p style={{ fontFamily: 'var(--font-display)', fontSize: '20px', fontWeight: 600, color: 'var(--color-text-primary)', margin: '0 0 8px' }}>
              No projects matched "{debouncedSearch}"
            </p>
            <p style={{ fontSize: '14px', color: 'var(--color-text-muted)', margin: '0 0 22px' }}>
              Try another technology, topic keyword, extracted fact, or filename.
            </p>
            <button onClick={() => { setSearchInput(''); setDebouncedSearch(''); }} className="btn-ghost" style={{ padding: '10px 22px', fontSize: '14px' }}>
              Show All Projects
            </button>
          </div>
        ) : projects.length === 0 ? (
          <div style={{ textAlign: 'center', padding: '60px 20px', background: 'var(--color-surface)', border: '1px solid rgba(108, 182, 255, 0.16)', borderRadius: '20px' }}>
            <div style={{ fontSize: '48px', marginBottom: '16px' }}>🧠</div>
            <p style={{ fontFamily: 'var(--font-display)', fontSize: '22px', fontWeight: 600, color: 'var(--color-text-primary)', margin: '0 0 8px' }}>No projects yet</p>
            <p style={{ fontSize: '14px', color: 'var(--color-text-muted)', margin: '0 0 28px' }}>Create your first project to start building persistent AI memory.</p>
            <button onClick={() => setShowCreate(true)} className="btn-primary" style={{ padding: '12px 28px', fontSize: '15px' }}>+ Create First Project</button>
          </div>
        ) : (
          <div className="projects-grid">
            {(isSearchMode
              ? (searchResult?.results || []).map((hit: ProjectSearchHit) => ({ project: hit.project, hit }))
              : projects.map((project) => ({ project, hit: null as ProjectSearchHit | null }))
            ).map(({ project, hit }, i) => (
              <div
                key={project.id}
                className="card"
                style={{ display: 'flex', flexDirection: 'column', padding: '22px', cursor: 'pointer', animation: `slide-up 0.4s ease-out ${i * 0.05}s both` }}
                onClick={() => handleOpenProject(project)}
              >
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '10px' }}>
                  <div style={{ display: 'flex', alignItems: 'center', minWidth: 0 }}>
                    <span style={{ fontFamily: 'var(--font-display)', fontSize: '18px', fontWeight: 600, color: 'var(--color-text-primary)', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                      {project.name}
                    </span>
                  </div>
                  <div style={{ display: 'flex', gap: '4px', flexShrink: 0 }} onClick={(e) => e.stopPropagation()}>
                    <button
                      title="Rename"
                      onClick={() => { setEditingProject(project); setEditName(project.name); setEditDesc(project.description); }}
                      style={{ padding: '6px 8px', background: 'transparent', border: 'none', cursor: 'pointer', fontSize: '14px', borderRadius: '8px', transition: 'background 0.15s', color: 'var(--color-text-muted)' }}
                      onMouseEnter={(e) => e.currentTarget.style.background = 'var(--color-surface-raised)'}
                      onMouseLeave={(e) => e.currentTarget.style.background = 'transparent'}
                    >✏️</button>
                    <button
                      title="Delete"
                      onClick={() => setShowDeleteConfirm(project.id)}
                      style={{ padding: '6px 8px', background: 'transparent', border: 'none', cursor: 'pointer', fontSize: '14px', borderRadius: '8px', transition: 'background 0.15s', color: 'var(--color-text-muted)' }}
                      onMouseEnter={(e) => e.currentTarget.style.background = 'rgba(248, 165, 184, 0.12)'}
                      onMouseLeave={(e) => e.currentTarget.style.background = 'transparent'}
                    >🗑️</button>
                  </div>
                </div>

                {project.description && (
                  <p style={{ fontSize: '13px', lineHeight: '20px', color: 'var(--color-text-muted)', margin: '0 0 12px', overflow: 'hidden', textOverflow: 'ellipsis', display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical' }}>
                    {project.description}
                  </p>
                )}

                {project.tech_stack?.length > 0 && (
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px', marginBottom: '12px' }}>
                    {project.tech_stack.slice(0, 4).map((tech) => (
                      <span key={tech} className="tech-tag">{tech}</span>
                    ))}
                  </div>
                )}

                {hit && (
                  <div style={{ marginBottom: '12px', padding: '10px 12px', borderRadius: '10px', background: 'rgba(14, 30, 72, 0.56)', border: '1px solid rgba(108, 182, 255, 0.2)' }}>
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px', marginBottom: hit.matches.length > 0 ? '8px' : 0 }}>
                      {hit.match_counts.metadata > 0 && <span className="badge badge--recall">Metadata ({hit.match_counts.metadata})</span>}
                      {hit.match_counts.facts > 0 && <span className="badge badge--recall">Facts ({hit.match_counts.facts})</span>}
                      {hit.match_counts.episodes > 0 && <span className="badge badge--purple">Chats ({hit.match_counts.episodes})</span>}
                      {hit.match_counts.files > 0 && <span className="badge badge--purple">Files ({hit.match_counts.files})</span>}
                    </div>
                    {hit.matches.slice(0, 2).map((m, idx) => (
                      <div key={idx} style={{ fontSize: '12px', lineHeight: '17px', color: 'var(--color-text-primary)', marginTop: idx > 0 ? '5px' : 0, overflow: 'hidden', textOverflow: 'ellipsis', display: '-webkit-box', WebkitLineClamp: 2, WebkitBoxOrient: 'vertical' }}>
                        <span style={{ color: 'var(--color-recall)', fontWeight: 600 }}>{m.label}: </span>
                        <span style={{ color: 'var(--color-text-muted)' }}>{m.snippet}</span>
                      </div>
                    ))}
                  </div>
                )}

                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginTop: 'auto', paddingTop: '14px', borderTop: '1px solid rgba(108, 182, 255, 0.12)' }}>
                  <span style={{ fontSize: '12px', fontWeight: 500, color: 'var(--color-text-muted)' }}>{projectTypeLabel[project.project_type] || project.project_type}</span>
                  <span style={{ fontSize: '12px', color: 'var(--color-text-muted)' }}>{new Date(project.updated_at).toLocaleDateString()}</span>
                </div>
              </div>
            ))}
          </div>
        )}
      </main>

      {/* Create Project Modal */}
      {showCreate && (
        <div className="modal-overlay" onClick={() => { setModalError(''); setShowCreate(false); }}>
          <div className="modal-card" onClick={(e) => e.stopPropagation()}>
            <h2 style={{ fontFamily: 'var(--font-display)', fontSize: '22px', fontWeight: 600, color: 'var(--color-text-primary)', marginBottom: '24px' }}>New Project</h2>
            {modalError && (
              <div style={{ marginBottom: '16px', padding: '10px 14px', borderRadius: '10px', fontSize: '13px', background: 'rgba(248, 165, 184, 0.12)', border: '1px solid rgba(248, 165, 184, 0.35)', color: 'var(--color-conflict)' }}>
                {modalError}
              </div>
            )}
            <form onSubmit={handleCreate}>
              <div style={{ marginBottom: '18px' }}>
                <label htmlFor="project-name-input" style={labelStyle}>Project Name</label>
                <input id="project-name-input" type="text" value={newName} onChange={(e) => setNewName(e.target.value)} required placeholder="My Awesome Project" style={inputStyle} />
              </div>
              <div style={{ marginBottom: '18px' }}>
                <label htmlFor="project-desc-input" style={labelStyle}>Description</label>
                <textarea id="project-desc-input" value={newDesc} onChange={(e) => setNewDesc(e.target.value)} rows={3} placeholder="What is this project about?" style={{ ...inputStyle, resize: 'none' as const }} />
              </div>
              <div style={{ marginBottom: '24px' }}>
                <label htmlFor="project-type-select" style={labelStyle}>Type</label>
                <select id="project-type-select" value={newType} onChange={(e) => setNewType(e.target.value)} style={inputStyle}>
                  <option value="software_dev">💻 Software Development</option>
                  <option value="research">🔬 Research & Data Science</option>
                  <option value="business">📊 Business / Product</option>
                </select>
              </div>
              <div style={{ display: 'flex', gap: '12px' }}>
                <button type="button" onClick={() => setShowCreate(false)} className="btn-ghost" style={{ flex: 1, padding: '13px', fontSize: '15px' }}>Cancel</button>
                <button id="project-create-submit" type="submit" className="btn-primary" style={{ flex: 1, padding: '13px', fontSize: '15px' }}>Create Project</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Rename Project Modal */}
      {editingProject && (
        <div className="modal-overlay" onClick={() => { setModalError(''); setEditingProject(null); }}>
          <div className="modal-card" onClick={(e) => e.stopPropagation()}>
            <h2 style={{ fontFamily: 'var(--font-display)', fontSize: '22px', fontWeight: 600, color: 'var(--color-text-primary)', marginBottom: '24px' }}>Edit Project</h2>
            {modalError && (
              <div style={{ marginBottom: '16px', padding: '10px 14px', borderRadius: '10px', fontSize: '13px', background: 'rgba(248, 165, 184, 0.12)', border: '1px solid rgba(248, 165, 184, 0.35)', color: 'var(--color-conflict)' }}>
                {modalError}
              </div>
            )}
            <form onSubmit={handleRename}>
              <div style={{ marginBottom: '18px' }}>
                <label style={labelStyle}>Project Name</label>
                <input type="text" value={editName} onChange={(e) => setEditName(e.target.value)} required style={inputStyle} />
              </div>
              <div style={{ marginBottom: '24px' }}>
                <label style={labelStyle}>Description</label>
                <textarea value={editDesc} onChange={(e) => setEditDesc(e.target.value)} rows={3} style={{ ...inputStyle, resize: 'none' as const }} />
              </div>
              <div style={{ display: 'flex', gap: '12px' }}>
                <button type="button" onClick={() => setEditingProject(null)} className="btn-ghost" style={{ flex: 1, padding: '13px', fontSize: '15px' }}>Cancel</button>
                <button type="submit" className="btn-primary" style={{ flex: 1, padding: '13px', fontSize: '15px' }}>Save Changes</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Delete Project Confirm */}
      {showDeleteConfirm && (
        <div className="modal-overlay" onClick={() => setShowDeleteConfirm(null)}>
          <div className="modal-card" style={{ maxWidth: '400px' }} onClick={(e) => e.stopPropagation()}>
            <h2 style={{ fontFamily: 'var(--font-display)', fontSize: '20px', fontWeight: 600, color: 'var(--color-conflict)', marginBottom: '12px' }}>Delete Project?</h2>
            <p style={{ fontSize: '14px', color: 'var(--color-text-muted)', marginBottom: '24px', lineHeight: '22px' }}>
              This will permanently delete this project, all conversations, and all stored memories. This action cannot be undone.
            </p>
            <div style={{ display: 'flex', gap: '12px' }}>
              <button onClick={() => setShowDeleteConfirm(null)} className="btn-ghost" style={{ flex: 1, padding: '12px', fontSize: '14px' }}>Cancel</button>
              <button onClick={() => handleDelete(showDeleteConfirm)} className="btn-danger" style={{ flex: 1, padding: '12px', fontSize: '14px', fontWeight: 600 }}>Delete Forever</button>
            </div>
          </div>
        </div>
      )}

      {/* Profile Settings Modal */}
      {showProfile && (
        <div className="modal-overlay" onClick={() => setShowProfile(false)}>
          <div className="modal-card" style={{ maxWidth: '640px', padding: '24px 28px' }} onClick={(e) => e.stopPropagation()}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '18px' }}>
              <h2 style={{ fontFamily: 'var(--font-display)', fontSize: '21px', fontWeight: 600, color: 'var(--color-text-primary)', margin: 0 }}>
                Profile Settings
              </h2>
              <button
                type="button"
                onClick={() => setShowProfile(false)}
                aria-label="Close profile settings"
                className="btn-ghost"
                style={{ padding: '6px 10px', fontSize: '13px', lineHeight: 1 }}
              >
                ✕
              </button>
            </div>

            {profileMsg && (
              <div style={{
                marginBottom: '16px', padding: '10px 14px', borderRadius: '10px', fontSize: '13px',
                background: (profileMsg === 'Profile updated!' || profileMsg === 'Password changed!') ? 'rgba(108, 182, 255, 0.14)' : 'rgba(248, 165, 184, 0.12)',
                color: (profileMsg === 'Profile updated!' || profileMsg === 'Password changed!') ? 'var(--color-healthy)' : 'var(--color-conflict)',
                border: '1px solid rgba(108, 182, 255, 0.22)',
              }}>
                {profileMsg}
              </div>
            )}

            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(230px, 1fr))', gap: '20px', marginBottom: '20px' }}>
              {/* Update Profile */}
              <form onSubmit={handleUpdateProfile} style={{ display: 'flex', flexDirection: 'column', justifyContent: 'space-between' }}>
                <div>
                  <h3 style={{ fontFamily: 'var(--font-display)', fontSize: '15px', fontWeight: 600, color: 'var(--color-text-primary)', marginBottom: '12px' }}>Account Details</h3>
                  <div style={{ marginBottom: '12px' }}>
                    <label style={labelStyle}>Name</label>
                    <input type="text" value={profileName} onChange={(e) => setProfileName(e.target.value)} required style={{ ...inputStyle, padding: '10px 14px', fontSize: '14px' }} />
                  </div>
                  <div style={{ marginBottom: '14px' }}>
                    <label style={labelStyle}>Email</label>
                    <input type="email" value={profileEmail} onChange={(e) => setProfileEmail(e.target.value)} required style={{ ...inputStyle, padding: '10px 14px', fontSize: '14px' }} />
                  </div>
                </div>
                <button type="submit" className="btn-primary" style={{ padding: '10px 18px', fontSize: '14px', alignSelf: 'flex-start' }}>Update Profile</button>
              </form>

              {/* Change Password */}
              <form onSubmit={handleChangePassword} style={{ display: 'flex', flexDirection: 'column', justifyContent: 'space-between' }}>
                <div>
                  <h3 style={{ fontFamily: 'var(--font-display)', fontSize: '15px', fontWeight: 600, color: 'var(--color-text-primary)', marginBottom: '12px' }}>Change Password</h3>
                  <div style={{ marginBottom: '12px' }}>
                    <label style={labelStyle}>Current Password</label>
                    <input type="password" value={currentPassword} onChange={(e) => setCurrentPassword(e.target.value)} required style={{ ...inputStyle, padding: '10px 14px', fontSize: '14px' }} />
                  </div>
                  <div style={{ marginBottom: '14px' }}>
                    <label style={labelStyle}>New Password</label>
                    <input type="password" value={newPassword} onChange={(e) => setNewPassword(e.target.value)} required minLength={8} style={{ ...inputStyle, padding: '10px 14px', fontSize: '14px' }} />
                  </div>
                </div>
                <button type="submit" className="btn-primary" style={{ padding: '10px 18px', fontSize: '14px', alignSelf: 'flex-start' }}>Change Password</button>
              </form>
            </div>

            <div className="divider" style={{ margin: '0 0 16px' }} />

            {/* Danger Zone */}
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '12px' }}>
              <div>
                <h3 style={{ fontFamily: 'var(--font-display)', fontSize: '15px', fontWeight: 600, color: 'var(--color-conflict)', marginBottom: '2px' }}>Danger Zone</h3>
                <p style={{ fontSize: '12px', color: 'var(--color-text-muted)', margin: 0, lineHeight: '18px' }}>
                  Permanently delete your account and all projects.
                </p>
              </div>
              {!showDeleteAccount ? (
                <button onClick={() => setShowDeleteAccount(true)} className="btn-danger" style={{ padding: '9px 16px', fontSize: '13px', flexShrink: 0 }}>Delete Account</button>
              ) : (
                <div style={{ display: 'flex', gap: '8px', alignItems: 'center', flexWrap: 'wrap' }}>
                  <span style={{ fontSize: '13px', color: 'var(--color-conflict)', fontWeight: 500 }}>Are you sure?</span>
                  <button onClick={handleDeleteAccount} className="btn-danger" style={{ padding: '8px 14px', fontSize: '13px', fontWeight: 600 }}>Yes, Delete</button>
                  <button onClick={() => setShowDeleteAccount(false)} className="btn-ghost" style={{ padding: '8px 14px', fontSize: '13px' }}>Cancel</button>
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      <FeedbackModal
        isOpen={showFeedback}
        onClose={() => setShowFeedback(false)}
        sourcePage="ProjectsPage"
        allowProjectSelect={true}
        projects={projects.map((p) => ({ id: p.id, name: p.name }))}
      />
    </div>
  );
}
