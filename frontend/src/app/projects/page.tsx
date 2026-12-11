"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  Copy,
  Download,
  Edit3,
  Film,
  FolderKanban,
  PlusCircle,
  RotateCcw,
  Search,
  Trash2,
  Video,
  X,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { apiFetch, ApiError, apiUrl, formatDateTime, formatDuration } from "@/lib/api";

interface ProjectItem {
  id: number;
  title: string;
  youtube_url?: string | null;
  clip_duration_seconds: number;
  expected_clip_count: number;
  clips_count: number;
  signed_zip_url?: string | null;
  aspect_ratio: string;
  resolution: string;
  status: string;
  progress_percent: number;
  created_at: string;
  video_source?: {
    thumbnail_url?: string | null;
    video_title?: string | null;
    actual_duration_seconds?: number | null;
    authorization_status: string;
  } | null;
  latest_job?: {
    id: number;
    status: string;
    completed_clips: number;
    total_clips: number;
    last_completed_part: number;
  } | null;
}

export default function ProjectsPage() {
  const [projects, setProjects] = useState<ProjectItem[]>([]);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [renamingId, setRenamingId] = useState<number | null>(null);
  const [renameText, setRenameText] = useState("");
  const [deleteTarget, setDeleteTarget] = useState<ProjectItem | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const loadProjects = useCallback(async () => {
    setLoading(true);
    try {
      const qs = new URLSearchParams();
      if (search.trim()) qs.set("search", search.trim());
      if (statusFilter) qs.set("status_filter", statusFilter);
      const res = await apiFetch<{ projects: ProjectItem[] }>(`/api/projects?${qs.toString()}`);
      setProjects(res.projects);
    } catch (e) {
      setErr(e instanceof ApiError ? e.detail : "Failed to load projects.");
    } finally {
      setLoading(false);
    }
  }, [search, statusFilter]);

  useEffect(() => {
    loadProjects();
  }, [loadProjects]);

  const handleDuplicate = async (id: number) => {
    try {
      await apiFetch(`/api/projects/${id}/duplicate`, { method: "POST" });
      setMsg("Project settings duplicated.");
      loadProjects();
    } catch (e) {
      setErr(e instanceof ApiError ? e.detail : "Duplicate failed.");
    }
  };

  const handleRenameSubmit = async (id: number) => {
    if (!renameText.trim()) return;
    try {
      await apiFetch(`/api/projects/${id}`, {
        method: "PATCH",
        body: JSON.stringify({ title: renameText.trim() }),
      });
      setRenamingId(null);
      setMsg("Project renamed.");
      loadProjects();
    } catch (e) {
      setErr(e instanceof ApiError ? e.detail : "Rename failed.");
    }
  };

  const handleResumeJob = async (jobId: number) => {
    try {
      await apiFetch(`/api/jobs/${jobId}/resume`, { method: "POST" });
      setMsg("Processing job resumed from last completed clip.");
      loadProjects();
    } catch (e) {
      setErr(e instanceof ApiError ? e.detail : "Could not resume job.");
    }
  };

  const handleConfirmDeleteFolder = async () => {
    if (!deleteTarget) return;
    setDeleting(true);
    setErr(null);
    try {
      const res = await apiFetch<{ message: string }>(`/api/projects/${deleteTarget.id}?confirm=true`, {
        method: "DELETE",
      });
      setMsg(res.message);
      setDeleteTarget(null);
      loadProjects();
    } catch (e) {
      setErr(e instanceof ApiError ? e.detail : "Failed to delete project folder.");
    } finally {
      setDeleting(false);
    }
  };

  return (
    <AppShell
      title="My Projects"
      subtitle="Open, resume, rename, or duplicate clipping projects — permanently saved in PostgreSQL"
      actions={
        <Link href="/clip-maker" className="btn-primary px-4 py-2 text-xs sm:text-sm flex items-center gap-2">
          <PlusCircle className="w-4 h-4" />
          New Project
        </Link>
      }
    >
      {msg && (
        <div className="mb-4 p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-200">
          {msg}
        </div>
      )}
      {err && (
        <div className="mb-4 p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-200">
          {err}
        </div>
      )}

      <div className="card-surface p-4 mb-6 flex flex-col sm:flex-row gap-3">
        <div className="relative flex-1">
          <Search className="w-4 h-4 text-[#94A3B8] absolute left-3 top-2.5" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search projects by title or YouTube URL..."
            className="input-dark w-full pl-9 pr-3 py-2 text-xs"
          />
        </div>
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="input-dark px-3 py-2 text-xs sm:w-48"
        >
          <option value="">All Statuses</option>
          <option value="draft">Draft</option>
          <option value="queued">Queued</option>
          <option value="processing">Processing</option>
          <option value="completed">Completed</option>
          <option value="interrupted">Interrupted</option>
          <option value="failed">Failed</option>
        </select>
      </div>

      {loading ? (
        <div className="py-16 text-center text-sm text-[#94A3B8]">Loading projects...</div>
      ) : !projects.length ? (
        <div className="card-surface p-12 text-center space-y-2">
          <FolderKanban className="w-10 h-10 text-slate-600 mx-auto" />
          <p className="text-sm font-semibold text-[#F8FAFC]">No projects found</p>
          <p className="text-xs text-[#94A3B8]">Start a new project to begin sequential video clipping.</p>
        </div>
      ) : (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          {projects.map((p) => (
            <div key={p.id} className="card-surface p-5 space-y-4">
              <div className="flex gap-4">
                <div className="w-24 h-16 rounded-xl bg-slate-900 overflow-hidden shrink-0 flex items-center justify-center border border-slate-800">
                  {p.video_source?.thumbnail_url ? (
                    <img
                      src={p.video_source.thumbnail_url}
                      alt={p.title}
                      className="w-full h-full object-cover"
                    />
                  ) : (
                    <Video className="w-6 h-6 text-slate-600" />
                  )}
                </div>

                <div className="min-w-0 flex-1">
                  {renamingId === p.id ? (
                    <div className="flex gap-2">
                      <input
                        type="text"
                        value={renameText}
                        onChange={(e) => setRenameText(e.target.value)}
                        className="input-dark flex-1 px-2.5 py-1 text-xs"
                      />
                      <button
                        onClick={() => handleRenameSubmit(p.id)}
                        className="btn-primary px-2.5 py-1 text-xs cursor-pointer"
                      >
                        Save
                      </button>
                      <button
                        onClick={() => setRenamingId(null)}
                        className="px-2 py-1 text-xs text-[#94A3B8] cursor-pointer"
                      >
                        Cancel
                      </button>
                    </div>
                  ) : (
                    <div className="flex items-start justify-between gap-2">
                      <h3 className="text-sm font-bold text-[#F8FAFC] truncate">{p.title}</h3>
                      <span className="text-[11px] px-2 py-0.5 rounded-full bg-slate-800 text-indigo-300 capitalize shrink-0">
                        {p.status}
                      </span>
                    </div>
                  )}

                  <div className="text-xs text-[#94A3B8] mt-1">
                    Clip Duration: <strong>{p.clip_duration_seconds}s</strong> · Format:{" "}
                    <strong>{p.aspect_ratio} {p.resolution}</strong>
                  </div>
                  <div className="text-xs text-[#94A3B8] mt-0.5">
                    Saved Clips: <strong>{p.clips_count}</strong>
                    {p.expected_clip_count > 0 && <> / {p.expected_clip_count} expected</>}
                    {p.video_source?.actual_duration_seconds && (
                      <> · Source: {formatDuration(p.video_source.actual_duration_seconds)}</>
                    )}
                  </div>
                </div>
              </div>

              <div className="w-full h-2 rounded-full bg-[#0B1020] overflow-hidden">
                <div
                  className={`h-full ${p.status === "completed" ? "bg-[#22C55E]" : "bg-[#6366F1]"}`}
                  style={{ width: `${Math.min(100, p.progress_percent)}%` }}
                />
              </div>

              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <span className="text-[11px] text-slate-500">
                  #{p.id} · Created {formatDateTime(p.created_at)}
                </span>
                <div className="flex flex-wrap items-center gap-2">
                  <Link
                    href={`/clip-maker?projectId=${p.id}`}
                    className="px-3 py-1.5 rounded-lg bg-[#6366F1] text-white font-medium hover:bg-[#4F46E5]"
                  >
                    Open / Resume
                  </Link>
                  <Link
                    href={`/clips?projectId=${p.id}`}
                    className="px-3 py-1.5 rounded-lg bg-[#0B1020] border border-slate-700 text-[#F8FAFC] hover:border-[#22C55E] flex items-center gap-1"
                  >
                    <Film className="w-3.5 h-3.5" />
                    Folder ({p.clips_count})
                  </Link>
                  {p.clips_count > 0 && (
                    <a
                      href={apiUrl(p.signed_zip_url || `/api/projects/${p.id}/download-zip`)}
                      className="px-3 py-1.5 rounded-lg bg-[#0B1020] border border-slate-700 text-[#F8FAFC] hover:border-[#6366F1] flex items-center gap-1"
                      title="Download all parts in one ZIP folder"
                    >
                      <Download className="w-3.5 h-3.5" />
                      ZIP
                    </a>
                  )}
                  {p.latest_job &&
                    ["interrupted", "failed", "cancelled"].includes(p.latest_job.status) && (
                      <button
                        type="button"
                        onClick={() => handleResumeJob(p.latest_job!.id)}
                        className="px-3 py-1.5 rounded-lg bg-amber-500/15 border border-amber-500/30 text-amber-200 flex items-center gap-1 cursor-pointer"
                      >
                        <RotateCcw className="w-3.5 h-3.5" />
                        Resume Job
                      </button>
                    )}
                  <button
                    type="button"
                    onClick={() => {
                      setRenamingId(p.id);
                      setRenameText(p.title);
                    }}
                    className="p-1.5 rounded-lg bg-[#0B1020] border border-slate-800 text-[#94A3B8] hover:text-white cursor-pointer"
                    title="Rename project"
                  >
                    <Edit3 className="w-3.5 h-3.5" />
                  </button>
                  <button
                    type="button"
                    onClick={() => handleDuplicate(p.id)}
                    className="p-1.5 rounded-lg bg-[#0B1020] border border-slate-800 text-[#94A3B8] hover:text-white cursor-pointer"
                    title="Duplicate project settings"
                  >
                    <Copy className="w-3.5 h-3.5" />
                  </button>
                  <button
                    type="button"
                    onClick={() => setDeleteTarget(p)}
                    className="p-1.5 rounded-lg bg-rose-500/10 border border-rose-500/30 text-rose-300 hover:bg-rose-500/20 cursor-pointer"
                    title="Delete folder and all clips inside"
                  >
                    <Trash2 className="w-3.5 h-3.5" />
                  </button>
                </div>
              </div>
            </div>
          ))}
        </div>
      )}

      {/* Explicit Folder Delete Confirmation Modal */}
      {deleteTarget && (
        <div className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4">
          <div className="card-surface max-w-md w-full p-6 space-y-4 border-rose-500/40">
            <div className="flex items-center justify-between">
              <h3 className="text-base font-bold text-[#F8FAFC] flex items-center gap-2">
                <AlertTriangle className="w-5 h-5 text-rose-400" />
                Delete Project Folder?
              </h3>
              <button onClick={() => setDeleteTarget(null)} className="text-[#94A3B8] hover:text-white cursor-pointer">
                <X className="w-5 h-5" />
              </button>
            </div>
            <p className="text-xs text-[#94A3B8] leading-relaxed">
              This will permanently delete folder <strong className="text-[#F8FAFC]">{deleteTarget.title}</strong> and
              all <strong>{deleteTarget.clips_count}</strong> generated video clip(s) inside it. This action cannot be
              undone.
            </p>
            <div className="flex justify-end gap-2 pt-2">
              <button
                type="button"
                onClick={() => setDeleteTarget(null)}
                className="px-4 py-2 rounded-xl bg-[#0B1020] border border-slate-700 text-xs text-[#F8FAFC] cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="button"
                disabled={deleting}
                onClick={handleConfirmDeleteFolder}
                className="px-4 py-2 rounded-xl bg-rose-600 hover:bg-rose-500 text-xs font-semibold text-white cursor-pointer"
              >
                {deleting ? "Deleting..." : "Confirm Delete Folder"}
              </button>
            </div>
          </div>
        </div>
      )}
    </AppShell>
  );
}
