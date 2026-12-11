"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import {
  Activity,
  Archive,
  CheckCircle2,
  Clapperboard,
  Clock,
  Download,
  Film,
  FolderKanban,
  HardDrive,
  PlusCircle,
  RefreshCw,
  Send,
  Video,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { apiFetch, apiUrl, formatBytes, formatDateTime, formatDuration } from "@/lib/api";

interface DashboardData {
  stats: {
    total_projects: number;
    total_videos: number;
    total_generated_clips: number;
    total_published_clips: number;
    total_pending_clips: number;
    total_downloaded_clips: number;
    total_saved_clips: number;
    storage_usage_bytes: number;
  };
  recent_projects: Array<{
    id: number;
    title: string;
    youtube_url?: string | null;
    thumbnail_url?: string | null;
    clip_duration_seconds: number;
    expected_clip_count: number;
    clips_count: number;
    aspect_ratio: string;
    resolution: string;
    status: string;
    progress_percent: number;
    authorization_status: string;
    created_at: string;
  }>;
  recent_clips: Array<{
    id: number;
    project_id: number;
    project_title: string;
    part_number: number;
    title: string;
    start_seconds: number;
    end_seconds: number;
    duration_seconds: number;
    aspect_ratio: string;
    publishing_status: string;
    download_count: number;
    file_size_bytes: number;
    thumbnail_url?: string | null;
    created_at: string;
  }>;
  processing_jobs: Array<{
    id: number;
    project_id: number;
    project_title: string;
    status: string;
    progress_percent: number;
    total_clips: number;
    completed_clips: number;
    current_part: number;
    error_message?: string | null;
    created_at: string;
  }>;
}

export default function DashboardPage() {
  const [data, setData] = useState<DashboardData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadSummary = useCallback(async () => {
    try {
      const res = await apiFetch<DashboardData>("/api/dashboard/summary");
      setData(res);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load dashboard");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadSummary();
    const timer = setInterval(loadSummary, 5000);
    return () => clearInterval(timer);
  }, [loadSummary]);

  const s = data?.stats;
  const statCards = [
    { label: "Total Projects", value: s?.total_projects ?? 0, icon: FolderKanban, color: "text-indigo-400", bg: "bg-indigo-500/10" },
    { label: "Total Videos", value: s?.total_videos ?? 0, icon: Video, color: "text-sky-400", bg: "bg-sky-500/10" },
    { label: "Generated Clips", value: s?.total_generated_clips ?? 0, icon: Film, color: "text-violet-400", bg: "bg-violet-500/10" },
    { label: "Published Clips", value: s?.total_published_clips ?? 0, icon: Send, color: "text-[#22C55E]", bg: "bg-emerald-500/10" },
    { label: "Pending Clips", value: s?.total_pending_clips ?? 0, icon: Clock, color: "text-amber-400", bg: "bg-amber-500/10" },
    { label: "Downloaded Clips", value: s?.total_downloaded_clips ?? 0, icon: Download, color: "text-cyan-400", bg: "bg-cyan-500/10" },
    { label: "Saved Permanently", value: s?.total_saved_clips ?? 0, icon: Archive, color: "text-emerald-300", bg: "bg-emerald-500/15" },
  ];

  return (
    <AppShell
      title="Studio Dashboard"
      subtitle="Live database metrics, permanent video library, and active FFmpeg jobs"
      actions={
        <>
          <button
            onClick={loadSummary}
            className="px-3 py-2 rounded-xl bg-[#172033] border border-slate-700/70 text-xs font-medium text-[#94A3B8] hover:text-white flex items-center gap-1.5 cursor-pointer"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            Refresh
          </button>
          <Link
            href="/clip-maker"
            className="btn-primary px-4 py-2 text-xs sm:text-sm flex items-center gap-2"
          >
            <PlusCircle className="w-4 h-4" />
            Quick Start New Project
          </Link>
        </>
      }
    >
      {error && (
        <div className="mb-6 p-4 rounded-xl bg-rose-500/10 border border-rose-500/30 text-sm text-rose-200">
          {error}
        </div>
      )}

      {/* 7 Real Database Statistics + Storage Card */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-4 mb-6">
        {statCards.map((card) => {
          const Icon = card.icon;
          return (
            <div key={card.label} className="card-surface p-4 sm:p-5 flex items-center justify-between">
              <div>
                <p className="text-xs font-medium text-[#94A3B8]">{card.label}</p>
                <p className="text-2xl sm:text-3xl font-bold text-[#F8FAFC] mt-1 tabular-nums">
                  {loading && !data ? "—" : card.value}
                </p>
              </div>
              <div className={`w-11 h-11 rounded-xl ${card.bg} flex items-center justify-center shrink-0`}>
                <Icon className={`w-5 h-5 ${card.color}`} />
              </div>
            </div>
          );
        })}

        <div className="card-surface p-4 sm:p-5 flex items-center justify-between">
          <div>
            <p className="text-xs font-medium text-[#94A3B8]">Storage Usage</p>
            <p className="text-xl sm:text-2xl font-bold text-[#F8FAFC] mt-1 tabular-nums">
              {loading && !data ? "—" : formatBytes(s?.storage_usage_bytes ?? 0)}
            </p>
            <p className="text-[11px] text-[#22C55E] mt-0.5">Permanent retention</p>
          </div>
          <div className="w-11 h-11 rounded-xl bg-[#6366F1]/15 flex items-center justify-center shrink-0">
            <HardDrive className="w-5 h-5 text-[#6366F1]" />
          </div>
        </div>
      </div>

      {/* Main Grid: Active Processing Jobs + Recent Projects */}
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-6 mb-6">
        {/* Processing Jobs */}
        <div className="card-surface p-5 xl:col-span-1 flex flex-col">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-sm font-semibold text-[#F8FAFC] flex items-center gap-2">
              <Activity className="w-4 h-4 text-[#6366F1]" />
              Processing Jobs
            </h2>
            <Link href="/projects" className="text-xs text-[#6366F1] hover:underline">
              View all
            </Link>
          </div>
          {!data?.processing_jobs.length ? (
            <div className="flex-1 flex flex-col items-center justify-center py-8 text-center text-xs text-[#94A3B8]">
              <Clapperboard className="w-8 h-8 text-slate-600 mb-2" />
              No processing jobs yet. Start a project in YouTube Clip Maker.
            </div>
          ) : (
            <div className="space-y-3">
              {data.processing_jobs.map((job) => (
                <div key={job.id} className="p-3.5 rounded-xl bg-[#0B1020]/70 border border-slate-800 space-y-2">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-[#F8FAFC] truncate">{job.project_title}</span>
                    <span
                      className={`text-[11px] px-2 py-0.5 rounded-full font-medium capitalize ${
                        job.status === "completed"
                          ? "bg-emerald-500/15 text-[#22C55E]"
                          : job.status === "processing"
                          ? "bg-indigo-500/20 text-indigo-300"
                          : job.status === "failed" || job.status === "interrupted"
                          ? "bg-rose-500/15 text-rose-300"
                          : "bg-slate-700/50 text-slate-300"
                      }`}
                    >
                      {job.status}
                    </span>
                  </div>
                  <div className="w-full h-2 rounded-full bg-slate-800 overflow-hidden">
                    <div
                      className={`h-full transition-all duration-300 ${
                        job.status === "completed" ? "bg-[#22C55E]" : "bg-[#6366F1]"
                      }`}
                      style={{ width: `${Math.min(100, job.progress_percent)}%` }}
                    />
                  </div>
                  <div className="flex items-center justify-between text-[11px] text-[#94A3B8]">
                    <span>
                      Clips: {job.completed_clips} / {job.total_clips || "?"}
                    </span>
                    <span>{job.progress_percent.toFixed(0)}%</span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Recent Projects */}
        <div className="card-surface p-5 xl:col-span-2">
          <div className="flex items-center justify-between mb-4">
            <h2 className="text-sm font-semibold text-[#F8FAFC] flex items-center gap-2">
              <FolderKanban className="w-4 h-4 text-[#6366F1]" />
              Recent Projects
            </h2>
            <Link href="/projects" className="text-xs text-[#6366F1] hover:underline">
              Manage projects
            </Link>
          </div>
          {!data?.recent_projects.length ? (
            <div className="py-10 text-center text-xs text-[#94A3B8]">
              No projects created yet. Click <strong>Quick Start New Project</strong> to begin.
            </div>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              {data.recent_projects.map((proj) => (
                <Link
                  key={proj.id}
                  href={`/clip-maker?projectId=${proj.id}`}
                  className="p-3.5 rounded-xl bg-[#0B1020]/70 border border-slate-800 hover:border-[#6366F1]/50 transition-colors flex gap-3 items-center"
                >
                  <div className="w-16 h-12 rounded-lg bg-slate-800 overflow-hidden shrink-0 flex items-center justify-center">
                    {proj.thumbnail_url ? (
                      <img src={proj.thumbnail_url} alt={proj.title} className="w-full h-full object-cover" />
                    ) : (
                      <Video className="w-5 h-5 text-slate-500" />
                    )}
                  </div>
                  <div className="min-w-0 flex-1">
                    <div className="text-sm font-semibold text-[#F8FAFC] truncate">{proj.title}</div>
                    <div className="text-[11px] text-[#94A3B8] mt-0.5">
                      {proj.clip_duration_seconds}s parts · {proj.aspect_ratio} · {proj.clips_count} clips saved
                    </div>
                    <div className="text-[11px] text-slate-500 mt-0.5">{formatDateTime(proj.created_at)}</div>
                  </div>
                </Link>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Recent Clips */}
      <div className="card-surface p-5">
        <div className="flex items-center justify-between mb-4">
          <h2 className="text-sm font-semibold text-[#F8FAFC] flex items-center gap-2">
            <Film className="w-4 h-4 text-[#22C55E]" />
            Recent Permanently Saved Clips
          </h2>
          <Link href="/clips" className="text-xs text-[#6366F1] hover:underline">
            Open Clip Library
          </Link>
        </div>

        {!data?.recent_clips.length ? (
          <div className="py-10 text-center text-xs text-[#94A3B8]">
            Generated clips will appear here and remain permanently saved until explicitly deleted.
          </div>
        ) : (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
            {data.recent_clips.map((clip) => (
              <Link
                key={clip.id}
                href={`/clips?projectId=${clip.project_id}`}
                className="rounded-xl bg-[#0B1020]/70 border border-slate-800 hover:border-[#6366F1]/50 overflow-hidden transition-colors"
              >
                <div className="aspect-video bg-slate-900 relative flex items-center justify-center">
                  {clip.thumbnail_url ? (
                    <img src={apiUrl(clip.thumbnail_url)} alt={clip.title} className="w-full h-full object-cover" />
                  ) : (
                    <Film className="w-6 h-6 text-slate-600" />
                  )}
                  <span className="absolute top-2 left-2 px-2 py-0.5 rounded-md bg-black/75 text-[11px] font-semibold text-white">
                    Part {String(clip.part_number).padStart(2, "0")}
                  </span>
                  <span className="absolute bottom-2 right-2 px-2 py-0.5 rounded-md bg-black/75 text-[11px] text-slate-200">
                    {formatDuration(clip.start_seconds)} – {formatDuration(clip.end_seconds)}
                  </span>
                </div>
                <div className="p-3 space-y-1">
                  <div className="text-xs font-semibold text-[#F8FAFC] truncate">{clip.title}</div>
                  <div className="flex items-center justify-between text-[11px] text-[#94A3B8]">
                    <span>{clip.aspect_ratio} · {formatBytes(clip.file_size_bytes)}</span>
                    <span className="text-[#22C55E] flex items-center gap-1">
                      <CheckCircle2 className="w-3 h-3" />
                      {clip.publishing_status}
                    </span>
                  </div>
                </div>
              </Link>
            ))}
          </div>
        )}
      </div>
    </AppShell>
  );
}
