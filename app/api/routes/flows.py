from typing import Optional
from fastapi import APIRouter, Depends, Query, Header, Response
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import logger
from app.db.database import get_db
from app.db.repository import FlowRepository
from app.db.models import User
from app.api.routes.auth import get_current_user
from app.salesforce.client import sf_client
from app.ai.analyzer import flow_analyzer
from app.pdf.generator import pdf_generator
from app.storage.md_storage import md_storage
from app.api.models.responses import (
    FlowListResponse,
    FlowItem,
    FlowAnalysisResponse,
    FlowStatusResponse,
)

router = APIRouter(prefix="/flows", tags=["Flow Documentation"])


async def _ensure_sf_authenticated(db: AsyncSession, user_id: int, x_salesforce_token: Optional[str] = None):
    """Authenticate SalesforceClient via explicit Bearer Token Header or DB-stored credentials."""
    if x_salesforce_token:
        sf_client.set_bearer_token(x_salesforce_token)
    else:
        await sf_client.authenticate_from_db(db, user_id)


@router.get("", response_model=FlowListResponse)
async def list_flows(
    status: str = Query("all", description="Filter flows by status: active, inactive, or all"),
    x_salesforce_token: Optional[str] = Header(None, alias="X-Salesforce-Token"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    List all Salesforce flows and merge download/analysis metadata from database.
    Protected endpoint: Requires OAuth Bearer authentication.
    """
    # 0. Authenticate Salesforce client from DB or custom header token
    await _ensure_sf_authenticated(db, current_user.id, x_salesforce_token)

    # 1. Fetch flows from Salesforce Tooling API
    sf_flows = await sf_client.list_flows(status_filter=status)

    
    # 2. Bulk upsert flows into database registry
    flow_repo = FlowRepository(db)
    await flow_repo.bulk_upsert_flows(sf_flows)
    
    # 3. Load DB status & analysis metadata
    statuses = await flow_repo.get_all_flow_statuses()

    # 4. Merge Salesforce items with DB stats
    flow_items = []
    org_url = sf_client.instance_url or ""

    for sf_flow in sf_flows:
        api_name = sf_flow["api_name"]
        db_stat = statuses.get(api_name, {})
        flow_items.append(

            FlowItem(
                flow_id=sf_flow["flow_id"],
                api_name=api_name,
                label=sf_flow["label"],
                process_type=sf_flow["process_type"],
                status=sf_flow["status"],
                downloaded=db_stat.get("downloaded", False),
                is_analyzed=db_stat.get("is_analyzed", False),
                org_url=db_stat.get("org_url") or org_url,
                download_count=db_stat.get("download_count", 0),
                last_downloaded_at=db_stat.get("last_downloaded_at")
            )
        )

    return FlowListResponse(total=len(flow_items), flows=flow_items)


@router.post("/{flow_api_name}/analyze", response_model=FlowAnalysisResponse)
async def analyze_flow(
    flow_api_name: str,
    x_salesforce_token: Optional[str] = Header(None, alias="X-Salesforce-Token"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Run 2-Pass Agentic reasoning pipeline on a Salesforce flow XML.
    Checks local storage/DB cache first to avoid redundant LLM calls.
    Saves analysis to local .md file and updates database registry.
    """
    await _ensure_sf_authenticated(db, current_user.id, x_salesforce_token)
    flow_repo = FlowRepository(db)
    org_url = sf_client.instance_url or ""

    # 1. Check local storage / DB cache with explicit 3-condition validation:
    # Condition 1: API name matches requested flow_api_name
    # Condition 2: Org URL matches active Salesforce instance URL
    # Condition 3: Stored .md file exists on disk and is readable
    cached_md = md_storage.load_flow_markdown(flow_api_name)
    db_flow = await flow_repo.get_flow_by_api_name(flow_api_name, org_url=org_url)

    api_name_matches = db_flow is not None and db_flow.flow_api_name == flow_api_name
    org_url_matches = db_flow is not None and db_flow.org_url == org_url and (cached_md and cached_md.get("org_url") == org_url)
    file_exists = cached_md is not None and bool(cached_md.get("storage_path")) and db_flow is not None and db_flow.is_analyzed

    if api_name_matches and org_url_matches and file_exists:
        logger.info(f"Cache HIT for flow '{flow_api_name}' (Org: {org_url}). Using stored .md file.")
        return FlowAnalysisResponse(
            flow_api_name=flow_api_name,
            summary_markdown=cached_md["summary_markdown"],
            mermaid_diagram=cached_md["mermaid_diagram"],
            mermaid_code=cached_md["mermaid_code"],
            key_steps=cached_md["key_steps"],
            org_url=db_flow.org_url or org_url,
            is_cached=True,
            storage_path=cached_md["storage_path"],
            model_used="cached-file-store",
            tokens_used=0,
            processing_time_ms=0
        )

    logger.info(f"Cache MISS for flow '{flow_api_name}' (Org: {org_url}). Triggering 2-Pass LLM analysis pipeline...")

    # 2. Resolve Salesforce Flow definition & XML
    flow_def = await sf_client.get_flow_definition(flow_api_name)
    flow_xml = await sf_client.get_flow_xml(flow_def["flow_id"], flow_api_name=flow_api_name)

    # 3. Perform 2-Pass Agentic AI analysis
    analysis_result = await flow_analyzer.analyze(
        flow_api_name=flow_def["api_name"],
        flow_label=flow_def["label"],
        process_type=flow_def["process_type"],
        flow_xml=flow_xml
    )

    # 4. Save to local .md storage
    storage_path = md_storage.save_flow_markdown(
        flow_api_name=flow_def["api_name"],
        flow_label=flow_def["label"],
        org_url=org_url,
        summary_markdown=analysis_result["summary_markdown"],
        mermaid_code=analysis_result.get("mermaid_code") or analysis_result["mermaid_diagram"],
        key_steps=analysis_result["key_steps"]
    )

    # 5. Save/Update DB registry
    await flow_repo.save_analysis(
        flow_api_name=flow_def["api_name"],
        org_url=org_url,
        summary_markdown=analysis_result["summary_markdown"],
        mermaid_code=analysis_result.get("mermaid_code") or analysis_result["mermaid_diagram"],
        storage_path=storage_path
    )

    return FlowAnalysisResponse(
        flow_api_name=flow_def["api_name"],
        summary_markdown=analysis_result["summary_markdown"],
        mermaid_diagram=analysis_result["mermaid_diagram"],
        mermaid_code=analysis_result.get("mermaid_code") or analysis_result["mermaid_diagram"],
        key_steps=analysis_result["key_steps"],
        org_url=org_url,
        is_cached=False,
        storage_path=storage_path,
        model_used=analysis_result["model_used"],
        tokens_used=analysis_result.get("tokens_used", 0),
        processing_time_ms=analysis_result["processing_time_ms"]
    )


@router.post("/{flow_api_name}/download")
async def download_flow_pdf(
    flow_api_name: str,
    x_salesforce_token: Optional[str] = Header(None, alias="X-Salesforce-Token"),
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Generate and download styled PDF documentation for specified Salesforce flow.
    Uses cached analysis if present, otherwise analyzes and caches locally.
    Records download event in database.
    """
    await _ensure_sf_authenticated(db, current_user.id, x_salesforce_token)
    flow_repo = FlowRepository(db)
    org_url = sf_client.instance_url or ""
    flow_def = await sf_client.get_flow_definition(flow_api_name)


    # 1. Check cached analysis with explicit 3-condition validation
    cached_md = md_storage.load_flow_markdown(flow_api_name)
    db_flow = await flow_repo.get_flow_by_api_name(flow_api_name, org_url=org_url)

    api_name_matches = db_flow is not None and db_flow.flow_api_name == flow_api_name
    org_url_matches = db_flow is not None and db_flow.org_url == org_url and (cached_md and cached_md.get("org_url") == org_url)
    file_exists = cached_md is not None and bool(cached_md.get("storage_path")) and db_flow is not None and db_flow.is_analyzed

    if api_name_matches and org_url_matches and file_exists:
        summary_markdown = cached_md["summary_markdown"]
        mermaid_diagram = cached_md["mermaid_diagram"]
        key_steps = cached_md["key_steps"]
        model_used = "cached-file-store"
        processing_ms = 0
    else:
        # Fetch XML & perform 2-Pass analysis
        flow_xml = await sf_client.get_flow_xml(flow_def["flow_id"], flow_api_name=flow_api_name)
        analysis = await flow_analyzer.analyze(
            flow_api_name=flow_def["api_name"],
            flow_label=flow_def["label"],
            process_type=flow_def["process_type"],
            flow_xml=flow_xml
        )
        summary_markdown = analysis["summary_markdown"]
        mermaid_diagram = analysis["mermaid_diagram"]
        key_steps = analysis["key_steps"]
        model_used = analysis["model_used"]
        processing_ms = analysis["processing_time_ms"]

        # Cache locally & update DB
        storage_path = md_storage.save_flow_markdown(
            flow_api_name=flow_def["api_name"],
            flow_label=flow_def["label"],
            org_url=org_url,
            summary_markdown=summary_markdown,
            mermaid_code=analysis.get("mermaid_code") or mermaid_diagram,
            key_steps=key_steps
        )
        await flow_repo.save_analysis(
            flow_api_name=flow_def["api_name"],
            org_url=org_url,
            summary_markdown=summary_markdown,
            mermaid_code=analysis.get("mermaid_code") or mermaid_diagram,
            storage_path=storage_path
        )


    # 2. Render PDF document
    pdf_bytes = await pdf_generator.generate_pdf(
        flow_api_name=flow_def["api_name"],
        flow_label=flow_def["label"],
        process_type=flow_def["process_type"],
        summary_markdown=summary_markdown,
        mermaid_diagram=mermaid_diagram,
        key_steps=key_steps
    )

    # 3. Record download event in database
    await flow_repo.record_download(
        flow_api_name=flow_def["api_name"],
        model_used=model_used,
        pdf_size_bytes=len(pdf_bytes),
        processing_ms=processing_ms,
        user_id=current_user.id
    )

    flow_status = await flow_repo.get_flow_status(flow_def["api_name"])

    # 4. Stream PDF response
    filename = f"{flow_def['api_name']}_documentation.pdf"
    headers = {
        "Content-Disposition": f'attachment; filename="{filename}"',
        "X-Flow-Api-Name": flow_def["api_name"],
        "X-Model-Used": model_used,
        "X-Processing-Time-Ms": str(processing_ms),
        "X-Download-Count": str(flow_status["download_count"]),
    }

    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers=headers
    )


@router.get("/{flow_api_name}/markdown")
async def get_flow_markdown_file(
    flow_api_name: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Retrieve or download the stored raw .md Markdown documentation file for specified flow.
    """
    from fastapi import HTTPException
    cached_md = md_storage.load_flow_markdown(flow_api_name)
    if not cached_md or not cached_md.get("storage_path"):
        raise HTTPException(status_code=404, detail=f"No stored markdown documentation found for flow '{flow_api_name}'. Run analysis first.")

    file_path = cached_md["storage_path"]
    with open(file_path, "r", encoding="utf-8") as f:
        md_content = f.read()

    return Response(
        content=md_content,
        media_type="text/markdown",
        headers={"Content-Disposition": f'inline; filename="{flow_api_name}.md"'}
    )


@router.get("/{flow_api_name}/status", response_model=FlowStatusResponse)
async def get_flow_status(
    flow_api_name: str,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Retrieve download statistics and analysis metadata for specified flow.
    """
    flow_repo = FlowRepository(db)
    status_data = await flow_repo.get_flow_status(flow_api_name)
    if status_data.get("is_analyzed"):
        status_data["file_url"] = f"/api/v1/flows/{flow_api_name}/markdown"
    return FlowStatusResponse(**status_data)


