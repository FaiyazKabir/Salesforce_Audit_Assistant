from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, Field


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in_minutes: int


class UserResponse(BaseModel):
    id: int
    username: str
    email: Optional[str] = None
    full_name: Optional[str] = None
    role: str = Field(default="super admin", description="User role in the system")
    isactive: str = Field(default="admin", description="Active/Admin status indicator")
    oauth_provider: Optional[str] = None
    created_at: datetime

    class Config:
        from_attributes = True


class FlowItem(BaseModel):
    flow_id: str
    api_name: str
    label: str
    process_type: str
    status: str
    downloaded: bool = False
    is_analyzed: bool = False
    org_url: Optional[str] = None
    download_count: int = 0
    last_downloaded_at: Optional[datetime] = None


class FlowListResponse(BaseModel):
    total: int
    flows: List[FlowItem]


class FlowAnalysisResponse(BaseModel):
    flow_api_name: str
    summary_markdown: str
    mermaid_diagram: str
    mermaid_code: Optional[str] = None
    key_steps: List[str]
    org_url: Optional[str] = None
    is_cached: bool = False
    storage_path: Optional[str] = None
    model_used: str
    tokens_used: int
    processing_time_ms: int


class FlowStatusResponse(BaseModel):
    flow_api_name: str
    downloaded: bool
    is_analyzed: bool = False
    org_url: Optional[str] = None
    storage_path: Optional[str] = None
    download_count: int
    first_downloaded_at: Optional[datetime] = None
    last_downloaded_at: Optional[datetime] = None





class HealthResponse(BaseModel):
    status: str = "healthy"
    salesforce_connected: bool
    database_connected: bool
    timestamp: datetime


class SegmentItem(BaseModel):
    segment_id: Optional[str] = None
    api_name: str
    label: str
    target_dmo: str = "UnifiedIndividual__dlm"
    total_member_count: int = 0
    status: str = "Active"
    downloaded: bool = False
    is_analyzed: bool = False
    org_url: Optional[str] = None
    download_count: int = 0
    last_downloaded_at: Optional[datetime] = None



class SegmentListResponse(BaseModel):
    total: int
    segments: List[SegmentItem]


class SegmentAnalysisResponse(BaseModel):
    segment_api_name: str
    segment_label: str
    target_dmo: str
    org_url: Optional[str] = None
    summary_markdown: str
    mermaid_diagram: str
    mermaid_code: Optional[str] = None
    key_insights: List[str]
    sample_rows: List[dict] = []
    is_cached: bool = False
    storage_path: Optional[str] = None
    ci_file_path: Optional[str] = None
    dmo_file_path: Optional[str] = None
    ir_file_path: Optional[str] = None


class SegmentStatusResponse(BaseModel):
    segment_api_name: str
    downloaded: bool
    is_analyzed: bool = False
    org_url: Optional[str] = None
    storage_path: Optional[str] = None
    download_count: int
    first_downloaded_at: Optional[datetime] = None
    last_downloaded_at: Optional[datetime] = None


class SubReportResponse(BaseModel):
    segment_api_name: str
    report_type: str
    content: str

