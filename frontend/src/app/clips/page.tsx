"use client";

import React, { Suspense, useCallback, useEffect, useState } from "react";
import { useSearchParams } from "next/navigation";
import {
  CheckCircle2,
  Copy,
  Download,
  ExternalLink,
  Film,
  Info,
  Pause,
  Play,
  Search,
  Share2,
  ShieldCheck,
  X,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { apiFetch, ApiError, apiUrl, formatBytes, formatDateTime, formatDuration } from "@/lib/api";

interface ClipItem {
  id: number;
  project_id: number;
  project_title: string;
  job_id: number;
  part_number: number;
  title: string;
  start_seconds: number;
  end_seconds: number;
  duration_seconds: number;
  aspect_ratio: string;
  resolution: string;
  file_size_bytes: number;
  sha256_checksum: string;
  processing_status: string;
  publishing_status: string;
  download_count: number;
  share_count: number;
  is_permanently_saved: boolean;
  stream_url: string;
  download_url: string;
  thumbnail_url?: string | null;
  signed_thumbnail_url?: string | null;
  signed_stream_url?: string;
  signed_download_url?: string;
  created_at: string;
}

interface ShareResponse {
  clip_id: number;
  publishing_status: string;
  share_count: number;
  signed_stream_url: string;
  signed_download_url: string;
  note: string;
}

const STATUS_OPTIONS = ["Saved", "Pending", "Downloaded", "Shared", "Published", "Failed"];

function ClipsContent() {
  const searchParams = useSearchParams();
  const initialProjectId = searchParams.get("projectId") || "";

  const [clips, setClips] = useState<ClipItem[]>([]);
  const [projects, setProjects] = useState<Array<{ id: number; title: string }>>([]);
  const [loading, setLoading] = useState(true);

  const [projectFilter, setProjectFilter] = useState(initialProjectId);
  const [statusFilter, setStatusFilter] = useState("");
  const [search, setSearch] = useState("");
  const [sortBy, setSortBy] = useState<"created_at" | "part_number" | "project" | "publishing_status">("part_number");
  const [sortDir, setSortDir] = useState<"asc" | "desc">("asc");

  // Active video preview modal / inline playback
  const [playingClipId, setPlayingClipId] = useState<number | null>(null);
  const [shareModalClip, setShareModalClip] = useState<ClipItem | null>(null);
  const [shareInfo, setShareInfo] = useState<ShareResponse | null>(null);
  const [statusModalClip, setStatusModalClip] = useState<ClipItem | null>(null);
  const [detailClip, setDetailClip] = useState<ClipItem | null>(null);

  const [editStatus, setEditStatus] = useState("Published");
  const [editPlatform, setEditPlatform] = useState("Instagram Reels");
  const [editPostUrl, setEditPostUrl] = useState("");
  const [editNotes, setEditNotes] = useState("");
  const [feedback, setFeedback] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const loadClips = useCallback(async () => {
    setLoading(true);
    try {
      const qs = new URLSearchParams();
      if (projectFilter) qs.set("project_id", projectFilter);
      if (statusFilter) qs.set("publishing_status", statusFilter);
      if (search.trim()) qs.set("search", search.trim());
      qs.set("sort_by", sortBy);
      qs.set("sort_dir", sortDir);

      const [clipsRes, projRes] = await Promise.all([
        apiFetch<{ clips: ClipItem[] }>(`/api/clips?${qs.toString()}`),
        apiFetch<{ projects: Array<{ id: number; title: string }> }>("/api/projects"),
      ]);
      setClips(clipsRes.clips);
      setProjects(projRes.projects);
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to load clips.");
    } finally {
      setLoading(false);
    }
  }, [projectFilter, statusFilter, search, sortBy, sortDir]);

  useEffect(() => {
    loadClips();
  }, [loadClips]);

  const handleDownload = (clip: ClipItem) => {
    // Trigger browser file download while permanently keeping stored copy
    const a = document.createElement("a");
    a.href = apiUrl(clip.signed_download_url || clip.download_url);
    a.download = `${clip.title}.mp4`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(loadClips, 800);
  };

  const handleShare = async (clip: ClipItem) => {
    setError(null);
    setShareModalClip(clip);
    setShareInfo(null);
    try {
      const res = await apiFetch<ShareResponse>(`/api/clips/${clip.id}/share`, {
        method: "POST",
        body: JSON.stringify({ platform: "Web Share / Copy Link" }),
      });
      setShareInfo(res);
      loadClips();

      // Use native Web Share API if supported
      if (typeof navigator !== "undefined" && navigator.share) {
        try {
          await navigator.share({
            title: clip.title,
            text: `${clip.project_title} - Part ${clip.part_number}`,
            url: res.signed_stream_url,
          });
        } catch {
          // user cancelled native sheet; modal remains open with copy/download options
        }
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to prepare share link.");
    }
  };

  const handleMarkPublishedQuick = async (clip: ClipItem) => {
    try {
      await apiFetch(`/api/clips/${clip.id}/status`, {
        method: "PATCH",
        body: JSON.stringify({
          publishing_status: "Published",
          platform: "Administrator Confirmed",
          notes: "Marked as Published from Generated Clips library.",
        }),
      });
      setFeedback(`Part ${clip.part_number} marked as Published.`);
      loadClips();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to update status.");
    }
  };

  const handleSaveStatusModal = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!statusModalClip) return;
    try {
      await apiFetch(`/api/clips/${statusModalClip.id}/status`, {
        method: "PATCH",
        body: JSON.stringify({
          publishing_status: editStatus,
          platform: editPlatform,
          post_url: editPostUrl.trim() || null,
          notes: editNotes.trim() || null,
        }),
      });
      setFeedback(`Updated Part ${statusModalClip.part_number} status to ${editStatus}.`);
      setStatusModalClip(null);
      loadClips();
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Failed to update clip status.");
    }
  };

  const handleMetaPublishAttempt = async (clipId: number, platform: "Instagram" | "Facebook") => {
    setError(null);
    try {
      await apiFetch(`/api/clips/${clipId}/publish-meta`, {
        method: "POST",
        body: JSON.stringify({ platform }),
      });
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : "Meta direct publishing unavailable.");
    }
  };

  return (
    <AppShell
      title="Generated Clips & Permanent Library"
      subtitle="Every generated clip is permanently stored until explicitly deleted by the administrator"
      actions={
        <div className="px-3 py-1.5 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-xs text-[#22C55E] flex items-center gap-1.5">
          <ShieldCheck className="w-4 h-4" />
          Permanent Retention Active ({clips.length} clips)
        </div>
      }
    >
      {error && (
        <div className="mb-4 p-3.5 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-200 flex items-center justify-between">
          <span>{error}</span>
          <button onClick={() => setError(null)} className="cursor-pointer">
            <X className="w-4 h-4" />
          </button>
        </div>
      )}
      {feedback && (
        <div className="mb-4 p-3.5 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-200 flex items-center justify-between">
          <span>{feedback}</span>
          <button onClick={() => setFeedback(null)} className="cursor-pointer">
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      {/* Search, Filter, Sort Toolbar */}
      <div className="card-surface p-4 mb-6 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
        <div className="relative lg:col-span-2">
          <Search className="w-4 h-4 text-[#94A3B8] absolute left-3 top-2.5" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search clip title or project..."
            className="input-dark w-full pl-9 pr-3 py-2 text-xs"
          />
        </div>
        <select
          value={projectFilter}
          onChange={(e) => setProjectFilter(e.target.value)}
          className="input-dark px-3 py-2 text-xs"
        >
          <option value="">All Projects</option>
          {projects.map((p) => (
            <option key={p.id} value={String(p.id)}>
              {p.title}
            </option>
          ))}
        </select>
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="input-dark px-3 py-2 text-xs"
        >
          <option value="">All Publishing Statuses</option>
          {STATUS_OPTIONS.map((st) => (
            <option key={st} value={st}>
              {st}
            </option>
          ))}
        </select>
        <div className="flex gap-2">
          <select
            value={sortBy}
            onChange={(e) => setSortBy(e.target.value as typeof sortBy)}
            className="input-dark flex-1 px-2.5 py-2 text-xs"
          >
            <option value="part_number">Sort: Part #</option>
            <option value="created_at">Sort: Creation Date</option>
            <option value="project">Sort: Project</option>
            <option value="publishing_status">Sort: Status</option>
          </select>
          <button
            type="button"
            onClick={() => setSortDir((d) => (d === "asc" ? "desc" : "asc"))}
            className="px-3 py-2 rounded-xl bg-[#0B1020] border border-slate-700 text-xs text-[#94A3B8] hover:text-white cursor-pointer"
          >
            {sortDir === "asc" ? "ASC" : "DESC"}
          </button>
        </div>
      </div>

      {/* Clips Grid */}
      {loading ? (
        <div className="py-16 text-center text-sm text-[#94A3B8]">Loading permanent clip library...</div>
      ) : !clips.length ? (
        <div className="card-surface p-12 text-center space-y-2">
          <Film className="w-10 h-10 text-slate-600 mx-auto" />
          <p className="text-sm font-semibold text-[#F8FAFC]">No generated clips found</p>
          <p className="text-xs text-[#94A3B8]">
            Create a project in YouTube Clip Maker to generate sequential MP4 clips.
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-5">
          {clips.map((clip) => {
            const isPlaying = playingClipId === clip.id;
            return (
              <div key={clip.id} className="card-surface overflow-hidden flex flex-col">
                <div className="aspect-video bg-black relative flex items-center justify-center">
                  {isPlaying ? (
                    <video
                      src={apiUrl(clip.signed_stream_url || clip.stream_url)}
                      controls
                      autoPlay
                      className="w-full h-full object-contain bg-black"
                      onEnded={() => setPlayingClipId(null)}
                    />
                  ) : (
                    <>
                      {(clip.signed_thumbnail_url || clip.thumbnail_url) ? (
                        <img
                          src={apiUrl(clip.signed_thumbnail_url || clip.thumbnail_url || "")}
                          alt={clip.title}
                          className="w-full h-full object-cover"
                        />
                      ) : (
                        <Film className="w-8 h-8 text-slate-600" />
                      )}
                      <button
                        type="button"
                        onClick={() => setPlayingClipId(clip.id)}
                        className="absolute inset-0 flex items-center justify-center bg-black/35 hover:bg-black/50 transition-colors cursor-pointer"
                        aria-label={`Preview Part ${clip.part_number}`}
                      >
                        <div className="w-12 h-12 rounded-full bg-[#6366F1] flex items-center justify-center shadow-lg">
                          <Play className="w-5 h-5 text-white ml-0.5" />
                        </div>
                      </button>
                    </>
                  )}
                  <span className="absolute top-2.5 left-2.5 px-2.5 py-0.5 rounded-md bg-black/80 text-xs font-bold text-white">
                    Part {String(clip.part_number).padStart(2, "0")}
                  </span>
                  <span className="absolute top-2.5 right-2.5 px-2 py-0.5 rounded-md bg-black/80 text-[11px] text-slate-200">
                    {clip.duration_seconds}s
                  </span>
                </div>

                <div className="p-4 flex-1 flex flex-col space-y-3">
                  <div>
                    <div className="text-sm font-bold text-[#F8FAFC] truncate">{clip.title}</div>
                    <div className="text-xs text-[#94A3B8] truncate mt-0.5">
                      Project: {clip.project_title}
                    </div>
                  </div>

                  <div className="grid grid-cols-2 gap-2 text-[11px] text-[#94A3B8] bg-[#0B1020]/70 p-2.5 rounded-xl border border-slate-800">
                    <div>
                      Window:{" "}
                      <span className="text-[#F8FAFC] font-mono">
                        {formatDuration(clip.start_seconds)}–{formatDuration(clip.end_seconds)}
                      </span>
                    </div>
                    <div>
                      Format: <span className="text-[#F8FAFC]">{clip.aspect_ratio} · {clip.resolution}</span>
                    </div>
                    <div>
                      Size: <span className="text-[#F8FAFC]">{formatBytes(clip.file_size_bytes)}</span>
                    </div>
                    <div>
                      Status:{" "}
                      <span
                        className={`font-semibold ${
                          clip.publishing_status === "Published"
                            ? "text-[#22C55E]"
                            : clip.publishing_status === "Failed"
                            ? "text-rose-400"
                            : "text-indigo-300"
                        }`}
                      >
                        {clip.publishing_status}
                      </span>
                    </div>
                    <div className="col-span-2 text-[10px] text-slate-500">
                      Created: {formatDateTime(clip.created_at)} · Downloads: {clip.download_count} · Shares:{" "}
                      {clip.share_count}
                    </div>
                  </div>

                  <div className="grid grid-cols-3 gap-2 pt-1 mt-auto">
                    <button
                      type="button"
                      onClick={() => setPlayingClipId(isPlaying ? null : clip.id)}
                      className="px-2.5 py-2 rounded-xl bg-[#0B1020] border border-slate-700/70 text-xs font-medium text-[#F8FAFC] hover:border-[#6366F1] flex items-center justify-center gap-1 cursor-pointer"
                    >
                      {isPlaying ? <Pause className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5" />}
                      {isPlaying ? "Pause" : "Preview"}
                    </button>

                    <button
                      type="button"
                      onClick={() => handleDownload(clip)}
                      className="px-2.5 py-2 rounded-xl bg-[#6366F1] hover:bg-[#4F46E5] text-xs font-semibold text-white flex items-center justify-center gap-1 cursor-pointer"
                    >
                      <Download className="w-3.5 h-3.5" />
                      Download
                    </button>

                    <button
                      type="button"
                      onClick={() => handleShare(clip)}
                      className="px-2.5 py-2 rounded-xl bg-[#0B1020] border border-slate-700/70 text-xs font-medium text-[#F8FAFC] hover:border-[#22C55E] flex items-center justify-center gap-1 cursor-pointer"
                    >
                      <Share2 className="w-3.5 h-3.5" />
                      Share
                    </button>
                  </div>

                  <div className="flex items-center justify-between gap-2 pt-1 border-t border-slate-800/80 text-[11px]">
                    <button
                      type="button"
                      onClick={() => handleMarkPublishedQuick(clip)}
                      className="text-[#22C55E] hover:underline flex items-center gap-1 cursor-pointer"
                    >
                      <CheckCircle2 className="w-3.5 h-3.5" />
                      Mark Published
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setStatusModalClip(clip);
                        setEditStatus(clip.publishing_status);
                        setEditPostUrl("");
                        setEditNotes("");
                      }}
                      className="text-[#94A3B8] hover:text-white cursor-pointer"
                    >
                      Edit Status
                    </button>
                    <button
                      type="button"
                      onClick={() => setDetailClip(clip)}
                      className="text-[#94A3B8] hover:text-white flex items-center gap-1 cursor-pointer"
                    >
                      <Info className="w-3 h-3" />
                      Details
                    </button>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Share Modal */}
      {shareModalClip && (
        <div className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4">
          <div className="card-surface max-w-lg w-full p-6 space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-base font-bold text-[#F8FAFC]">
                Share Part {String(shareModalClip.part_number).padStart(2, "0")}
              </h3>
              <button onClick={() => setShareModalClip(null)} className="text-[#94A3B8] hover:text-white cursor-pointer">
                <X className="w-5 h-5" />
              </button>
            </div>
            <p className="text-xs text-[#94A3B8]">
              Sharing generates a secure signed link and preserves your permanent MP4 file. Status is updated to{" "}
              <strong>Shared</strong> — it will only be marked <strong>Published</strong> once you confirm posting.
            </p>
            {shareInfo && (
              <div className="space-y-3">
                <div>
                  <label className="block text-[11px] text-[#94A3B8] mb-1">Secure Signed Preview/Share Link</label>
                  <div className="flex gap-2">
                    <input
                      type="text"
                      readOnly
                      value={shareInfo.signed_stream_url}
                      className="input-dark flex-1 px-3 py-2 text-xs font-mono"
                    />
                    <button
                      type="button"
                      onClick={() => {
                        navigator.clipboard.writeText(shareInfo.signed_stream_url);
                        setFeedback("Signed share link copied to clipboard.");
                      }}
                      className="btn-primary px-3 py-2 text-xs flex items-center gap-1 cursor-pointer"
                    >
                      <Copy className="w-3.5 h-3.5" />
                      Copy
                    </button>
                  </div>
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 pt-1">
                  <button
                    type="button"
                    onClick={() => handleDownload(shareModalClip)}
                    className="px-3 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-xs font-medium text-white flex items-center justify-center gap-1.5 cursor-pointer"
                  >
                    <Download className="w-3.5 h-3.5" />
                    Download MP4
                  </button>
                  <button
                    type="button"
                    onClick={() => handleMetaPublishAttempt(shareModalClip.id, "Instagram")}
                    className="px-3 py-2 rounded-xl bg-pink-500/15 border border-pink-500/30 text-xs font-medium text-pink-200 flex items-center justify-center gap-1.5 cursor-pointer"
                  >
                    <ExternalLink className="w-3.5 h-3.5" />
                    Instagram API
                  </button>
                  <button
                    type="button"
                    onClick={() => handleMetaPublishAttempt(shareModalClip.id, "Facebook")}
                    className="px-3 py-2 rounded-xl bg-blue-500/15 border border-blue-500/30 text-xs font-medium text-blue-200 flex items-center justify-center gap-1.5 cursor-pointer"
                  >
                    <ExternalLink className="w-3.5 h-3.5" />
                    Facebook API
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {/* Edit Publishing Status Modal */}
      {statusModalClip && (
        <div className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4">
          <form onSubmit={handleSaveStatusModal} className="card-surface max-w-md w-full p-6 space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-base font-bold text-[#F8FAFC]">
                Update Status — Part {String(statusModalClip.part_number).padStart(2, "0")}
              </h3>
              <button type="button" onClick={() => setStatusModalClip(null)} className="text-[#94A3B8] cursor-pointer">
                <X className="w-5 h-5" />
              </button>
            </div>
            <div>
              <label className="block text-xs text-[#94A3B8] mb-1">Publishing Status</label>
              <select
                value={editStatus}
                onChange={(e) => setEditStatus(e.target.value)}
                className="input-dark w-full px-3 py-2 text-xs"
              >
                {STATUS_OPTIONS.map((st) => (
                  <option key={st} value={st}>
                    {st}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs text-[#94A3B8] mb-1">Platform</label>
              <input
                type="text"
                value={editPlatform}
                onChange={(e) => setEditPlatform(e.target.value)}
                className="input-dark w-full px-3 py-2 text-xs"
              />
            </div>
            <div>
              <label className="block text-xs text-[#94A3B8] mb-1">Post URL (optional)</label>
              <input
                type="url"
                value={editPostUrl}
                onChange={(e) => setEditPostUrl(e.target.value)}
                placeholder="https://instagram.com/reel/..."
                className="input-dark w-full px-3 py-2 text-xs"
              />
            </div>
            <div>
              <label className="block text-xs text-[#94A3B8] mb-1">Notes (optional)</label>
              <textarea
                rows={2}
                value={editNotes}
                onChange={(e) => setEditNotes(e.target.value)}
                className="input-dark w-full px-3 py-2 text-xs"
              />
            </div>
            <button type="submit" className="btn-primary w-full py-2.5 text-xs cursor-pointer">
              Save Status Update
            </button>
          </form>
        </div>
      )}

      {/* Details Modal */}
      {detailClip && (
        <div className="fixed inset-0 z-50 bg-black/75 flex items-center justify-center p-4">
          <div className="card-surface max-w-lg w-full p-6 space-y-3 text-xs">
            <div className="flex items-center justify-between">
              <h3 className="text-base font-bold text-[#F8FAFC]">{detailClip.title}</h3>
              <button onClick={() => setDetailClip(null)} className="text-[#94A3B8] cursor-pointer">
                <X className="w-5 h-5" />
              </button>
            </div>
            <div className="space-y-1.5 text-[#94A3B8]">
              <div><strong className="text-[#F8FAFC]">Project:</strong> {detailClip.project_title}</div>
              <div><strong className="text-[#F8FAFC]">Part:</strong> {detailClip.part_number}</div>
              <div>
                <strong className="text-[#F8FAFC]">Timestamp Range:</strong> {formatDuration(detailClip.start_seconds)} →{" "}
                {formatDuration(detailClip.end_seconds)} ({detailClip.duration_seconds}s)
              </div>
              <div><strong className="text-[#F8FAFC]">Format:</strong> {detailClip.aspect_ratio} · {detailClip.resolution}</div>
              <div><strong className="text-[#F8FAFC]">File Size:</strong> {formatBytes(detailClip.file_size_bytes)}</div>
              <div className="break-all"><strong className="text-[#F8FAFC]">SHA-256:</strong> <code>{detailClip.sha256_checksum}</code></div>
              <div><strong className="text-[#F8FAFC]">Permanent Library:</strong> {detailClip.is_permanently_saved ? "Yes (Protected)" : "No"}</div>
            </div>
          </div>
        </div>
      )}
    </AppShell>
  );
}

export default function ClipsPage() {
  return (
    <Suspense fallback={<div className="min-h-screen bg-[#0B1020]" />}>
      <ClipsContent />
    </Suspense>
  );
}
