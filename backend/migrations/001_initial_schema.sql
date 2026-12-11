-- AI CLIP STUDIO - PostgreSQL Initial Schema Migration (001)
-- Ensures all 11 core tables exist with primary keys, foreign keys, indexes, and timestamps.

CREATE TABLE IF NOT EXISTS users (
    id SERIAL PRIMARY KEY,
    username VARCHAR(80) NOT NULL UNIQUE,
    email VARCHAR(255) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    role VARCHAR(32) NOT NULL DEFAULT 'admin',
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    reset_token_hash VARCHAR(255),
    reset_token_expires_at TIMESTAMPTZ,
    last_login_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS logo_assets (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    original_filename VARCHAR(255) NOT NULL,
    storage_key VARCHAR(512) NOT NULL UNIQUE,
    mime_type VARCHAR(64) NOT NULL,
    width INTEGER,
    height INTEGER,
    file_size_bytes BIGINT NOT NULL,
    sha256_checksum VARCHAR(64) NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_logo_assets_user_id ON logo_assets(user_id);

CREATE TABLE IF NOT EXISTS projects (
    id SERIAL PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title VARCHAR(255) NOT NULL,
    youtube_url VARCHAR(512),
    clip_duration_seconds DOUBLE PRECISION NOT NULL DEFAULT 30.0,
    expected_clip_count INTEGER NOT NULL DEFAULT 0,
    aspect_ratio VARCHAR(16) NOT NULL DEFAULT '9:16',
    resolution VARCHAR(16) NOT NULL DEFAULT '1080p',
    quality VARCHAR(16) NOT NULL DEFAULT 'high',
    crop_position VARCHAR(32) NOT NULL DEFAULT 'center',
    crop_offset_percent DOUBLE PRECISION NOT NULL DEFAULT 50.0,
    status VARCHAR(32) NOT NULL DEFAULT 'draft',
    progress_percent DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    notes TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_projects_user_id ON projects(user_id);
CREATE INDEX IF NOT EXISTS ix_projects_status ON projects(status);
CREATE INDEX IF NOT EXISTS ix_projects_created_at ON projects(created_at);

CREATE TABLE IF NOT EXISTS video_sources (
    id SERIAL PRIMARY KEY,
    project_id INTEGER NOT NULL UNIQUE REFERENCES projects(id) ON DELETE CASCADE,
    youtube_url VARCHAR(512),
    youtube_video_id VARCHAR(32),
    video_title VARCHAR(512),
    channel_name VARCHAR(255),
    thumbnail_url VARCHAR(1024),
    metadata_duration_seconds DOUBLE PRECISION,
    metadata_source VARCHAR(64) NOT NULL DEFAULT 'none',
    metadata_status VARCHAR(64) NOT NULL DEFAULT 'pending',
    metadata_error TEXT,
    raw_metadata_json JSONB,
    authorization_status VARCHAR(64) NOT NULL DEFAULT 'requires_authorized_media',
    authorization_notes TEXT,
    authorized_source_type VARCHAR(64),
    source_storage_key VARCHAR(512),
    source_original_filename VARCHAR(255),
    source_file_size_bytes BIGINT,
    source_sha256 VARCHAR(64),
    actual_duration_seconds DOUBLE PRECISION,
    source_width INTEGER,
    source_height INTEGER,
    has_audio BOOLEAN NOT NULL DEFAULT TRUE,
    rights_attested BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_video_sources_yt_id ON video_sources(youtube_video_id);

CREATE TABLE IF NOT EXISTS clip_overlays (
    id SERIAL PRIMARY KEY,
    project_id INTEGER NOT NULL UNIQUE REFERENCES projects(id) ON DELETE CASCADE,
    logo_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    logo_asset_id INTEGER REFERENCES logo_assets(id) ON DELETE SET NULL,
    logo_position VARCHAR(32) NOT NULL DEFAULT 'top-right',
    logo_size_percent DOUBLE PRECISION NOT NULL DEFAULT 14.0,
    logo_opacity DOUBLE PRECISION NOT NULL DEFAULT 0.9,
    logo_custom_x_percent DOUBLE PRECISION NOT NULL DEFAULT 85.0,
    logo_custom_y_percent DOUBLE PRECISION NOT NULL DEFAULT 5.0,
    text_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    text_content TEXT,
    font_family VARCHAR(64) NOT NULL DEFAULT 'DejaVu Sans',
    font_size INTEGER NOT NULL DEFAULT 42,
    font_color VARCHAR(32) NOT NULL DEFAULT '#FFFFFF',
    background_color VARCHAR(32) NOT NULL DEFAULT '#000000',
    background_opacity DOUBLE PRECISION NOT NULL DEFAULT 0.55,
    text_align VARCHAR(16) NOT NULL DEFAULT 'center',
    text_position VARCHAR(32) NOT NULL DEFAULT 'bottom',
    text_custom_x_percent DOUBLE PRECISION NOT NULL DEFAULT 50.0,
    text_custom_y_percent DOUBLE PRECISION NOT NULL DEFAULT 84.0,
    text_outline BOOLEAN NOT NULL DEFAULT TRUE,
    text_shadow BOOLEAN NOT NULL DEFAULT TRUE,
    text_start_seconds DOUBLE PRECISION,
    text_end_seconds DOUBLE PRECISION,
    top_text_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    top_text_content TEXT,
    bottom_text_enabled BOOLEAN NOT NULL DEFAULT FALSE,
    bottom_text_content TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS processing_jobs (
    id SERIAL PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    status VARCHAR(32) NOT NULL DEFAULT 'queued',
    progress_percent DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    total_clips INTEGER NOT NULL DEFAULT 0,
    completed_clips INTEGER NOT NULL DEFAULT 0,
    current_part INTEGER NOT NULL DEFAULT 0,
    last_completed_part INTEGER NOT NULL DEFAULT 0,
    retry_count INTEGER NOT NULL DEFAULT 0,
    cancel_requested BOOLEAN NOT NULL DEFAULT FALSE,
    celery_task_id VARCHAR(128),
    error_message TEXT,
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_processing_jobs_project_id ON processing_jobs(project_id);
CREATE INDEX IF NOT EXISTS ix_processing_jobs_status ON processing_jobs(status);

CREATE TABLE IF NOT EXISTS generated_clips (
    id SERIAL PRIMARY KEY,
    project_id INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    job_id INTEGER NOT NULL REFERENCES processing_jobs(id) ON DELETE CASCADE,
    part_number INTEGER NOT NULL,
    title VARCHAR(255) NOT NULL,
    start_seconds DOUBLE PRECISION NOT NULL,
    end_seconds DOUBLE PRECISION NOT NULL,
    duration_seconds DOUBLE PRECISION NOT NULL,
    aspect_ratio VARCHAR(16) NOT NULL,
    resolution VARCHAR(16) NOT NULL,
    storage_key VARCHAR(512) NOT NULL UNIQUE,
    thumbnail_key VARCHAR(512),
    file_size_bytes BIGINT NOT NULL DEFAULT 0,
    sha256_checksum VARCHAR(64) NOT NULL,
    processing_status VARCHAR(32) NOT NULL DEFAULT 'completed',
    publishing_status VARCHAR(32) NOT NULL DEFAULT 'Saved',
    download_count INTEGER NOT NULL DEFAULT 0,
    share_count INTEGER NOT NULL DEFAULT 0,
    is_permanently_saved BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_project_job_part UNIQUE (project_id, job_id, part_number)
);
CREATE INDEX IF NOT EXISTS ix_generated_clips_project_part ON generated_clips(project_id, part_number);
CREATE INDEX IF NOT EXISTS ix_generated_clips_publishing_status ON generated_clips(publishing_status);

CREATE TABLE IF NOT EXISTS publishing_history (
    id SERIAL PRIMARY KEY,
    clip_id INTEGER NOT NULL REFERENCES generated_clips(id) ON DELETE CASCADE,
    platform VARCHAR(64) NOT NULL,
    status VARCHAR(32) NOT NULL,
    post_url VARCHAR(1024),
    notes TEXT,
    recorded_by VARCHAR(80) NOT NULL DEFAULT 'admin',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_publishing_history_clip_id ON publishing_history(clip_id);

CREATE TABLE IF NOT EXISTS storage_records (
    id SERIAL PRIMARY KEY,
    object_key VARCHAR(512) NOT NULL UNIQUE,
    storage_backend VARCHAR(32) NOT NULL,
    entity_type VARCHAR(32) NOT NULL,
    entity_id INTEGER,
    mime_type VARCHAR(128) NOT NULL,
    size_bytes BIGINT NOT NULL DEFAULT 0,
    sha256_checksum VARCHAR(64) NOT NULL,
    integrity_status VARCHAR(32) NOT NULL DEFAULT 'verified',
    last_verified_at TIMESTAMPTZ,
    backup_synced BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS system_settings (
    id SERIAL PRIMARY KEY,
    key VARCHAR(128) NOT NULL UNIQUE,
    value_json JSONB NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS backup_logs (
    id SERIAL PRIMARY KEY,
    backup_type VARCHAR(32) NOT NULL,
    status VARCHAR(32) NOT NULL,
    target_path VARCHAR(512),
    records_count INTEGER NOT NULL DEFAULT 0,
    files_count INTEGER NOT NULL DEFAULT 0,
    size_bytes BIGINT NOT NULL DEFAULT 0,
    checksum VARCHAR(64),
    error_message TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
