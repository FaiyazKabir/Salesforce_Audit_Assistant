import time
from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from app.core.logging import logger
from app.core.exceptions import FlowDocumenterException


class RequestLoggerMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        start_time = time.perf_counter()
        response = await call_next(request)
        process_time = (time.perf_counter() - start_time) * 1000
        
        logger.info(
            f"{request.method} {request.url.path} - Status: {response.status_code} - Duration: {process_time:.2f}ms"
        )
        response.headers["X-Process-Time-Ms"] = f"{process_time:.2f}"
        return response


async def custom_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    if isinstance(exc, FlowDocumenterException):
        return JSONResponse(
            status_code=exc.status_code,
            headers=exc.headers,
            content={
                "type": exc.type_uri,
                "title": exc.title,
                "status": exc.status_code,
                "detail": exc.detail,
                "instance": str(request.url.path),
            },
        )
    
    logger.error(f"Unhandled exception on {request.url.path}: {exc}", exc_info=True)
    return JSONResponse(
        status_code=500,
        content={
            "type": "https://flow-documenter.modal.run/errors/internal-error",
            "title": "Internal Server Error",
            "status": 500,
            "detail": str(exc) if str(exc) else "An unexpected error occurred",
            "instance": str(request.url.path),
        },
    )
