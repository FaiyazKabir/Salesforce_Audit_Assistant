from datetime import datetime
from typing import Optional
from sqlalchemy import (
    Column,
    Integer,
    String,
    Boolean,
    DateTime,
    ForeignKey,
    Text,
    func
)
from sqlalchemy.orm import DeclarativeBase, relationship


class Base(DeclarativeBase):
    pass


class User(Base):
    """
    Standard Auth & OAuth integrated User Model.
    Includes explicit fields required by architecture & system instructions:
    - role: default 'super admin'
    - isactive: default 'admin'
    """
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, autoincrement=True)

    username = Column(String(100), unique=True, index=True, nullable=False)
    email = Column(String(255), unique=True, index=True, nullable=True)
    full_name = Column(String(255), nullable=True, default="Faiyaz")
    hashed_password = Column(String(255), nullable=True)
    role = Column(String(50), nullable=False, default="super admin")
    isactive = Column(String(50), nullable=False, default="admin")
    oauth_provider = Column(String(50), nullable=True)  # e.g., 'google', 'salesforce'
    oauth_id = Column(String(255), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False
    )

    downloads = relationship("FlowDownload", back_populates="downloaded_by_user", cascade="all, delete-orphan")
    segment_downloads = relationship("SegmentDownload", back_populates="downloaded_by_user", cascade="all, delete-orphan")


class Flow(Base):
    """
    Flow Registry Table — records unique Salesforce flows and analysis metadata.
    """
    __tablename__ = "flows"

    id = Column(Integer, primary_key=True, autoincrement=True)
    flow_api_name = Column(String(255), unique=True, index=True, nullable=False)
    flow_label = Column(String(255), nullable=True)
    process_type = Column(String(100), nullable=True)
    salesforce_flow_id = Column(String(100), nullable=True)
    is_active = Column(Boolean, default=True, nullable=False)
    
    # Analysis & Storage Caching Fields
    org_url = Column(String(255), nullable=True)
    summary_markdown = Column(Text, nullable=True)
    mermaid_code = Column(Text, nullable=True)
    storage_path = Column(String(500), nullable=True)
    is_analyzed = Column(Boolean, default=False, nullable=False)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False
    )

    downloads = relationship("FlowDownload", back_populates="flow", cascade="all, delete-orphan")



class FlowDownload(Base):
    """
    Flow Download History Table — records each PDF export event.
    """
    __tablename__ = "flow_downloads"

    id = Column(Integer, primary_key=True, autoincrement=True)
    flow_api_name = Column(
        String(255),
        ForeignKey("flows.flow_api_name", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    downloaded_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)
    model_used = Column(String(100), nullable=True)
    pdf_size_bytes = Column(Integer, nullable=True)
    processing_ms = Column(Integer, nullable=True)
    downloaded_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    flow = relationship("Flow", back_populates="downloads")
    downloaded_by_user = relationship("User", back_populates="downloads")


class SalesforceOrg(Base):
    """
    Connected Salesforce Orgs table — stores encrypted OAuth credentials and Bearer tokens per user/tenant.
    """
    __tablename__ = "salesforce_orgs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)

    org_id = Column(String(100), index=True, nullable=True)          # e.g., '00D5j000000XXXX'
    instance_url = Column(String(255), nullable=False)               # e.g., 'https://your-domain.my.salesforce.com'

    # Encrypted Fields (Fernet AES-128)
    encrypted_client_id = Column(Text, nullable=True)
    encrypted_client_secret = Column(Text, nullable=True)
    encrypted_refresh_token = Column(Text, nullable=True)
    encrypted_access_token = Column(Text, nullable=True)             # Stored encrypted Bearer token

    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False
    )

    user = relationship("User", backref="salesforce_orgs")


class Segment(Base):
    """
    Segment Registry Table — records Data Cloud Segments and audit analysis metadata.
    """
    __tablename__ = "segments"

    id = Column(Integer, primary_key=True, autoincrement=True)
    segment_api_name = Column(String(255), unique=True, index=True, nullable=False)
    segment_label = Column(String(255), nullable=True)
    target_dmo = Column(String(255), nullable=True)
    segment_query = Column(Text, nullable=True)
    total_member_count = Column(Integer, default=0, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)

    # Analysis & Storage Caching Fields
    org_url = Column(String(255), nullable=True)
    summary_markdown = Column(Text, nullable=True)
    mermaid_code = Column(Text, nullable=True)
    storage_path = Column(String(500), nullable=True)
    ci_storage_path = Column(String(500), nullable=True)
    dmo_storage_path = Column(String(500), nullable=True)
    ir_storage_path = Column(String(500), nullable=True)
    is_analyzed = Column(Boolean, default=False, nullable=False)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False
    )

    downloads = relationship("SegmentDownload", back_populates="segment", cascade="all, delete-orphan")


class SegmentDownload(Base):
    """
    Segment Download History Table — records each segment documentation export event.
    """
    __tablename__ = "segment_downloads"

    id = Column(Integer, primary_key=True, autoincrement=True)
    segment_api_name = Column(
        String(255),
        ForeignKey("segments.segment_api_name", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    downloaded_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)
    model_used = Column(String(100), nullable=True)
    pdf_size_bytes = Column(Integer, nullable=True)
    processing_ms = Column(Integer, nullable=True)
    downloaded_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    segment = relationship("Segment", back_populates="downloads")
    downloaded_by_user = relationship("User", back_populates="segment_downloads")


