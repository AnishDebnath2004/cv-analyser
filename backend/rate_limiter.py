import os
import sys
import hmac
import time
import hashlib
import ipaddress
import threading
from typing import Dict, List, Tuple, Optional, Set
from fastapi import Request, HTTPException, status
import logging

_current_dir = os.path.dirname(os.path.abspath(__file__))
_parent_dir = os.path.dirname(_current_dir)
for _p in (_current_dir, _parent_dir):
    if _p and os.path.isdir(_p) and _p not in sys.path:
        sys.path.insert(0, _p)

try:
    from backend.storage import persistence_store, PersistenceStore
except ImportError:
    from storage import persistence_store, PersistenceStore

logger = logging.getLogger("rate_limiter")


def _parse_valid_ip(raw_value: Optional[str]) -> Optional[str]:
    """Validate and normalize an IPv4/IPv6 address string."""
    if not raw_value:
        return None
    candidate = raw_value.strip()
    if not candidate or len(candidate) > 64:
        return None
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        return None


def _get_trusted_proxies() -> Set[str]:
    defaults = {"127.0.0.1", "::1"}
    extra = os.getenv("TRUSTED_PROXIES", "")
    for item in extra.split(","):
        parsed = _parse_valid_ip(item)
        if parsed:
            defaults.add(parsed)
    return defaults


class InMemoryRateLimiter:
    """
    Thread-safe sliding window rate limiter backed by persistent SQLite storage
    (and optional signed guest quota cookies for multi-instance serverless deployments).
    Returns HTTP 429 Too Many Requests when rate limits are exceeded.
    """

    def __init__(self, store: Optional[PersistenceStore] = None):
        self._lock = threading.Lock()
        self._store = store or persistence_store

    def check_guest_quota(self, client_ip: str, max_allowed: int = 2, cookie_used: int = 0) -> Tuple[bool, int]:
        """
        Check if an anonymous guest has remaining free analyses.
        Combines persistent DB count and signed HttpOnly cookie count.
        """
        db_used = self._store.get_guest_used(client_ip)
        used = max(db_used, cookie_used)
        if used >= max_allowed:
            return False, 0
        return True, max_allowed - used

    def record_guest_analysis(self, client_ip: str):
        """Record an analysis consumption for an anonymous guest IP."""
        self._store.increment_guest_used(client_ip, time.time())

    def get_guest_remaining(self, client_ip: str, max_allowed: int = 2, cookie_used: int = 0) -> int:
        """Get remaining free analyses for an anonymous guest."""
        db_used = self._store.get_guest_used(client_ip)
        used = max(db_used, cookie_used)
        return max(0, max_allowed - used)

    @staticmethod
    def sign_guest_quota(count: int, secret_key: bytes) -> str:
        val = str(max(0, int(count)))
        sig = hmac.new(secret_key, f"gq:{val}".encode("utf-8"), hashlib.sha256).hexdigest()[:32]
        return f"{val}.{sig}"

    @staticmethod
    def verify_guest_quota(cookie_val: Optional[str], secret_key: bytes) -> int:
        if not cookie_val or "." not in cookie_val:
            return 0
        try:
            val_str, sig = cookie_val.split(".", 1)
            expected = hmac.new(secret_key, f"gq:{val_str}".encode("utf-8"), hashlib.sha256).hexdigest()[:32]
            if hmac.compare_digest(expected, sig):
                return max(0, int(val_str))
        except Exception:
            pass
        return 0

    @staticmethod
    def get_client_ip(request: Request) -> str:
        """
        Resolve the client IP securely without blindly trusting spoofable proxy headers.
        Proxy headers are only honored when running behind Vercel or a configured trusted proxy.
        """
        direct_ip = _parse_valid_ip(request.client.host if request.client else None)
        trusted_proxies = _get_trusted_proxies()
        is_vercel = bool(os.environ.get("VERCEL") or os.environ.get("VERCEL_ENV"))
        trust_proxy = (
            is_vercel
            or os.getenv("TRUST_PROXY_HEADERS", "").lower() in ("1", "true", "yes")
            or (direct_ip is not None and direct_ip in trusted_proxies)
        )

        if trust_proxy:
            if os.getenv("TRUST_CLOUDFLARE", "").lower() in ("1", "true", "yes"):
                cf_ip = _parse_valid_ip(request.headers.get("cf-connecting-ip"))
                if cf_ip:
                    return cf_ip

            if is_vercel:
                for hdr in ("x-vercel-forwarded-for", "x-real-ip"):
                    raw = request.headers.get(hdr)
                    if raw:
                        ip = _parse_valid_ip(raw.split(",")[-1])
                        if ip:
                            return ip

            x_forwarded = request.headers.get("x-forwarded-for")
            if x_forwarded:
                parts = [p.strip() for p in x_forwarded.split(",") if p.strip()]
                for part in reversed(parts):
                    ip = _parse_valid_ip(part)
                    if ip and ip not in trusted_proxies:
                        return ip

            x_real = _parse_valid_ip(request.headers.get("x-real-ip"))
            if x_real:
                return x_real

        return direct_ip or "127.0.0.1"

    def check(self, key: str, max_requests: int, window_seconds: int) -> Tuple[bool, int, int]:
        """
        Check if a request is allowed using atomic SQLite sliding-window state.
        Returns: (is_allowed, remaining_attempts, retry_after_seconds)
        """
        return self._store.check_rate_limit(key, max_requests, window_seconds, time.time())

    def enforce(self, request: Request, bucket: str, max_requests: int, window_seconds: int, action_name: str = "requests"):
        """Enforce rate limit for an incoming request or raise HTTP 429."""
        client_ip = self.get_client_ip(request)
        rate_key = f"{bucket}:{client_ip}"

        allowed, remaining, retry_after = self.check(rate_key, max_requests, window_seconds)
        if not allowed:
            logger.warning(f"Rate limit exceeded for IP {client_ip} on action '{bucket}'")
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"Too many {action_name}. Please wait {retry_after} seconds before trying again.",
                headers={"Retry-After": str(retry_after)}
            )


# Global instance
rate_limiter = InMemoryRateLimiter()


# FastAPI Dependency callables
def rate_limit_login(request: Request):
    """Allow up to 5 login attempts per minute per IP."""
    rate_limiter.enforce(request, bucket="auth_login", max_requests=5, window_seconds=60, action_name="login attempts")


def rate_limit_register(request: Request):
    """Allow up to 5 registration attempts per 10 minutes per IP."""
    rate_limiter.enforce(request, bucket="auth_register", max_requests=5, window_seconds=600, action_name="registration attempts")


def rate_limit_forgot_password(request: Request):
    """Allow up to 3 password recovery attempts per 10 minutes per IP."""
    rate_limiter.enforce(request, bucket="auth_forgot_password", max_requests=3, window_seconds=600, action_name="password reset attempts")


def rate_limit_reset_password(request: Request):
    """Allow up to 5 password reset verification attempts per 15 minutes per IP."""
    rate_limiter.enforce(request, bucket="auth_reset_password", max_requests=5, window_seconds=900, action_name="password reset verifications")


def rate_limit_mfa(request: Request):
    """Allow up to 5 MFA verification attempts per minute per IP."""
    rate_limiter.enforce(request, bucket="auth_mfa", max_requests=5, window_seconds=60, action_name="MFA verification attempts")


def rate_limit_upload(request: Request):
    """Allow up to 20 resume analyses per minute per IP."""
    rate_limiter.enforce(request, bucket="analyze_upload", max_requests=20, window_seconds=60, action_name="resume analysis requests")


def rate_limit_chat(request: Request):
    """Allow up to 15 AI career chat messages per minute per IP."""
    rate_limiter.enforce(request, bucket="career_chat", max_requests=15, window_seconds=60, action_name="chat messages")


def rate_limit_diagnostics(request: Request):
    """Allow up to 10 external service connectivity tests per minute per IP."""
    rate_limiter.enforce(request, bucket="diagnostics", max_requests=10, window_seconds=60, action_name="connection tests")


def rate_limit_profile_update(request: Request):
    """Allow up to 15 profile updates per 5 minutes per IP."""
    rate_limiter.enforce(request, bucket="auth_profile", max_requests=15, window_seconds=300, action_name="profile updates")

