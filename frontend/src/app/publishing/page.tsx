"use client";

import React, { useCallback, useEffect, useState } from "react";
import { CheckCircle2, ExternalLink, Plus, Send } from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { apiFetch, ApiError, formatDateTime } from "@/lib/api";

interface HistoryEntry {
  id: number;
  clip_id: number;
  project_id: number;
  project_title: string;
  part_number: number;
  clip_title: string;
  platform: string;
  status: string;
  post_url?: string | null;
  notes?: string | null;
  recorded_by: string;
  created_at: string;
}

interface ClipOption {
  id: number;
  title: string;
  part_number: number;
  project_title: string;
  publishing_status: string;
}

const STATUSES = ["Saved", "Pending", "Downloaded", "Shared", "Published", "Failed"];

export default function PublishingTrackerPage() {
  const [history, setHistory] = useState<HistoryEntry[]>([]);
  const [clips, setClips] = useState<ClipOption[]>([]);
  const [statusFilter, setStatusFilter] = useState("");
  const [platformFilter, setPlatformFilter] = useState("");

  // New log form
  const [clipId, setClipId] = useState<string>("");
  const [platform, setPlatform] = useState("Instagram Reels");
  const [status, setStatus] = useState("Published");
  const [postUrl, setPostUrl] = useState("");
  const [notes, setNotes] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const loadData = useCallback(async () => {
    try {
      const qs = new URLSearchParams();
      if (statusFilter) qs.set("status_filter", statusFilter);
      if (platformFilter.trim()) qs.set("platform", platformFilter.trim());
      const [hRes, cRes] = await Promise.all([
        apiFetch<{ history: HistoryEntry[] }>(`/api/publishing/history?${qs.toString()}`),
        apiFetch<{ clips: ClipOption[] }>("/api/clips"),
      ]);
      setHistory(hRes.history);
      setClips(cRes.clips);
      if (!clipId && cRes.clips.length > 0) {
        setClipId(String(cRes.clips[0].id));
      }
    } catch (e) {
      setErr(e instanceof ApiError ? e.detail : "Failed to load publishing history.");
    }
  }, [statusFilter, platformFilter, clipId]);

  useEffect(() => {
    loadData();
  }, [loadData]);

  const handleRecord = async (e: React.FormEvent) => {
    e.preventDefault();
    setMsg(null);
    setErr(null);
    if (!clipId) {
      setErr("Select a generated clip first.");
      return;
    }
    try {
      await apiFetch("/api/publishing/record", {
        method: "POST",
        body: JSON.stringify({
          clip_id: Number(clipId),
          platform,
          status,
          post_url: postUrl.trim() || null,
          notes: notes.trim() || null,
        }),
      });
      setPostUrl("");
      setNotes("");
      setMsg("Publishing status logged successfully.");
      loadData();
    } catch (e2) {
      setErr(e2 instanceof ApiError ? e2.detail : "Failed to log publishing update.");
    }
  };

  return (
    <AppShell
      title="Publishing & Sharing Tracker"
      subtitle="Verified status audit log across Instagram Reels, Facebook, YouTube Shorts, and manual downloads"
    >
      {msg && (
        <div className="mb-4 p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-200 flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 text-[#22C55E]" />
          {msg}
        </div>
      )}
      {err && (
        <div className="mb-4 p-3 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-200">
          {err}
        </div>
      )}

      <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">
        {/* Record Manual Update Form */}
        <form onSubmit={handleRecord} className="card-surface p-5 space-y-4 xl:col-span-1 h-fit">
          <h2 className="text-sm font-bold text-[#F8FAFC] flex items-center gap-2">
            <Plus className="w-4 h-4 text-[#6366F1]" />
            Update Clip Publishing Status
          </h2>
          <p className="text-xs text-[#94A3B8]">
            Clips are never marked Published automatically from Share clicks. Confirm your post URL or status here.
          </p>

          <div>
            <label className="block text-xs text-[#94A3B8] mb-1">Select Clip</label>
            <select
              value={clipId}
              onChange={(e) => setClipId(e.target.value)}
              className="input-dark w-full px-3 py-2 text-xs"
            >
              {!clips.length && <option value="">No generated clips available</option>}
              {clips.map((c) => (
                <option key={c.id} value={String(c.id)}>
                  Part {String(c.part_number).padStart(2, "0")} — {c.title} ({c.publishing_status})
                </option>
              ))}
            </select>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs text-[#94A3B8] mb-1">Platform</label>
              <select
                value={platform}
                onChange={(e) => setPlatform(e.target.value)}
                className="input-dark w-full px-3 py-2 text-xs"
              >
                <option value="Instagram Reels">Instagram Reels</option>
                <option value="Facebook Reels">Facebook Reels</option>
                <option value="YouTube Shorts">YouTube Shorts</option>
                <option value="TikTok">TikTok</option>
                <option value="Manual">Manual / Other</option>
              </select>
            </div>
            <div>
              <label className="block text-xs text-[#94A3B8] mb-1">Status</label>
              <select
                value={status}
                onChange={(e) => setStatus(e.target.value)}
                className="input-dark w-full px-3 py-2 text-xs"
              >
                {STATUSES.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div>
            <label className="block text-xs text-[#94A3B8] mb-1">Post URL (optional)</label>
            <input
              type="url"
              value={postUrl}
              onChange={(e) => setPostUrl(e.target.value)}
              placeholder="https://www.instagram.com/reel/..."
              className="input-dark w-full px-3 py-2 text-xs"
            />
          </div>

          <div>
            <label className="block text-xs text-[#94A3B8] mb-1">Notes (optional)</label>
            <textarea
              rows={3}
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder="Caption, campaign, or verification notes..."
              className="input-dark w-full px-3 py-2 text-xs"
            />
          </div>

          <button type="submit" disabled={!clips.length} className="btn-primary w-full py-2.5 text-xs cursor-pointer">
            Record Publishing Entry
          </button>
        </form>

        {/* History Table */}
        <div className="card-surface p-5 xl:col-span-2 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="text-sm font-bold text-[#F8FAFC] flex items-center gap-2">
              <Send className="w-4 h-4 text-[#22C55E]" />
              Sharing & Publishing History ({history.length})
            </h2>
            <div className="flex gap-2">
              <input
                type="text"
                value={platformFilter}
                onChange={(e) => setPlatformFilter(e.target.value)}
                placeholder="Filter platform..."
                className="input-dark px-3 py-1.5 text-xs w-36"
              />
              <select
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                className="input-dark px-3 py-1.5 text-xs"
              >
                <option value="">All Statuses</option>
                {STATUSES.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {!history.length ? (
            <div className="py-12 text-center text-xs text-[#94A3B8]">
              No sharing or publishing records yet. Download, share, or update a clip status to track it here.
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-800 text-[#94A3B8]">
                  <tr>
                    <th className="py-2.5 pr-3">Clip</th>
                    <th className="py-2.5 pr-3">Platform</th>
                    <th className="py-2.5 pr-3">Status</th>
                    <th className="py-2.5 pr-3">Link / Notes</th>
                    <th className="py-2.5">Date & Time</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {history.map((item) => (
                    <tr key={item.id}>
                      <td className="py-3 pr-3">
                        <div className="font-semibold text-[#F8FAFC]">
                          Part {String(item.part_number).padStart(2, "0")}
                        </div>
                        <div className="text-[11px] text-[#94A3B8] truncate max-w-[180px]">
                          {item.project_title}
                        </div>
                      </td>
                      <td className="py-3 pr-3 text-[#F8FAFC]">{item.platform}</td>
                      <td className="py-3 pr-3">
                        <span
                          className={`px-2 py-0.5 rounded-full text-[11px] font-medium ${
                            item.status === "Published"
                              ? "bg-emerald-500/15 text-[#22C55E]"
                              : item.status === "Failed"
                              ? "bg-rose-500/15 text-rose-300"
                              : "bg-indigo-500/15 text-indigo-300"
                          }`}
                        >
                          {item.status}
                        </span>
                      </td>
                      <td className="py-3 pr-3 max-w-[220px]">
                        {item.post_url && (
                          <a
                            href={item.post_url}
                            target="_blank"
                            rel="noreferrer"
                            className="text-[#6366F1] hover:underline flex items-center gap-1 truncate"
                          >
                            <ExternalLink className="w-3 h-3 shrink-0" />
                            View Post
                          </a>
                        )}
                        {item.notes && <div className="text-[11px] text-[#94A3B8] truncate">{item.notes}</div>}
                      </td>
                      <td className="py-3 text-[11px] text-[#94A3B8] whitespace-nowrap">
                        {formatDateTime(item.created_at)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </AppShell>
  );
}
