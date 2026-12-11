from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest
from PIL import Image

# Ensure backend root is on sys.path
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Use isolated temporary directories and SQLite DB for tests before importing app modules
_TEST_TMP = Path(tempfile.mkdtemp(prefix="aiclip_pytest_"))
os.environ["DATABASE_URL"] = f"sqlite:///{(_TEST_TMP / 'test_ai_clip_studio.db').as_posix()}"
os.environ["LOCAL_STORAGE_DIR"] = str(_TEST_TMP / "storage")
os.environ["BACKUP_DIR"] = str(_TEST_TMP / "backups")
os.environ["AUTHORIZED_MEDIA_DIR"] = str(_TEST_TMP / "authorized_media")
os.environ["ADMIN_USERNAME"] = "testadmin"
os.environ["ADMIN_PASSWORD"] = "TestAdmin!Pass123"
os.environ["JWT_SECRET"] = "pytest-jwt-secret-key-at-least-32-characters-long"
os.environ["CSRF_SECRET"] = "pytest-csrf-secret-key-at-least-32-characters-long"
os.environ["SIGNED_URL_SECRET"] = "pytest-signed-url-secret-key-at-least-32-chars"
os.environ["USE_CELERY"] = "false"

from fastapi.testclient import TestClient  # noqa: E402
from app.core.security import is_safe_public_url  # noqa: E402
from app.db.database import SessionLocal  # noqa: E402
from app.db.models import GeneratedClip, ProcessingJob, Project  # noqa: E402
from app.main import app  # noqa: E402
from app.services.backup import create_backup_snapshot, run_integrity_verification  # noqa: E402
from app.services.storage import get_storage  # noqa: E402
from app.services.video_processor import (  # noqa: E402
    calculate_clip_segments,
    get_ffmpeg_binary,
    probe_media,
)
from app.services.youtube import extract_youtube_video_id  # noqa: E402
from app.workers.job_runner import execute_processing_job, mark_stale_jobs_interrupted  # noqa: E402


def _synthesize_test_video(target_path: Path, duration_seconds: int = 25) -> None:
    """Create a real valid H.264 MP4 with AAC audio using FFmpeg test sources."""
    ffmpeg_bin = get_ffmpeg_binary()
    cmd = [
        ffmpeg_bin,
        "-y",
        "-f",
        "lavfi",
        "-i",
        f"testsrc=size=1280x720:rate=24:duration={duration_seconds}",
        "-f",
        "lavfi",
        "-i",
        f"sine=frequency=440:sample_rate=44100:duration={duration_seconds}",
        "-c:v",
        "libx264",
        "-preset",
        "ultrafast",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-shortest",
        str(target_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    assert res.returncode == 0, f"FFmpeg test video synthesis failed: {res.stderr}"


def _create_test_logo(target_path: Path) -> None:
    img = Image.new("RGBA", (120, 120), (99, 102, 241, 220))
    img.save(target_path, format="PNG")


def _login_client(client: TestClient) -> str:
    resp = client.post(
        "/api/auth/login",
        json={"username": "testadmin", "password": "TestAdmin!Pass123"},
    )
    assert resp.status_code == 200, resp.text
    csrf_token = resp.json()["csrf_token"]
    return csrf_token


def test_1_to_4_sequential_splitting_mathematics():
    # TEST 1: 10-minute (600s) video with 30s clip duration -> exactly 20 clips
    segs_10m = calculate_clip_segments(600.0, 30.0)
    assert len(segs_10m) == 20
    assert segs_10m[0].start_seconds == 0.0
    assert segs_10m[0].end_seconds == 30.0
    assert segs_10m[-1].start_seconds == 570.0
    assert segs_10m[-1].end_seconds == 600.0

    # TEST 2: 10m 15s (615s) video with 30s clip duration -> 20 clips of 30s + 1 final clip of 15s
    segs_10m15 = calculate_clip_segments(615.0, 30.0)
    assert len(segs_10m15) == 21
    for i in range(20):
        assert segs_10m15[i].duration_seconds == 30.0
    assert segs_10m15[20].start_seconds == 600.0
    assert segs_10m15[20].end_seconds == 615.0
    assert segs_10m15[20].duration_seconds == 15.0

    # TEST 3 & TEST 4: No missing or overlapping timestamps, strictly sequential part numbers
    for idx, seg in enumerate(segs_10m15):
        assert seg.part_number == idx + 1
        if idx > 0:
            assert seg.start_seconds == segs_10m15[idx - 1].end_seconds


def test_security_ssrf_and_youtube_url_validation():
    assert extract_youtube_video_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert extract_youtube_video_id("https://youtu.be/dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert extract_youtube_video_id("https://youtube.com/shorts/dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert extract_youtube_video_id("https://evil.com/watch?v=dQw4w9WgXcQ") is None
    assert extract_youtube_video_id("not-a-url") is None

    ok, _ = is_safe_public_url("http://127.0.0.1:8000/secret")
    assert not ok
    ok, _ = is_safe_public_url("http://169.254.169.254/latest/meta-data/")
    assert not ok
    ok, _ = is_safe_public_url("file:///etc/passwd")
    assert not ok


def test_10_unauthorized_access_blocked():
    with TestClient(app) as client:
        assert client.get("/api/dashboard/summary").status_code == 401
        assert client.get("/api/projects").status_code == 401
        assert client.get("/api/clips").status_code == 401
        assert client.get("/api/settings").status_code == 401

        # Authenticated cookie WITHOUT CSRF header must be blocked on mutations
        _login_client(client)
        resp_no_csrf = client.post("/api/projects", json={"title": "Should Fail"})
        assert resp_no_csrf.status_code == 403


def test_11_unavailable_source_honest_error_no_fake_clips():
    with TestClient(app) as client:
        csrf = _login_client(client)
        headers = {"X-CSRF-Token": csrf}

        # Invalid YouTube link returns valid=False cleanly
        yt_resp = client.post("/api/youtube/fetch", json={"url": "https://invalid.example.com/foo"}, headers=headers)
        assert yt_resp.status_code == 200
        assert yt_resp.json()["valid"] is False

        # Create project without authorized media file
        proj_resp = client.post(
            "/api/projects",
            json={"title": "No Media Project", "youtube_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"},
            headers=headers,
        )
        assert proj_resp.status_code == 201
        pid = proj_resp.json()["id"]

        # Attempt to START processing without authorized source -> must refuse honestly (422)
        start_resp = client.post(f"/api/projects/{pid}/start", headers=headers)
        assert start_resp.status_code == 422
        assert "authorized media file" in start_resp.json()["detail"].lower()

        # Verify 0 fake clips created
        clips_resp = client.get(f"/api/clips?project_id={pid}")
        assert clips_resp.status_code == 200
        assert len(clips_resp.json()["clips"]) == 0


def test_end_to_end_ffmpeg_splitting_overlays_download_share_resume_and_persistence():
    sample_video = _TEST_TMP / "sample_25s.mp4"
    sample_logo = _TEST_TMP / "brand_logo.png"
    _synthesize_test_video(sample_video, duration_seconds=25)
    _create_test_logo(sample_logo)

    with TestClient(app) as client:
        csrf = _login_client(client)
        headers = {"X-CSRF-Token": csrf}

        # Upload logo
        with open(sample_logo, "rb") as lf:
            logo_resp = client.post("/api/logos", files={"file": ("brand_logo.png", lf, "image/png")}, headers=headers)
        assert logo_resp.status_code == 200, logo_resp.text
        logo_id = logo_resp.json()["id"]

        # Create project: 25s video split into 10s parts -> 3 clips (10s, 10s, 5s), 9:16 720p, logo + text enabled
        proj_resp = client.post(
            "/api/projects",
            json={
                "title": "E2E Sequential Clip Test",
                "clip_duration_seconds": 10,
                "aspect_ratio": "9:16",
                "resolution": "720p",
                "quality": "compact",
                "crop_position": "center",
                "overlay": {
                    "logo_enabled": True,
                    "logo_asset_id": logo_id,
                    "logo_position": "top-right",
                    "logo_size_percent": 15,
                    "logo_opacity": 0.9,
                    "text_enabled": True,
                    "text_content": "AI CLIP STUDIO TEST",
                    "font_family": "DejaVu Sans",
                    "font_size": 36,
                    "font_color": "#FFFFFF",
                    "background_color": "#000000",
                    "background_opacity": 0.5,
                    "text_align": "center",
                    "text_position": "bottom",
                    "text_outline": True,
                    "text_shadow": True,
                    "top_text_enabled": True,
                    "top_text_content": "TOP HEADER MESSAGE",
                    "bottom_text_enabled": True,
                    "bottom_text_content": "BOTTOM FOOTER MESSAGE",
                },
            },
            headers=headers,
        )
        assert proj_resp.status_code == 201, proj_resp.text
        pid = proj_resp.json()["id"]

        # Upload authorized source video
        with open(sample_video, "rb") as vf:
            up_resp = client.post(
                f"/api/projects/{pid}/upload-source",
                data={"rights_attested": "true"},
                files={"file": ("sample_25s.mp4", vf, "video/mp4")},
                headers=headers,
            )
        assert up_resp.status_code == 200, up_resp.text
        assert up_resp.json()["expected_clip_count"] == 3
        assert up_resp.json()["video_source"]["authorization_status"] == "authorized"

        # Start processing job
        start_resp = client.post(f"/api/projects/{pid}/start", headers=headers)
        assert start_resp.status_code == 200, start_resp.text
        job_id = start_resp.json()["job_id"]

        # Poll until job finishes
        for _ in range(90):
            j_resp = client.get(f"/api/jobs/{job_id}")
            assert j_resp.status_code == 200
            status_val = j_resp.json()["status"]
            if status_val in ("completed", "failed"):
                break
            time.sleep(0.5)

        final_job = client.get(f"/api/jobs/{job_id}").json()
        assert final_job["status"] == "completed", final_job
        assert final_job["completed_clips"] == 3

        # Verify generated clips in DB & storage
        clips_resp = client.get(f"/api/clips?project_id={pid}&sort_by=part_number&sort_dir=asc")
        assert clips_resp.status_code == 200
        clips = clips_resp.json()["clips"]
        assert len(clips) == 3

        # Verify sequential timestamps, part numbers, and actual FFmpeg output dimensions/durations (TESTS 2, 3, 4, 5)
        storage = get_storage()
        expected_windows = [(0.0, 10.0, 10.0), (10.0, 20.0, 10.0), (20.0, 25.0, 5.0)]
        for idx, clip in enumerate(clips):
            exp_s, exp_e, exp_d = expected_windows[idx]
            assert clip["part_number"] == idx + 1
            assert abs(clip["start_seconds"] - exp_s) < 0.1
            assert abs(clip["end_seconds"] - exp_e) < 0.1
            assert abs(clip["duration_seconds"] - exp_d) < 0.1
            local_mp4 = storage.resolve_local_path(clip["storage_key"])
            assert local_mp4.is_file()
            out_probe = probe_media(local_mp4)
            assert out_probe.width == 720
            assert out_probe.height == 1280
            assert abs(out_probe.duration_seconds - exp_d) < 0.6

        # TEST 6: Download clip 1 -> must NOT delete clip 1 or clips 2/3
        dl_resp = client.get(f"/api/clips/{clips[0]['id']}/download")
        assert dl_resp.status_code == 200
        assert len(dl_resp.content) > 1000
        assert "attachment" in dl_resp.headers.get("content-disposition", "").lower()

        # TEST 7: Share clip 2 -> must NOT delete any clip and must NOT auto-mark Published
        sh_resp = client.post(
            f"/api/clips/{clips[1]['id']}/share",
            json={"platform": "Instagram Reels"},
            headers=headers,
        )
        assert sh_resp.status_code == 200
        assert sh_resp.json()["publishing_status"] == "Shared"

        # Signed stream link works without cookies
        rel_stream = sh_resp.json()["relative_stream_url"]
        with TestClient(app) as anon_client:
            stream_resp = anon_client.get(rel_stream)
            assert stream_resp.status_code == 200
            assert len(stream_resp.content) > 1000

        # Verify all 3 clips still exist and remain permanently saved (TESTS 6, 7, 8)
        clips_after = client.get(f"/api/clips?project_id={pid}").json()["clips"]
        assert len(clips_after) == 3
        for c in clips_after:
            assert storage.exists(c["storage_key"])

        # Verify Dashboard stats match real DB records
        dash = client.get("/api/dashboard/summary").json()["stats"]
        assert dash["total_generated_clips"] >= 3
        assert dash["total_downloaded_clips"] >= 1
        assert dash["total_saved_clips"] >= 3

        # TEST 12: Simulate interrupted processing on part 3 and recover via resume
        with SessionLocal() as db:
            part3_row = db.get(GeneratedClip, clips[2]["id"])
            db.delete(part3_row)
            job_row = db.get(ProcessingJob, job_id)
            job_row.status = "processing"
            job_row.completed_clips = 2
            job_row.last_completed_part = 2
            job_row.current_part = 3
            job_row.completed_at = None
            proj_row = db.get(Project, pid)
            proj_row.status = "processing"
            db.commit()

        # Backend restart recovery marks stale running jobs as 'interrupted' without touching parts 1 & 2
        interrupted_count = mark_stale_jobs_interrupted()
        assert interrupted_count >= 1
        assert len(client.get(f"/api/clips?project_id={pid}").json()["clips"]) == 2

        # Resume job and verify it regenerates part 3 without duplicating parts 1 & 2
        res_resp = client.post(f"/api/jobs/{job_id}/resume", headers=headers)
        assert res_resp.status_code == 200
        for _ in range(90):
            j_resp = client.get(f"/api/jobs/{job_id}").json()
            if j_resp["status"] in ("completed", "failed"):
                break
            time.sleep(0.5)
        assert client.get(f"/api/jobs/{job_id}").json()["status"] == "completed"
        assert len(client.get(f"/api/clips?project_id={pid}").json()["clips"]) == 3

        # Backup & Storage Integrity Verification
        with SessionLocal() as db:
            integrity = run_integrity_verification(db)
            assert integrity["issues_count"] == 0
            assert integrity["verified"] >= 3
            backup_log = create_backup_snapshot(db)
            assert backup_log.status == "completed"
            assert Path(backup_log.target_path, "manifest.json").is_file()

        # Verify Folder ZIP Download (contains all 3 sequential MP4s in one folder archive)
        import io, zipfile

        zip_resp = client.get(f"/api/projects/{pid}/download-zip")
        assert zip_resp.status_code == 200
        with zipfile.ZipFile(io.BytesIO(zip_resp.content)) as zf:
            names = zf.namelist()
            assert len(names) == 3
            assert any("Part_01.mp4" in n for n in names)
            assert any("Part_02.mp4" in n for n in names)
            assert any("Part_03.mp4" in n for n in names)

        # Verify Explicit Folder Deletion requires confirm=true, then cleans up project & files
        del_no_confirm = client.delete(f"/api/projects/{pid}", headers=headers)
        assert del_no_confirm.status_code == 400

        del_ok = client.delete(f"/api/projects/{pid}?confirm=true", headers=headers)
        assert del_ok.status_code == 200
        assert client.get(f"/api/projects/{pid}").status_code == 404
        assert len(client.get(f"/api/clips?project_id={pid}").json()["clips"]) == 0
