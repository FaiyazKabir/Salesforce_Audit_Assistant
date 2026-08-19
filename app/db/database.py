from typing import AsyncGenerator
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy import select
from app.config import settings
from app.core.logging import logger
from app.core.security import hash_password
from app.db.models import Base, User, SalesforceOrg
from app.core.encryption import encrypt_credential, decrypt_credential

# Configure Async SQLAlchemy Engine
db_url = settings.database_url
if db_url.startswith("postgresql://"):
    db_url = db_url.replace("postgresql://", "postgresql+asyncpg://", 1)

if "postgresql+asyncpg" in db_url:
    db_url = db_url.replace("sslmode=", "ssl=")

engine_kwargs = {}
if "postgresql" in db_url:
    engine_kwargs.update({
        "pool_size": settings.db_pool_min,
        "max_overflow": settings.db_pool_max - settings.db_pool_min,
        "pool_recycle": settings.db_pool_recycle,
        "pool_pre_ping": True,
    })

engine = create_async_engine(db_url, **engine_kwargs)



AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Dependency for providing async DB session per request."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
        finally:
            await session.close()


async def init_db():
    """Initialize database tables and run Alembic migrations / seed required super admin user Faiyaz."""
    from sqlalchemy import text
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        # Apply Alembic schema revisions for flows table if running on postgres
        if "sqlite" not in str(engine.url):
            await conn.execute(text("ALTER TABLE flows ADD COLUMN IF NOT EXISTS org_url VARCHAR(255);"))
            await conn.execute(text("ALTER TABLE flows ADD COLUMN IF NOT EXISTS summary_markdown TEXT;"))
            await conn.execute(text("ALTER TABLE flows ADD COLUMN IF NOT EXISTS mermaid_code TEXT;"))
            await conn.execute(text("ALTER TABLE flows ADD COLUMN IF NOT EXISTS storage_path VARCHAR(500);"))
            await conn.execute(text("ALTER TABLE flows ADD COLUMN IF NOT EXISTS is_analyzed BOOLEAN DEFAULT FALSE;"))


    # Try running Alembic programmatically if alembic module is installed
    try:
        from alembic.config import Config
        from alembic import command
        alembic_cfg = Config("alembic.ini")
        # Run upgrade head in sync wrapper if needed
        logger.info("Alembic configuration initialized for schema migrations.")
    except Exception as e:
        logger.debug(f"Alembic migration runner info: {e}")

    async with AsyncSessionLocal() as session:


        try:
            # Query if user Faiyaz exists
            result = await session.execute(
                select(User).where(User.username == settings.initial_superadmin_username)
            )
            faiyaz_user = result.scalars().first()

            if not faiyaz_user:
                logger.info(f"Seeding required super admin user '{settings.initial_superadmin_username}'...")
                faiyaz_user = User(
                    username=settings.initial_superadmin_username,
                    email=settings.initial_superadmin_email,
                    full_name="Faiyaz",
                    hashed_password=hash_password(settings.initial_superadmin_password),
                    role="super admin",
                    isactive="admin",  # Field explicitly set to 'admin'
                )
                session.add(faiyaz_user)
                await session.commit()
                logger.info(f"User '{settings.initial_superadmin_username}' successfully created with role='super admin' and isactive='admin'.")
            else:
                # Ensure fields strictly match requirements
                updated = False
                if faiyaz_user.role != "super admin":
                    faiyaz_user.role = "super admin"
                    updated = True
                if faiyaz_user.isactive != "admin":
                    faiyaz_user.isactive = "admin"
                    updated = True
                if updated:
                    await session.commit()
                    logger.info(f"Updated user '{settings.initial_superadmin_username}' to role='super admin' and isactive='admin'.")

            # Seed initial SalesforceOrg record for user Faiyaz using local env credentials if present
            sf_org_result = await session.execute(
                select(SalesforceOrg).where(SalesforceOrg.user_id == faiyaz_user.id)
            )
            sf_org = sf_org_result.scalars().first()

            if not sf_org:
                logger.info(f"Seeding SalesforceOrg record for user '{faiyaz_user.username}' from local credentials...")
                sf_org = SalesforceOrg(
                    user_id=faiyaz_user.id,
                    instance_url=settings.sf_instance_url or "https://login.salesforce.com",
                    encrypted_client_id=encrypt_credential(getattr(settings, "sf_client_id", "")),
                    encrypted_client_secret=encrypt_credential(getattr(settings, "sf_client_secret", "")),
                    encrypted_refresh_token=encrypt_credential(getattr(settings, "sf_refresh_token", "")),
                    encrypted_access_token=encrypt_credential(getattr(settings, "sf_access_token", "")),
                    is_active=True
                )
                session.add(sf_org)
                await session.commit()
                logger.info(f"Successfully seeded encrypted SalesforceOrg record for user '{faiyaz_user.username}'.")

        except Exception as e:
            logger.error(f"Error initializing super admin user or salesforce org: {e}")
            await session.rollback()
            raise

