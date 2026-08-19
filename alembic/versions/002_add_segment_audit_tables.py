"""Add segment and segment_downloads registry tables

Revision ID: 002_add_segment_audit_tables
Revises: 001_add_flow_analysis_columns
Create Date: 2026-08-06 10:15:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = '002_add_segment_audit_tables'
down_revision: Union[str, None] = '001_add_flow_analysis_columns'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Create segments table
    op.execute("""
    CREATE TABLE IF NOT EXISTS segments (
        id SERIAL PRIMARY KEY,
        segment_id VARCHAR(255) UNIQUE NOT NULL,
        api_name VARCHAR(255) UNIQUE NOT NULL,
        label VARCHAR(255) NOT NULL,
        target_dmo VARCHAR(255) DEFAULT 'UnifiedIndividual__dlm',
        total_member_count INTEGER DEFAULT 0,
        status VARCHAR(50) DEFAULT 'Active',
        org_url VARCHAR(255),
        summary_markdown TEXT,
        mermaid_code TEXT,
        storage_path VARCHAR(500),
        ci_storage_path VARCHAR(500),
        dmo_storage_path VARCHAR(500),
        ir_storage_path VARCHAR(500),
        is_analyzed BOOLEAN DEFAULT FALSE,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP
    );
    """)

    # 2. Create segment_downloads table
    op.execute("""
    CREATE TABLE IF NOT EXISTS segment_downloads (
        id SERIAL PRIMARY KEY,
        segment_api_name VARCHAR(255) NOT NULL,
        downloaded_at TIMESTAMP WITH TIME ZONE DEFAULT CURRENT_TIMESTAMP,
        model_used VARCHAR(100) DEFAULT 'gemini-2.0-flash',
        pdf_size_bytes INTEGER DEFAULT 0,
        processing_ms INTEGER DEFAULT 0,
        user_id INTEGER REFERENCES users(id) ON DELETE CASCADE
    );
    """)

    # 3. Create indices
    op.execute("CREATE INDEX IF NOT EXISTS ix_segments_api_name ON segments (api_name);")
    op.execute("CREATE INDEX IF NOT EXISTS ix_segment_downloads_api_name ON segment_downloads (segment_api_name);")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS segment_downloads;")
    op.execute("DROP TABLE IF EXISTS segments;")
