from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Dict, Optional
from urllib.parse import parse_qs, urlparse

import httpx

from app.core.config import get_settings


YOUTUBE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")
ISO8601_DURATION_RE = re.compile(
    r"^PT(?:(?P<hours>\d+)H)?(?:(?P<minutes>\d+)M)?(?:(?P<seconds>\d+(?:\.\d+)?)S)?$"
)


@dataclass
class YouTubeMetadataResult:
    valid: bool
    video_id: Optional[str] = None
    canonical_url: Optional[str] = None
    embed_url: Optional[str] = None
    title: Optional[str] = None
    channel_name: Optional[str] = None
    thumbnail_url: Optional[str] = None
    duration_seconds: Optional[float] = None
    metadata_source: str = "none"
    metadata_status: str = "error"
    error_code: Optional[str] = None
    error_message: Optional[str] = None
    authorization_status: str = "requires_authorized_media"
    authorization_message: str = (
        "YouTube Data API and embed players do not provide a general-purpose MP4 download endpoint. "
        "Upload or attach an authorized media file you own or have rights to process before starting clipping."
    )
    raw_metadata: Optional[Dict[str, Any]] = None


def extract_youtube_video_id(raw_url: str) -> Optional[str]:
    if not raw_url or not isinstance(raw_url, str):
        return None
    url = raw_url.strip()
    if not url:
        return None
    if not url.startswith(("http://", "https://")):
        url = "https://" + url

    try:
        parsed = urlparse(url)
    except Exception:
        return None

    host = (parsed.hostname or "").lower()
    allowed_hosts = {
        "youtube.com",
        "www.youtube.com",
        "m.youtube.com",
        "music.youtube.com",
        "youtu.be",
        "www.youtu.be",
        "youtube-nocookie.com",
        "www.youtube-nocookie.com",
    }
    if host not in allowed_hosts:
        return None

    video_id: Optional[str] = None
    path_parts = [p for p in parsed.path.split("/") if p]

    if host in ("youtu.be", "www.youtu.be"):
        if path_parts:
            video_id = path_parts[0]
    else:
        if parsed.path == "/watch" or parsed.path.startswith("/watch"):
            qs = parse_qs(parsed.query)
            video_id = (qs.get("v") or [None])[0]
        elif len(path_parts) >= 2 and path_parts[0] in ("embed", "shorts", "live", "v"):
            video_id = path_parts[1]

    if video_id and YOUTUBE_ID_RE.match(video_id):
        return video_id
    return None


def parse_iso8601_duration(duration_str: Optional[str]) -> Optional[float]:
    if not duration_str:
        return None
    m = ISO8601_DURATION_RE.match(duration_str.strip())
    if not m:
        return None
    hours = int(m.group("hours") or 0)
    minutes = int(m.group("minutes") or 0)
    seconds = float(m.group("seconds") or 0)
    total = hours * 3600 + minutes * 60 + seconds
    return total if total > 0 else None


async def fetch_youtube_metadata(raw_url: str, override_api_key: Optional[str] = None) -> YouTubeMetadataResult:
    video_id = extract_youtube_video_id(raw_url)
    if not video_id:
        return YouTubeMetadataResult(
            valid=False,
            metadata_status="invalid_url",
            error_code="INVALID_YOUTUBE_URL",
            error_message="Invalid YouTube URL. Please enter a valid youtube.com/watch?v=..., youtu.be/..., or youtube.com/shorts/... link.",
        )

    canonical_url = f"https://www.youtube.com/watch?v={video_id}"
    embed_url = f"https://www.youtube-nocookie.com/embed/{video_id}"
    settings = get_settings()
    api_key = (override_api_key or settings.YOUTUBE_API_KEY or "").strip()

    if api_key:
        result = await _fetch_via_data_api(video_id, canonical_url, embed_url, api_key)
        if result is not None:
            return result

    return await _fetch_via_oembed(video_id, canonical_url, embed_url, has_api_key=bool(api_key))


async def _fetch_via_data_api(
    video_id: str, canonical_url: str, embed_url: str, api_key: str
) -> Optional[YouTubeMetadataResult]:
    endpoint = "https://www.googleapis.com/youtube/v3/videos"
    params = {
        "part": "snippet,contentDetails,status",
        "id": video_id,
        "key": api_key,
    }
    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.get(endpoint, params=params)
    except httpx.TimeoutException:
        return YouTubeMetadataResult(
            valid=True,
            video_id=video_id,
            canonical_url=canonical_url,
            embed_url=embed_url,
            metadata_source="youtube_data_api_v3",
            metadata_status="network_error",
            error_code="NETWORK_TIMEOUT",
            error_message="Timed out connecting to official YouTube Data API v3.",
        )
    except httpx.RequestError as exc:
        return YouTubeMetadataResult(
            valid=True,
            video_id=video_id,
            canonical_url=canonical_url,
            embed_url=embed_url,
            metadata_source="youtube_data_api_v3",
            metadata_status="network_error",
            error_code="NETWORK_ERROR",
            error_message=f"Network error contacting YouTube Data API v3: {exc}",
        )

    if resp.status_code == 403:
        data = resp.json() if resp.headers.get("content-type", "").startswith("application/json") else {}
        err_reason = ""
        try:
            err_reason = data["error"]["errors"][0].get("reason", "")
        except Exception:
            pass
        if "quota" in err_reason.lower():
            return YouTubeMetadataResult(
                valid=True,
                video_id=video_id,
                canonical_url=canonical_url,
                embed_url=embed_url,
                metadata_source="youtube_data_api_v3",
                metadata_status="quota_exceeded",
                error_code="API_QUOTA_EXCEEDED",
                error_message="YouTube Data API daily quota exceeded. Try again later or verify API quota in Google Cloud Console.",
            )
        return YouTubeMetadataResult(
            valid=True,
            video_id=video_id,
            canonical_url=canonical_url,
            embed_url=embed_url,
            metadata_source="youtube_data_api_v3",
            metadata_status="api_forbidden",
            error_code="API_KEY_FORBIDDEN",
            error_message="YouTube Data API rejected the request (check API key permissions or restrictions).",
        )

    if resp.status_code >= 400:
        return YouTubeMetadataResult(
            valid=True,
            video_id=video_id,
            canonical_url=canonical_url,
            embed_url=embed_url,
            metadata_source="youtube_data_api_v3",
            metadata_status="api_error",
            error_code="API_ERROR",
            error_message=f"YouTube Data API returned HTTP {resp.status_code}.",
        )

    payload = resp.json()
    items = payload.get("items") or []
    if not items:
        return YouTubeMetadataResult(
            valid=True,
            video_id=video_id,
            canonical_url=canonical_url,
            embed_url=embed_url,
            metadata_source="youtube_data_api_v3",
            metadata_status="unavailable_or_private",
            error_code="VIDEO_NOT_FOUND_OR_PRIVATE",
            error_message="Video was not returned by YouTube Data API. It may be deleted, private, or inaccessible.",
        )

    item = items[0]
    snippet = item.get("snippet") or {}
    content_details = item.get("contentDetails") or {}
    status_info = item.get("status") or {}

    privacy = status_info.get("privacyStatus", "public")
    if privacy == "private":
        return YouTubeMetadataResult(
            valid=True,
            video_id=video_id,
            canonical_url=canonical_url,
            embed_url=embed_url,
            title=snippet.get("title"),
            channel_name=snippet.get("channelTitle"),
            metadata_source="youtube_data_api_v3",
            metadata_status="private",
            error_code="PRIVATE_VIDEO",
            error_message="This YouTube video is private and cannot be accessed.",
            raw_metadata=item,
        )

    content_rating = content_details.get("contentRating") or {}
    is_age_restricted = content_rating.get("ytRating") == "ytAgeRestricted"
    region_restriction = content_details.get("regionRestriction") or {}
    restrictions_notes = []
    if is_age_restricted:
        restrictions_notes.append("Age-restricted video")
    if region_restriction.get("blocked"):
        restrictions_notes.append(f"Region-blocked in: {', '.join(region_restriction['blocked'][:8])}")

    thumbs = snippet.get("thumbnails") or {}
    thumb_url = (
        (thumbs.get("maxres") or {}).get("url")
        or (thumbs.get("high") or {}).get("url")
        or (thumbs.get("medium") or {}).get("url")
        or f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg"
    )
    duration_seconds = parse_iso8601_duration(content_details.get("duration"))

    status_label = "ready"
    err_code = None
    err_msg = None
    if restrictions_notes:
        status_label = "restricted_metadata"
        err_code = "AGE_OR_REGION_RESTRICTED"
        err_msg = "; ".join(restrictions_notes)

    return YouTubeMetadataResult(
        valid=True,
        video_id=video_id,
        canonical_url=canonical_url,
        embed_url=embed_url,
        title=snippet.get("title") or f"YouTube Video ({video_id})",
        channel_name=snippet.get("channelTitle") or "Unknown Channel",
        thumbnail_url=thumb_url,
        duration_seconds=duration_seconds,
        metadata_source="youtube_data_api_v3",
        metadata_status=status_label,
        error_code=err_code,
        error_message=err_msg,
        raw_metadata={
            "id": video_id,
            "title": snippet.get("title"),
            "channelTitle": snippet.get("channelTitle"),
            "publishedAt": snippet.get("publishedAt"),
            "duration": content_details.get("duration"),
            "privacyStatus": privacy,
            "embeddable": status_info.get("embeddable", True),
            "ageRestricted": is_age_restricted,
            "regionRestriction": region_restriction,
        },
    )


async def _fetch_via_oembed(
    video_id: str, canonical_url: str, embed_url: str, has_api_key: bool
) -> YouTubeMetadataResult:
    oembed_url = "https://www.youtube.com/oembed"
    params = {"url": canonical_url, "format": "json"}
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.get(oembed_url, params=params)
    except httpx.RequestError as exc:
        return YouTubeMetadataResult(
            valid=True,
            video_id=video_id,
            canonical_url=canonical_url,
            embed_url=embed_url,
            thumbnail_url=f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
            metadata_source="youtube_oembed",
            metadata_status="network_error",
            error_code="NETWORK_ERROR",
            error_message=f"Could not reach YouTube oEmbed endpoint ({exc}). Embedded preview still available if online.",
        )

    if resp.status_code == 404:
        return YouTubeMetadataResult(
            valid=True,
            video_id=video_id,
            canonical_url=canonical_url,
            embed_url=embed_url,
            metadata_source="youtube_oembed",
            metadata_status="unavailable_or_deleted",
            error_code="VIDEO_UNAVAILABLE",
            error_message="Video is deleted, unavailable, or private on YouTube.",
        )
    if resp.status_code in (401, 403):
        return YouTubeMetadataResult(
            valid=True,
            video_id=video_id,
            canonical_url=canonical_url,
            embed_url=embed_url,
            metadata_source="youtube_oembed",
            metadata_status="restricted_or_private",
            error_code="EMBED_RESTRICTED_OR_PRIVATE",
            error_message="Video is private, age-restricted, or embedding is disabled by the owner.",
        )
    if resp.status_code >= 400:
        return YouTubeMetadataResult(
            valid=True,
            video_id=video_id,
            canonical_url=canonical_url,
            embed_url=embed_url,
            metadata_source="youtube_oembed",
            metadata_status="unavailable_metadata",
            error_code="METADATA_UNAVAILABLE",
            error_message=f"Unable to retrieve YouTube metadata (HTTP {resp.status_code}).",
        )

    data = resp.json()
    notice = None
    if not has_api_key:
        notice = (
            "Fetched via official YouTube oEmbed (duration requires YOUTUBE_API_KEY in server environment). "
            "Exact duration will be read from your authorized source media file via FFmpeg/FFprobe."
        )

    return YouTubeMetadataResult(
        valid=True,
        video_id=video_id,
        canonical_url=canonical_url,
        embed_url=embed_url,
        title=data.get("title") or f"YouTube Video ({video_id})",
        channel_name=data.get("author_name") or "Unknown Channel",
        thumbnail_url=data.get("thumbnail_url") or f"https://i.ytimg.com/vi/{video_id}/hqdefault.jpg",
        duration_seconds=None,
        metadata_source="youtube_oembed",
        metadata_status="ready_oembed",
        error_message=notice,
        raw_metadata=data,
    )
