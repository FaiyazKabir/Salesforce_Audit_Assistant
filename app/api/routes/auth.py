from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.security import verify_password, create_access_token, decode_access_token
from app.core.exceptions import AuthenticationFailedError, SignupDisabledError
from app.db.database import get_db
from app.db.repository import UserRepository
from app.db.models import User
from app.api.models.requests import LoginRequest, OAuthCallbackRequest, SalesforceConnectRequest
from app.api.models.responses import TokenResponse, UserResponse

router = APIRouter(prefix="/auth", tags=["Authentication"])

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/token")


async def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: AsyncSession = Depends(get_db)
) -> User:
    payload = decode_access_token(token)
    if not payload:
        raise AuthenticationFailedError("Invalid or expired authentication token")
    
    username: str = payload.get("sub")
    if not username:
        raise AuthenticationFailedError("Malformed token payload")
        
    user_repo = UserRepository(db)
    user = await user_repo.get_by_username(username)
    if not user:
        raise AuthenticationFailedError("User not found in system")
        
    return user


@router.post("/token", response_model=TokenResponse)
async def login_for_access_token(
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: AsyncSession = Depends(get_db)
):
    """
    Standard OAuth2 Password Bearer authentication endpoint.
    Login with username (e.g., Faiyaz) and password.
    """
    user_repo = UserRepository(db)
    user = await user_repo.get_by_username(form_data.username)
    
    if not user or not user.hashed_password:
        raise AuthenticationFailedError("Invalid username or password")
        
    if not verify_password(form_data.password, user.hashed_password):
        raise AuthenticationFailedError("Invalid username or password")
        
    access_token = create_access_token(data={"sub": user.username, "role": user.role, "isactive": user.isactive})
    return TokenResponse(
        access_token=access_token,
        token_type="bearer",
        expires_in_minutes=settings.access_token_expire_minutes
    )


@router.post("/login", response_model=TokenResponse)
async def json_login(
    login_data: LoginRequest,
    db: AsyncSession = Depends(get_db)
):
    """
    JSON-based login endpoint.
    """
    user_repo = UserRepository(db)
    user = await user_repo.get_by_username(login_data.username)
    
    if not user or not user.hashed_password:
        raise AuthenticationFailedError("Invalid username or password")
        
    if not verify_password(login_data.password, user.hashed_password):
        raise AuthenticationFailedError("Invalid username or password")
        
    access_token = create_access_token(data={"sub": user.username, "role": user.role, "isactive": user.isactive})
    return TokenResponse(
        access_token=access_token,
        token_type="bearer",
        expires_in_minutes=settings.access_token_expire_minutes
    )


@router.post("/register")
@router.post("/signup")
async def signup_disabled():
    """
    Registration / Signup endpoint. Public registration is explicitly disabled.
    """
    raise SignupDisabledError()


def get_salesforce_callback_url() -> str:
    """
    Resolves Salesforce OAuth callback URL in order of priority:
    1. Explicit env var: SALESFORCE_CALLBACK_URL
    2. Derived from env var: SERVER_BASE_URL + '/api/v1/auth/oauth/callback'
    3. Fallback tunnel URL
    """
    if settings.salesforce_callback_url and settings.salesforce_callback_url.strip():
        return settings.salesforce_callback_url.strip()
    if settings.server_base_url and settings.server_base_url.strip():
        return f"{settings.server_base_url.rstrip('/')}/api/v1/auth/oauth/callback"
    return "https://8a9d4e2367cacb.lhr.life/api/v1/auth/oauth/callback"


@router.get("/oauth/login/{provider}")
async def oauth_login_redirect(provider: str):
    """
    Generates OAuth social login authorization URL for Google / Salesforce.
    Supports PKCE for Salesforce authorization flow.
    """
    import hashlib
    import base64
    import secrets

    provider_clean = provider.lower()
    if provider_clean == "google":
        client_id = settings.oauth_google_client_id or "GOOGLE_CLIENT_ID_PLACEHOLDER"
        auth_url = f"https://accounts.google.com/o/oauth2/v2/auth?response_type=code&client_id={client_id}&scope=openid%20email%20profile"
        return {"provider": "google", "authorization_url": auth_url}
    elif provider_clean == "salesforce":
        client_id = settings.sf_client_id or "SF_CLIENT_ID_PLACEHOLDER"
        redirect_uri = get_salesforce_callback_url()


        
        # Generate PKCE code verifier & challenge
        code_verifier = secrets.token_urlsafe(64)
        digest = hashlib.sha256(code_verifier.encode('utf-8')).digest()
        code_challenge = base64.urlsafe_b64encode(digest).decode('utf-8').rstrip('=')

        # Embed code_verifier in state so it returns in the browser redirect
        auth_url = (
            f"{settings.sf_instance_url}/services/oauth2/authorize"
            f"?response_type=code&client_id={client_id}"
            f"&redirect_uri={redirect_uri}"
            f"&code_challenge={code_challenge}"
            f"&code_challenge_method=S256"
            f"&state={code_verifier}"
        )

        return {
            "provider": "salesforce",
            "authorization_url": auth_url,
            "code_verifier": code_verifier,
            "redirect_uri": redirect_uri
        }
    else:
        raise HTTPException(status_code=400, detail=f"Unsupported OAuth provider '{provider}'. Supported providers: google, salesforce")


from fastapi.responses import HTMLResponse


@router.get("/oauth/callback", response_class=HTMLResponse)
async def oauth_callback_get(
    code: str,
    state: Optional[str] = None,
    provider: Optional[str] = "salesforce",
    redirect_uri: Optional[str] = None,
    code_verifier: Optional[str] = None,
    db: AsyncSession = Depends(get_db)
):
    """
    OAuth Callback GET endpoint for browser redirects.
    Renders a success page and automatically closes the browser tab.
    """
    actual_verifier = code_verifier or state
    callback_data = OAuthCallbackRequest(
        provider=provider or "salesforce",
        code=code,
        redirect_uri=redirect_uri,
        code_verifier=actual_verifier
    )
    token_resp = await oauth_callback(callback_data=callback_data, db=db)

    html_content = f"""
    <!DOCTYPE html>
    <html lang="en">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>Salesforce Connected</title>
        <style>
            body {{
                font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
                background-color: #0f172a;
                color: #f8fafc;
                display: flex;
                align-items: center;
                justify-content: center;
                height: 100vh;
                margin: 0;
            }}
            .card {{
                background: #1e293b;
                padding: 2.5rem;
                border-radius: 1rem;
                box-shadow: 0 10px 25px -5px rgba(0, 0, 0, 0.5);
                text-align: center;
                max-width: 400px;
                border: 1px solid #334155;
            }}
            .checkmark {{
                width: 64px;
                height: 64px;
                border-radius: 50%;
                background: #166534;
                color: #4ade80;
                display: flex;
                align-items: center;
                justify-content: center;
                font-size: 32px;
                margin: 0 auto 1.5rem auto;
            }}
            h2 {{ margin: 0 0 0.5rem 0; font-size: 1.5rem; color: #ffffff; }}
            p {{ color: #94a3b8; font-size: 0.95rem; line-height: 1.5; margin-bottom: 1.5rem; }}
            .subtext {{ font-size: 0.8rem; color: #64748b; }}
        </style>
    </head>
    <body>
        <div class="card">
            <div class="checkmark">✓</div>
            <h2>Salesforce Connected!</h2>
            <p>Your Salesforce Org was successfully authenticated and saved. You can close this window now.</p>
            <p class="subtext">Closing automatically in 3 seconds...</p>
        </div>
        <script>
            setTimeout(() => {{
                window.close();
            }}, 2500);
        </script>
    </body>
    </html>
    """
    return HTMLResponse(content=html_content)




@router.post("/oauth/callback", response_model=TokenResponse)
async def oauth_callback(
    callback_data: OAuthCallbackRequest,
    db: AsyncSession = Depends(get_db)
):
    """
    OAuth Callback code exchange.
    Exchanges OAuth code for tokens with provider (Google / Salesforce) and saves encrypted credentials.
    """
    import httpx
    from sqlalchemy import select
    from app.db.models import SalesforceOrg
    from app.core.encryption import encrypt_credential

    user_repo = UserRepository(db)
    faiyaz_user = await user_repo.get_by_username(settings.initial_superadmin_username)
    if not faiyaz_user:
        raise AuthenticationFailedError("Authorized system user account not found")

    if callback_data.provider.lower() == "salesforce":
        token_url = f"{settings.sf_instance_url.rstrip('/')}/services/oauth2/token"
        try:
            default_redirect_uri = get_salesforce_callback_url()
            token_payload = {
                "grant_type": "authorization_code",
                "code": callback_data.code,
                "client_id": settings.sf_client_id,
                "client_secret": settings.sf_client_secret,
                "redirect_uri": callback_data.redirect_uri or default_redirect_uri
            }
            if callback_data.code_verifier:
                token_payload["code_verifier"] = callback_data.code_verifier

            async with httpx.AsyncClient(timeout=15.0) as client:
                resp = await client.post(token_url, data=token_payload)

                if resp.status_code == 200:
                    sf_data = resp.json()
                    instance_url = sf_data.get("instance_url", settings.sf_instance_url)

                    stmt = select(SalesforceOrg).where(SalesforceOrg.user_id == faiyaz_user.id)
                    res = await db.execute(stmt)
                    sf_org = res.scalars().first()

                    if not sf_org:
                        sf_org = SalesforceOrg(
                            user_id=faiyaz_user.id,
                            instance_url=instance_url,
                            encrypted_refresh_token=encrypt_credential(sf_data.get("refresh_token")),
                            encrypted_access_token=encrypt_credential(sf_data.get("access_token")),
                            is_active=True
                        )
                        db.add(sf_org)
                    else:
                        sf_org.instance_url = instance_url
                        if sf_data.get("refresh_token"):
                            sf_org.encrypted_refresh_token = encrypt_credential(sf_data.get("refresh_token"))
                        if sf_data.get("access_token"):
                            sf_org.encrypted_access_token = encrypt_credential(sf_data.get("access_token"))

                    await db.commit()
                else:
                    raise AuthenticationFailedError(f"Salesforce OAuth token exchange failed [{resp.status_code}]: {resp.text}")
        except Exception as e:
            if isinstance(e, AuthenticationFailedError):
                raise e
            raise AuthenticationFailedError(f"Failed to exchange Salesforce OAuth code: {e}")

    access_token = create_access_token(
        data={"sub": faiyaz_user.username, "role": faiyaz_user.role, "isactive": faiyaz_user.isactive}
    )
    return TokenResponse(
        access_token=access_token,
        token_type="bearer",
        expires_in_minutes=settings.access_token_expire_minutes
    )




@router.get("/me", response_model=UserResponse)
async def get_me(current_user: User = Depends(get_current_user)):
    """
    Return currently authenticated user profile.
    """
    return current_user


@router.post("/salesforce")
async def connect_salesforce_org(
    connect_data: SalesforceConnectRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Connect and store encrypted Salesforce credentials / Bearer tokens in Neon Postgres.
    """
    from sqlalchemy import select
    from app.db.models import SalesforceOrg
    from app.core.encryption import encrypt_credential

    stmt = select(SalesforceOrg).where(SalesforceOrg.user_id == current_user.id)
    result = await db.execute(stmt)
    sf_org = result.scalars().first()

    if not sf_org:
        sf_org = SalesforceOrg(
            user_id=current_user.id,
            instance_url=connect_data.instance_url,
            encrypted_client_id=encrypt_credential(connect_data.client_id),
            encrypted_client_secret=encrypt_credential(connect_data.client_secret),
            encrypted_refresh_token=encrypt_credential(connect_data.refresh_token),
            encrypted_access_token=encrypt_credential(connect_data.access_token),
            is_active=True
        )
        db.add(sf_org)
    else:
        sf_org.instance_url = connect_data.instance_url
        if connect_data.client_id:
            sf_org.encrypted_client_id = encrypt_credential(connect_data.client_id)
        if connect_data.client_secret:
            sf_org.encrypted_client_secret = encrypt_credential(connect_data.client_secret)
        if connect_data.refresh_token:
            sf_org.encrypted_refresh_token = encrypt_credential(connect_data.refresh_token)
        if connect_data.access_token:
            sf_org.encrypted_access_token = encrypt_credential(connect_data.access_token)

    await db.commit()
    return {
        "status": "connected",
        "message": f"Salesforce Org '{connect_data.instance_url}' successfully authenticated and saved.",
        "user": current_user.username,
        "instance_url": connect_data.instance_url
    }

