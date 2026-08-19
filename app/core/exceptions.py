from typing import Optional, Any
from fastapi import HTTPException, status


class FlowDocumenterException(HTTPException):
    def __init__(
        self,
        status_code: int,
        title: str,
        detail: str,
        type_uri: Optional[str] = None,
        headers: Optional[dict[str, str]] = None,
    ):
        super().__init__(status_code=status_code, detail=detail, headers=headers)
        self.title = title
        self.type_uri = type_uri or f"https://flow-documenter.modal.run/errors/{status_code}"


class SalesforceAuthError(FlowDocumenterException):
    def __init__(self, detail: str):
        super().__init__(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            title="Salesforce Authentication Failure",
            detail=detail,
            type_uri="https://flow-documenter.modal.run/errors/salesforce-auth-failure",
        )


class FlowNotFoundError(FlowDocumenterException):
    def __init__(self, flow_api_name: str):
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            title="Flow Not Found",
            detail=f"Flow '{flow_api_name}' not found in Salesforce org",
            type_uri="https://flow-documenter.modal.run/errors/flow-not-found",
        )


class AnalysisError(FlowDocumenterException):
    def __init__(self, detail: str):
        super().__init__(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            title="Flow Analysis Failure",
            detail=detail,
            type_uri="https://flow-documenter.modal.run/errors/analysis-failure",
        )


class LLMServiceUnavailableError(FlowDocumenterException):
    def __init__(self, detail: str = "All LLM providers are currently unavailable. Retry after 60 seconds."):
        super().__init__(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            title="LLM Service Unavailable",
            detail=detail,
            type_uri="https://flow-documenter.modal.run/errors/llm-unavailable",
        )


class AuthenticationFailedError(FlowDocumenterException):
    def __init__(self, detail: str = "Could not validate credentials"):
        super().__init__(
            status_code=status.HTTP_401_UNAUTHORIZED,
            title="Authentication Failed",
            detail=detail,
            type_uri="https://flow-documenter.modal.run/errors/auth-failed",
            headers={"WWW-Authenticate": "Bearer"},
        )


class SignupDisabledError(FlowDocumenterException):
    def __init__(self, detail: str = "Public user signup is disabled. Access is restricted to authorized administrative users only."):
        super().__init__(
            status_code=status.HTTP_403_FORBIDDEN,
            title="Signup Disabled",
            detail=detail,
            type_uri="https://flow-documenter.modal.run/errors/signup-disabled",
        )
