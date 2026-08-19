"""Add flow analysis caching columns

Revision ID: 001_add_flow_analysis_columns
Revises: 
Create Date: 2026-08-06 00:00:00.000000

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = '001_add_flow_analysis_columns'
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Add analysis & storage caching columns to flows table safely
    conn = op.get_bind()
    
    # Use IF NOT EXISTS for postgres compatibility
    op.execute("ALTER TABLE flows ADD COLUMN IF NOT EXISTS org_url VARCHAR(255);")
    op.execute("ALTER TABLE flows ADD COLUMN IF NOT EXISTS summary_markdown TEXT;")
    op.execute("ALTER TABLE flows ADD COLUMN IF NOT EXISTS mermaid_code TEXT;")
    op.execute("ALTER TABLE flows ADD COLUMN IF NOT EXISTS storage_path VARCHAR(500);")
    op.execute("ALTER TABLE flows ADD COLUMN IF NOT EXISTS is_analyzed BOOLEAN DEFAULT FALSE;")


def downgrade() -> None:
    op.drop_column('flows', 'is_analyzed')
    op.drop_column('flows', 'storage_path')
    op.drop_column('flows', 'mermaid_code')
    op.drop_column('flows', 'summary_markdown')
    op.drop_column('flows', 'org_url')
