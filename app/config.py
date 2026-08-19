from typing import Optional
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Application Settings
    app_name: str = "Salesforce Flow Documenter API"
    app_version: str = "1.0.0-POC"
    debug: bool = True
    secret_key: str = "2d49f5160b900dab76d7829378cf2256"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 1440  # 24 hours
    server_base_url: str = ""
    salesforce_callback_url: str = ""



    # Super Admin Seed User
    initial_superadmin_username: str = "Faiyaz"
    initial_superadmin_password: str = "FaiyazSuperAdmin2026!"
    initial_superadmin_email: str = "faiyaz@admin.local"

    # Salesforce Credentials
    sf_instance_url: str = "https://nurontechnologieslimited.my.salesforce.com"
    sf_client_id: str = ""
    sf_client_secret: str = ""
    sf_username: str = ""
    sf_password: str = ""
    sf_refresh_token: str = ""
    sf_access_token: str = ""
    sf_api_version: str = "v62.0"
    sf_token_refresh_interval_minutes: int = 110

    # Social OAuth Client Settings
    oauth_google_client_id: str = ""
    oauth_google_client_secret: str = ""

    # LLM Credentials & Config
    gemini_api_key: str = ""
    groq_api_key: str = ""
    gemini_model: str = "gemini-2.0-flash"
    groq_model: str = "llama-3.3-70b-versatile"
    llm_temperature: float = 0.2
    llm_max_tokens: int = 8192

    # Database
    database_url: str = "sqlite+aiosqlite:///./flow_doc.db"
    db_pool_min: int = 1
    db_pool_max: int = 5
    db_pool_recycle: int = 300

    # PDF Generation
    pdf_use_playwright: bool = True
    pdf_mermaid_timeout_ms: int = 10000

    # Cloudflare R2 / S3 Storage Settings
    r2_endpoint_url: str = ""
    r2_bucket_name: str = "salesforce-audit-assistant"
    r2_access_key_id: str = ""
    r2_secret_access_key: str = ""


    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False
    )


settings = Settings()
