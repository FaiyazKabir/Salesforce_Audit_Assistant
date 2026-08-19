from typing import Optional, Sequence, Dict, Any
from datetime import datetime
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, update
from app.db.models import User, Flow, FlowDownload, Segment, SegmentDownload


class UserRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def get_by_id(self, user_id: int) -> Optional[User]:
        result = await self.session.execute(select(User).where(User.id == user_id))
        return result.scalars().first()

    async def get_by_username(self, username: str) -> Optional[User]:
        result = await self.session.execute(select(User).where(User.username == username))
        return result.scalars().first()

    async def get_by_oauth(self, provider: str, oauth_id: str) -> Optional[User]:
        result = await self.session.execute(
            select(User).where(User.oauth_provider == provider, User.oauth_id == oauth_id)
        )
        return result.scalars().first()


class FlowRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def upsert_flow(
        self,
        flow_api_name: str,
        flow_label: Optional[str] = None,
        process_type: Optional[str] = None,
        sf_id: Optional[str] = None,
        is_active: bool = True
    ) -> Flow:
        result = await self.session.execute(select(Flow).where(Flow.flow_api_name == flow_api_name))
        flow = result.scalars().first()
        if not flow:
            flow = Flow(
                flow_api_name=flow_api_name,
                flow_label=flow_label,
                process_type=process_type,
                salesforce_flow_id=sf_id,
                is_active=is_active
            )
            self.session.add(flow)
        else:
            if flow_label is not None:
                flow.flow_label = flow_label
            if process_type is not None:
                flow.process_type = process_type
            if sf_id is not None:
                flow.salesforce_flow_id = sf_id
            flow.is_active = is_active
        await self.session.commit()
        await self.session.refresh(flow)
        return flow

    async def bulk_upsert_flows(self, flows_data: list[dict[str, Any]]):
        for f_data in flows_data:
            api_name = f_data.get("api_name")
            if not api_name:
                continue
            result = await self.session.execute(select(Flow).where(Flow.flow_api_name == api_name))
            flow = result.scalars().first()
            if not flow:
                flow = Flow(
                    flow_api_name=api_name,
                    flow_label=f_data.get("label"),
                    process_type=f_data.get("process_type"),
                    salesforce_flow_id=f_data.get("flow_id"),
                    is_active=f_data.get("status") == "Active"
                )
                self.session.add(flow)
            else:
                flow.flow_label = f_data.get("label", flow.flow_label)
                flow.process_type = f_data.get("process_type", flow.process_type)
                flow.salesforce_flow_id = f_data.get("flow_id", flow.salesforce_flow_id)
                flow.is_active = f_data.get("status") == "Active"
        await self.session.commit()

    async def get_flow_by_api_name(self, flow_api_name: str, org_url: Optional[str] = None) -> Optional[Flow]:
        query = select(Flow).where(Flow.flow_api_name == flow_api_name)
        if org_url:
            query = query.where(Flow.org_url == org_url)
        result = await self.session.execute(query)
        return result.scalars().first()


    async def save_analysis(
        self,
        flow_api_name: str,
        org_url: str,
        summary_markdown: str,
        mermaid_code: str,
        storage_path: str
    ) -> Flow:
        flow = await self.get_flow_by_api_name(flow_api_name)
        if not flow:
            flow = Flow(flow_api_name=flow_api_name)
            self.session.add(flow)

        flow.org_url = org_url
        flow.summary_markdown = summary_markdown
        flow.mermaid_code = mermaid_code
        flow.storage_path = storage_path
        flow.is_analyzed = True

        await self.session.commit()
        await self.session.refresh(flow)
        return flow

    async def record_download(
        self,
        flow_api_name: str,
        model_used: str,
        pdf_size_bytes: int,
        processing_ms: int,
        user_id: Optional[int] = None
    ) -> FlowDownload:
        download_rec = FlowDownload(
            flow_api_name=flow_api_name,
            model_used=model_used,
            pdf_size_bytes=pdf_size_bytes,
            processing_ms=processing_ms,
            downloaded_by_user_id=user_id
        )
        self.session.add(download_rec)
        await self.session.commit()
        await self.session.refresh(download_rec)
        return download_rec

    async def get_flow_status(self, flow_api_name: str) -> dict[str, Any]:
        flow = await self.get_flow_by_api_name(flow_api_name)
        result = await self.session.execute(
            select(
                func.count(FlowDownload.id).label("download_count"),
                func.min(FlowDownload.downloaded_at).label("first_downloaded_at"),
                func.max(FlowDownload.downloaded_at).label("last_downloaded_at")
            ).where(FlowDownload.flow_api_name == flow_api_name)
        )
        stats = result.one()
        download_count = stats.download_count or 0
        return {
            "flow_api_name": flow_api_name,
            "downloaded": download_count > 0,
            "is_analyzed": getattr(flow, "is_analyzed", False) if flow else False,
            "download_count": download_count,
            "first_downloaded_at": stats.first_downloaded_at,
            "last_downloaded_at": stats.last_downloaded_at,
            "org_url": getattr(flow, "org_url", None) if flow else None,
            "storage_path": getattr(flow, "storage_path", None) if flow else None,
        }

    async def get_all_flow_statuses(self) -> dict[str, dict[str, Any]]:
        # Fetch download stats
        dl_result = await self.session.execute(
            select(
                FlowDownload.flow_api_name,
                func.count(FlowDownload.id).label("download_count"),
                func.max(FlowDownload.downloaded_at).label("last_downloaded_at")
            ).group_by(FlowDownload.flow_api_name)
        )
        download_stats = {row.flow_api_name: row for row in dl_result}

        # Fetch flow analysis states
        flow_result = await self.session.execute(select(Flow))
        flows = flow_result.scalars().all()

        statuses = {}
        for f in flows:
            dl_stat = download_stats.get(f.flow_api_name)
            download_count = dl_stat.download_count if dl_stat else 0
            statuses[f.flow_api_name] = {
                "downloaded": download_count > 0,
                "is_analyzed": f.is_analyzed,
                "download_count": download_count,
                "last_downloaded_at": dl_stat.last_downloaded_at if dl_stat else None,
                "org_url": f.org_url,
                "storage_path": f.storage_path
            }
        return statuses


class SegmentRepository:
    def __init__(self, session: AsyncSession):
        self.session = session

    async def bulk_upsert_segments(self, segments_data: list[dict[str, Any]]):
        for s_data in segments_data:
            api_name = s_data.get("api_name")
            if not api_name:
                continue
            result = await self.session.execute(select(Segment).where(Segment.segment_api_name == api_name))
            segment = result.scalars().first()
            if not segment:
                segment = Segment(
                    segment_api_name=api_name,
                    segment_label=s_data.get("label"),
                    target_dmo=s_data.get("target_dmo"),
                    segment_query=s_data.get("segment_query"),
                    total_member_count=s_data.get("total_member_count", 0),
                    is_active=s_data.get("status", "Active") == "Active"
                )
                self.session.add(segment)
            else:
                segment.segment_label = s_data.get("label", segment.segment_label)
                segment.target_dmo = s_data.get("target_dmo", segment.target_dmo)
                segment.segment_query = s_data.get("segment_query", segment.segment_query)
                segment.total_member_count = s_data.get("total_member_count", segment.total_member_count)
                segment.is_active = s_data.get("status", "Active") == "Active"
        await self.session.commit()

    async def get_segment_by_api_name(self, segment_api_name: str, org_url: Optional[str] = None) -> Optional[Segment]:
        query = select(Segment).where(Segment.segment_api_name == segment_api_name)
        if org_url:
            query = query.where(Segment.org_url == org_url)
        result = await self.session.execute(query)
        return result.scalars().first()

    async def save_analysis(
        self,
        segment_api_name: str,
        org_url: str,
        summary_markdown: str,
        mermaid_code: str,
        storage_path: str,
        ci_storage_path: Optional[str] = None,
        dmo_storage_path: Optional[str] = None,
        ir_storage_path: Optional[str] = None
    ) -> Segment:
        segment = await self.get_segment_by_api_name(segment_api_name)
        if not segment:
            segment = Segment(segment_api_name=segment_api_name)
            self.session.add(segment)

        segment.org_url = org_url
        segment.summary_markdown = summary_markdown
        segment.mermaid_code = mermaid_code
        segment.storage_path = storage_path
        if ci_storage_path:
            segment.ci_storage_path = ci_storage_path
        if dmo_storage_path:
            segment.dmo_storage_path = dmo_storage_path
        if ir_storage_path:
            segment.ir_storage_path = ir_storage_path
        segment.is_analyzed = True

        await self.session.commit()
        await self.session.refresh(segment)
        return segment

    async def record_download(
        self,
        segment_api_name: str,
        model_used: str,
        pdf_size_bytes: int,
        processing_ms: int,
        user_id: Optional[int] = None
    ) -> SegmentDownload:
        download_rec = SegmentDownload(
            segment_api_name=segment_api_name,
            model_used=model_used,
            pdf_size_bytes=pdf_size_bytes,
            processing_ms=processing_ms,
            downloaded_by_user_id=user_id
        )
        self.session.add(download_rec)
        await self.session.commit()
        await self.session.refresh(download_rec)
        return download_rec

    async def get_segment_status(self, segment_api_name: str) -> dict[str, Any]:
        segment = await self.get_segment_by_api_name(segment_api_name)
        result = await self.session.execute(
            select(
                func.count(SegmentDownload.id).label("download_count"),
                func.min(SegmentDownload.downloaded_at).label("first_downloaded_at"),
                func.max(SegmentDownload.downloaded_at).label("last_downloaded_at")
            ).where(SegmentDownload.segment_api_name == segment_api_name)
        )
        stats = result.one()
        download_count = stats.download_count or 0
        return {
            "segment_api_name": segment_api_name,
            "downloaded": download_count > 0,
            "is_analyzed": getattr(segment, "is_analyzed", False) if segment else False,
            "download_count": download_count,
            "first_downloaded_at": stats.first_downloaded_at,
            "last_downloaded_at": stats.last_downloaded_at,
            "org_url": getattr(segment, "org_url", None) if segment else None,
            "storage_path": getattr(segment, "storage_path", None) if segment else None,
        }

    async def get_all_segment_statuses(self) -> dict[str, dict[str, Any]]:
        dl_result = await self.session.execute(
            select(
                SegmentDownload.segment_api_name,
                func.count(SegmentDownload.id).label("download_count"),
                func.max(SegmentDownload.downloaded_at).label("last_downloaded_at")
            ).group_by(SegmentDownload.segment_api_name)
        )
        download_stats = {row.segment_api_name: row for row in dl_result}

        segment_result = await self.session.execute(select(Segment))
        segments = segment_result.scalars().all()

        statuses = {}
        for s in segments:
            dl_stat = download_stats.get(s.segment_api_name)
            download_count = dl_stat.download_count if dl_stat else 0
            statuses[s.segment_api_name] = {
                "downloaded": download_count > 0,
                "is_analyzed": s.is_analyzed,
                "download_count": download_count,
                "last_downloaded_at": dl_stat.last_downloaded_at if dl_stat else None,
                "org_url": s.org_url,
                "storage_path": s.storage_path
            }
        return statuses


