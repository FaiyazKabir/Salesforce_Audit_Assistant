from typing import Optional
from pydantic import BaseModel, Field, EmailStr


class LoginRequest(BaseModel):
    username: str = Field(..., description="Username (e.g. Faiyaz)")
    password: str = Field(..., description="User password")


class OAuthCallbackRequest(BaseModel):
    provider: str = Field(..., description="OAuth Provider name (e.g., google, salesforce)")
    code: str = Field(..., description="OAuth authorization code received from provider redirect")
    redirect_uri: Optional[str] = Field(None, description="Original redirect URI used for OAuth")
    code_verifier: Optional[str] = Field(None, description="Optional PKCE Code Verifier string")



class SalesforceConnectRequest(BaseModel):
    instance_url: str = Field(..., description="Salesforce My Domain URL, e.g. https://yourcompany.my.salesforce.com")
    client_id: Optional[str] = Field(None, description="OAuth Connected App Client ID")
    client_secret: Optional[str] = Field(None, description="OAuth Connected App Client Secret")
    refresh_token: Optional[str] = Field(None, description="OAuth Refresh Token")
    access_token: Optional[str] = Field(None, description="Direct Salesforce Bearer Access Token")

