from typing import Optional
from fastapi import APIRouter, Depends, Query, Header, HTTPException, Response
from sqlalchemy.ext.asyncio import AsyncSession
from pathlib import Path

from app.core.logging import logger
from app.db.database import get_db
from app.db.repository import SegmentRepository
from app.db.models import User
from app.api.routes.auth import get_current_user
from app.salesforce.client import sf_client
from app.ai.segment_analyzer import segment_analyzer
from app.storage.segment_md_storage import segment_md_storage
from app.api.models.responses import (
    SegmentListResponse,
    SegmentItem,
    SegmentAnalysisResponse,
    SegmentStatusResponse,
    SubReportResponse
)

router = APIRouter(prefix="/segments", tags=["Data Cloud Segment Audit"])


async def _ensure_sf_authenticated(db: AsyncSession, user_id: int, x_salesforce_token: Optional[str] = None):
    """Authenticate SalesforceClient via explicit Bearer Token Header or DB-stored credentials."""
    if x_salesforce_token:
        sf_client.set_bearer_token(x_salesforce_token)
    else:
        await sf_client.authenticate_from_db(db, user_id)


@router.get("", response_model=SegmentListResponse)
async def list_segments(
    status: str = Query("all", description="Filter segments by status: active, inactive, or all"),
    x_salesforce_token: Optional[str] = Header(None, alias="X-Salesforce-Token"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    List all Salesforce Data Cloud segments and merge download/analysis metadata from database.
    """
    await _ensure_sf_authenticated(db, current_user.id, x_salesforce_token)

    sf_segments = await sf_client.list_segments(status_filter=status)

    segment_repo = SegmentRepository(db)
    await segment_repo.bulk_upsert_segments(sf_segments)

    statuses = await segment_repo.get_all_segment_statuses()
    org_url = sf_client.instance_url or ""

    segment_items = []
    for s in sf_segments:
        api_name = s["api_name"]
        st = statuses.get(api_name, {})
        segment_items.append(SegmentItem(
            segment_id=s.get("segment_id") or api_name,
            api_name=api_name,

            label=s["label"],
            target_dmo=s.get("target_dmo", "UnifiedIndividual__dlm"),
            total_member_count=s.get("total_member_count", 0),
            status=s["status"],
            downloaded=st.get("downloaded", False),
            is_analyzed=st.get("is_analyzed", False),
            org_url=st.get("org_url") or org_url,
            download_count=st.get("download_count", 0),
            last_downloaded_at=st.get("last_downloaded_at")
        ))

    return SegmentListResponse(total=len(segment_items), segments=segment_items)


@router.post("/{segment_api_name}/analyze", response_model=SegmentAnalysisResponse)
async def analyze_segment(
    segment_api_name: str,
    x_salesforce_token: Optional[str] = Header(None, alias="X-Salesforce-Token"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Triggers the 4-stage Data Cloud Segment Audit pipeline:
    Executes CI, DMO/DLO, and Identity Resolution sub-reports in parallel,
    followed by Agentic Loop Mermaid validation and Master Report synthesis.

    Optimized for cost efficiency: Reuses existing .md report bundles (from local disk or Cloudflare R2)
    without calling LLM if already generated.
    """
    await _ensure_sf_authenticated(db, current_user.id, x_salesforce_token)
    org_url = sf_client.instance_url or "https://login.salesforce.com"

    segment_repo = SegmentRepository(db)

    # 1. Check if .md documentation bundle has already been made (on local disk or restored from Cloudflare R2)
    cached_bundle = segment_md_storage.load_segment_bundle(segment_api_name)
    if cached_bundle and cached_bundle.get("summary_markdown"):
        logger.info(f"Cache HIT for data segment '{segment_api_name}'. Reusing existing .md documentation bundle to save LLM token costs.")

        # Ensure DB status is synced and marked analyzed
        await segment_repo.save_analysis(
            segment_api_name=segment_api_name,
            org_url=cached_bundle.get("org_url") or org_url,
            summary_markdown=cached_bundle["summary_markdown"],
            mermaid_code=cached_bundle["mermaid_code"],
            storage_path=cached_bundle["storage_path"],
            ci_storage_path=str(Path(cached_bundle["storage_path"]).parent / "ci.md") if cached_bundle.get("ci_content") else None,
            dmo_storage_path=str(Path(cached_bundle["storage_path"]).parent / "dmo.md") if cached_bundle.get("dmo_content") else None,
            ir_storage_path=str(Path(cached_bundle["storage_path"]).parent / "ir.md") if cached_bundle.get("ir_content") else None,
        )

        return SegmentAnalysisResponse(
            segment_api_name=segment_api_name,
            segment_label=cached_bundle.get("segment_label", segment_api_name),
            target_dmo=cached_bundle.get("target_dmo", "UnifiedIndividual__dlm"),
            org_url=cached_bundle.get("org_url") or org_url,
            summary_markdown=cached_bundle["summary_markdown"],
            mermaid_diagram=cached_bundle["mermaid_diagram"],
            mermaid_code=cached_bundle["mermaid_code"],
            key_insights=cached_bundle.get("key_insights", []),
            sample_rows=[],
            is_cached=True,
            storage_path=cached_bundle["storage_path"],
            ci_file_path=str(Path(cached_bundle["storage_path"]).parent / "ci.md") if cached_bundle.get("ci_content") else None,
            dmo_file_path=str(Path(cached_bundle["storage_path"]).parent / "dmo.md") if cached_bundle.get("dmo_content") else None,
            ir_file_path=str(Path(cached_bundle["storage_path"]).parent / "ir.md") if cached_bundle.get("ir_content") else None,
        )

    # 2. If .md has NOT been made, run Data Cloud Segment Audit pipeline to analyze and create it
    logger.info(f"Cache MISS for data segment '{segment_api_name}'. Running LLM analysis pipeline to generate .md documentation...")
    result = await segment_analyzer.analyze_segment(segment_api_name, org_url=org_url)

    # 3. Save analysis state to database
    await segment_repo.save_analysis(
        segment_api_name=segment_api_name,
        org_url=org_url,
        summary_markdown=result["summary_markdown"],
        mermaid_code=result["mermaid_code"],
        storage_path=result["storage_path"],
        ci_storage_path=result.get("ci_file_path"),
        dmo_storage_path=result.get("dmo_file_path"),
        ir_storage_path=result.get("ir_file_path")
    )

    return SegmentAnalysisResponse(
        segment_api_name=segment_api_name,
        segment_label=result["segment_label"],
        target_dmo=result["target_dmo"],
        org_url=org_url,
        summary_markdown=result["summary_markdown"],
        mermaid_diagram=result["mermaid_code"],
        mermaid_code=result["mermaid_code"],
        key_insights=result["key_insights"],
        sample_rows=result["sample_rows"],
        is_cached=False,
        storage_path=result["storage_path"],
        ci_file_path=result.get("ci_file_path"),
        dmo_file_path=result.get("dmo_file_path"),
        ir_file_path=result.get("ir_file_path")
    )


@router.get("/{segment_api_name}", response_model=SegmentStatusResponse)
async def get_segment_status(
    segment_api_name: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Get audit status and download metrics for a specific segment.
    """
    segment_repo = SegmentRepository(db)
    status_dict = await segment_repo.get_segment_status(segment_api_name)
    return SegmentStatusResponse(**status_dict)


@router.get("/{segment_api_name}/sub-reports/{report_type}", response_model=SubReportResponse)
async def get_sub_report(
    segment_api_name: str,
    report_type: str,  # 'ci', 'dmo', or 'ir'
    current_user: User = Depends(get_current_user)
):
    """
    Retrieve an individual sub-report (.md) file content (Calculated Insights, DMO/DLO, or Identity Resolution).
    If local file is missing, attempts to restore sub-report files from Cloudflare R2.
    """
    if report_type.lower() not in ["ci", "dmo", "ir"]:
        raise HTTPException(status_code=400, detail="Invalid sub-report type. Must be 'ci', 'dmo', or 'ir'.")

    target_file = Path("storage/segments") / segment_api_name / f"{report_type.lower()}.md"
    if not target_file.exists():
        # Try restoring sub-reports from Cloudflare R2 bucket
        segment_md_storage.load_segment_bundle(segment_api_name)

    if not target_file.exists():
        raise HTTPException(status_code=404, detail=f"Sub-report '{report_type}' not found for segment '{segment_api_name}'. Ensure segment is analyzed first.")

    with open(target_file, "r", encoding="utf-8") as f:
        content = f.read()

    return SubReportResponse(
        segment_api_name=segment_api_name,
        report_type=report_type.lower(),
        content=content
    )


from fastapi import Query
from app.pdf.segment_pdf_generator import segment_pdf_generator
from app.storage.segment_md_storage import segment_md_storage


@router.get("/{segment_api_name}/download")
async def download_segment_report(
    segment_api_name: str,
    format: str = Query("pdf", description="Download format: 'pdf' or 'markdown'"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Download master segment audit report as a print-ready PDF document
    (including embedded Mermaid diagram images & sub-reports) or Markdown bundle.
    """
    bundle = segment_md_storage.load_segment_bundle(segment_api_name)
    if not bundle:
        raise HTTPException(status_code=404, detail=f"Segment report for '{segment_api_name}' not found. Please analyze first.")

    format_clean = format.lower().strip()
    if format_clean == "markdown" or format_clean == "md":
        content = bundle.get("summary_markdown", "")
        segment_repo = SegmentRepository(db)
        await segment_repo.record_download(
            segment_api_name=segment_api_name,
            model_used="gemini-2.0-flash",
            pdf_size_bytes=len(content.encode("utf-8")),
            processing_ms=120,
            user_id=current_user.id
        )
        return Response(
            content=content,
            media_type="text/markdown",
            headers={
                "Content-Disposition": f'attachment; filename="{segment_api_name}_audit_report.md"'
            }
        )

    # Generate styled PDF report (default)
    pdf_bytes = await segment_pdf_generator.generate_segment_pdf(
        segment_api_name=segment_api_name,
        segment_label=bundle.get("segment_label", segment_api_name),
        target_dmo=bundle.get("target_dmo", "UnifiedIndividual__dlm"),
        org_url=bundle.get("org_url", ""),
        summary_markdown=bundle.get("summary_markdown", ""),
        mermaid_code=bundle.get("mermaid_code", ""),
        key_insights=bundle.get("key_insights", []),
        ci_content=bundle.get("ci_content"),
        dmo_content=bundle.get("dmo_content"),
        ir_content=bundle.get("ir_content")
    )

    # Upload generated PDF to Cloudflare R2 Bucket
    from app.storage.r2_storage import r2_storage
    r2_storage.upload_content(pdf_bytes, f"segments/{segment_api_name}/segment_audit.pdf", content_type="application/pdf")

    segment_repo = SegmentRepository(db)
    await segment_repo.record_download(
        segment_api_name=segment_api_name,
        model_used="gemini-2.0-flash",
        pdf_size_bytes=len(pdf_bytes),
        processing_ms=1500,
        user_id=current_user.id
    )


    is_pdf_bytes = pdf_bytes.startswith(b"%PDF")
    media_type = "application/pdf" if is_pdf_bytes else "text/html"
    file_ext = "pdf" if is_pdf_bytes else "html"

    return Response(
        content=pdf_bytes,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{segment_api_name}_audit_report.{file_ext}"'
        }
    )

