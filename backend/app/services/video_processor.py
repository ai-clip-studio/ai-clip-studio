from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from app.core.config import get_settings


@dataclass
class MediaProbeInfo:
    duration_seconds: float
    width: int
    height: int
    has_audio: bool
    fps: float = 30.0
    codec_name: str = "unknown"


@dataclass
class ClipSegment:
    part_number: int
    start_seconds: float
    end_seconds: float
    duration_seconds: float


@dataclass
class OverlayConfig:
    logo_enabled: bool = False
    logo_path: Optional[Path] = None
    logo_position: str = "top-right"
    logo_size_percent: float = 14.0
    logo_opacity: float = 0.9
    logo_custom_x_percent: float = 85.0
    logo_custom_y_percent: float = 5.0

    text_enabled: bool = False
    text_content: str = ""
    font_family: str = "DejaVu Sans"
    font_size: int = 42
    font_color: str = "#FFFFFF"
    background_color: str = "#000000"
    background_opacity: float = 0.55
    text_align: str = "center"
    text_position: str = "bottom"
    text_custom_x_percent: float = 50.0
    text_custom_y_percent: float = 84.0
    text_outline: bool = True
    text_shadow: bool = True
    text_start_seconds: Optional[float] = None
    text_end_seconds: Optional[float] = None
    top_text_enabled: bool = False
    top_text_content: str = ""
    bottom_text_enabled: bool = False
    bottom_text_content: str = ""


DURATION_STDERR_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")
VIDEO_DIM_STDERR_RE = re.compile(r"Video:.*?,\s*(\d{2,5})x(\d{2,5})")
FPS_STDERR_RE = re.compile(r"(\d+(?:\.\d+)?)\s*fps")


def get_ffmpeg_binary() -> str:
    settings = get_settings()
    if settings.FFMPEG_PATH and Path(settings.FFMPEG_PATH).exists():
        return settings.FFMPEG_PATH
    sys_ffmpeg = shutil.which("ffmpeg")
    if sys_ffmpeg:
        return sys_ffmpeg
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def get_ffprobe_binary() -> Optional[str]:
    settings = get_settings()
    if settings.FFPROBE_PATH and Path(settings.FFPROBE_PATH).exists():
        return settings.FFPROBE_PATH
    return shutil.which("ffprobe")


def probe_media(media_path: Path) -> MediaProbeInfo:
    if not media_path.exists():
        raise FileNotFoundError(f"Media file does not exist: {media_path}")

    ffprobe_bin = get_ffprobe_binary()
    if ffprobe_bin:
        cmd = [
            ffprobe_bin,
            "-v",
            "quiet",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(media_path),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if res.returncode == 0 and res.stdout.strip():
            data = json.loads(res.stdout)
            streams = data.get("streams") or []
            fmt = data.get("format") or {}
            v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
            a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
            if v_stream is None:
                raise ValueError("Source file does not contain a valid video stream")

            duration = float(fmt.get("duration") or v_stream.get("duration") or 0.0)
            width = int(v_stream.get("width") or 0)
            height = int(v_stream.get("height") or 0)
            fps = 30.0
            rate_str = v_stream.get("avg_frame_rate") or v_stream.get("r_frame_rate") or "30/1"
            if "/" in rate_str:
                num, den = rate_str.split("/", 1)
                if float(den) > 0:
                    fps = round(float(num) / float(den), 3)
            if duration > 0 and width > 0 and height > 0:
                return MediaProbeInfo(
                    duration_seconds=round(duration, 3),
                    width=width,
                    height=height,
                    has_audio=a_stream is not None,
                    fps=fps,
                    codec_name=v_stream.get("codec_name", "unknown"),
                )

    # Fallback: parse ffmpeg -i stderr cleanly
    ffmpeg_bin = get_ffmpeg_binary()
    res = subprocess.run([ffmpeg_bin, "-i", str(media_path)], capture_output=True, text=True, check=False)
    stderr = res.stderr or ""
    dur_match = DURATION_STDERR_RE.search(stderr)
    dim_match = VIDEO_DIM_STDERR_RE.search(stderr)
    if not dur_match or not dim_match:
        raise ValueError(f"Could not inspect media file with FFmpeg: {media_path.name}")

    hrs, mins, secs = int(dur_match.group(1)), int(dur_match.group(2)), float(dur_match.group(3))
    duration = round(hrs * 3600 + mins * 60 + secs, 3)
    width = int(dim_match.group(1))
    height = int(dim_match.group(2))
    has_audio = "Audio:" in stderr
    fps_match = FPS_STDERR_RE.search(stderr)
    fps = float(fps_match.group(1)) if fps_match else 30.0

    if duration <= 0 or width <= 0 or height <= 0:
        raise ValueError("Invalid media dimensions or zero duration")

    return MediaProbeInfo(
        duration_seconds=duration,
        width=width,
        height=height,
        has_audio=has_audio,
        fps=fps,
    )


def calculate_clip_segments(total_duration: float, clip_duration: float) -> List[ClipSegment]:
    """
    Divide total_duration sequentially from 00:00 to total_duration.
    - Total clips = ceil(total_duration / clip_duration)
    - Never skips, never overlaps: next.start == prev.end
    - Preserves final remaining seconds in the last clip.
    """
    if total_duration <= 0:
        raise ValueError("Original video duration must be greater than 0")
    if clip_duration < 1:
        raise ValueError("Clip duration must be at least 1 second")

    total_rounded = round(float(total_duration), 3)
    step = round(float(clip_duration), 3)

    # Guard against tiny floating-point dust (< 50ms) creating an empty trailing frame
    raw_count = total_rounded / step
    whole = int(math.floor(raw_count))
    remainder = round(total_rounded - whole * step, 3)
    if remainder <= 0.05 and whole >= 1:
        total_clips = whole
    else:
        total_clips = int(math.ceil(raw_count))

    segments: List[ClipSegment] = []
    for idx in range(total_clips):
        part_num = idx + 1
        start = round(idx * step, 3)
        if part_num == total_clips:
            end = total_rounded
        else:
            end = round(min((idx + 1) * step, total_rounded), 3)
        seg_dur = round(end - start, 3)
        if seg_dur <= 0:
            continue
        segments.append(
            ClipSegment(
                part_number=part_num,
                start_seconds=start,
                end_seconds=end,
                duration_seconds=seg_dur,
            )
        )
    return segments


def resolve_target_dimensions(
    aspect_ratio: str,
    resolution: str,
    src_width: int,
    src_height: int,
) -> Tuple[int, int]:
    ratio = (aspect_ratio or "9:16").strip()
    res = (resolution or "1080p").strip().lower()

    if res == "original":
        if ratio == "9:16":
            target_h = src_height if src_height % 2 == 0 else src_height - 1
            target_w = int(round(target_h * 9 / 16))
        elif ratio == "1:1":
            side = min(src_width, src_height)
            target_w = target_h = side if side % 2 == 0 else side - 1
        elif ratio == "16:9":
            target_w = src_width if src_width % 2 == 0 else src_width - 1
            target_h = int(round(target_w * 9 / 16))
        else:
            target_w = src_width
            target_h = src_height
    else:
        base = 720 if res == "720p" else 1080
        if ratio == "9:16":
            target_w, target_h = base, int(round(base * 16 / 9))
        elif ratio == "1:1":
            target_w, target_h = base, base
        elif ratio == "16:9":
            target_w, target_h = int(round(base * 16 / 9)), base
        else:
            scale = base / max(min(src_width, src_height), 1)
            target_w = int(round(src_width * scale))
            target_h = int(round(src_height * scale))

    # H.264 requires even dimensions
    target_w = max(2, target_w - (target_w % 2))
    target_h = max(2, target_h - (target_h % 2))
    return target_w, target_h


def _resolve_font_path(font_family: str) -> Optional[str]:
    family = (font_family or "").lower()
    candidates: List[str] = []

    if os.name == "nt":
        win_fonts = Path(os.environ.get("WINDIR", "C:\\Windows")) / "Fonts"
        if "mono" in family or "consolas" in family or "courier" in family:
            candidates.extend([str(win_fonts / "consola.ttf"), str(win_fonts / "cour.ttf")])
        elif "serif" in family or "georgia" in family or "times" in family:
            candidates.extend([str(win_fonts / "georgia.ttf"), str(win_fonts / "times.ttf")])
        elif "impact" in family or "bold" in family:
            candidates.extend([str(win_fonts / "impact.ttf"), str(win_fonts / "arialbd.ttf")])
        candidates.extend(
            [
                str(win_fonts / "arial.ttf"),
                str(win_fonts / "segoeui.ttf"),
                str(win_fonts / "calibri.ttf"),
                str(win_fonts / "tahoma.ttf"),
            ]
        )
    else:
        if "mono" in family:
            candidates.append("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf")
        elif "serif" in family:
            candidates.append("/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf")
        candidates.extend(
            [
                "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
            ]
        )

    for c in candidates:
        if Path(c).is_file():
            return c
    return None


def _escape_ffmpeg_path(path_str: str) -> str:
    # Normalize forward slashes and escape colon & single quotes for FFmpeg filter options
    normalized = path_str.replace("\\", "/")
    normalized = normalized.replace(":", "\\:")
    normalized = normalized.replace("'", "\\'")
    return normalized


def _hex_to_ffmpeg_color(hex_color: str, opacity: float = 1.0) -> str:
    c = (hex_color or "#FFFFFF").strip().lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    if not re.match(r"^[0-9A-Fa-f]{6}$", c):
        c = "FFFFFF"
    alpha = max(0.0, min(1.0, float(opacity)))
    return f"0x{c}@{alpha:.2f}"


def _crop_ratios(crop_position: str, crop_offset_percent: float) -> Tuple[float, float]:
    pos = (crop_position or "center").lower()
    offset = max(0.0, min(100.0, float(crop_offset_percent))) / 100.0
    if pos == "top":
        return 0.5, 0.0
    if pos == "bottom":
        return 0.5, 1.0
    if pos == "left":
        return 0.0, 0.5
    if pos == "right":
        return 1.0, 0.5
    if pos == "custom":
        return offset, offset
    return offset, offset


def _quality_crf_preset(quality: str) -> Tuple[str, str, str]:
    settings = get_settings()
    q = (quality or "high").lower()
    if q == "compact":
        crf, preset, abr = "26", "fast", "128k"
    elif q == "balanced":
        crf, preset, abr = "22", "medium", "160k"
    else:
        crf, preset, abr = "18", "medium", "192k"
    if settings.FFMPEG_PRESET_OVERRIDE.strip():
        preset = settings.FFMPEG_PRESET_OVERRIDE.strip()
    return crf, preset, abr


def _build_drawtext_filter(
    text_file_path: Path,
    overlay: OverlayConfig,
    target_w: int,
    segment_duration: float,
    position: str,
) -> str:
    font_path = _resolve_font_path(overlay.font_family)
    scaled_font_size = max(14, int(round(overlay.font_size * (target_w / 1080.0))))
    font_color_str = _hex_to_ffmpeg_color(overlay.font_color, 1.0)
    box_color_str = _hex_to_ffmpeg_color(overlay.background_color, overlay.background_opacity)

    align = (overlay.text_align or "center").lower()
    if align == "left":
        tx = "w*0.06"
    elif align == "right":
        tx = "w-text_w-w*0.06"
    else:
        tx = "(w-text_w)/2"

    tpos = (position or "bottom").lower()
    if tpos == "top":
        ty = "h*0.07"
    elif tpos == "center":
        ty = "(h-text_h)/2"
    elif tpos == "custom":
        cx = max(0.0, min(100.0, overlay.text_custom_x_percent)) / 100.0
        cy = max(0.0, min(100.0, overlay.text_custom_y_percent)) / 100.0
        tx = f"(w-text_w)*{cx:.4f}"
        ty = f"(h-text_h)*{cy:.4f}"
    else:
        ty = "h-text_h-h*0.09"

    dt_parts = [
        f"textfile='{_escape_ffmpeg_path(str(text_file_path))}'",
        f"fontsize={scaled_font_size}",
        f"fontcolor={font_color_str}",
        f"x={tx}",
        f"y={ty}",
    ]
    if font_path:
        dt_parts.append(f"fontfile='{_escape_ffmpeg_path(font_path)}'")
    if overlay.background_opacity > 0.01:
        dt_parts.extend(["box=1", f"boxcolor={box_color_str}", "boxborderw=14"])
    if overlay.text_outline:
        dt_parts.extend(["borderw=2", "bordercolor=0x000000@0.85"])
    if overlay.text_shadow:
        dt_parts.extend(["shadowx=2", "shadowy=2", "shadowcolor=0x000000@0.65"])

    if overlay.text_start_seconds is not None or overlay.text_end_seconds is not None:
        vis_start = max(0.0, float(overlay.text_start_seconds or 0.0))
        vis_end = float(overlay.text_end_seconds) if overlay.text_end_seconds is not None else segment_duration
        if vis_end > vis_start:
            dt_parts.append(f"enable='between(t,{vis_start:.3f},{vis_end:.3f})'")

    return "drawtext=" + ":".join(dt_parts)


def render_clip_part(
    source_path: Path,
    output_path: Path,
    thumbnail_path: Path,
    segment: ClipSegment,
    aspect_ratio: str,
    resolution: str,
    quality: str,
    crop_position: str,
    crop_offset_percent: float,
    src_probe: MediaProbeInfo,
    overlay: OverlayConfig,
    work_dir: Path,
) -> None:
    ffmpeg_bin = get_ffmpeg_binary()
    target_w, target_h = resolve_target_dimensions(
        aspect_ratio, resolution, src_probe.width, src_probe.height
    )
    x_ratio, y_ratio = _crop_ratios(crop_position, crop_offset_percent)
    crf, preset, audio_bitrate = _quality_crf_preset(quality)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    thumbnail_path.parent.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)

    # Frame-accurate seeking: place -ss and -t cleanly for exact start/end synchronization
    cmd: List[str] = [
        ffmpeg_bin,
        "-y",
        "-ss",
        f"{segment.start_seconds:.3f}",
        "-i",
        str(source_path),
    ]

    use_logo = bool(overlay.logo_enabled and overlay.logo_path and overlay.logo_path.is_file())
    if use_logo:
        cmd.extend(["-i", str(overlay.logo_path)])

    filter_steps: List[str] = []
    # 1. Scale preserving aspect ratio + crop without stretching + normalize SAR
    base_chain = (
        f"[0:v]scale=w={target_w}:h={target_h}:force_original_aspect_ratio=increase,"
        f"crop={target_w}:{target_h}:x='(iw-{target_w})*{x_ratio:.4f}':y='(ih-{target_h})*{y_ratio:.4f}',"
        f"setsar=1,format=yuv420p[vbase]"
    )
    filter_steps.append(base_chain)
    current_video_label = "[vbase]"

    # 2. Optional Logo Overlay
    if use_logo:
        logo_width_px = max(24, int(round(target_w * max(3.0, min(60.0, overlay.logo_size_percent)) / 100.0)))
        logo_alpha = max(0.05, min(1.0, float(overlay.logo_opacity)))
        filter_steps.append(
            f"[1:v]format=rgba,scale=w={logo_width_px}:h=-1,colorchannelmixer=aa={logo_alpha:.2f}[vlogo]"
        )

        pos = (overlay.logo_position or "top-right").lower()
        if pos == "top-left":
            ox, oy = "W*0.03", "H*0.03"
        elif pos == "bottom-left":
            ox, oy = "W*0.03", "H-h-H*0.03"
        elif pos == "bottom-right":
            ox, oy = "W-w-W*0.03", "H-h-H*0.03"
        elif pos == "custom":
            cx = max(0.0, min(100.0, overlay.logo_custom_x_percent)) / 100.0
            cy = max(0.0, min(100.0, overlay.logo_custom_y_percent)) / 100.0
            ox, oy = f"(W-w)*{cx:.4f}", f"(H-h)*{cy:.4f}"
        else:
            ox, oy = "W-w-W*0.03", "H*0.03"

        filter_steps.append(f"{current_video_label}[vlogo]overlay=x={ox}:y={oy}:shortest=1[vwithlogo]")
        current_video_label = "[vwithlogo]"

    # 3. Optional Text Overlays (supports Top message, Bottom message, and/or General overlay)
    text_items: List[Tuple[str, str, str]] = []
    if overlay.top_text_enabled and (overlay.top_text_content or "").strip():
        text_items.append(("top", overlay.top_text_content.strip(), "top"))
    if overlay.bottom_text_enabled and (overlay.bottom_text_content or "").strip():
        text_items.append(("bottom", overlay.bottom_text_content.strip(), "bottom"))
    if overlay.text_enabled and (overlay.text_content or "").strip():
        text_items.append(("custom", overlay.text_content.strip(), overlay.text_position))

    temp_text_files: List[Path] = []
    for idx, (slot, content, pos_name) in enumerate(text_items):
        tf = work_dir / f"part_{segment.part_number:04d}_{slot}.txt"
        tf.write_text(content, encoding="utf-8")
        temp_text_files.append(tf)
        drawtext_expr = _build_drawtext_filter(tf, overlay, target_w, segment.duration_seconds, pos_name)
        out_label = f"[vtxt{idx}]"
        filter_steps.append(f"{current_video_label}{drawtext_expr}{out_label}")
        current_video_label = out_label

    filter_complex = ";".join(filter_steps)
    cmd.extend(["-t", f"{segment.duration_seconds:.3f}", "-filter_complex", filter_complex, "-map", current_video_label])

    if src_probe.has_audio:
        cmd.extend(["-map", "0:a?", "-c:a", "aac", "-b:a", audio_bitrate, "-ac", "2", "-ar", "44100"])
    else:
        cmd.append("-an")

    settings = get_settings()
    if settings.FFMPEG_THREADS > 0:
        cmd.extend(["-threads", str(settings.FFMPEG_THREADS)])

    cmd.extend(
        [
            "-c:v",
            "libx264",
            "-preset",
            preset,
            "-crf",
            crf,
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            "-avoid_negative_ts",
            "make_zero",
            str(output_path),
        ]
    )

    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if proc.returncode != 0:
            raise RuntimeError(f"FFmpeg failed on part {segment.part_number}: {proc.stderr[-1000:]}")

        # Generate thumbnail from the rendered clip at midpoint (or 0.2s)
        thumb_time = min(max(0.1, segment.duration_seconds * 0.35), max(0.1, segment.duration_seconds - 0.1))
        thumb_cmd = [
            ffmpeg_bin,
            "-y",
            "-ss",
            f"{thumb_time:.3f}",
            "-i",
            str(output_path),
            "-vframes",
            "1",
            "-q:v",
            "3",
            str(thumbnail_path),
        ]
        thumb_proc = subprocess.run(thumb_cmd, capture_output=True, text=True, check=False)
        if thumb_proc.returncode != 0 or not thumbnail_path.exists():
            # Fallback to frame 0
            subprocess.run(
                [ffmpeg_bin, "-y", "-i", str(output_path), "-vframes", "1", "-q:v", "3", str(thumbnail_path)],
                capture_output=True,
                text=True,
                check=False,
            )
    finally:
        for tf in temp_text_files:
            if tf.exists():
                tf.unlink(missing_ok=True)
