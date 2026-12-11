# AI CLIP STUDIO

Production-ready AI-powered YouTube & Authorized Video Clipping, Branding, and Permanent Library Management Platform.

## Features

- **Secure Administrator Authentication**: bcrypt password hashing, `HttpOnly` JWT session cookies, CSRF double-submit token protection, login rate limiting, password change, and time-limited recovery token flow.
- **Official YouTube Metadata & Embed System**: Safe YouTube URL validation & ID extraction, official YouTube Data API v3 integration (with official oEmbed fallback), privacy/deletion/region/age-restriction/quota error handling, and embedded `youtube-nocookie.com` preview.
- **Compliant Source Access Layer**: Never bypasses YouTube DRM or access controls. Video clipping starts only when an authorized, legally accessible media file is uploaded or attached from the configured authorized media directory.
- **Automatic Sequential Video Splitting (FFmpeg)**: Divides the full video sequentially from `00:00` to end with `Total Clips = ceil(Duration / ClipDuration)`, preserving exact remaining seconds in the final clip without gaps, overlaps, or drift.
- **Logo & Text Overlay Studio**: Supports PNG/JPG/JPEG/WebP logos (resize, opacity, preset & custom positioning) and `drawtext` text overlays (font family, size, color, background opacity, outline, shadow, alignment, visibility window) with live interactive preview.
- **Multi-Format Export**: H.264 MP4 + AAC audio in `9:16` Vertical, `1:1` Square, or `16:9` Landscape (`720p`, `1080p`, or `original`) without stretching, with adjustable crop framing.
- **Background Processing & Crash Recovery**: Supports Celery + Redis in production/Docker and a persistent thread-pool worker locally, saving each clip transactionally and supporting safe cancel, retry, and resume from the last completed part.
- **Permanent Video Library & Backups**: Generated clips are never auto-expired or deleted upon download or sharing. Includes SHA-256 checksum storage records, integrity verification, and snapshot backups.

## Project Structure

```text
ai-clip-studio/
├── .env.example
├── docker-compose.yml
├── README.md
├── backend/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── alembic.ini
│   ├── alembic/
│   ├── migrations/001_initial_schema.sql
│   ├── app/
│   │   ├── main.py
│   │   ├── core/          # config, security, rate-limiter, SSRF, signed URLs
│   │   ├── db/            # SQLAlchemy models (11 tables), init_db, sessions
│   │   ├── services/      # youtube, video_processor (FFmpeg), storage, backup
│   │   ├── workers/       # Celery app + crash-safe resumable job runner
│   │   └── api/routes/    # auth, dashboard, youtube, projects, jobs, clips, logos, publishing, settings
│   └── tests/             # End-to-end & unit acceptance suite
└── frontend/
    ├── Dockerfile
    ├── package.json
    └── src/
        ├── lib/api.ts
        ├── components/    # AuthContext, AppShell
        └── app/           # /, /login, /clip-maker, /clips, /projects, /publishing, /settings
```

## Quick Start (Local Development)

1. Copy `.env.example` to `.env` in `ai-clip-studio/` and customize secrets and `ADMIN_PASSWORD`.
2. **Backend**:
   ```bash
   cd backend
   python -m pip install -r requirements.txt
   uvicorn app.main:app --host 0.0.0.0 --port 8000
   ```
3. **Frontend**:
   ```bash
   cd frontend
   npm install
   npm run dev
   ```
4. Open `http://localhost:3000` and sign in with your configured `ADMIN_USERNAME` and `ADMIN_PASSWORD`.

## Production Deployment (Docker Compose)

Includes PostgreSQL 16, Redis 7, MinIO (S3-compatible object storage), FastAPI backend, Celery worker, and Next.js frontend:

```bash
cp .env.example .env
# Edit .env with strong secrets, PostgreSQL credentials, and YOUTUBE_API_KEY
docker compose up -d --build
```

Apply SQL migration if provisioning an external PostgreSQL database manually:
```bash
psql "$DATABASE_URL" -f backend/migrations/001_initial_schema.sql
```

## Running Tests

```bash
cd backend
python -m pytest -v tests/test_ai_clip_studio.py
```
