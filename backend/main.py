import os
import sys
import re
import urllib.parse
import secrets
import logging
from typing import Optional, Dict, Any, List, Tuple

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

# Ensure current directory, parent directory, cwd, and Lambda task root are on sys.path
_current_dir = os.path.dirname(os.path.abspath(__file__))
_parent_dir = os.path.dirname(_current_dir)
for _p in (_current_dir, _parent_dir, os.getcwd(), os.environ.get("LAMBDA_TASK_ROOT", "/var/task")):
    if _p and os.path.isdir(_p) and _p not in sys.path:
        sys.path.insert(0, _p)

from fastapi import FastAPI, APIRouter, UploadFile, File, Form, HTTPException, Query, Body, Header, Depends, Request, status, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, HTMLResponse
from pydantic import BaseModel, Field

try:
    from backend.models import (
        AnalysisResult, ChatRequest, ChatResponse,
        UserRegisterRequest, UserLoginRequest, UserResponse, AuthResponse,
        UpdateProfileRequest, ChangePasswordRequest, DeleteAccountRequest,
        ForgotPasswordRequest, ResetPasswordRequest, MfaVerifyLoginRequest,
        MfaEnableRequest, MfaSetupResponse, SummaryAgentRequest, SummaryAgentResponse
    )
    from backend.resume_parser import ResumeParser
    from backend.onet_service import ONetService
    from backend.agent import CVAgent
    from backend.sample_resumes import SAMPLE_RESUMES
    from backend.auth_service import auth_service
    from backend.supabase_service import SESSION_TTL_SECONDS, MFA_SETUP_TTL_SECONDS, MfaAttemptError
    from backend.storage import persistence_store
    from backend.rate_limiter import (
        rate_limiter,
        InMemoryRateLimiter,
        rate_limit_login,
        rate_limit_register,
        rate_limit_forgot_password,
        rate_limit_reset_password,
        rate_limit_mfa,
        rate_limit_upload,
        rate_limit_chat,
        rate_limit_diagnostics,
        rate_limit_profile_update
    )
except ImportError:
    from models import (
        AnalysisResult, ChatRequest, ChatResponse,
        UserRegisterRequest, UserLoginRequest, UserResponse, AuthResponse,
        UpdateProfileRequest, ChangePasswordRequest, DeleteAccountRequest,
        ForgotPasswordRequest, ResetPasswordRequest, MfaVerifyLoginRequest,
        MfaEnableRequest, MfaSetupResponse, SummaryAgentRequest, SummaryAgentResponse
    )
    from resume_parser import ResumeParser
    from onet_service import ONetService
    from agent import CVAgent
    from sample_resumes import SAMPLE_RESUMES
    from auth_service import auth_service
    from supabase_service import SESSION_TTL_SECONDS, MFA_SETUP_TTL_SECONDS, MfaAttemptError
    from storage import persistence_store
    from rate_limiter import (
        rate_limiter,
        InMemoryRateLimiter,
        rate_limit_login,
        rate_limit_register,
        rate_limit_forgot_password,
        rate_limit_reset_password,
        rate_limit_mfa,
        rate_limit_upload,
        rate_limit_chat,
        rate_limit_diagnostics,
        rate_limit_profile_update
    )

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("cv_analyzer_api")

SESSION_COOKIE_NAME = "pathfinder_session"
MFA_SETUP_COOKIE_NAME = "pathfinder_mfa_setup"
MFA_LOCK_COOKIE_NAME = "pathfinder_mfa_lock"
GUEST_QUOTA_COOKIE_NAME = "pathfinder_guest_quota"
MAX_UPLOAD_BYTES = int(4.5 * 1024 * 1024)

app = FastAPI(
    title="O*NET AI CV Analyzer & Career Guidance Agent",
    description="Intelligent AI Agent for scanning resumes and matching candidates to optimal O*NET job profiles.",
    version="1.0.2",
    openapi_url="/api/openapi.json",
    docs_url=None,
    redoc_url=None,
    redirect_slashes=False
)

@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    if isinstance(exc, HTTPException):
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail},
            headers=getattr(exc, "headers", None)
        )
    logger.error(f"Unhandled server error on {request.method} {request.url.path}: {exc}", exc_info=True)
    return JSONResponse(
        status_code=500,
        content={"detail": "A server error occurred while processing your request. Please try again or check the server logs."}
    )

api_router = APIRouter(redirect_slashes=False)


def _get_allowed_origins() -> List[str]:
    configured = os.getenv("ALLOWED_ORIGINS", "").strip()
    if configured:
        return [o.strip().rstrip("/") for o in configured.split(",") if o.strip()]

    origins = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    ]
    for env_key in ("VERCEL_URL", "VERCEL_PROJECT_PRODUCTION_URL"):
        host = os.getenv(env_key, "").strip().rstrip("/")
        if host:
            if not host.startswith(("http://", "https://")):
                origins.append(f"https://{host}")
            else:
                origins.append(host)
    return origins


app.add_middleware(
    CORSMiddleware,
    allow_origins=_get_allowed_origins(),
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization"],
)


@app.middleware("http")
async def block_sensitive_files_middleware(request: Request, call_next):
    """
    Security Middleware: Block public HTTP access to .env files, sensitive dotfiles,
    and local account/data storage files.
    """
    raw_path = urllib.parse.unquote(request.url.path).lower()
    if (
        bool(re.search(r'(^|/)\.(?!well-known)', raw_path))
        or "supabase_accounts.json" in raw_path
        or "/backend/data" in raw_path
    ):
        return Response(
            status_code=status.HTTP_403_FORBIDDEN,
            content="Forbidden: Access to sensitive configuration or data files is blocked.\n",
            media_type="text/plain"
        )
    return await call_next(request)


@app.middleware("http")
async def add_security_headers_middleware(request: Request, call_next):
    """
    Security Middleware: Enforce strict CSP, anti-clickjacking, and transport protections.
    """
    nonce = secrets.token_urlsafe(16)
    request.state.csp_nonce = nonce

    response = await call_next(request)
    if request.url.path in ("/api/docs", "/docs"):
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            f"script-src 'self' 'nonce-{nonce}' https://cdn.jsdelivr.net; "
            "object-src 'none'; "
            "frame-ancestors 'none'; "
            "base-uri 'self'; "
            "form-action 'self'; "
            "style-src 'self' 'unsafe-inline' https://cdn.jsdelivr.net; "
            "font-src 'self' data:; "
            "img-src 'self' data: blob:; "
            "connect-src 'self';"
        )
    else:
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self'; "
            "object-src 'none'; "
            "frame-ancestors 'none'; "
            "base-uri 'self'; "
            "form-action 'self'; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
            "font-src 'self' https://fonts.gstatic.com data:; "
            "img-src 'self' data: blob:; "
            "connect-src 'self' https://*.supabase.co; "
            "worker-src 'self' blob:;"
        )
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    if request.url.scheme == "https" or request.headers.get("x-forwarded-proto", "").lower() == "https":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response

# Runtime Settings state loaded from environment variables (never hardcoded secrets)
runtime_settings = {
    "onet_api_key": os.getenv("ONET_API_KEY", ""),
    "onet_username": os.getenv("ONET_USERNAME", ""),
    "onet_password": os.getenv("ONET_PASSWORD", ""),
    "onet_version": os.getenv("ONET_API_VERSION", "v2"),
    "gemini_api_key": os.getenv("GEMINI_API_KEY", ""),
    "supabase_url": os.getenv("SUPABASE_URL", ""),
    "supabase_key": (
        os.getenv("SUPABASE_KEY") or
        os.getenv("SUPABASE_ANON_KEY") or
        ""
    ).strip()
}


def get_onet_service() -> ONetService:
    return ONetService(
        api_key=runtime_settings["onet_api_key"],
        username=runtime_settings["onet_username"],
        password=runtime_settings["onet_password"],
        version=runtime_settings["onet_version"]
    )


def get_cv_agent() -> CVAgent:
    return CVAgent(
        onet_service=get_onet_service(),
        gemini_api_key=runtime_settings["gemini_api_key"]
    )


class TextAnalyzeRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=250_000)


class SupabaseCallbackRequest(BaseModel):
    access_token: str = Field(..., min_length=20, max_length=8000)


def _is_https_request(request: Request) -> bool:
    return (
        request.url.scheme == "https"
        or request.headers.get("x-forwarded-proto", "").lower() == "https"
    )


def _get_public_redirect_url(request: Request) -> Optional[str]:
    allowed = set(_get_allowed_origins())
    origin = (request.headers.get("origin") or "").strip().rstrip("/")
    if origin and (origin in allowed or origin.endswith(".vercel.app")):
        return f"{origin}/"
    host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "").strip()
    if host:
        scheme = "https" if _is_https_request(request) else "http"
        candidate = f"{scheme}://{host}"
        if candidate in allowed or host.endswith(".vercel.app") or host.startswith(("localhost", "127.0.0.1")):
            return f"{candidate}/"
    return None


def _set_session_cookie(response: Response, request: Request, token: str):
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=_is_https_request(request),
        max_age=SESSION_TTL_SECONDS,
        path="/"
    )


def _clear_session_cookie(response: Response, request: Request):
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        samesite="lax",
        secure=_is_https_request(request),
        httponly=True
    )


def _extract_token(request: Request, authorization: Optional[str]) -> Optional[str]:
    cookie_token = request.cookies.get(SESSION_COOKIE_NAME)
    if cookie_token:
        return cookie_token.strip()
    if authorization:
        if authorization.lower().startswith("bearer "):
            return authorization[7:].strip()
        return authorization.strip()
    return None


def _get_authenticated_user(
    request: Request,
    authorization: Optional[str] = Header(None)
) -> Dict[str, Any]:
    """Helper dependency to retrieve user from HttpOnly session cookie or Authorization header."""
    token = _extract_token(request, authorization)
    if not token:
        raise HTTPException(status_code=401, detail="Authentication required. Please sign up or log in to continue.")

    user = auth_service.get_user_by_token(token)
    if not user:
        raise HTTPException(status_code=401, detail="Invalid or expired session. Please log in again.")

    return user


def _get_guest_cookie_count(request: Request) -> int:
    raw = request.cookies.get(GUEST_QUOTA_COOKIE_NAME)
    return InMemoryRateLimiter.verify_guest_quota(raw, auth_service.signing_key)


def _record_guest_usage(request: Request, response: Response, client_ip: str):
    rate_limiter.record_guest_analysis(client_ip)
    prev_cookie = _get_guest_cookie_count(request)
    db_used = rate_limiter._store.get_guest_used(client_ip)
    new_count = max(prev_cookie + 1, db_used)
    signed = InMemoryRateLimiter.sign_guest_quota(new_count, auth_service.signing_key)
    response.set_cookie(
        key=GUEST_QUOTA_COOKIE_NAME,
        value=signed,
        httponly=True,
        samesite="lax",
        secure=_is_https_request(request),
        max_age=30 * 86400,
        path="/"
    )


def _save_user_evaluation(auth_user: Optional[Dict[str, Any]], result: AnalysisResult):
    if not auth_user:
        return
    try:
        persistence_store.save_evaluation(
            user_id=str(auth_user["id"]),
            evaluation=result.model_dump(),
            supabase_url=runtime_settings["supabase_url"],
            supabase_key=runtime_settings["supabase_key"],
            sb_access_token=auth_user.get("sb_access_token"),
        )
    except Exception as e:
        logger.warning(f"Failed to persist CV evaluation history: {e}")


def check_analysis_quota(
    request: Request,
    authorization: Optional[str] = Header(None)
) -> Tuple[Optional[Dict[str, Any]], str]:
    """
    Enforces analysis quota:
    - Logged-in users have unlimited resume analyses.
    - Anonymous/guest users are limited to 2 free analyses.
    Returns (user_dict_or_none, client_ip).
    """
    token = _extract_token(request, authorization)
    if token:
        user = auth_service.get_user_by_token(token)
        if user:
            return user, InMemoryRateLimiter.get_client_ip(request)

    client_ip = InMemoryRateLimiter.get_client_ip(request)
    cookie_used = _get_guest_cookie_count(request)
    allowed, _ = rate_limiter.check_guest_quota(client_ip, max_allowed=2, cookie_used=cookie_used)
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Free analysis limit reached (2 free analyses). Please sign up or log in to continue analyzing resumes."
        )
    return None, client_ip


@api_router.get("/health")
async def health_check():
    try:
        onet_service = get_onet_service()
        supabase_configured = auth_service.is_configured()
        return {
            "status": "healthy",
            "onet_credentials_present": onet_service.has_credentials(),
            "gemini_configured": bool(runtime_settings["gemini_api_key"]),
            "auth_provider": auth_service.provider,
            "supabase_active": supabase_configured
        }
    except Exception as e:
        logger.error(f"Health check error: {e}")
        return {
            "status": "degraded"
        }


@api_router.get("/auth/provider")
async def get_auth_provider():
    """Get the active authentication provider."""
    configured = auth_service.is_configured()
    return {
        "provider": auth_service.provider,
        "supabase_active": configured,
        "supabase_configured": configured
    }


# ==========================================
# Authentication & User Management Routes
# ==========================================

@api_router.post("/auth/register", response_model=AuthResponse, dependencies=[Depends(rate_limit_register)])
@api_router.post("/auth/signup", response_model=AuthResponse, dependencies=[Depends(rate_limit_register)])
async def register_user(payload: UserRegisterRequest, request: Request, response: Response):
    """Register a new user account and issue an HttpOnly session cookie when confirmed."""
    try:
        user_dict, token = auth_service.register(
            email=payload.email,
            full_name=payload.full_name,
            password=payload.password,
            email_redirect_to=_get_public_redirect_url(request),
        )
        if not user_dict or not token:
            return AuthResponse(
                user=None,
                token="",
                message="Registration received. Please verify your email address from your inbox before logging in."
            )
        _set_session_cookie(response, request, token)
        return AuthResponse(
            user=UserResponse(**user_dict),
            token="",
            message="Account registered successfully"
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Registration error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Internal server error during registration")


@api_router.post("/auth/login", response_model=AuthResponse, dependencies=[Depends(rate_limit_login)])
async def login_user(payload: UserLoginRequest, request: Request, response: Response):
    """Authenticate with email and password to set an HttpOnly session cookie or issue an MFA challenge."""
    try:
        user_dict, token, temp_mfa_token = auth_service.login(
            email=payload.email,
            password=payload.password
        )
        if temp_mfa_token:
            return AuthResponse(
                mfa_required=True,
                temp_token=temp_mfa_token,
                message="Two-Factor Authentication required. Please enter your 6-digit code."
            )
        if token:
            _set_session_cookie(response, request, token)
        return AuthResponse(
            user=UserResponse(**user_dict),
            token="",
            message="Logged in successfully"
        )
    except ValueError as e:
        raise HTTPException(status_code=401, detail=str(e))
    except Exception as e:
        logger.error(f"Login error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Internal server error during login")


@api_router.post("/auth/supabase-callback", response_model=AuthResponse, dependencies=[Depends(rate_limit_login)])
async def supabase_auth_callback(payload: SupabaseCallbackRequest, request: Request, response: Response):
    """Exchange a Supabase confirmation access_token fragment into an HttpOnly session cookie."""
    try:
        user_dict, token, temp_mfa_token = auth_service.exchange_supabase_access_token(payload.access_token)
        if temp_mfa_token:
            return AuthResponse(
                mfa_required=True,
                temp_token=temp_mfa_token,
                message="Email confirmed. Please log in and complete Two-Factor Authentication."
            )
        if token:
            _set_session_cookie(response, request, token)
        return AuthResponse(
            user=UserResponse(**user_dict),
            token="",
            message="Email verified and signed in successfully!"
        )
    except ValueError as e:
        raise HTTPException(status_code=401, detail=str(e))
    except Exception as e:
        logger.error(f"Supabase callback error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Error finalizing email verification")


@api_router.post("/auth/mfa/verify-login", response_model=AuthResponse, dependencies=[Depends(rate_limit_mfa)])
async def verify_mfa_login(payload: MfaVerifyLoginRequest, request: Request, response: Response):
    """Verify 6-digit TOTP code during two-factor login challenge."""
    try:
        attempt_cookie = request.cookies.get(MFA_LOCK_COOKIE_NAME)
        user_dict, token = auth_service.verify_mfa_login(
            payload.temp_token,
            payload.code,
            attempt_cookie_token=attempt_cookie,
        )
        _set_session_cookie(response, request, token)
        response.delete_cookie(
            key=MFA_LOCK_COOKIE_NAME,
            path="/",
            samesite="lax",
            secure=_is_https_request(request),
            httponly=True,
        )
        return AuthResponse(
            user=UserResponse(**user_dict),
            token="",
            message="Two-factor authentication verified successfully"
        )
    except MfaAttemptError as e:
        err_resp = JSONResponse(status_code=400, content={"detail": str(e)})
        if e.attempt_cookie:
            err_resp.set_cookie(
                key=MFA_LOCK_COOKIE_NAME,
                value=e.attempt_cookie,
                httponly=True,
                samesite="lax",
                secure=_is_https_request(request),
                max_age=300,
                path="/",
            )
        return err_resp
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"MFA verify login error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Error verifying MFA code")


@api_router.post("/auth/mfa/setup", response_model=MfaSetupResponse, dependencies=[Depends(rate_limit_mfa)])
async def setup_mfa(request: Request, response: Response, user: Dict[str, Any] = Depends(_get_authenticated_user)):
    """Generate 2FA secret and local SVG QR code for Authenticator apps."""
    try:
        setup_data = auth_service.setup_mfa(user)
        setup_cookie = setup_data.pop("_setup_cookie", None)
        if setup_cookie:
            response.set_cookie(
                key=MFA_SETUP_COOKIE_NAME,
                value=setup_cookie,
                httponly=True,
                samesite="lax",
                secure=_is_https_request(request),
                max_age=MFA_SETUP_TTL_SECONDS,
                path="/",
            )
        return MfaSetupResponse(**setup_data)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"MFA setup error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Unable to initialize Two-Factor Authentication setup")


@api_router.post("/auth/mfa/enable", dependencies=[Depends(rate_limit_mfa)])
async def enable_mfa(
    payload: MfaEnableRequest,
    request: Request,
    response: Response,
    user: Dict[str, Any] = Depends(_get_authenticated_user)
):
    """Verify 6-digit code and permanently enable MFA on account."""
    try:
        setup_cookie = request.cookies.get(MFA_SETUP_COOKIE_NAME)
        result = auth_service.enable_mfa(user, payload.secret, payload.code, setup_cookie_token=setup_cookie)
        response.delete_cookie(
            key=MFA_SETUP_COOKIE_NAME,
            path="/",
            samesite="lax",
            secure=_is_https_request(request),
            httponly=True,
        )
        return result
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"MFA enable error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Unable to enable Two-Factor Authentication")


@api_router.post("/auth/mfa/disable", dependencies=[Depends(rate_limit_mfa)])
async def disable_mfa(user: Dict[str, Any] = Depends(_get_authenticated_user)):
    """Disable 2FA on account."""
    try:
        return auth_service.disable_mfa(user)
    except Exception as e:
        logger.error(f"MFA disable error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Unable to disable Two-Factor Authentication")


@api_router.post("/auth/forgot-password", dependencies=[Depends(rate_limit_forgot_password)])
async def forgot_password(payload: ForgotPasswordRequest, request: Request):
    """Initiate password recovery email for the user."""
    try:
        return auth_service.forgot_password(payload.email, redirect_to=_get_public_redirect_url(request))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Forgot password error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Error initiating password reset")


@api_router.post("/auth/reset-password", dependencies=[Depends(rate_limit_reset_password)])
async def reset_password(payload: ResetPasswordRequest):
    """Verify recovery token (code or email link) and update user password."""
    try:
        return auth_service.reset_password(
            payload.email,
            payload.code,
            payload.new_password,
            recovery_token=payload.recovery_token,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Reset password error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Error resetting password")


@api_router.get("/auth/me", response_model=UserResponse)
async def get_current_user(user: Dict[str, Any] = Depends(_get_authenticated_user)):
    """Retrieve the currently authenticated user profile."""
    return UserResponse(**user)


@api_router.post("/auth/profile", response_model=AuthResponse, dependencies=[Depends(rate_limit_profile_update)])
async def update_user_profile(
    payload: UpdateProfileRequest,
    request: Request,
    response: Response,
    user: Dict[str, Any] = Depends(_get_authenticated_user)
):
    """Update authenticated user's display name / username and refresh session cookie."""
    try:
        updated_user, new_token = auth_service.update_profile(user, payload.full_name)
        _set_session_cookie(response, request, new_token)
        return AuthResponse(
            user=UserResponse(**updated_user),
            token="",
            message="Username updated successfully"
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Profile update error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Unable to update username")


@api_router.post("/auth/change-password", dependencies=[Depends(rate_limit_reset_password)])
async def change_user_password(
    payload: ChangePasswordRequest,
    request: Request,
    response: Response,
    user: Dict[str, Any] = Depends(_get_authenticated_user)
):
    """Verify current password, update password, invalidate older sessions, and keep current session active."""
    try:
        _, new_token = auth_service.change_password(user, payload.current_password, payload.new_password)
        _set_session_cookie(response, request, new_token)
        return {
            "status": "success",
            "message": "Password updated successfully! Older sessions have been signed out."
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Change password error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Unable to update password")


@api_router.post("/auth/delete-account", dependencies=[Depends(rate_limit_reset_password)])
async def delete_user_account(
    payload: DeleteAccountRequest,
    request: Request,
    response: Response,
    authorization: Optional[str] = Header(None),
    user: Dict[str, Any] = Depends(_get_authenticated_user),
):
    """Permanently delete the authenticated user's account, profile, MFA config, and saved evaluations."""
    try:
        token = _extract_token(request, authorization)
        result = auth_service.delete_account(
            user_dict=user,
            password=payload.password,
            confirmation=payload.confirmation,
            token=token,
        )
        _clear_session_cookie(response, request)
        return result
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Account deletion error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="Unable to delete account")


@api_router.post("/auth/logout")
async def logout_user(request: Request, response: Response, authorization: Optional[str] = Header(None)):
    """Log out, revoke the current session token, and clear the session cookie."""
    token = _extract_token(request, authorization)
    if token:
        auth_service.logout(token)
    _clear_session_cookie(response, request)
    return {"status": "success", "message": "Logged out successfully"}


# ==========================================
# Core Resume Analysis Endpoints
# ==========================================

@api_router.get("/samples")
async def get_samples():
    """Return list of pre-configured sample resumes for instant testing."""
    summary_list = []
    for k, v in SAMPLE_RESUMES.items():
        summary_list.append({
            "id": v["id"],
            "title": v["title"],
            "candidate_name": v["candidate_name"],
            "headline": v["headline"],
            "experience": v["experience"]
        })
    return summary_list


@api_router.post("/analyze/sample/{sample_id}", response_model=AnalysisResult, dependencies=[Depends(rate_limit_upload)])
async def analyze_sample(
    request: Request,
    response: Response,
    sample_id: str,
    authorization: Optional[str] = Header(None)
):
    """Analyze one of the pre-configured sample resumes."""
    auth_user, client_ip = check_analysis_quota(request, authorization)
    if sample_id not in SAMPLE_RESUMES:
        raise HTTPException(status_code=404, detail="Sample resume not found")
    
    agent = get_cv_agent()
    sample_text = SAMPLE_RESUMES[sample_id]["text"]
    result = await agent.analyze(sample_text)
    if auth_user is None:
        _record_guest_usage(request, response, client_ip)
    else:
        _save_user_evaluation(auth_user, result)
    return result


@api_router.get("/analyze/quota")
async def get_analysis_quota(request: Request, authorization: Optional[str] = Header(None)):
    """Return remaining guest analysis quota or unlimited status for logged-in user."""
    token = _extract_token(request, authorization)
    if token:
        user = auth_service.get_user_by_token(token)
        if user:
            return {"authenticated": True, "remaining": -1, "max_allowed": -1}
    client_ip = InMemoryRateLimiter.get_client_ip(request)
    cookie_used = _get_guest_cookie_count(request)
    remaining = rate_limiter.get_guest_remaining(client_ip, max_allowed=2, cookie_used=cookie_used)
    return {"authenticated": False, "remaining": remaining, "max_allowed": 2}


@api_router.post("/analyze/upload", response_model=AnalysisResult, dependencies=[Depends(rate_limit_upload)])
async def analyze_upload(
    request: Request,
    response: Response,
    file: UploadFile = File(...),
    authorization: Optional[str] = Header(None)
):
    """Upload and analyze a resume file (PDF, DOCX, or TXT)."""
    auth_user, client_ip = check_analysis_quota(request, authorization)

    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > MAX_UPLOAD_BYTES + 16384:
                raise HTTPException(
                    status_code=413,
                    detail="File size exceeds Vercel's 4.5MB serverless limit. Please compress the document or retry with smaller text."
                )
        except ValueError:
            pass

    filename = file.filename.lower() if file.filename else ""
    chunks: List[bytes] = []
    total_bytes = 0
    while True:
        chunk = await file.read(65536)
        if not chunk:
            break
        total_bytes += len(chunk)
        if total_bytes > MAX_UPLOAD_BYTES:
            raise HTTPException(
                status_code=413,
                detail="File size exceeds Vercel's 4.5MB serverless limit. Please compress the document."
            )
        chunks.append(chunk)
    contents = b"".join(chunks)

    raw_text = ""
    try:
        if filename.endswith(".pdf") or contents.startswith(b"%PDF"):
            raw_text = ResumeParser.extract_text_from_pdf(contents)
        elif filename.endswith(".docx") or contents.startswith(b"PK\x03\x04"):
            raw_text = ResumeParser.extract_text_from_docx(contents)
        elif filename.endswith(".txt"):
            raw_text = contents.decode("utf-8", errors="ignore")
        else:
            raise HTTPException(
                status_code=400,
                detail="Unsupported file format. Please upload a PDF, DOCX, or TXT resume."
            )
    except HTTPException:
        raise
    except ValueError as e:
        logger.warning(f"Validation/parse error for uploaded file {filename}: {e}")
        raise HTTPException(status_code=400, detail="Unable to parse the uploaded document. Please verify the file is not corrupted.")
    except Exception as e:
        logger.error(f"Error parsing uploaded file {filename}: {e}", exc_info=True)
        raise HTTPException(status_code=400, detail="Failed to read uploaded resume file.")

    if not raw_text.strip():
        raise HTTPException(status_code=400, detail="The uploaded document contains no readable text. Please check the file.")

    is_resume_valid, resume_warning = ResumeParser.validate_is_resume(raw_text)
    if not is_resume_valid:
        raise HTTPException(status_code=422, detail=resume_warning)

    try:
        agent = get_cv_agent()
        result = await agent.analyze(raw_text)
        if auth_user is None:
            _record_guest_usage(request, response, client_ip)
        else:
            _save_user_evaluation(auth_user, result)
        return result
    except Exception as e:
        logger.error(f"Analysis engine error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="An internal error occurred while analyzing your resume.")


@api_router.post("/analyze/text", response_model=AnalysisResult, dependencies=[Depends(rate_limit_upload)])
async def analyze_text(
    request: Request,
    response: Response,
    payload: TextAnalyzeRequest,
    authorization: Optional[str] = Header(None)
):
    """Analyze pasted resume text."""
    auth_user, client_ip = check_analysis_quota(request, authorization)
    if not payload.text.strip():
        raise HTTPException(status_code=400, detail="Resume text cannot be empty.")

    is_resume_valid, resume_warning = ResumeParser.validate_is_resume(payload.text)
    if not is_resume_valid:
        raise HTTPException(status_code=422, detail=resume_warning)

    try:
        agent = get_cv_agent()
        result = await agent.analyze(payload.text)
        if auth_user is None:
            _record_guest_usage(request, response, client_ip)
        else:
            _save_user_evaluation(auth_user, result)
        return result
    except Exception as e:
        logger.error(f"Analysis engine error: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail="An internal error occurred while analyzing your resume.")


# ==========================================
# Saved Evaluation History (Supabase / SQLite)
# ==========================================

@api_router.get("/evaluations")
async def list_saved_evaluations(
    limit: int = Query(default=20, ge=1, le=50),
    user: Dict[str, Any] = Depends(_get_authenticated_user)
):
    """List saved CV evaluations for the authenticated user."""
    items = persistence_store.list_evaluations(
        user_id=str(user["id"]),
        limit=limit,
        supabase_url=runtime_settings["supabase_url"],
        supabase_key=runtime_settings["supabase_key"],
        sb_access_token=user.get("sb_access_token"),
    )
    return {"evaluations": items}


@api_router.get("/evaluations/{eval_id}")
async def get_saved_evaluation(
    eval_id: str,
    user: Dict[str, Any] = Depends(_get_authenticated_user)
):
    """Fetch a saved CV evaluation belonging to the authenticated user."""
    data = persistence_store.get_evaluation(
        eval_id=eval_id,
        user_id=str(user["id"]),
        supabase_url=runtime_settings["supabase_url"],
        supabase_key=runtime_settings["supabase_key"],
        sb_access_token=user.get("sb_access_token"),
    )
    if not data:
        raise HTTPException(status_code=404, detail="Evaluation not found")
    return data


@api_router.delete("/evaluations/{eval_id}")
async def delete_saved_evaluation(
    eval_id: str,
    user: Dict[str, Any] = Depends(_get_authenticated_user)
):
    """Delete a saved CV evaluation belonging to the authenticated user."""
    deleted = persistence_store.delete_evaluation(
        eval_id=eval_id,
        user_id=str(user["id"]),
        supabase_url=runtime_settings["supabase_url"],
        supabase_key=runtime_settings["supabase_key"],
        sb_access_token=user.get("sb_access_token"),
    )
    if not deleted:
        raise HTTPException(status_code=404, detail="Evaluation not found")
    return {"status": "success"}


@api_router.get("/onet/search")
async def onet_search(q: str = Query(..., min_length=1), limit: int = 10):
    """Search O*NET occupations by keyword or technology."""
    onet_service = get_onet_service()
    results = await onet_service.search_occupations(q, limit=limit)
    return {
        "query": q,
        "count": len(results),
        "results": results
    }


@api_router.get("/onet/occupation/{soc_code}")
async def get_occupation_details(soc_code: str):
    """Retrieve full details for an O*NET occupation."""
    onet_service = get_onet_service()
    details = await onet_service.get_occupation_details(soc_code)
    if not details:
        raise HTTPException(status_code=404, detail="Occupation not found")
    return details


@api_router.get("/onet/skills/{soc_code}")
async def get_occupation_skills(soc_code: str):
    """Get required skills for an occupation."""
    onet_service = get_onet_service()
    skills = await onet_service.get_occupation_skills(soc_code)
    if not skills:
        raise HTTPException(status_code=404, detail="Occupation not found")
    return skills


@api_router.get("/onet/knowledge/{soc_code}")
async def get_occupation_knowledge(soc_code: str):
    """Get knowledge domains for an occupation."""
    onet_service = get_onet_service()
    knowledge = await onet_service.get_occupation_knowledge(soc_code)
    if not knowledge:
        raise HTTPException(status_code=404, detail="Occupation not found")
    return knowledge


@api_router.get("/onet/technology/{soc_code}")
async def get_occupation_technology(soc_code: str):
    """Get technology and software skills for an occupation."""
    onet_service = get_onet_service()
    technology = await onet_service.get_occupation_technology(soc_code)
    if not technology:
        raise HTTPException(status_code=404, detail="Occupation not found")
    return technology


@api_router.get("/onet/hot-technologies")
async def get_hot_technologies():
    """Retrieve in-demand hot technologies from O*NET taxonomy."""
    onet_service = get_onet_service()
    return onet_service.get_hot_technologies()


@api_router.post("/onet/test", dependencies=[Depends(rate_limit_diagnostics)])
async def test_onet_connection(user: Dict[str, Any] = Depends(_get_authenticated_user)):
    """Test connection to the O*NET Web Services API (authenticated)."""
    onet_service = get_onet_service()
    return await onet_service.test_connection()


@api_router.post("/supabase/test", dependencies=[Depends(rate_limit_diagnostics)])
async def test_supabase_connection(user: Dict[str, Any] = Depends(_get_authenticated_user)):
    """Test connection to the configured Supabase instance (authenticated)."""
    return auth_service.test_supabase_connection()


@api_router.post("/chat", response_model=ChatResponse, dependencies=[Depends(rate_limit_chat)])
async def chat_with_agent(
    req: ChatRequest,
    user: Dict[str, Any] = Depends(_get_authenticated_user)
):
    """Interactive conversational agent for career advice based on the analyzed CV (authenticated)."""
    try:
        agent = get_cv_agent()
        response = await agent.chat(
            message=req.message,
            chat_history=req.chat_history,
            analysis_context=req.analysis_context
        )
        return response
    except Exception as e:
        logger.error(f"Chat agent error: {e}", exc_info=True)
        return ChatResponse(
            reply="I encountered an issue processing that query. Please try again or rephrase your question.",
            suggested_questions=[
                "What are the top career recommendations for my profile?",
                "Which skill gaps should I prioritize first?"
            ]
        )


@api_router.post("/builder/generate-summary", response_model=SummaryAgentResponse, dependencies=[Depends(rate_limit_chat)])
async def generate_builder_summary(
    req: SummaryAgentRequest,
    user: Dict[str, Any] = Depends(_get_authenticated_user)
):
    """AI Agent endpoint to write or refine resume professional summary on demand (user must be authenticated)."""
    try:
        agent = get_cv_agent()
        res = await agent.generate_professional_summary(
            user_instruction=req.user_instruction or "",
            current_summary=req.current_summary or "",
            target_title=req.target_title or "",
            skills=req.skills,
            experience_highlights=req.experience_highlights,
            custom_gemini_key=req.custom_gemini_key or runtime_settings.get("gemini_api_key", ""),
        )
        return SummaryAgentResponse(
            summary=res["summary"],
            suggested_refinements=res.get("suggested_refinements", [])
        )
    except Exception as e:
        logger.error(f"Summary Agent error: {e}", exc_info=True)
        return SummaryAgentResponse(
            summary="Results-oriented technical professional with a track record of building reliable, maintainable software and driving project success.",
            suggested_refinements=[
                "Make it more concise (2 sentences)",
                "Highlight technical architecture & scale"
            ]
        )



# Custom Swagger UI route without inline scripts (using external bundle + cryptographic nonce)
SWAGGER_INIT_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "static", "assets", "swagger-init.js")
if not os.path.exists(SWAGGER_INIT_PATH):
    SWAGGER_INIT_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "frontend", "public", "assets", "swagger-init.js")

@app.get("/assets/swagger-init.js", include_in_schema=False)
async def serve_swagger_init():
    if os.path.exists(SWAGGER_INIT_PATH):
        return FileResponse(SWAGGER_INIT_PATH, media_type="application/javascript")
    raise HTTPException(status_code=404, detail="File not found")

@app.get("/api/docs", include_in_schema=False)
@app.get("/docs", include_in_schema=False)
async def custom_swagger_ui_html(request: Request):
    nonce = getattr(request.state, "csp_nonce", secrets.token_urlsafe(16))
    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>O*NET AI CV Analyzer - Swagger UI</title>
    <link rel="stylesheet" type="text/css" href="https://cdn.jsdelivr.net/npm/swagger-ui-dist@5/swagger-ui.css" />
</head>
<body>
    <div id="swagger-ui"></div>
    <script nonce="{nonce}" src="https://cdn.jsdelivr.net/npm/swagger-ui-dist@5/swagger-ui-bundle.js"></script>
    <script nonce="{nonce}" src="https://cdn.jsdelivr.net/npm/swagger-ui-dist@5/swagger-ui-standalone-preset.js"></script>
    <script nonce="{nonce}" src="/assets/swagger-init.js"></script>
</body>
</html>"""
    return HTMLResponse(content=html)

# Mount API router strictly under /api to avoid duplicate OpenAPI specs and SPA route collisions
app.include_router(api_router, prefix="/api")


# Serve built static frontend files if they exist
STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")
ROOT_STATIC = os.path.join(os.path.dirname(os.path.dirname(__file__)), "static")
FRONTEND_DIST = os.path.join(os.path.dirname(os.path.dirname(__file__)), "frontend", "dist")
PUBLIC_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "frontend", "public")

if not os.path.exists(STATIC_DIR):
    if os.path.exists(ROOT_STATIC):
        STATIC_DIR = ROOT_STATIC
    elif os.path.exists(FRONTEND_DIST):
        STATIC_DIR = FRONTEND_DIST


def _resolve_root_asset(filename: str) -> Optional[str]:
    for directory in (STATIC_DIR, ROOT_STATIC, PUBLIC_DIR):
        candidate = os.path.join(directory, filename)
        if os.path.isfile(candidate):
            return candidate
    return None


@app.get("/favicon.svg", include_in_schema=False)
async def serve_favicon_svg():
    path = _resolve_root_asset("favicon.svg")
    if path:
        return FileResponse(path, media_type="image/svg+xml")
    raise HTTPException(status_code=404, detail="File not found")


@app.get("/icons.svg", include_in_schema=False)
async def serve_icons_svg():
    path = _resolve_root_asset("icons.svg")
    if path:
        return FileResponse(path, media_type="image/svg+xml")
    raise HTTPException(status_code=404, detail="File not found")


if os.path.exists(STATIC_DIR):
    assets_dir = os.path.join(STATIC_DIR, "assets")
    if os.path.exists(assets_dir):
        app.mount("/assets", StaticFiles(directory=assets_dir), name="assets")

    @app.get("/")
    async def serve_root(request: Request):
        index_file = os.path.join(STATIC_DIR, "index.html")
        if os.path.exists(index_file):
            with open(index_file, "r", encoding="utf-8") as f:
                html = f.read()
            return HTMLResponse(content=html, headers={"Cache-Control": "no-store, max-age=0"})
        return {"message": "CV Analyzer API is running. Frontend static build not yet generated."}

    @app.get("/{full_path:path}")
    async def serve_frontend(full_path: str, request: Request):
        if full_path.startswith("api"):
            raise HTTPException(status_code=404, detail="API route not found")
        # Block access to sensitive dotfiles and data files
        normalized = urllib.parse.unquote(full_path).lower().lstrip("/")
        if bool(re.search(r'(^|/)\.(?!well-known)', normalized)) or "supabase_accounts.json" in normalized or normalized.startswith("backend/data"):
            raise HTTPException(status_code=403, detail="Forbidden: Access to sensitive files is blocked.")
        index_file = os.path.join(STATIC_DIR, "index.html")
        if os.path.exists(index_file):
            with open(index_file, "r", encoding="utf-8") as f:
                html = f.read()
            return HTMLResponse(content=html, headers={"Cache-Control": "no-store, max-age=0"})
        return {"message": "CV Analyzer API is running. Frontend static build not yet generated."}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("backend.main:app", host="127.0.0.1", port=8000, reload=True)