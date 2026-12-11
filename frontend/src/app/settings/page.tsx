"use client";

import React, { useCallback, useEffect, useState } from "react";
import {
  CheckCircle2,
  Database,
  HardDrive,
  KeyRound,
  RefreshCw,
  Server,
  ShieldCheck,
  Sliders,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { apiFetch, ApiError, formatBytes, formatDateTime } from "@/lib/api";

interface SettingsPayload {
  account: { id: number; username: string; email: string; role: string };
  defaults: {
    video_defaults: {
      clip_duration_seconds?: number;
      aspect_ratio?: string;
      resolution?: string;
      quality?: string;
    };
    processing_settings: {
      max_concurrent_jobs?: number;
      preserve_original_source?: boolean;
    };
  };
  integrations: {
    youtube_api_configured: boolean;
    meta_configured: boolean;
    storage_backend: string;
    s3_bucket?: string | null;
    local_storage_dir?: string | null;
    backup_dir: string;
    storage_usage_bytes: number;
    queue_mode: string;
    database_engine: string;
    ffmpeg_available: boolean;
    ffprobe_available: boolean;
  };
  app_info: {
    name: string;
    version: string;
    environment: string;
    permanent_library_policy: string;
  };
}

interface BackupLog {
  id: number;
  backup_type: string;
  status: string;
  target_path?: string | null;
  records_count: number;
  files_count: number;
  size_bytes: number;
  checksum?: string | null;
  error_message?: string | null;
  created_at: string;
}

export default function SettingsPage() {
  const [data, setData] = useState<SettingsPayload | null>(null);
  const [backups, setBackups] = useState<BackupLog[]>([]);
  const [defaultDuration, setDefaultDuration] = useState(30);
  const [defaultRatio, setDefaultRatio] = useState("9:16");
  const [defaultResolution, setDefaultResolution] = useState("1080p");
  const [defaultQuality, setDefaultQuality] = useState("high");

  // Password Change
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");

  const [busyBackup, setBusyBackup] = useState(false);
  const [busyVerify, setBusyVerify] = useState(false);
  const [verifyResult, setVerifyResult] = useState<{
    total_records: number;
    verified: number;
    issues_count: number;
  } | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    try {
      const [sRes, bRes] = await Promise.all([
        apiFetch<SettingsPayload>("/api/settings"),
        apiFetch<{ backups: BackupLog[] }>("/api/settings/backups"),
      ]);
      setData(sRes);
      setBackups(bRes.backups);
      const vd = sRes.defaults.video_defaults || {};
      if (vd.clip_duration_seconds) setDefaultDuration(vd.clip_duration_seconds);
      if (vd.aspect_ratio) setDefaultRatio(vd.aspect_ratio);
      if (vd.resolution) setDefaultResolution(vd.resolution);
      if (vd.quality) setDefaultQuality(vd.quality);
    } catch (e) {
      setErr(e instanceof ApiError ? e.detail : "Failed to load settings.");
    }
  }, []);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const handleSaveDefaults = async (e: React.FormEvent) => {
    e.preventDefault();
    setMsg(null);
    setErr(null);
    try {
      await apiFetch("/api/settings", {
        method: "PATCH",
        body: JSON.stringify({
          video_defaults: {
            clip_duration_seconds: defaultDuration,
            aspect_ratio: defaultRatio,
            resolution: defaultResolution,
            quality: defaultQuality,
          },
        }),
      });
      setMsg("Video quality and clip defaults updated.");
    } catch (e2) {
      setErr(e2 instanceof ApiError ? e2.detail : "Failed to update defaults.");
    }
  };

  const handleChangePassword = async (e: React.FormEvent) => {
    e.preventDefault();
    setMsg(null);
    setErr(null);
    try {
      const res = await apiFetch<{ message: string }>("/api/auth/change-password", {
        method: "POST",
        body: JSON.stringify({
          current_password: currentPassword,
          new_password: newPassword,
        }),
      });
      setCurrentPassword("");
      setNewPassword("");
      setMsg(res.message);
    } catch (e2) {
      setErr(e2 instanceof ApiError ? e2.detail : "Password update failed.");
    }
  };

  const handleRunBackup = async () => {
    setBusyBackup(true);
    setMsg(null);
    setErr(null);
    try {
      await apiFetch("/api/settings/backups/run", { method: "POST" });
      setMsg("Database & permanent media backup snapshot completed.");
      loadAll();
    } catch (e) {
      setErr(e instanceof ApiError ? e.detail : "Backup failed.");
    } finally {
      setBusyBackup(false);
    }
  };

  const handleVerifyIntegrity = async () => {
    setBusyVerify(true);
    setMsg(null);
    setErr(null);
    try {
      const res = await apiFetch<{ total_records: number; verified: number; issues_count: number }>(
        "/api/settings/storage/verify",
        { method: "POST" }
      );
      setVerifyResult(res);
      setMsg(`Integrity check complete: ${res.verified} / ${res.total_records} objects verified.`);
      loadAll();
    } catch (e) {
      setErr(e instanceof ApiError ? e.detail : "Integrity verification failed.");
    } finally {
      setBusyVerify(false);
    }
  };

  return (
    <AppShell
      title="Settings, Backups & System Health"
      subtitle="Manage administrator security, video defaults, storage integrity checks, and backups"
    >
      {msg && (
        <div className="mb-4 p-3.5 rounded-xl bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-200 flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 text-[#22C55E]" />
          {msg}
        </div>
      )}
      {err && (
        <div className="mb-4 p-3.5 rounded-xl bg-rose-500/10 border border-rose-500/30 text-xs text-rose-200">
          {err}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* Account & Password */}
        <form onSubmit={handleChangePassword} className="card-surface p-5 space-y-4">
          <h2 className="text-sm font-bold text-[#F8FAFC] flex items-center gap-2">
            <KeyRound className="w-4 h-4 text-[#6366F1]" />
            Administrator Account & Password
          </h2>
          {data && (
            <div className="p-3 rounded-xl bg-[#0B1020] border border-slate-800 text-xs text-[#94A3B8] space-y-1">
              <div>Username: <strong className="text-[#F8FAFC]">{data.account.username}</strong></div>
              <div>Email: <strong className="text-[#F8FAFC]">{data.account.email}</strong></div>
              <div>Role: <strong className="text-[#22C55E] uppercase">{data.account.role}</strong></div>
            </div>
          )}
          <div>
            <label className="block text-xs text-[#94A3B8] mb-1">Current Password</label>
            <input
              type="password"
              required
              value={currentPassword}
              onChange={(e) => setCurrentPassword(e.target.value)}
              className="input-dark w-full px-3 py-2 text-xs"
            />
          </div>
          <div>
            <label className="block text-xs text-[#94A3B8] mb-1">New Password (min 8 chars)</label>
            <input
              type="password"
              required
              minLength={8}
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              className="input-dark w-full px-3 py-2 text-xs"
            />
          </div>
          <button type="submit" className="btn-primary px-4 py-2 text-xs cursor-pointer">
            Update Password
          </button>
        </form>

        {/* Video Quality & Clip Defaults */}
        <form onSubmit={handleSaveDefaults} className="card-surface p-5 space-y-4">
          <h2 className="text-sm font-bold text-[#F8FAFC] flex items-center gap-2">
            <Sliders className="w-4 h-4 text-[#6366F1]" />
            Default Clip & Video Format Settings
          </h2>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs text-[#94A3B8] mb-1">Default Clip Duration (s)</label>
              <input
                type="number"
                min={2}
                max={600}
                value={defaultDuration}
                onChange={(e) => setDefaultDuration(Number(e.target.value))}
                className="input-dark w-full px-3 py-2 text-xs"
              />
            </div>
            <div>
              <label className="block text-xs text-[#94A3B8] mb-1">Default Format</label>
              <select
                value={defaultRatio}
                onChange={(e) => setDefaultRatio(e.target.value)}
                className="input-dark w-full px-3 py-2 text-xs"
              >
                <option value="9:16">9:16 Vertical</option>
                <option value="1:1">1:1 Square</option>
                <option value="16:9">16:9 Landscape</option>
              </select>
            </div>
            <div>
              <label className="block text-xs text-[#94A3B8] mb-1">Default Resolution</label>
              <select
                value={defaultResolution}
                onChange={(e) => setDefaultResolution(e.target.value)}
                className="input-dark w-full px-3 py-2 text-xs"
              >
                <option value="1080p">1080p</option>
                <option value="720p">720p</option>
                <option value="original">Original</option>
              </select>
            </div>
            <div>
              <label className="block text-xs text-[#94A3B8] mb-1">Default Quality</label>
              <select
                value={defaultQuality}
                onChange={(e) => setDefaultQuality(e.target.value)}
                className="input-dark w-full px-3 py-2 text-xs"
              >
                <option value="high">High (CRF 18)</option>
                <option value="balanced">Balanced (CRF 22)</option>
                <option value="compact">Compact (CRF 26)</option>
              </select>
            </div>
          </div>
          <button type="submit" className="btn-primary px-4 py-2 text-xs cursor-pointer">
            Save Defaults
          </button>
        </form>

        {/* Server Integration & Storage Configuration Status */}
        <div className="card-surface p-5 space-y-3">
          <h2 className="text-sm font-bold text-[#F8FAFC] flex items-center gap-2">
            <Server className="w-4 h-4 text-[#6366F1]" />
            Server Integrations & Environment Status
          </h2>
          {data && (
            <div className="space-y-2 text-xs">
              <div className="flex justify-between p-2.5 rounded-lg bg-[#0B1020] border border-slate-800">
                <span className="text-[#94A3B8]">YouTube Data API v3 Key (server env)</span>
                <span className={data.integrations.youtube_api_configured ? "text-[#22C55E]" : "text-amber-300"}>
                  {data.integrations.youtube_api_configured ? "Configured" : "Not set (oEmbed fallback active)"}
                </span>
              </div>
              <div className="flex justify-between p-2.5 rounded-lg bg-[#0B1020] border border-slate-800">
                <span className="text-[#94A3B8]">Official Meta Graph API</span>
                <span className={data.integrations.meta_configured ? "text-[#22C55E]" : "text-[#94A3B8]"}>
                  {data.integrations.meta_configured ? "Configured" : "Not connected (Manual workflow active)"}
                </span>
              </div>
              <div className="flex justify-between p-2.5 rounded-lg bg-[#0B1020] border border-slate-800">
                <span className="text-[#94A3B8]">Database & Queue</span>
                <span className="text-[#F8FAFC]">
                  {data.integrations.database_engine} · {data.integrations.queue_mode}
                </span>
              </div>
              <div className="flex justify-between p-2.5 rounded-lg bg-[#0B1020] border border-slate-800">
                <span className="text-[#94A3B8]">FFmpeg / FFprobe</span>
                <span className="text-[#22C55E]">
                  FFmpeg {data.integrations.ffmpeg_available ? "Ready" : "Missing"} · FFprobe{" "}
                  {data.integrations.ffprobe_available ? "Ready" : "FFmpeg-probe fallback"}
                </span>
              </div>
              <div className="flex justify-between p-2.5 rounded-lg bg-[#0B1020] border border-slate-800">
                <span className="text-[#94A3B8]">Permanent Storage ({data.integrations.storage_backend})</span>
                <span className="text-[#F8FAFC]">{formatBytes(data.integrations.storage_usage_bytes)}</span>
              </div>
              <p className="text-[11px] text-[#22C55E] pt-1">{data.app_info.permanent_library_policy}</p>
            </div>
          )}
        </div>

        {/* Backups & Integrity Checks */}
        <div className="card-surface p-5 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-sm font-bold text-[#F8FAFC] flex items-center gap-2">
              <Database className="w-4 h-4 text-[#22C55E]" />
              Database Backups & File Integrity
            </h2>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={handleVerifyIntegrity}
                disabled={busyVerify}
                className="px-3 py-1.5 rounded-lg bg-[#0B1020] border border-slate-700 text-xs text-[#F8FAFC] hover:border-[#22C55E] flex items-center gap-1 cursor-pointer"
              >
                <ShieldCheck className="w-3.5 h-3.5 text-[#22C55E]" />
                {busyVerify ? "Verifying..." : "Verify All Files"}
              </button>
              <button
                type="button"
                onClick={handleRunBackup}
                disabled={busyBackup}
                className="btn-primary px-3 py-1.5 text-xs flex items-center gap-1 cursor-pointer"
              >
                <RefreshCw className={`w-3.5 h-3.5 ${busyBackup ? "animate-spin" : ""}`} />
                {busyBackup ? "Backing up..." : "Run Backup Now"}
              </button>
            </div>
          </div>

          {verifyResult && (
            <div className="p-3 rounded-xl bg-[#0B1020] border border-slate-800 text-xs flex items-center justify-between">
              <span>Verified {verifyResult.verified} / {verifyResult.total_records} objects</span>
              <span className={verifyResult.issues_count === 0 ? "text-[#22C55E]" : "text-rose-400"}>
                {verifyResult.issues_count} issues
              </span>
            </div>
          )}

          <div className="max-h-56 overflow-y-auto space-y-2">
            {!backups.length ? (
              <div className="py-6 text-center text-xs text-[#94A3B8]">
                <HardDrive className="w-6 h-6 text-slate-600 mx-auto mb-1" />
                No backups executed yet. Click &ldquo;Run Backup Now&rdquo; to create a verified snapshot.
              </div>
            ) : (
              backups.map((b) => (
                <div
                  key={b.id}
                  className="p-3 rounded-xl bg-[#0B1020] border border-slate-800 text-xs flex items-center justify-between gap-3"
                >
                  <div className="min-w-0">
                    <div className="font-semibold text-[#F8FAFC] capitalize">
                      {b.backup_type.replace("_", " ")} ·{" "}
                      <span className={b.status === "completed" ? "text-[#22C55E]" : "text-rose-400"}>
                        {b.status}
                      </span>
                    </div>
                    <div className="text-[11px] text-[#94A3B8]">
                      Records: {b.records_count} · Files: {b.files_count} · Size: {formatBytes(b.size_bytes)}
                    </div>
                  </div>
                  <div className="text-[11px] text-slate-500 shrink-0">{formatDateTime(b.created_at)}</div>
                </div>
              ))
            )}
          </div>
        </div>
      </div>
    </AppShell>
  );
}
