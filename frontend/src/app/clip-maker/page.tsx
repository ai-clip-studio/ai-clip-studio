"use client";

import React, { Suspense, useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import {
  AlertTriangle,
  CheckCircle2,
  Clapperboard,
  Download,
  Film,
  Image as ImageIcon,
  Layers,
  Loader2,
  Play,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Square,
  Type,
  Upload,
  X,
  Youtube,
} from "lucide-react";
import { AppShell } from "@/components/AppShell";
import { apiFetch, ApiError, apiUrl, formatBytes, formatDuration, uploadWithProgress } from "@/lib/api";

interface YouTubeFetchResponse {
  valid: boolean;
  video_id?: string | null;
  canonical_url?: string | null;
  embed_url?: string | null;
  title?: string | null;
  channel_name?: string | null;
  thumbnail_url?: string | null;
  duration_seconds?: number | null;
  metadata_source: string;
  metadata_status: string;
  error_code?: string | null;
  error_message?: string | null;
  authorization_status: string;
  authorization_message: string;
}

interface LogoAsset {
  id: number;
  original_filename: string;
  url: string;
  width?: number | null;
  height?: number | null;
}

interface SegmentPreview {
  part_number: number;
  start_seconds: number;
  end_seconds: number;
  duration_seconds: number;
}

interface ProjectDetail {
  id: number;
  title: string;
  youtube_url?: string | null;
  clip_duration_seconds: number;
  expected_clip_count: number;
  clips_count: number;
  signed_zip_url?: string | null;
  aspect_ratio: string;
  resolution: string;
  quality: string;
  crop_position: string;
  crop_offset_percent: number;
  status: string;
  progress_percent: number;
  video_source?: {
    youtube_url?: string | null;
    youtube_video_id?: string | null;
    video_title?: string | null;
    channel_name?: string | null;
    thumbnail_url?: string | null;
    metadata_duration_seconds?: number | null;
    metadata_source: string;
    metadata_status: string;
    metadata_error?: string | null;
    authorization_status: string;
    authorization_notes?: string | null;
    source_original_filename?: string | null;
    source_file_size_bytes?: number | null;
    actual_duration_seconds?: number | null;
    source_width?: number | null;
    source_height?: number | null;
    has_audio: boolean;
  } | null;
  overlay?: {
    logo_enabled: boolean;
    logo_asset_id?: number | null;
    logo_position: string;
    logo_size_percent: number;
    logo_opacity: number;
    logo_custom_x_percent: number;
    logo_custom_y_percent: number;
    text_enabled: boolean;
    text_content: string;
    font_family: string;
    font_size: number;
    font_color: string;
    background_color: string;
    background_opacity: number;
    text_align: string;
    text_position: string;
    text_custom_x_percent: number;
    text_custom_y_percent: number;
    text_outline: boolean;
    text_shadow: boolean;
    text_start_seconds?: number | null;
    text_end_seconds?: number | null;
    top_text_enabled?: boolean;
    top_text_content?: string;
    bottom_text_enabled?: boolean;
    bottom_text_content?: string;
  } | null;
  latest_job?: {
    id: number;
    status: string;
    progress_percent: number;
    total_clips: number;
    completed_clips: number;
    current_part: number;
    last_completed_part: number;
    error_message?: string | null;
  } | null;
  segments_preview: SegmentPreview[];
}

const PRESET_DURATIONS = [10, 15, 20, 30, 45, 60];

function ClipMakerContent() {
  const searchParams = useSearchParams();
  const initialProjectId = searchParams.get("projectId");

  const [projectId, setProjectId] = useState<number | null>(
    initialProjectId ? Number(initialProjectId) : null
  );
  const [projectTitle, setProjectTitle] = useState("Untitled Clip Project");
  const [youtubeUrl, setYoutubeUrl] = useState("");
  const [ytData, setYtData] = useState<YouTubeFetchResponse | null>(null);
  const [fetchingYt, setFetchingYt] = useState(false);

  // Split & Output Settings
  const [clipDuration, setClipDuration] = useState<number>(30);
  const [customDuration, setCustomDuration] = useState<string>("30");
  const [aspectRatio, setAspectRatio] = useState<"9:16" | "1:1" | "16:9">("9:16");
  const [resolution, setResolution] = useState<"720p" | "1080p" | "original">("1080p");
  const [quality, setQuality] = useState<"high" | "balanced" | "compact">("high");
  const [cropPosition, setCropPosition] = useState<"top" | "center" | "bottom" | "left" | "right" | "custom">("center");
  const [cropOffset, setCropOffset] = useState<number>(50);

  // Logo Overlay
  const [logos, setLogos] = useState<LogoAsset[]>([]);
  const [logoEnabled, setLogoEnabled] = useState(false);
  const [logoAssetId, setLogoAssetId] = useState<number | null>(null);
  const [logoPosition, setLogoPosition] = useState("top-right");
  const [logoSizePercent, setLogoSizePercent] = useState(14);
  const [logoOpacity, setLogoOpacity] = useState(0.9);
  const [logoCustomX, setLogoCustomX] = useState(85);
  const [logoCustomY, setLogoCustomY] = useState(5);
  const [uploadingLogo, setUploadingLogo] = useState(false);

  // Text Overlay
  const [textEnabled, setTextEnabled] = useState(false);
  const [textContent, setTextContent] = useState("");
  const [fontFamily, setFontFamily] = useState("DejaVu Sans");
  const [fontSize, setFontSize] = useState(42);
  const [fontColor, setFontColor] = useState("#FFFFFF");
  const [bgColor, setBgColor] = useState("#000000");
  const [bgOpacity, setBgOpacity] = useState(0.55);
  const [textAlign, setTextAlign] = useState("center");
  const [textPosition, setTextPosition] = useState("bottom");
  const [textCustomX, setTextCustomX] = useState(50);
  const [textCustomY, setTextCustomY] = useState(84);
  const [textOutline, setTextOutline] = useState(true);
  const [textShadow, setTextShadow] = useState(true);
  const [textStartSec, setTextStartSec] = useState("");
  const [textEndSec, setTextEndSec] = useState("");
  const [topTextEnabled, setTopTextEnabled] = useState(false);
  const [topTextContent, setTopTextContent] = useState("");
  const [bottomTextEnabled, setBottomTextEnabled] = useState(false);
  const [bottomTextContent, setBottomTextContent] = useState("");

  // Authorized Media Upload & Server Library
  const [projectState, setProjectState] = useState<ProjectDetail | null>(null);
  const [rightsAttested, setRightsAttested] = useState(true);
  const [uploadProgress, setUploadProgress] = useState<number | null>(null);
  const [authorizedServerFiles, setAuthorizedServerFiles] = useState<Array<{ filename: string; size_bytes: number }>>([]);
  const [selectedServerFile, setSelectedServerFile] = useState("");

  // Processing & Feedback
  const [starting, setStarting] = useState(false);
  const [saving, setSaving] = useState(false);
  const [bannerError, setBannerError] = useState<string | null>(null);
  const [bannerSuccess, setBannerSuccess] = useState<string | null>(null);

  const loadLogosAndLibrary = useCallback(async () => {
    try {
      const [logosRes, authRes] = await Promise.all([
        apiFetch<{ logos: LogoAsset[] }>("/api/logos"),
        apiFetch<{ files: Array<{ filename: string; size_bytes: number }> }>("/api/sources/authorized-media"),
      ]);
      setLogos(logosRes.logos);
      setAuthorizedServerFiles(authRes.files);
    } catch {
      // handled gracefully
    }
  }, []);

  const hydrateFromProject = useCallback((p: ProjectDetail) => {
    setProjectId(p.id);
    setProjectState(p);
    setProjectTitle(p.title);
    setYoutubeUrl(p.youtube_url || "");
    setClipDuration(p.clip_duration_seconds);
    setCustomDuration(String(p.clip_duration_seconds));
    setAspectRatio((p.aspect_ratio as "9:16" | "1:1" | "16:9") || "9:16");
    setResolution((p.resolution as "720p" | "1080p" | "original") || "1080p");
    setQuality((p.quality as "high" | "balanced" | "compact") || "high");
    setCropPosition((p.crop_position as "center") || "center");
    setCropOffset(p.crop_offset_percent);

    if (p.video_source?.youtube_video_id) {
      setYtData({
        valid: true,
        video_id: p.video_source.youtube_video_id,
        canonical_url: p.video_source.youtube_url,
        embed_url: `https://www.youtube-nocookie.com/embed/${p.video_source.youtube_video_id}`,
        title: p.video_source.video_title,
        channel_name: p.video_source.channel_name,
        thumbnail_url: p.video_source.thumbnail_url,
        duration_seconds: p.video_source.metadata_duration_seconds,
        metadata_source: p.video_source.metadata_source,
        metadata_status: p.video_source.metadata_status,
        error_message: p.video_source.metadata_error,
        authorization_status: p.video_source.authorization_status,
        authorization_message: p.video_source.authorization_notes || "",
      });
    }

    if (p.overlay) {
      setLogoEnabled(p.overlay.logo_enabled);
      setLogoAssetId(p.overlay.logo_asset_id ?? null);
      setLogoPosition(p.overlay.logo_position);
      setLogoSizePercent(p.overlay.logo_size_percent);
      setLogoOpacity(p.overlay.logo_opacity);
      setLogoCustomX(p.overlay.logo_custom_x_percent);
      setLogoCustomY(p.overlay.logo_custom_y_percent);
      setTextEnabled(p.overlay.text_enabled);
      setTextContent(p.overlay.text_content || "");
      setFontFamily(p.overlay.font_family);
      setFontSize(p.overlay.font_size);
      setFontColor(p.overlay.font_color);
      setBgColor(p.overlay.background_color);
      setBgOpacity(p.overlay.background_opacity);
      setTextAlign(p.overlay.text_align);
      setTextPosition(p.overlay.text_position);
      setTextCustomX(p.overlay.text_custom_x_percent);
      setTextCustomY(p.overlay.text_custom_y_percent);
      setTextOutline(p.overlay.text_outline);
      setTextShadow(p.overlay.text_shadow);
      setTextStartSec(p.overlay.text_start_seconds !== null && p.overlay.text_start_seconds !== undefined ? String(p.overlay.text_start_seconds) : "");
      setTextEndSec(p.overlay.text_end_seconds !== null && p.overlay.text_end_seconds !== undefined ? String(p.overlay.text_end_seconds) : "");
      setTopTextEnabled(Boolean(p.overlay.top_text_enabled));
      setTopTextContent(p.overlay.top_text_content || "");
      setBottomTextEnabled(Boolean(p.overlay.bottom_text_enabled));
      setBottomTextContent(p.overlay.bottom_text_content || "");
    }
  }, []);

  useEffect(() => {
    loadLogosAndLibrary();
  }, [loadLogosAndLibrary]);

  useEffect(() => {
    if (initialProjectId) {
      apiFetch<ProjectDetail>(`/api/projects/${initialProjectId}`)
        .then(hydrateFromProject)
        .catch((err) => setBannerError(err instanceof ApiError ? err.detail : "Could not load project."));
    }
  }, [initialProjectId, hydrateFromProject]);

  // Poll active processing job
  const activeJob = projectState?.latest_job;
  useEffect(() => {
    if (!projectId) return;
    if (!activeJob || !["queued", "processing"].includes(activeJob.status)) return;

    const timer = setInterval(async () => {
      try {
        const updated = await apiFetch<ProjectDetail>(`/api/projects/${projectId}`);
        setProjectState(updated);
      } catch {
        // ignore transient poll error
      }
    }, 1500);
    return () => clearInterval(timer);
  }, [projectId, activeJob]);

  const buildOverlayPayload = () => ({
    logo_enabled: logoEnabled,
    logo_asset_id: logoAssetId,
    logo_position: logoPosition,
    logo_size_percent: logoSizePercent,
    logo_opacity: logoOpacity,
    logo_custom_x_percent: logoCustomX,
    logo_custom_y_percent: logoCustomY,
    text_enabled: textEnabled,
    text_content: textContent,
    font_family: fontFamily,
    font_size: fontSize,
    font_color: fontColor,
    background_color: bgColor,
    background_opacity: bgOpacity,
    text_align: textAlign,
    text_position: textPosition,
    text_custom_x_percent: textCustomX,
    text_custom_y_percent: textCustomY,
    text_outline: textOutline,
    text_shadow: textShadow,
    text_start_seconds: textStartSec.trim() !== "" ? Number(textStartSec) : null,
    text_end_seconds: textEndSec.trim() !== "" ? Number(textEndSec) : null,
    top_text_enabled: topTextEnabled && topTextContent.trim().length > 0,
    top_text_content: topTextContent,
    bottom_text_enabled: bottomTextEnabled && bottomTextContent.trim().length > 0,
    bottom_text_content: bottomTextContent,
  });

  const ensureProjectSaved = async (overrideTitle?: string): Promise<number> => {
    setSaving(true);
    try {
      const payload = {
        title: (overrideTitle || projectTitle).trim() || "Untitled Clip Project",
        youtube_url: youtubeUrl.trim() || null,
        clip_duration_seconds: Math.max(2, Number(clipDuration) || 30),
        aspect_ratio: aspectRatio,
        resolution,
        quality,
        crop_position: cropPosition,
        crop_offset_percent: cropOffset,
        overlay: buildOverlayPayload(),
      };

      if (!projectId) {
        const created = await apiFetch<ProjectDetail>("/api/projects", {
          method: "POST",
          body: JSON.stringify(payload),
        });
        setProjectId(created.id);
        setProjectState(created);
        return created.id;
      } else {
        const updated = await apiFetch<ProjectDetail>(`/api/projects/${projectId}`, {
          method: "PATCH",
          body: JSON.stringify(payload),
        });
        setProjectState(updated);
        return updated.id;
      }
    } finally {
      setSaving(false);
    }
  };

  const handleFetchYoutube = async () => {
    setBannerError(null);
    setBannerSuccess(null);
    if (!youtubeUrl.trim()) {
      setBannerError("Please enter a YouTube video URL.");
      return;
    }
    setFetchingYt(true);
    try {
      const meta = await apiFetch<YouTubeFetchResponse>("/api/youtube/fetch", {
        method: "POST",
        body: JSON.stringify({ url: youtubeUrl.trim() }),
      });
      setYtData(meta);
      if (meta.valid && meta.title) {
        setProjectTitle(meta.title);
      }
      if (!meta.valid) {
        setBannerError(meta.error_message || "Invalid YouTube URL.");
      } else {
        // Save project record immediately with fetched metadata
        const createdOrUpdated = await apiFetch<ProjectDetail>(
          projectId ? `/api/projects/${projectId}` : "/api/projects",
          {
            method: projectId ? "PATCH" : "POST",
            body: JSON.stringify({
              title: meta.title || projectTitle,
              youtube_url: meta.canonical_url || youtubeUrl.trim(),
              clip_duration_seconds: clipDuration,
              aspect_ratio: aspectRatio,
              resolution,
              quality,
              crop_position: cropPosition,
              crop_offset_percent: cropOffset,
              overlay: buildOverlayPayload(),
            }),
          }
        );
        setProjectId(createdOrUpdated.id);
        setProjectState(createdOrUpdated);
        setBannerSuccess("YouTube metadata fetched and project record saved.");
      }
    } catch (err) {
      setBannerError(err instanceof ApiError ? err.detail : "Failed to fetch YouTube metadata.");
    } finally {
      setFetchingYt(false);
    }
  };

  const handleClearUrl = () => {
    setYoutubeUrl("");
    setYtData(null);
    setBannerError(null);
    setBannerSuccess(null);
  };

  const handleUploadSourceVideo = async (file: File) => {
    setBannerError(null);
    setBannerSuccess(null);
    if (!rightsAttested) {
      setBannerError("Please confirm you own or have authorization to process this video file.");
      return;
    }
    try {
      const pid = await ensureProjectSaved(
        projectTitle === "Untitled Clip Project" ? file.name.replace(/\.[^.]+$/, "") : projectTitle
      );
      if (projectTitle === "Untitled Clip Project") {
        setProjectTitle(file.name.replace(/\.[^.]+$/, ""));
      }
      const fd = new FormData();
      fd.append("file", file);
      fd.append("rights_attested", String(rightsAttested));
      setUploadProgress(0);
      const updated = await uploadWithProgress<ProjectDetail>(
        `/api/projects/${pid}/upload-source`,
        fd,
        (pct) => setUploadProgress(pct)
      );
      setProjectState(updated);
      setUploadProgress(null);
      setBannerSuccess(
        `Authorized media verified (${formatDuration(updated.video_source?.actual_duration_seconds)}). Ready to generate ${updated.expected_clip_count} sequential clips.`
      );
    } catch (err) {
      setUploadProgress(null);
      setBannerError(err instanceof ApiError ? err.detail : "Video upload failed.");
    }
  };

  const handleAttachServerMedia = async () => {
    if (!selectedServerFile) return;
    setBannerError(null);
    setBannerSuccess(null);
    try {
      const pid = await ensureProjectSaved();
      const updated = await apiFetch<ProjectDetail>(`/api/projects/${pid}/attach-authorized-media`, {
        method: "POST",
        body: JSON.stringify({ filename: selectedServerFile, rights_attested: rightsAttested }),
      });
      setProjectState(updated);
      setBannerSuccess(`Attached authorized library file '${selectedServerFile}'.`);
    } catch (err) {
      setBannerError(err instanceof ApiError ? err.detail : "Failed to attach authorized media.");
    }
  };

  const handleUploadLogo = async (file: File) => {
    setBannerError(null);
    setUploadingLogo(true);
    try {
      const fd = new FormData();
      fd.append("file", file);
      const created = await apiFetch<LogoAsset>("/api/logos", { method: "POST", body: fd });
      setLogos((prev) => [created, ...prev]);
      setLogoAssetId(created.id);
      setLogoEnabled(true);
      setBannerSuccess(`Logo '${created.original_filename}' uploaded and selected.`);
    } catch (err) {
      setBannerError(err instanceof ApiError ? err.detail : "Logo upload failed.");
    } finally {
      setUploadingLogo(false);
    }
  };

  const handleStartProcessing = async () => {
    setBannerError(null);
    setBannerSuccess(null);
    setStarting(true);
    try {
      const pid = await ensureProjectSaved();
      const res = await apiFetch<{ job_id: number; total_clips: number; message: string }>(
        `/api/projects/${pid}/start`,
        { method: "POST" }
      );
      setBannerSuccess(`Processing started (Job #${res.job_id}, ${res.total_clips} clips queued).`);
      const updated = await apiFetch<ProjectDetail>(`/api/projects/${pid}`);
      setProjectState(updated);
    } catch (err) {
      setBannerError(err instanceof ApiError ? err.detail : "Cannot start processing.");
    } finally {
      setStarting(false);
    }
  };

  const handleJobAction = async (action: "cancel" | "resume" | "retry") => {
    if (!activeJob || !projectId) return;
    setBannerError(null);
    try {
      await apiFetch(`/api/jobs/${activeJob.id}/${action}`, { method: "POST" });
      const updated = await apiFetch<ProjectDetail>(`/api/projects/${projectId}`);
      setProjectState(updated);
    } catch (err) {
      setBannerError(err instanceof ApiError ? err.detail : `Failed to ${action} job.`);
    }
  };

  // Live sequential clip calculation
  const effectiveDuration =
    projectState?.video_source?.actual_duration_seconds ??
    ytData?.duration_seconds ??
    null;

  const computedSegments = useMemo<SegmentPreview[]>(() => {
    if (!effectiveDuration || effectiveDuration <= 0 || clipDuration < 1) return [];
    const total = Math.round(effectiveDuration * 1000) / 1000;
    const step = Math.max(1, Number(clipDuration));
    const rawCount = total / step;
    const whole = Math.floor(rawCount);
    const rem = Math.round((total - whole * step) * 1000) / 1000;
    const count = rem <= 0.05 && whole >= 1 ? whole : Math.ceil(rawCount);
    const out: SegmentPreview[] = [];
    for (let i = 0; i < count; i++) {
      const start = Math.round(i * step * 1000) / 1000;
      const end = i === count - 1 ? total : Math.round(Math.min((i + 1) * step, total) * 1000) / 1000;
      out.push({
        part_number: i + 1,
        start_seconds: start,
        end_seconds: end,
        duration_seconds: Math.round((end - start) * 1000) / 1000,
      });
    }
    return out;
  }, [effectiveDuration, clipDuration]);

  const selectedLogo = logos.find((l) => l.id === logoAssetId) || null;
  const isAuthorized = projectState?.video_source?.authorization_status === "authorized";

  return (
    <AppShell
      title="YouTube Clip Maker"
      subtitle="Fetch YouTube metadata, attach authorized media, configure overlays, and split sequentially with FFmpeg"
      actions={
        <>
          <button
            onClick={() => ensureProjectSaved().then(() => setBannerSuccess("Project settings saved."))}
            disabled={saving}
            className="px-3.5 py-2 rounded-xl bg-[#172033] border border-slate-700/70 text-xs font-medium text-[#F8FAFC] hover:border-[#6366F1] cursor-pointer"
          >
            {saving ? "Saving..." : "Save Draft"}
          </button>
          <button
            onClick={handleStartProcessing}
            disabled={starting || (activeJob?.status === "processing" || activeJob?.status === "queued")}
            className="btn-primary px-5 py-2 text-xs sm:text-sm flex items-center gap-2 cursor-pointer"
          >
            {starting ? <Loader2 className="w-4 h-4 animate-spin" /> : <Play className="w-4 h-4" />}
            START PROCESSING
          </button>
        </>
      }
    >
      {bannerError && (
        <div className="mb-5 p-4 rounded-xl bg-rose-500/10 border border-rose-500/35 text-sm text-rose-200 flex items-start gap-2.5">
          <AlertTriangle className="w-5 h-5 text-rose-400 shrink-0 mt-0.5" />
          <div className="flex-1">{bannerError}</div>
          <button onClick={() => setBannerError(null)} className="text-rose-300 hover:text-white cursor-pointer">
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      {bannerSuccess && (
        <div className="mb-5 p-4 rounded-xl bg-emerald-500/10 border border-emerald-500/35 text-sm text-emerald-200 flex items-start gap-2.5">
          <CheckCircle2 className="w-5 h-5 text-[#22C55E] shrink-0 mt-0.5" />
          <div className="flex-1">{bannerSuccess}</div>
          <button onClick={() => setBannerSuccess(null)} className="text-emerald-300 hover:text-white cursor-pointer">
            <X className="w-4 h-4" />
          </button>
        </div>
      )}

      {/* Real-time Processing Progress Banner */}
      {activeJob && (
        <div className="mb-6 card-surface p-5 border-[#6366F1]/40">
          <div className="flex flex-wrap items-center justify-between gap-3 mb-3">
            <div>
              <div className="text-sm font-bold text-[#F8FAFC] flex items-center gap-2">
                {activeJob.status === "processing" && <Loader2 className="w-4 h-4 text-[#6366F1] animate-spin" />}
                Processing Video: {activeJob.progress_percent.toFixed(0)}%
                <span className="text-xs font-normal px-2 py-0.5 rounded-full bg-slate-800 text-[#94A3B8] capitalize">
                  {activeJob.status}
                </span>
              </div>
              <div className="text-xs text-[#94A3B8] mt-1">
                Generated Clips: <strong>{activeJob.completed_clips} / {activeJob.total_clips || "?"}</strong>
                {activeJob.current_part > 0 && activeJob.status === "processing" && (
                  <> · Current Part: <strong>{activeJob.current_part}</strong></>
                )}
              </div>
            </div>

            <div className="flex items-center gap-2">
              {(activeJob.status === "processing" || activeJob.status === "queued") && (
                <button
                  onClick={() => handleJobAction("cancel")}
                  className="px-3 py-1.5 rounded-lg bg-rose-500/15 border border-rose-500/30 text-xs font-medium text-rose-200 hover:bg-rose-500/25 flex items-center gap-1.5 cursor-pointer"
                >
                  <Square className="w-3.5 h-3.5" />
                  Cancel Safely
                </button>
              )}
              {(activeJob.status === "interrupted" || activeJob.status === "failed" || activeJob.status === "cancelled") && (
                <button
                  onClick={() => handleJobAction("resume")}
                  className="px-3 py-1.5 rounded-lg bg-[#6366F1] text-xs font-medium text-white flex items-center gap-1.5 cursor-pointer"
                >
                  <RotateCcw className="w-3.5 h-3.5" />
                  Resume From Part {activeJob.last_completed_part + 1}
                </button>
              )}
              {activeJob.completed_clips > 0 && projectId && (
                <>
                  <Link
                    href={`/clips?projectId=${projectId}`}
                    className="px-3 py-1.5 rounded-lg bg-[#22C55E]/15 border border-[#22C55E]/30 text-xs font-medium text-[#22C55E] hover:bg-[#22C55E]/25 flex items-center gap-1.5"
                  >
                    <Film className="w-3.5 h-3.5" />
                    Open Folder ({activeJob.completed_clips} Clips)
                  </Link>
                  <a
                    href={apiUrl(projectState?.signed_zip_url || `/api/projects/${projectId}/download-zip`)}
                    className="px-3 py-1.5 rounded-lg bg-[#6366F1]/20 border border-[#6366F1]/40 text-xs font-medium text-indigo-200 hover:bg-[#6366F1]/30 flex items-center gap-1.5"
                  >
                    <Download className="w-3.5 h-3.5" />
                    Download Folder (.ZIP)
                  </a>
                </>
              )}
            </div>
          </div>

          <div className="w-full h-3 rounded-full bg-[#0B1020] overflow-hidden border border-slate-800">
            <div
              className={`h-full transition-all duration-300 ${
                activeJob.status === "completed" ? "bg-[#22C55E]" : "bg-[#6366F1]"
              }`}
              style={{ width: `${Math.min(100, activeJob.progress_percent)}%` }}
            />
          </div>

          {activeJob.error_message && (
            <p className="mt-2.5 text-xs text-rose-300 bg-rose-500/10 p-2.5 rounded-lg border border-rose-500/20">
              {activeJob.error_message}
            </p>
          )}
        </div>
      )}

      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6">
        {/* Left & Center Column (7 cols): YouTube Link + Source Auth + Split + Logo + Text + Format */}
        <div className="xl:col-span-7 space-y-6">
          {/* 1. Project & YouTube Link System */}
          <section className="card-surface p-5 space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-bold text-[#F8FAFC] flex items-center gap-2">
                <Youtube className="w-4 h-4 text-rose-400" />
                1. YouTube Video Link & Project Details
              </h2>
              {projectId && <span className="text-xs text-[#94A3B8]">Project #{projectId}</span>}
            </div>

            <div>
              <label className="block text-xs font-medium text-[#94A3B8] mb-1.5">
                Video / Folder Name (व्हिडिओ व फोल्डरचे नाव)
              </label>
              <input
                type="text"
                value={projectTitle}
                onChange={(e) => setProjectTitle(e.target.value)}
                className="input-dark w-full px-3.5 py-2.5 text-sm"
                placeholder="Enter video / folder name"
              />
            </div>

            <div>
              <label className="block text-xs font-medium text-[#94A3B8] mb-1.5">YouTube Video URL</label>
              <div className="flex flex-col sm:flex-row gap-2">
                <input
                  type="url"
                  value={youtubeUrl}
                  onChange={(e) => setYoutubeUrl(e.target.value)}
                  placeholder="https://www.youtube.com/watch?v=..."
                  className="input-dark flex-1 px-3.5 py-2.5 text-sm"
                />
                <button
                  type="button"
                  onClick={handleFetchYoutube}
                  disabled={fetchingYt}
                  className="btn-primary px-4 py-2.5 text-xs sm:text-sm flex items-center justify-center gap-1.5 cursor-pointer shrink-0"
                >
                  {fetchingYt ? <Loader2 className="w-4 h-4 animate-spin" /> : <RefreshCw className="w-4 h-4" />}
                  Fetch Video
                </button>
                <button
                  type="button"
                  onClick={handleClearUrl}
                  className="px-3.5 py-2.5 rounded-xl bg-[#0B1020] border border-slate-700/70 text-xs text-[#94A3B8] hover:text-white cursor-pointer shrink-0"
                >
                  Clear URL
                </button>
              </div>
            </div>

            {ytData && ytData.valid && (
              <div className="p-4 rounded-xl bg-[#0B1020]/80 border border-slate-800 space-y-4">
                <div className="flex flex-col sm:flex-row gap-4">
                  {ytData.thumbnail_url && (
                    <img
                      src={ytData.thumbnail_url}
                      alt={ytData.title || "YouTube thumbnail"}
                      className="w-full sm:w-44 h-28 object-cover rounded-lg border border-slate-800 shrink-0"
                    />
                  )}
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="text-sm font-semibold text-[#F8FAFC]">{ytData.title || "YouTube Video"}</div>
                    <div className="text-xs text-[#94A3B8]">
                      Channel: {ytData.channel_name || "Unknown"} · ID: <code>{ytData.video_id}</code>
                    </div>
                    <div className="text-xs text-[#94A3B8]">
                      Metadata Duration: <strong>{formatDuration(ytData.duration_seconds)}</strong> · Source:{" "}
                      <span className="text-indigo-300">{ytData.metadata_source}</span>
                    </div>
                    {ytData.error_message && (
                      <p className="text-xs text-amber-300 mt-1">{ytData.error_message}</p>
                    )}
                  </div>
                </div>

                {ytData.embed_url && (
                  <div className="aspect-video w-full rounded-xl overflow-hidden border border-slate-800 bg-black">
                    <iframe
                      src={ytData.embed_url}
                      title={ytData.title || "YouTube Embedded Preview"}
                      className="w-full h-full"
                      allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
                      allowFullScreen
                    />
                  </div>
                )}
              </div>
            )}
          </section>

          {/* 2. Compliant Source Authorization & Media File */}
          <section className="card-surface p-5 space-y-4">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-sm font-bold text-[#F8FAFC] flex items-center gap-2">
                {isAuthorized ? (
                  <ShieldCheck className="w-4 h-4 text-[#22C55E]" />
                ) : (
                  <ShieldAlert className="w-4 h-4 text-amber-400" />
                )}
                2. Source Authorization & Media Access
              </h2>
              <span
                className={`text-[11px] px-2.5 py-0.5 rounded-full font-semibold ${
                  isAuthorized
                    ? "bg-emerald-500/15 text-[#22C55E]"
                    : "bg-amber-500/15 text-amber-300"
                }`}
              >
                {isAuthorized ? "Authorized Media Ready" : "Authorized File Required"}
              </span>
            </div>

            <p className="text-xs text-[#94A3B8] leading-relaxed">
              YouTube Data API and embed players provide official metadata and playback preview only — they do not provide an MP4 download endpoint. Upload your authorized video file (MP4, MOV, MKV, WebM) or select from your server&apos;s authorized media directory to enable real FFmpeg processing.
            </p>

            <label className="flex items-start gap-2.5 text-xs text-[#F8FAFC] cursor-pointer">
              <input
                type="checkbox"
                checked={rightsAttested}
                onChange={(e) => setRightsAttested(e.target.checked)}
                className="mt-0.5 accent-[#6366F1]"
              />
              <span>
                I confirm that I own or hold explicit legal authorization to process and clip this media source.
              </span>
            </label>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <label className="p-4 rounded-xl bg-[#0B1020] border border-dashed border-slate-700 hover:border-[#6366F1] transition-colors flex flex-col items-center justify-center text-center cursor-pointer">
                <Upload className="w-5 h-5 text-[#6366F1] mb-1.5" />
                <span className="text-xs font-semibold text-[#F8FAFC]">Upload Authorized Video</span>
                <span className="text-[11px] text-[#94A3B8] mt-0.5">MP4, MOV, MKV, WebM</span>
                <input
                  type="file"
                  accept=".mp4,.mov,.mkv,.webm,.m4v,.avi,video/*"
                  className="hidden"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) handleUploadSourceVideo(f);
                  }}
                />
              </label>

              <div className="p-4 rounded-xl bg-[#0B1020] border border-slate-800 space-y-2">
                <div className="text-xs font-semibold text-[#F8FAFC]">Attach From Server Media Library</div>
                <select
                  value={selectedServerFile}
                  onChange={(e) => setSelectedServerFile(e.target.value)}
                  className="input-dark w-full px-2.5 py-2 text-xs"
                >
                  <option value="">
                    {authorizedServerFiles.length
                      ? "Select authorized file..."
                      : "No files in data/authorized_media"}
                  </option>
                  {authorizedServerFiles.map((f) => (
                    <option key={f.filename} value={f.filename}>
                      {f.filename} ({formatBytes(f.size_bytes)})
                    </option>
                  ))}
                </select>
                <button
                  type="button"
                  disabled={!selectedServerFile}
                  onClick={handleAttachServerMedia}
                  className="w-full py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 disabled:opacity-40 text-xs font-medium text-white cursor-pointer"
                >
                  Attach Selected File
                </button>
              </div>
            </div>

            {uploadProgress !== null && (
              <div className="space-y-1">
                <div className="flex justify-between text-xs text-[#94A3B8]">
                  <span>Uploading & verifying media with FFmpeg...</span>
                  <span>{uploadProgress}%</span>
                </div>
                <div className="w-full h-2 rounded-full bg-[#0B1020] overflow-hidden">
                  <div className="h-full bg-[#6366F1]" style={{ width: `${uploadProgress}%` }} />
                </div>
              </div>
            )}

            {projectState?.video_source?.source_original_filename && (
              <div className="p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/25 text-xs text-emerald-100 flex flex-wrap items-center justify-between gap-2">
                <div>
                  <strong>Attached:</strong> {projectState.video_source.source_original_filename} (
                  {formatBytes(projectState.video_source.source_file_size_bytes)})
                </div>
                <div>
                  Actual Duration: <strong>{formatDuration(projectState.video_source.actual_duration_seconds)}</strong> ·{" "}
                  {projectState.video_source.source_width}x{projectState.video_source.source_height}
                </div>
              </div>
            )}
          </section>

          {/* 3. Sequential Video Splitting Configuration */}
          <section className="card-surface p-5 space-y-4">
            <h2 className="text-sm font-bold text-[#F8FAFC] flex items-center gap-2">
              <Layers className="w-4 h-4 text-[#6366F1]" />
              3. Automatic Sequential Video Splitting
            </h2>

            <div className="flex flex-wrap gap-2">
              {PRESET_DURATIONS.map((sec) => (
                <button
                  key={sec}
                  type="button"
                  onClick={() => {
                    setClipDuration(sec);
                    setCustomDuration(String(sec));
                  }}
                  className={`px-3.5 py-2 rounded-xl text-xs font-semibold border transition-colors cursor-pointer ${
                    clipDuration === sec
                      ? "bg-[#6366F1] border-[#6366F1] text-white"
                      : "bg-[#0B1020] border-slate-700/70 text-[#94A3B8] hover:text-white"
                  }`}
                >
                  {sec}s
                </button>
              ))}
              <div className="flex items-center gap-2 ml-auto">
                <label className="text-xs text-[#94A3B8]">Custom (sec):</label>
                <input
                  type="number"
                  min={2}
                  max={600}
                  value={customDuration}
                  onChange={(e) => {
                    setCustomDuration(e.target.value);
                    const n = Number(e.target.value);
                    if (n >= 2 && n <= 600) setClipDuration(n);
                  }}
                  className="input-dark w-20 px-2.5 py-1.5 text-xs"
                />
              </div>
            </div>

            <div className="p-3.5 rounded-xl bg-[#0B1020] border border-slate-800">
              <div className="flex items-center justify-between text-xs mb-2">
                <span className="text-[#94A3B8]">Pre-Processing Sequential Split Calculation</span>
                <span className="font-bold text-[#F8FAFC]">
                  {computedSegments.length > 0
                    ? `${computedSegments.length} Sequential Clips`
                    : "Awaiting video duration"}
                </span>
              </div>
              {computedSegments.length > 0 && (
                <div className="max-h-36 overflow-y-auto space-y-1 pr-1">
                  {computedSegments.map((seg) => (
                    <div
                      key={seg.part_number}
                      className="flex items-center justify-between text-[11px] px-2.5 py-1 rounded-lg bg-[#172033]/70 text-[#94A3B8]"
                    >
                      <span className="font-semibold text-[#F8FAFC]">
                        Part {String(seg.part_number).padStart(2, "0")}
                      </span>
                      <span>
                        {formatDuration(seg.start_seconds)} → {formatDuration(seg.end_seconds)} ({seg.duration_seconds}s)
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </section>

          {/* 4. Logo Upload & Positioning */}
          <section className="card-surface p-5 space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-bold text-[#F8FAFC] flex items-center gap-2">
                <ImageIcon className="w-4 h-4 text-[#6366F1]" />
                4. Logo Overlay
              </h2>
              <label className="flex items-center gap-2 text-xs font-medium cursor-pointer">
                <input
                  type="checkbox"
                  checked={logoEnabled}
                  onChange={(e) => setLogoEnabled(e.target.checked)}
                  className="accent-[#6366F1]"
                />
                Enable Logo
              </label>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="block text-xs text-[#94A3B8] mb-1">Upload New Logo (PNG, JPG, WebP)</label>
                <input
                  type="file"
                  accept=".png,.jpg,.jpeg,.webp,image/png,image/jpeg,image/webp"
                  onChange={(e) => {
                    const f = e.target.files?.[0];
                    if (f) handleUploadLogo(f);
                  }}
                  className="block w-full text-xs text-[#94A3B8] file:mr-3 file:py-1.5 file:px-3 file:rounded-lg file:border-0 file:bg-[#6366F1] file:text-white file:text-xs file:cursor-pointer"
                />
                {uploadingLogo && <p className="text-[11px] text-indigo-300 mt-1">Uploading logo...</p>}
              </div>

              <div>
                <label className="block text-xs text-[#94A3B8] mb-1">Select Saved Logo</label>
                <select
                  value={logoAssetId ?? ""}
                  onChange={(e) => setLogoAssetId(e.target.value ? Number(e.target.value) : null)}
                  className="input-dark w-full px-3 py-2 text-xs"
                >
                  <option value="">No logo selected</option>
                  {logos.map((l) => (
                    <option key={l.id} value={l.id}>
                      {l.original_filename} ({l.width}x{l.height})
                    </option>
                  ))}
                </select>
              </div>
            </div>

            {logoEnabled && (
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 pt-2">
                <div>
                  <label className="block text-xs text-[#94A3B8] mb-1">Position</label>
                  <select
                    value={logoPosition}
                    onChange={(e) => setLogoPosition(e.target.value)}
                    className="input-dark w-full px-2.5 py-2 text-xs"
                  >
                    <option value="top-left">Top Left</option>
                    <option value="top-right">Top Right</option>
                    <option value="bottom-left">Bottom Left</option>
                    <option value="bottom-right">Bottom Right</option>
                    <option value="custom">Custom Position</option>
                  </select>
                </div>
                <div>
                  <label className="block text-xs text-[#94A3B8] mb-1">Size: {logoSizePercent}%</label>
                  <input
                    type="range"
                    min={5}
                    max={45}
                    value={logoSizePercent}
                    onChange={(e) => setLogoSizePercent(Number(e.target.value))}
                    className="w-full accent-[#6366F1]"
                  />
                </div>
                <div>
                  <label className="block text-xs text-[#94A3B8] mb-1">Opacity: {Math.round(logoOpacity * 100)}%</label>
                  <input
                    type="range"
                    min={10}
                    max={100}
                    value={Math.round(logoOpacity * 100)}
                    onChange={(e) => setLogoOpacity(Number(e.target.value) / 100)}
                    className="w-full accent-[#6366F1]"
                  />
                </div>
                {logoPosition === "custom" && (
                  <>
                    <div>
                      <label className="block text-xs text-[#94A3B8] mb-1">Custom X: {logoCustomX}%</label>
                      <input
                        type="range"
                        min={0}
                        max={100}
                        value={logoCustomX}
                        onChange={(e) => setLogoCustomX(Number(e.target.value))}
                        className="w-full accent-[#6366F1]"
                      />
                    </div>
                    <div>
                      <label className="block text-xs text-[#94A3B8] mb-1">Custom Y: {logoCustomY}%</label>
                      <input
                        type="range"
                        min={0}
                        max={100}
                        value={logoCustomY}
                        onChange={(e) => setLogoCustomY(Number(e.target.value))}
                        className="w-full accent-[#6366F1]"
                      />
                    </div>
                  </>
                )}
              </div>
            )}
          </section>

          {/* 5. Top & Bottom Video Messages (Text Overlays) */}
          <section className="card-surface p-5 space-y-4">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-bold text-[#F8FAFC] flex items-center gap-2">
                <Type className="w-4 h-4 text-[#6366F1]" />
                5. Video Top & Bottom Messages
              </h2>
              <span className="text-[11px] text-[#94A3B8]">Applies to every part</span>
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div className="p-3 rounded-xl bg-[#0B1020] border border-slate-800 space-y-2">
                <label className="flex items-center justify-between text-xs font-semibold text-[#F8FAFC] cursor-pointer">
                  <span>Top Message (व्हिडिओच्या वर)</span>
                  <input
                    type="checkbox"
                    checked={topTextEnabled}
                    onChange={(e) => setTopTextEnabled(e.target.checked)}
                    className="accent-[#6366F1]"
                  />
                </label>
                <input
                  type="text"
                  value={topTextContent}
                  onChange={(e) => {
                    setTopTextContent(e.target.value);
                    if (e.target.value.trim() && !topTextEnabled) setTopTextEnabled(true);
                  }}
                  placeholder="Optional message above video..."
                  className="input-dark w-full px-3 py-2 text-xs"
                />
              </div>

              <div className="p-3 rounded-xl bg-[#0B1020] border border-slate-800 space-y-2">
                <label className="flex items-center justify-between text-xs font-semibold text-[#F8FAFC] cursor-pointer">
                  <span>Bottom Message (व्हिडिओच्या खाली)</span>
                  <input
                    type="checkbox"
                    checked={bottomTextEnabled}
                    onChange={(e) => setBottomTextEnabled(e.target.checked)}
                    className="accent-[#6366F1]"
                  />
                </label>
                <input
                  type="text"
                  value={bottomTextContent}
                  onChange={(e) => {
                    setBottomTextContent(e.target.value);
                    if (e.target.value.trim() && !bottomTextEnabled) setBottomTextEnabled(true);
                  }}
                  placeholder="Optional message below video..."
                  className="input-dark w-full px-3 py-2 text-xs"
                />
              </div>
            </div>

            <div className="flex items-center justify-between pt-1">
              <label className="flex items-center gap-2 text-xs text-[#94A3B8] cursor-pointer">
                <input
                  type="checkbox"
                  checked={textEnabled}
                  onChange={(e) => setTextEnabled(e.target.checked)}
                  className="accent-[#6366F1]"
                />
                Add extra custom-position text overlay
              </label>
            </div>

            {textEnabled && (
              <input
                type="text"
                value={textContent}
                onChange={(e) => setTextContent(e.target.value)}
                placeholder="Extra custom text overlay..."
                className="input-dark w-full px-3.5 py-2.5 text-sm"
              />
            )}

            {(topTextEnabled || bottomTextEnabled || textEnabled) && (
              <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
                <div>
                  <label className="block text-xs text-[#94A3B8] mb-1">Font Family</label>
                  <select
                    value={fontFamily}
                    onChange={(e) => setFontFamily(e.target.value)}
                    className="input-dark w-full px-2.5 py-2 text-xs"
                  >
                    <option value="DejaVu Sans">Sans Clean</option>
                    <option value="Impact Bold">Bold Impact</option>
                    <option value="Georgia Serif">Editorial Serif</option>
                    <option value="Consolas Mono">Monospace</option>
                  </select>
                </div>
                <div>
                  <label className="block text-xs text-[#94A3B8] mb-1">Font Size: {fontSize}px</label>
                  <input
                    type="range"
                    min={18}
                    max={88}
                    value={fontSize}
                    onChange={(e) => setFontSize(Number(e.target.value))}
                    className="w-full accent-[#6366F1]"
                  />
                </div>
                <div>
                  <label className="block text-xs text-[#94A3B8] mb-1">Position</label>
                  <select
                    value={textPosition}
                    onChange={(e) => setTextPosition(e.target.value)}
                    className="input-dark w-full px-2.5 py-2 text-xs"
                  >
                    <option value="top">Top</option>
                    <option value="center">Center</option>
                    <option value="bottom">Bottom</option>
                    <option value="custom">Custom X/Y</option>
                  </select>
                </div>
                <div>
                  <label className="block text-xs text-[#94A3B8] mb-1">Text Color</label>
                  <input
                    type="color"
                    value={fontColor}
                    onChange={(e) => setFontColor(e.target.value)}
                    className="w-full h-9 rounded-lg bg-[#0B1020] border border-slate-700 cursor-pointer"
                  />
                </div>
                <div>
                  <label className="block text-xs text-[#94A3B8] mb-1">Background Color</label>
                  <input
                    type="color"
                    value={bgColor}
                    onChange={(e) => setBgColor(e.target.value)}
                    className="w-full h-9 rounded-lg bg-[#0B1020] border border-slate-700 cursor-pointer"
                  />
                </div>
                <div>
                  <label className="block text-xs text-[#94A3B8] mb-1">
                    Bg Opacity: {Math.round(bgOpacity * 100)}%
                  </label>
                  <input
                    type="range"
                    min={0}
                    max={100}
                    value={Math.round(bgOpacity * 100)}
                    onChange={(e) => setBgOpacity(Number(e.target.value) / 100)}
                    className="w-full accent-[#6366F1]"
                  />
                </div>
                <div>
                  <label className="block text-xs text-[#94A3B8] mb-1">Alignment</label>
                  <select
                    value={textAlign}
                    onChange={(e) => setTextAlign(e.target.value)}
                    className="input-dark w-full px-2.5 py-2 text-xs"
                  >
                    <option value="left">Left</option>
                    <option value="center">Center</option>
                    <option value="right">Right</option>
                  </select>
                </div>
                <div>
                  <label className="block text-xs text-[#94A3B8] mb-1">Visible From (sec)</label>
                  <input
                    type="number"
                    min={0}
                    step="0.5"
                    value={textStartSec}
                    onChange={(e) => setTextStartSec(e.target.value)}
                    placeholder="0"
                    className="input-dark w-full px-2.5 py-1.5 text-xs"
                  />
                </div>
                <div>
                  <label className="block text-xs text-[#94A3B8] mb-1">Visible Until (sec)</label>
                  <input
                    type="number"
                    min={0}
                    step="0.5"
                    value={textEndSec}
                    onChange={(e) => setTextEndSec(e.target.value)}
                    placeholder="Full clip"
                    className="input-dark w-full px-2.5 py-1.5 text-xs"
                  />
                </div>
                {textPosition === "custom" && (
                  <>
                    <div>
                      <label className="block text-xs text-[#94A3B8] mb-1">Text X: {textCustomX}%</label>
                      <input
                        type="range"
                        min={0}
                        max={100}
                        value={textCustomX}
                        onChange={(e) => setTextCustomX(Number(e.target.value))}
                        className="w-full accent-[#6366F1]"
                      />
                    </div>
                    <div>
                      <label className="block text-xs text-[#94A3B8] mb-1">Text Y: {textCustomY}%</label>
                      <input
                        type="range"
                        min={0}
                        max={100}
                        value={textCustomY}
                        onChange={(e) => setTextCustomY(Number(e.target.value))}
                        className="w-full accent-[#6366F1]"
                      />
                    </div>
                  </>
                )}
                <div className="col-span-full flex flex-wrap gap-4 pt-1">
                  <label className="flex items-center gap-2 text-xs text-[#F8FAFC] cursor-pointer">
                    <input
                      type="checkbox"
                      checked={textOutline}
                      onChange={(e) => setTextOutline(e.target.checked)}
                      className="accent-[#6366F1]"
                    />
                    Text Outline
                  </label>
                  <label className="flex items-center gap-2 text-xs text-[#F8FAFC] cursor-pointer">
                    <input
                      type="checkbox"
                      checked={textShadow}
                      onChange={(e) => setTextShadow(e.target.checked)}
                      className="accent-[#6366F1]"
                    />
                    Drop Shadow
                  </label>
                </div>
              </div>
            )}
          </section>
        </div>

        {/* Right Column (5 cols): Video Format + Live Visual Preview */}
        <div className="xl:col-span-5 space-y-6">
          {/* 6. Format & Crop Settings */}
          <section className="card-surface p-5 space-y-4">
            <h2 className="text-sm font-bold text-[#F8FAFC] flex items-center gap-2">
              <Sparkles className="w-4 h-4 text-[#6366F1]" />
              6. Output Format & Resolution (H.264 MP4 / AAC)
            </h2>

            <div className="grid grid-cols-3 gap-2.5">
              {[
                { id: "9:16", label: "9:16 Vertical", sub: "Reels / Shorts" },
                { id: "1:1", label: "1:1 Square", sub: "Feed / Social" },
                { id: "16:9", label: "16:9 Landscape", sub: "YouTube / Web" },
              ].map((opt) => (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => setAspectRatio(opt.id as "9:16" | "1:1" | "16:9")}
                  className={`p-3 rounded-xl border text-left transition-colors cursor-pointer ${
                    aspectRatio === opt.id
                      ? "bg-[#6366F1]/20 border-[#6366F1] text-white"
                      : "bg-[#0B1020] border-slate-800 text-[#94A3B8] hover:text-white"
                  }`}
                >
                  <div className="text-xs font-bold">{opt.label}</div>
                  <div className="text-[11px] opacity-80">{opt.sub}</div>
                </button>
              ))}
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs text-[#94A3B8] mb-1">Resolution</label>
                <select
                  value={resolution}
                  onChange={(e) => setResolution(e.target.value as "720p" | "1080p" | "original")}
                  className="input-dark w-full px-3 py-2 text-xs"
                >
                  <option value="1080p">1080p Full HD</option>
                  <option value="720p">720p HD</option>
                  <option value="original">Original Resolution</option>
                </select>
              </div>
              <div>
                <label className="block text-xs text-[#94A3B8] mb-1">Encoding Quality</label>
                <select
                  value={quality}
                  onChange={(e) => setQuality(e.target.value as "high" | "balanced" | "compact")}
                  className="input-dark w-full px-3 py-2 text-xs"
                >
                  <option value="high">High Quality (CRF 18)</option>
                  <option value="balanced">Balanced (CRF 22)</option>
                  <option value="compact">Compact File (CRF 26)</option>
                </select>
              </div>
              <div>
                <label className="block text-xs text-[#94A3B8] mb-1">Crop Framing</label>
                <select
                  value={cropPosition}
                  onChange={(e) => setCropPosition(e.target.value as "center")}
                  className="input-dark w-full px-3 py-2 text-xs"
                >
                  <option value="center">Center</option>
                  <option value="top">Top</option>
                  <option value="bottom">Bottom</option>
                  <option value="left">Left</option>
                  <option value="right">Right</option>
                  <option value="custom">Custom Offset</option>
                </select>
              </div>
              <div>
                <label className="block text-xs text-[#94A3B8] mb-1">Crop Offset: {cropOffset}%</label>
                <input
                  type="range"
                  min={0}
                  max={100}
                  value={cropOffset}
                  onChange={(e) => setCropOffset(Number(e.target.value))}
                  className="w-full accent-[#6366F1] mt-2"
                />
              </div>
            </div>
          </section>

          {/* Interactive Live Aspect Ratio + Logo + Text Preview */}
          <section className="card-surface p-5 space-y-3 sticky top-24">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-bold text-[#F8FAFC] flex items-center gap-2">
                <Clapperboard className="w-4 h-4 text-[#22C55E]" />
                Live Clip Canvas Preview
              </h3>
              <span className="text-xs text-[#94A3B8]">
                {aspectRatio} · {resolution}
              </span>
            </div>

            <div className="w-full py-4 px-2 rounded-xl bg-[#0B1020] border border-slate-800 flex items-center justify-center">
              <div
                className="relative overflow-hidden rounded-xl bg-gradient-to-br from-slate-800 via-slate-900 to-indigo-950 border border-slate-700 shadow-xl"
                style={{
                  aspectRatio: aspectRatio === "9:16" ? "9 / 16" : aspectRatio === "1:1" ? "1 / 1" : "16 / 9",
                  width: aspectRatio === "9:16" ? "210px" : aspectRatio === "1:1" ? "270px" : "100%",
                  maxWidth: "100%",
                }}
              >
                {ytData?.thumbnail_url && (
                  <img
                    src={ytData.thumbnail_url}
                    alt="Preview"
                    className="w-full h-full object-cover opacity-80"
                    style={{
                      objectPosition:
                        cropPosition === "top"
                          ? "center top"
                          : cropPosition === "bottom"
                          ? "center bottom"
                          : cropPosition === "left"
                          ? "left center"
                          : cropPosition === "right"
                          ? "right center"
                          : `${cropOffset}% ${cropOffset}%`,
                    }}
                  />
                )}

                {/* Logo Overlay Preview */}
                {logoEnabled && selectedLogo && (
                  <img
                    src={apiUrl(selectedLogo.url)}
                    alt="Logo overlay"
                    className="absolute pointer-events-none object-contain"
                    style={{
                      width: `${logoSizePercent}%`,
                      opacity: logoOpacity,
                      ...(logoPosition === "top-left"
                        ? { top: "4%", left: "4%" }
                        : logoPosition === "top-right"
                        ? { top: "4%", right: "4%" }
                        : logoPosition === "bottom-left"
                        ? { bottom: "4%", left: "4%" }
                        : logoPosition === "bottom-right"
                        ? { bottom: "4%", right: "4%" }
                        : { left: `${logoCustomX}%`, top: `${logoCustomY}%`, transform: "translate(-50%, -50%)" }),
                    }}
                  />
                )}

                {/* Top Message Preview */}
                {topTextEnabled && topTextContent.trim() && (
                  <div
                    className="absolute px-2.5 py-1 rounded max-w-[88%] break-words pointer-events-none"
                    style={{
                      top: "7%",
                      left: "50%",
                      transform: "translateX(-50%)",
                      color: fontColor,
                      backgroundColor: `${bgColor}${Math.round(bgOpacity * 255)
                        .toString(16)
                        .padStart(2, "0")}`,
                      fontSize: `${Math.max(10, Math.round(fontSize * 0.36))}px`,
                      textAlign: textAlign as "left" | "center" | "right",
                      textShadow: textShadow ? "1px 1px 3px rgba(0,0,0,0.85)" : "none",
                      WebkitTextStroke: textOutline ? "0.4px rgba(0,0,0,0.9)" : "none",
                    }}
                  >
                    {topTextContent}
                  </div>
                )}

                {/* Bottom Message Preview */}
                {bottomTextEnabled && bottomTextContent.trim() && (
                  <div
                    className="absolute px-2.5 py-1 rounded max-w-[88%] break-words pointer-events-none"
                    style={{
                      bottom: "9%",
                      left: "50%",
                      transform: "translateX(-50%)",
                      color: fontColor,
                      backgroundColor: `${bgColor}${Math.round(bgOpacity * 255)
                        .toString(16)
                        .padStart(2, "0")}`,
                      fontSize: `${Math.max(10, Math.round(fontSize * 0.36))}px`,
                      textAlign: textAlign as "left" | "center" | "right",
                      textShadow: textShadow ? "1px 1px 3px rgba(0,0,0,0.85)" : "none",
                      WebkitTextStroke: textOutline ? "0.4px rgba(0,0,0,0.9)" : "none",
                    }}
                  >
                    {bottomTextContent}
                  </div>
                )}

                {/* Extra Custom Text Overlay Preview */}
                {textEnabled && textContent.trim() && (
                  <div
                    className="absolute px-2.5 py-1 rounded max-w-[88%] break-words pointer-events-none"
                    style={{
                      color: fontColor,
                      backgroundColor: `${bgColor}${Math.round(bgOpacity * 255)
                        .toString(16)
                        .padStart(2, "0")}`,
                      fontSize: `${Math.max(10, Math.round(fontSize * 0.36))}px`,
                      textAlign: textAlign as "left" | "center" | "right",
                      textShadow: textShadow ? "1px 1px 3px rgba(0,0,0,0.85)" : "none",
                      WebkitTextStroke: textOutline ? "0.4px rgba(0,0,0,0.9)" : "none",
                      ...(textPosition === "top"
                        ? { top: "7%", left: "50%", transform: "translateX(-50%)" }
                        : textPosition === "center"
                        ? { top: "50%", left: "50%", transform: "translate(-50%, -50%)" }
                        : textPosition === "bottom"
                        ? { bottom: "9%", left: "50%", transform: "translateX(-50%)" }
                        : { left: `${textCustomX}%`, top: `${textCustomY}%`, transform: "translate(-50%, -50%)" }),
                    }}
                  >
                    {textContent}
                  </div>
                )}

                <div className="absolute bottom-2 left-2 px-2 py-0.5 rounded bg-black/70 text-[10px] text-slate-200">
                  Part 01 Preview · 00:00–{formatDuration(clipDuration)}
                </div>
              </div>
            </div>

            <button
              type="button"
              onClick={handleStartProcessing}
              disabled={starting || (activeJob?.status === "processing" || activeJob?.status === "queued")}
              className="btn-primary w-full py-3 text-sm flex items-center justify-center gap-2 cursor-pointer"
            >
              {starting ? <Loader2 className="w-4 h-4 animate-spin" /> : <Play className="w-4 h-4" />}
              CREATE CLIPS IN FOLDER
            </button>
            {!isAuthorized && (
              <p className="text-[11px] text-amber-300 text-center">
                Attach an authorized source video file in Step 2 before clicking START.
              </p>
            )}
          </section>
        </div>
      </div>
    </AppShell>
  );
}

export default function ClipMakerPage() {
  return (
    <Suspense fallback={<div className="min-h-screen bg-[#0B1020]" />}>
      <ClipMakerContent />
    </Suspense>
  );
}
