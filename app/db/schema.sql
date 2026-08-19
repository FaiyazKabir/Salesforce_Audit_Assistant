-- ============================================================
-- SCHEMA: flow_documenter
-- Database: Neon PostgreSQL (serverless) / Standard PostgreSQL
-- ============================================================

SET timezone = 'UTC';

-- ── Table: users ─────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS users (
    id                   SERIAL PRIMARY KEY,
    username             VARCHAR(100) UNIQUE NOT NULL,
    email                VARCHAR(255) UNIQUE,
    full_name            VARCHAR(255) DEFAULT 'Faiyaz',
    hashed_password      VARCHAR(255),
    role                 VARCHAR(50) NOT NULL DEFAULT 'super admin',
    isactive             VARCHAR(50) NOT NULL DEFAULT 'admin',
    oauth_provider       VARCHAR(50),
    oauth_id             VARCHAR(255),
    created_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at           TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_users_username ON users(username);
CREATE INDEX IF NOT EXISTS idx_users_email ON users(email);

-- Seed Faiyaz Super Admin user if not exists
INSERT INTO users (username, email, full_name, role, isactive)
VALUES ('Faiyaz', 'faiyaz@admin.local', 'Faiyaz', 'super admin', 'admin')
ON CONFLICT (username) DO UPDATE
SET role = 'super admin', isactive = 'admin';

-- ── Table: flows ────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS flows (
    id                   SERIAL PRIMARY KEY,
    flow_api_name        TEXT UNIQUE NOT NULL,
    flow_label           TEXT,
    process_type         TEXT,
    salesforce_flow_id   TEXT,
    is_active            BOOLEAN DEFAULT TRUE,
    created_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at           TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_flows_api_name ON flows(flow_api_name);
CREATE INDEX IF NOT EXISTS idx_flows_is_active ON flows(is_active);

-- Auto-update updated_at on row change
CREATE OR REPLACE FUNCTION update_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS flows_updated_at ON flows;
CREATE TRIGGER flows_updated_at
    BEFORE UPDATE ON flows
    FOR EACH ROW EXECUTE FUNCTION update_updated_at();

-- ── Table: flow_downloads ────────────────────────────────────
CREATE TABLE IF NOT EXISTS flow_downloads (
    id                   SERIAL PRIMARY KEY,
    flow_api_name        TEXT NOT NULL,
    downloaded_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    model_used           TEXT,
    pdf_size_bytes       INT,
    processing_ms        INT,
    downloaded_by_user_id INT REFERENCES users(id) ON DELETE SET NULL,

    CONSTRAINT fk_flow
        FOREIGN KEY (flow_api_name)
        REFERENCES flows(flow_api_name)
        ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_downloads_api_name ON flow_downloads(flow_api_name);
CREATE INDEX IF NOT EXISTS idx_downloads_downloaded_at ON flow_downloads(downloaded_at DESC);

-- ── View: flow_download_summary ──────────────────────────────
CREATE OR REPLACE VIEW flow_download_summary AS
SELECT
    f.flow_api_name,
    f.flow_label,
    f.process_type,
    f.is_active,
    f.salesforce_flow_id,
    COUNT(d.id)::INT                  AS download_count,
    MIN(d.downloaded_at)              AS first_downloaded_at,
    MAX(d.downloaded_at)              AS last_downloaded_at,
    (COUNT(d.id) > 0)                 AS downloaded
FROM flows f
LEFT JOIN flow_downloads d ON f.flow_api_name = d.flow_api_name
GROUP BY
    f.flow_api_name, f.flow_label,
    f.process_type, f.is_active, f.salesforce_flow_id;
