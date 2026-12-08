"""FastAPI application entry point for CodePulse AI."""

from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.config import BASE_DIR, get_settings
from app.routers.audit import router as audit_router

app = FastAPI(
    title="CodePulse AI",
    description="Hybrid AST, OWASP Security, Gemini AI Refactor & Live Sandbox Verification Platform",
    version="1.0.0",
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next: Any) -> Response:
    """Attach standard HTTP security hardening headers to every response."""
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; "
        "style-src 'self' 'unsafe-inline'; "
        "script-src 'self' 'unsafe-inline'; "
        "img-src 'self' data:;"
    )
    return response


app.include_router(audit_router)
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


@app.get("/", response_class=HTMLResponse)
async def home(request: Request) -> HTMLResponse:
    """Serve the futuristic CodePulse AI workspace."""
    settings = get_settings()
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "app_name": settings.APP_NAME,
            "gemini_configured": bool(settings.GEMINI_API_KEY.strip()),
            "gemini_model": settings.GEMINI_MODEL,
        },
    )


@app.get("/health")
async def health() -> dict[str, Any]:
    """Cloud Run & Render load balancer health check endpoint."""
    settings = get_settings()
    return {
        "status": "ok",
        "app": settings.APP_NAME,
        "gemini_configured": bool(settings.GEMINI_API_KEY.strip()),
        "gemini_model": settings.GEMINI_MODEL,
    }
