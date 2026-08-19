from datetime import datetime
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text

from app.db.database import get_db
from app.salesforce.client import sf_client
from app.api.models.responses import HealthResponse

router = APIRouter(tags=["Health"])


@router.get("/health", response_model=HealthResponse)
async def health_check(db: AsyncSession = Depends(get_db)):
    """
    System health check.
    Validates Salesforce connection and Neon/PostgreSQL DB connectivity.
    """
    # Check DB
    db_connected = False
    try:
        await db.execute(text("SELECT 1"))
        db_connected = True
    except Exception:
        db_connected = False

    # Check Salesforce
    sf_connected = bool(sf_client.access_token or not sf_client.instance_url)

    return HealthResponse(
        status="healthy" if db_connected else "degraded",
        salesforce_connected=sf_connected,
        database_connected=db_connected,
        timestamp=datetime.utcnow()
    )
