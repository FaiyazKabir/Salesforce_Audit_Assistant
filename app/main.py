from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import settings
from app.core.logging import logger
from app.core.middleware import RequestLoggerMiddleware, custom_exception_handler
from app.core.exceptions import FlowDocumenterException
from app.db.database import init_db
from app.salesforce.client import sf_client
from app.api.routes import auth, health, flows, segments


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Lifespan context manager:
    - Startup: initialize database tables and seed required super admin user Faiyaz, authenticate Salesforce client
    - Shutdown: close client sessions
    """
    logger.info("Initializing Salesforce Flow Documenter API...")
    await init_db()
    await sf_client.authenticate()
    yield
    logger.info("Shutting down Salesforce Flow Documenter API...")
    await sf_client.close()


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description=(
        "Serverless FastAPI service for Salesforce Flow Documentation & AI Analysis. "
        "Integrated with OAuth 2.0 security, standard user management with default super admin Faiyaz, "
        "and automated PDF export engine."
    ),
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc"
)

# Exception handler
app.add_exception_handler(Exception, custom_exception_handler)
app.add_exception_handler(FlowDocumenterException, custom_exception_handler)

# Middlewares
app.add_middleware(RequestLoggerMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# API v1 Router Registration
app.include_router(auth.router, prefix="/api/v1")
app.include_router(health.router, prefix="/api/v1")
app.include_router(flows.router, prefix="/api/v1")
app.include_router(segments.router, prefix="/api/v1")



@app.get("/")
async def root():
    return {
        "service": settings.app_name,
        "version": settings.app_version,
        "status": "running",
        "docs": "/docs"
    }
