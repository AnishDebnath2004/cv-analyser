import os
import re
import sys
import hmac
import json
import secrets
import hashlib
import logging
import threading
from datetime import datetime
from typing import Optional, Dict, Any, Tuple
import httpx

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

_current_dir = os.path.dirname(os.path.abspath(__file__))
_parent_dir = os.path.dirname(_current_dir)
for _p in (_current_dir, _parent_dir, os.getcwd(), os.environ.get("LAMBDA_TASK_ROOT", "/var/task")):
    if _p and os.path.isdir(_p) and _p not in sys.path:
        sys.path.insert(0, _p)

try:
    from backend.mfa_service import mfa_service
    from backend.qr_generator import generate_qr_svg_data_uri
    from backend.storage import (
        persistence_store,
        PersistenceStore,
        is_serverless_env,
        encrypt_json,
        decrypt_json,
        b64url_encode,
        b64url_decode,
    )
except ImportError:
    from mfa_service import mfa_service
    from qr_generator import generate_qr_svg_data_uri
    from storage import (
        persistence_store,
        PersistenceStore,
        is_serverless_env,
        encrypt_json,
        decrypt_json,
        b64url_encode,
        b64url_decode,
    )

logger = logging.getLogger("supabase_auth")

EMAIL_REGEX = re.compile(r"^[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+$")
SESSION_TTL_SECONDS = 86400  # 24 hours
MFA_CHALLENGE_TTL_SECONDS = 300  # 5 minutes
MFA_SETUP_TTL_SECONDS = 600  # 10 minutes
PBKDF2_ITERATIONS = 600_000


class MfaAttemptError(ValueError):
    """MFA validation error carrying an optional signed attempt counter cookie."""

    def __init__(self, message: str, attempt_cookie: Optional[str] = None):
        super().__init__(message)
        self.attempt_cookie = attempt_cookie


def hash_password(password: str, salt: Optional[bytes] = None, iterations: int = PBKDF2_ITERATIONS) -> Tuple[str, str]:
    """Cryptographically hash a password using PBKDF2-HMAC-SHA256 with a random salt."""
    if salt is None:
        salt = secrets.token_bytes(16)
    hashed = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"pbkdf2_sha256${iterations}${hashed.hex()}", salt.hex()


def verify_password(password: str, password_hash: str, salt_hex: str) -> bool:
    """Verify a plain password against stored hash and salt in constant time."""
    if not password or len(password) > 128:
        return False
    try:
        salt = bytes.fromhex(salt_hex)
        if password_hash.startswith("pbkdf2_sha256$"):
            parts = password_hash.split("$", 2)
            if len(parts) != 3:
                return False
            iterations = int(parts[1])
            recalculated, _ = hash_password(password, salt, iterations=iterations)
            return secrets.compare_digest(recalculated, password_hash)
        legacy_hash = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 100_000).hex()
        return secrets.compare_digest(legacy_hash, password_hash)
    except Exception:
        return False


class SupabaseAuthService:
    """
    User Authentication, MFA, and Session Management engine backed by Supabase Auth
    and persistent SQLite/PostgreSQL storage, using encrypted stateless tokens so
    multi-instance serverless deployments stay consistent.
    """

    def __init__(
        self,
        supabase_url: Optional[str] = None,
        supabase_key: Optional[str] = None,
        store: Optional[PersistenceStore] = None,
    ):
        self.supabase_url = (supabase_url if supabase_url is not None else os.getenv("SUPABASE_URL", "")).strip().rstrip("/")
        self.supabase_key = (
            supabase_key if supabase_key is not None else (
                os.getenv("SUPABASE_KEY") or os.getenv("SUPABASE_ANON_KEY") or ""
            )
        ).strip()
        self._store = store or persistence_store

        app_secret = os.getenv("APP_SECRET_TOKEN", "").strip()
        self._ephemeral_signing_key = False
        if app_secret:
            self._signing_key = hashlib.sha256(app_secret.encode("utf-8")).digest()
        else:
            local_key = None if is_serverless_env() else self._store.get_or_create_local_signing_key()
            if local_key:
                self._signing_key = local_key
                logger.info(
                    "APP_SECRET_TOKEN is not set; using persisted local signing key in DATA_DIR."
                )
            else:
                self._signing_key = secrets.token_bytes(32)
                self._ephemeral_signing_key = True
                logger.warning(
                    "APP_SECRET_TOKEN is not set; using an ephemeral signing key. "
                    "Sessions will not survive server restarts or multiple serverless instances."
                )

        self._lock = threading.Lock()
        self._pending_mfa_secrets: Dict[str, Dict[str, Any]] = {}

        self._init_optional_demo_user()

    @property
    def signing_key(self) -> bytes:
        return self._signing_key

    def _init_optional_demo_user(self):
        """Optionally seed a demo user only when explicitly enabled via environment variables."""
        if os.getenv("ENABLE_DEMO_USER", "").lower() not in ("1", "true", "yes"):
            return
        demo_password = os.getenv("DEMO_USER_PASSWORD", "").strip()
        if len(demo_password) < 8:
            return
        demo_email = os.getenv("DEMO_USER_EMAIL", "demo@pathfinder.ai").strip().lower()
        if not self._store.get_account(demo_email):
            pw_hash, salt_hex = hash_password(demo_password)
            self._store.upsert_account({
                "id": "demo-0000-0000-0000-000000000001",
                "email": demo_email,
                "full_name": "Alex Morgan",
                "password_hash": pw_hash,
                "salt": salt_hex,
                "mfa_enabled": False,
                "mfa_secret": None,
                "created_at": datetime.now().isoformat(),
                "last_login": datetime.now().isoformat(),
            })

    def _issue_session_token(
        self,
        user_dict: Dict[str, Any],
        sb_access_token: Optional[str] = None,
        issued_at: Optional[float] = None,
    ) -> str:
        """Issue an authenticated, expiring session token compatible across restarts and serverless instances."""
        if self._ephemeral_signing_key and sb_access_token and self.is_configured():
            return sb_access_token
        now = issued_at if issued_at is not None else datetime.now().timestamp()
        jti = secrets.token_hex(16)
        payload: Dict[str, Any] = {
            "id": str(user_dict["id"]),
            "email": user_dict["email"],
            "full_name": user_dict["full_name"],
            "mfa_enabled": bool(user_dict.get("mfa_enabled", False)),
            "created_at": user_dict.get("created_at"),
            "iat": now,
            "exp": now + SESSION_TTL_SECONDS,
            "jti": jti,
        }
        if sb_access_token:
            payload["sb_access_token"] = sb_access_token
        return encrypt_json(payload, self._signing_key, prefix="sb_v2")

    def _verify_session_token(self, token: str) -> Optional[Dict[str, Any]]:
        """Decrypt, authenticate, and validate expiration/revocation of an issued session token."""
        payload = decrypt_json(token, self._signing_key, expected_prefix="sb_v2")
        if not payload:
            return None

        now = datetime.now().timestamp()
        if now > float(payload.get("exp", 0)):
            return None

        jti = str(payload.get("jti", ""))
        email = str(payload.get("email", "")).lower()
        iat = float(payload.get("iat", 0))

        if jti and self._store.is_jti_revoked(jti):
            return None

        reset_ts = self._store.get_password_reset_at(email)
        if reset_ts is not None and iat < reset_ts:
            return None

        account = self._store.get_account(email)
        if not self.is_configured() and account is None:
            return None
        mfa_enabled = bool(account["mfa_enabled"]) if account else bool(payload.get("mfa_enabled", False))
        sb_access_token = payload.get("sb_access_token")
        sb_full_name = None

        if sb_access_token and self.is_configured():
            try:
                with httpx.Client(timeout=3.5) as client:
                    res = client.get(
                        f"{self.supabase_url}/auth/v1/user",
                        headers=self._get_headers(sb_access_token),
                    )
                    if res.status_code in (401, 403, 404):
                        return None
                    if res.status_code == 200:
                        sb_user = res.json() or {}
                        sb_full_name = (sb_user.get("user_metadata") or {}).get("full_name")
            except Exception as e:
                logger.warning(f"Supabase session revocation check notice: {e}")

        effective_name = (
            sb_full_name
            or payload.get("full_name")
            or (account.get("full_name") if account else None)
            or email.split("@")[0].capitalize()
        )

        result = {
            "id": str(payload["id"]),
            "email": email,
            "full_name": effective_name,
            "mfa_enabled": mfa_enabled,
            "created_at": payload.get("created_at"),
        }
        if sb_access_token:
            result["sb_access_token"] = sb_access_token
        return result

    @property
    def provider(self) -> str:
        return "supabase" if self.is_configured() else "local"

    def is_configured(self) -> bool:
        return bool(self.supabase_url and self.supabase_key)

    def is_supabase_active(self) -> bool:
        return self.is_configured()

    def update_credentials(self, supabase_url: str, supabase_key: str):
        if supabase_url:
            self.supabase_url = supabase_url.strip().rstrip("/")
        if supabase_key:
            self.supabase_key = supabase_key.strip()

    def update_supabase_credentials(self, supabase_url: str, supabase_key: str):
        self.update_credentials(supabase_url, supabase_key)

    def test_supabase_connection(self) -> Dict[str, Any]:
        return self.test_connection()

    def _get_headers(self, token: Optional[str] = None) -> Dict[str, str]:
        effective_key = self.supabase_key.strip()
        headers = {
            "Content-Type": "application/json",
        }
        if effective_key:
            headers["apikey"] = effective_key
        if token:
            headers["Authorization"] = f"Bearer {token}"
        elif effective_key:
            headers["Authorization"] = f"Bearer {effective_key}"
        return headers

    def test_connection(self) -> Dict[str, Any]:
        """Test connection to configured Supabase project."""
        if not self.is_configured():
            return {
                "success": False,
                "message": "Supabase URL and Key are not configured in environment variables."
            }
        try:
            with httpx.Client(timeout=4.0) as client:
                url = f"{self.supabase_url}/auth/v1/settings"
                res = client.get(url, headers={"apikey": self.supabase_key})
                if res.status_code == 200:
                    return {
                        "success": True,
                        "message": "Successfully connected to Supabase Auth."
                    }
                return {
                    "success": False,
                    "message": f"Supabase responded with status {res.status_code}"
                }
        except Exception as e:
            logger.error(f"Supabase ping error: {e}")
            return {"success": False, "message": "Unable to reach configured Supabase endpoint."}

    def register(
        self,
        email: str,
        full_name: str,
        password: str,
        email_redirect_to: Optional[str] = None,
    ) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        """
        Register a new user account.
        Returns (user_dict, session_token) or (None, None) when email confirmation is pending.
        """
        email = email.strip().lower()
        full_name = full_name.strip()

        if not email or len(email) > 254 or not EMAIL_REGEX.match(email):
            raise ValueError("A valid email address is required.")
        if not full_name or len(full_name) > 120:
            raise ValueError("Full name is required (max 120 characters).")
        if len(password) < 6 or len(password) > 128:
            raise ValueError("Password must be between 6 and 128 characters.")

        if self._store.get_account(email):
            raise ValueError("An account with this email address already exists. Please log in.")

        user_id = secrets.token_hex(16)
        created_at = datetime.now().isoformat()
        requires_email_confirmation = False
        sb_access_token = None

        if self.is_configured():
            try:
                with httpx.Client(timeout=5.0) as client:
                    signup_params = {"redirect_to": email_redirect_to} if email_redirect_to else None
                    res = client.post(
                        f"{self.supabase_url}/auth/v1/signup",
                        params=signup_params,
                        json={"email": email, "password": password, "data": {"full_name": full_name}},
                        headers=self._get_headers()
                    )
                    if res.status_code in (200, 201):
                        data = res.json()
                        sb_user = data.get("user") or data
                        if isinstance(sb_user, dict) and sb_user.get("identities") == []:
                            raise ValueError("An account with this email address already exists. Please log in.")
                        if sb_user and sb_user.get("id"):
                            user_id = str(sb_user["id"])
                            created_at = sb_user.get("created_at", created_at)
                        sb_access_token = data.get("access_token") or (data.get("session") or {}).get("access_token")
                        if not sb_access_token:
                            requires_email_confirmation = True
                    else:
                        err_data = {}
                        try:
                            err_data = res.json()
                        except Exception:
                            pass
                        msg = err_data.get("msg") or err_data.get("error_description") or err_data.get("message") or "Registration rejected by authentication provider."
                        raise ValueError(msg)
            except ValueError:
                raise
            except Exception as e:
                logger.error(f"Supabase signup error: {e}")
                raise ValueError("Authentication service is temporarily unavailable. Please try again later.")

        if self._store.get_account(email):
            raise ValueError("An account with this email address already exists. Please log in.")

        pw_hash, salt_hex = ("", "") if self.is_configured() else hash_password(password)
        self._store.upsert_account({
            "id": user_id,
            "email": email,
            "full_name": full_name,
            "password_hash": pw_hash,
            "salt": salt_hex,
            "mfa_enabled": False,
            "mfa_secret": None,
            "created_at": created_at,
            "last_login": created_at,
        })

        if requires_email_confirmation:
            return None, None

        user_dict = {
            "id": user_id,
            "email": email,
            "full_name": full_name,
            "mfa_enabled": False,
            "created_at": created_at
        }
        session_token = self._issue_session_token(user_dict, sb_access_token=sb_access_token)
        return user_dict, session_token

    def login(self, email: str, password: str) -> Tuple[Dict[str, Any], Optional[str], Optional[str]]:
        """
        Authenticate user credentials.
        Returns: (user_dict, session_token, temp_mfa_token)
        """
        email = email.strip().lower()
        if not email or not password or len(password) > 128:
            raise ValueError("Invalid email or password.")

        is_valid = False
        user_id = None
        full_name = email.split("@")[0].capitalize()
        mfa_enabled = False
        mfa_secret = None
        created_at = datetime.now().isoformat()
        sb_access_token = None

        if self.is_configured():
            try:
                with httpx.Client(timeout=5.0) as client:
                    res = client.post(
                        f"{self.supabase_url}/auth/v1/token?grant_type=password",
                        json={"email": email, "password": password},
                        headers=self._get_headers()
                    )
                    if res.status_code == 200:
                        data = res.json()
                        sb_user = data.get("user", {})
                        sb_access_token = data.get("access_token")
                        user_meta = sb_user.get("user_metadata", {}) or {}
                        user_id = str(sb_user.get("id", secrets.token_hex(16)))
                        full_name = user_meta.get("full_name", full_name)
                        created_at = sb_user.get("created_at", created_at)

                        # Read encrypted MFA state synced to Supabase user_metadata (survives cold starts)
                        if user_meta.get("mfa_enabled") and user_meta.get("mfa_secret_enc"):
                            dec = decrypt_json(user_meta["mfa_secret_enc"], self._signing_key, expected_prefix="mfa_sec")
                            if dec and dec.get("email") == email and dec.get("secret"):
                                mfa_enabled = True
                                mfa_secret = dec["secret"]

                        is_valid = True
                    elif res.status_code == 400:
                        err_data = res.json()
                        error_code = err_data.get("error_code", "")
                        error_msg = (err_data.get("msg") or err_data.get("error_description") or "").lower()
                        if error_code == "email_not_confirmed" or "not confirmed" in error_msg:
                            raise ValueError("Please confirm your email address before logging in.")
            except ValueError:
                raise
            except httpx.TimeoutException:
                logger.warning(f"Supabase login timed out for {email}")
                raise ValueError("Authentication service timed out. Please try again.")
            except Exception as e:
                logger.warning(f"Supabase login error: {e}")
                raise ValueError("Authentication service error. Please try again.")

            if not is_valid:
                raise ValueError("Invalid email or password.")

            if not mfa_enabled:
                global_mfa = self._store.get_global_mfa_secret(email)
                if global_mfa and global_mfa.get("mfa_enabled") and global_mfa.get("mfa_secret_enc"):
                    dec = decrypt_json(global_mfa["mfa_secret_enc"], self._signing_key, expected_prefix="mfa_sec")
                    if dec and dec.get("email") == email and dec.get("secret"):
                        mfa_enabled = True
                        mfa_secret = dec["secret"]

            existing = self._store.get_account(email)
            if not mfa_enabled and existing and existing.get("mfa_enabled") and existing.get("mfa_secret"):
                mfa_enabled = True
                mfa_secret = existing["mfa_secret"]

            self._store.upsert_account({
                "id": user_id,
                "email": email,
                "full_name": full_name,
                "password_hash": "",
                "salt": "",
                "mfa_enabled": mfa_enabled,
                "mfa_secret": mfa_secret,
                "created_at": created_at,
                "last_login": datetime.now().isoformat(),
            })
        else:
            account = self._store.get_account(email)
            if account and account.get("password_hash") and verify_password(password, account["password_hash"], account["salt"]):
                is_valid = True
                user_id = account["id"]
                full_name = account.get("full_name", full_name)
                mfa_enabled = bool(account.get("mfa_enabled", False))
                mfa_secret = account.get("mfa_secret")
                created_at = account.get("created_at", created_at)
                account["last_login"] = datetime.now().isoformat()
                self._store.upsert_account(account)

            if not is_valid:
                raise ValueError("Invalid email or password.")

        user_dict = {
            "id": user_id,
            "email": email,
            "full_name": full_name,
            "mfa_enabled": mfa_enabled,
            "created_at": created_at
        }

        if mfa_enabled and mfa_secret:
            now = datetime.now().timestamp()
            jti = secrets.token_hex(16)
            challenge_payload: Dict[str, Any] = {
                "user_dict": user_dict,
                "email": email,
                "mfa_secret": mfa_secret,
                "exp": now + MFA_CHALLENGE_TTL_SECONDS,
                "jti": jti,
            }
            if sb_access_token:
                challenge_payload["sb_access_token"] = sb_access_token
            temp_token = encrypt_json(challenge_payload, self._signing_key, prefix="mfa_v2")
            return user_dict, None, temp_token

        session_token = self._issue_session_token(user_dict, sb_access_token=sb_access_token)
        return user_dict, session_token, None

    def verify_mfa_login(
        self,
        temp_token: str,
        code: str,
        attempt_cookie_token: Optional[str] = None,
    ) -> Tuple[Dict[str, Any], str]:
        """Verify 6-digit TOTP code during encrypted stateless MFA challenge with persistent replay & lockout checks."""
        now = datetime.now().timestamp()
        data = decrypt_json(temp_token, self._signing_key, expected_prefix="mfa_v2")
        if not data:
            raise ValueError("MFA session expired or invalid. Please log in again.")

        exp = float(data.get("exp", 0))
        if now > exp:
            raise ValueError("MFA session expired. Please log in again.")

        jti = str(data.get("jti", ""))
        if jti and self._store.is_jti_revoked(jti):
            raise ValueError("MFA session expired or invalid. Please log in again.")

        email = str(data.get("email", "")).lower()
        secret = data.get("mfa_secret")

        cookie_attempts = 0
        if attempt_cookie_token:
            c_data = decrypt_json(attempt_cookie_token, self._signing_key, expected_prefix="mfa_lk")
            if c_data and c_data.get("jti") == jti and now <= float(c_data.get("exp", 0)):
                cookie_attempts = int(c_data.get("attempts") or 0)

        with self._lock:
            db_attempts = self._store.get_mfa_attempts(jti)
            prior_attempts = max(cookie_attempts, db_attempts)
            if prior_attempts >= 5:
                if jti:
                    self._store.revoke_jti(jti, exp or (now + MFA_CHALLENGE_TTL_SECONDS))
                lock_cookie = encrypt_json({"jti": jti, "attempts": prior_attempts, "exp": exp}, self._signing_key, prefix="mfa_lk")
                raise MfaAttemptError("Too many invalid MFA attempts. Please log in again.", attempt_cookie=lock_cookie)

            last_step = self._store.get_last_totp_step(email)
            global_mfa = self._store.get_global_mfa_secret(email)
            if global_mfa and global_mfa.get("last_totp_step") is not None:
                g_step = int(global_mfa["last_totp_step"])
                last_step = g_step if last_step is None else max(last_step, g_step)

            matched_step = mfa_service.verify_code_with_step(secret, code, last_used_step=last_step)
            if matched_step is None:
                db_after = self._store.record_failed_mfa_attempt(jti, exp or (now + MFA_CHALLENGE_TTL_SECONDS), max_attempts=5)
                attempts = max(prior_attempts + 1, db_after)
                lock_cookie = encrypt_json({"jti": jti, "attempts": attempts, "exp": exp}, self._signing_key, prefix="mfa_lk")
                if attempts >= 5:
                    if jti:
                        self._store.revoke_jti(jti, exp or (now + MFA_CHALLENGE_TTL_SECONDS))
                    raise MfaAttemptError("Too many invalid MFA attempts. Please log in again.", attempt_cookie=lock_cookie)
                raise MfaAttemptError("Invalid 6-digit verification code. Please check your authenticator app.", attempt_cookie=lock_cookie)

            self._store.set_last_totp_step(email, matched_step)
            if jti:
                self._store.revoke_jti(jti, exp or (now + MFA_CHALLENGE_TTL_SECONDS))
            self._store.clear_mfa_attempts(jti)

        user_dict = dict(data["user_dict"])
        session_token = self._issue_session_token(user_dict, sb_access_token=data.get("sb_access_token"))
        return user_dict, session_token

    def setup_mfa(self, user_dict: Dict[str, Any]) -> Dict[str, str]:
        """Generate a 2FA TOTP secret, local SVG QR code, and encrypted serverless setup token."""
        email = str(user_dict.get("email", "")).strip().lower()
        if not email:
            raise ValueError("Authenticated user email is required for MFA setup.")

        secret = mfa_service.generate_secret()
        otpauth_url = mfa_service.get_otpauth_url(secret, email, issuer="PathFinder AI")
        qr_preview_url = generate_qr_svg_data_uri(otpauth_url)

        now = datetime.now().timestamp()
        with self._lock:
            self._pending_mfa_secrets[email] = {
                "secret": secret,
                "expires_at": now + MFA_SETUP_TTL_SECONDS,
            }

        setup_cookie_token = encrypt_json(
            {"email": email, "secret": secret, "exp": now + MFA_SETUP_TTL_SECONDS},
            self._signing_key,
            prefix="mfa_setup",
        )

        return {
            "secret": secret,
            "otpauth_url": otpauth_url,
            "qr_preview_url": qr_preview_url,
            "manual_entry_key": " ".join([secret[i:i + 4] for i in range(0, len(secret), 4)]),
            "_setup_cookie": setup_cookie_token,
        }

    def _sync_supabase_mfa_metadata(self, user_dict: Dict[str, Any], enabled: bool, secret: Optional[str]):
        email = str(user_dict.get("email", "")).strip().lower()
        mfa_secret_enc = None
        if enabled and secret and email:
            mfa_secret_enc = encrypt_json(
                {"email": email, "secret": secret},
                self._signing_key,
                prefix="mfa_sec",
            )
        if email:
            self._store.sync_global_mfa_secret(
                email=email,
                user_id=str(user_dict.get("id", "")),
                enabled=enabled,
                secret_enc=mfa_secret_enc,
            )

        sb_access_token = user_dict.get("sb_access_token")
        if not (self.is_configured() and sb_access_token):
            return
        try:
            with httpx.Client(timeout=4.5) as client:
                client.put(
                    f"{self.supabase_url}/auth/v1/user",
                    json={"data": {"mfa_enabled": enabled, "mfa_secret_enc": mfa_secret_enc}},
                    headers=self._get_headers(sb_access_token),
                )
        except Exception as e:
            logger.warning(f"Supabase MFA metadata sync notice: {e}")

    def enable_mfa(
        self,
        user_dict: Dict[str, Any],
        secret: str,
        code: str,
        setup_cookie_token: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Verify server-issued setup secret (memory or encrypted HttpOnly cookie) & 6-digit TOTP code."""
        email = str(user_dict.get("email", "")).strip().lower()
        clean_secret = secret.strip().upper()
        now = datetime.now().timestamp()

        expected_secret: Optional[str] = None
        with self._lock:
            pending = self._pending_mfa_secrets.get(email)
            if pending and now <= pending.get("expires_at", 0):
                expected_secret = pending["secret"]

        if expected_secret is None and setup_cookie_token:
            cookie_data = decrypt_json(setup_cookie_token, self._signing_key, expected_prefix="mfa_setup")
            if cookie_data and cookie_data.get("email") == email and now <= float(cookie_data.get("exp", 0)):
                expected_secret = cookie_data.get("secret")

        if not expected_secret:
            raise ValueError("MFA setup session expired. Please restart 2FA setup.")
        if not secrets.compare_digest(expected_secret, clean_secret):
            raise ValueError("MFA secret mismatch. Please restart 2FA setup.")

        with self._lock:
            last_step = self._store.get_last_totp_step(email)
            matched_step = mfa_service.verify_code_with_step(clean_secret, code, last_used_step=last_step)
            if matched_step is None:
                raise ValueError("Invalid verification code. Please ensure your authenticator app time is accurate.")

            if not self._store.get_account(email):
                self._store.upsert_account({
                    "id": str(user_dict.get("id", secrets.token_hex(16))),
                    "email": email,
                    "full_name": user_dict.get("full_name", email.split("@")[0]),
                    "password_hash": "",
                    "salt": "",
                    "mfa_enabled": True,
                    "mfa_secret": clean_secret,
                    "created_at": user_dict.get("created_at") or datetime.now().isoformat(),
                    "last_login": datetime.now().isoformat(),
                })
            else:
                self._store.update_mfa(email, True, clean_secret)

            self._store.set_last_totp_step(email, matched_step)
            self._pending_mfa_secrets.pop(email, None)

        self._sync_supabase_mfa_metadata(user_dict, True, clean_secret)
        return {"status": "success", "message": "Two-Factor Authentication (2FA) is now enabled on your account!"}

    def disable_mfa(self, user_dict: Dict[str, Any]) -> Dict[str, Any]:
        """Deactivate MFA on the user account."""
        email = str(user_dict.get("email", "")).strip().lower()
        self._store.update_mfa(email, False, None)
        self._sync_supabase_mfa_metadata(user_dict, False, None)
        return {"status": "success", "message": "Two-Factor Authentication (2FA) has been disabled."}

    def forgot_password(self, email: str, redirect_to: Optional[str] = None) -> Dict[str, Any]:
        """Initiate password recovery via Supabase Auth email recovery."""
        email = email.strip().lower()
        if not email or len(email) > 254 or not EMAIL_REGEX.match(email):
            raise ValueError("Please provide a valid email address.")

        if self.is_configured():
            try:
                with httpx.Client(timeout=4.5) as client:
                    params = {"redirect_to": redirect_to} if redirect_to else None
                    client.post(
                        f"{self.supabase_url}/auth/v1/recover",
                        params=params,
                        json={"email": email},
                        headers=self._get_headers()
                    )
            except Exception as e:
                logger.info(f"Supabase recover notice: {e}")
            return {
                "status": "success",
                "message": "If an account exists for that email address, password recovery instructions have been sent."
            }

        return {
            "status": "success",
            "message": "If an account exists and email delivery is configured, password recovery instructions have been sent."
        }

    def reset_password(
        self,
        email: Optional[str],
        code: Optional[str],
        new_password: str,
        recovery_token: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Verify recovery token (email link JWT or 6-digit OTP code) via Supabase Auth and update password."""
        clean_email = (email or "").strip().lower()
        clean_code = (code or "").strip()
        clean_token = (recovery_token or "").strip()

        if len(new_password) < 6 or len(new_password) > 128:
            raise ValueError("New password must be between 6 and 128 characters long.")
        if not self.is_configured():
            raise ValueError("Password recovery requires Supabase Auth email delivery to be configured.")
        if not clean_token and (not clean_email or not clean_code):
            raise ValueError("Either a recovery link token or email with recovery code is required.")

        try:
            with httpx.Client(timeout=5.0) as client:
                if clean_token:
                    if not clean_token.startswith("eyJ"):
                        raise ValueError("Invalid recovery token. Please request a new password reset link.")
                    user_res = client.get(
                        f"{self.supabase_url}/auth/v1/user",
                        headers=self._get_headers(clean_token),
                    )
                    if user_res.status_code != 200:
                        raise ValueError("Recovery link expired or invalid. Please request a new password reset.")
                    user_data = user_res.json()
                    clean_email = str(user_data.get("email") or clean_email).strip().lower()
                    access_token = clean_token
                else:
                    verify_res = client.post(
                        f"{self.supabase_url}/auth/v1/verify",
                        json={"type": "recovery", "email": clean_email, "token": clean_code},
                        headers=self._get_headers()
                    )
                    if verify_res.status_code != 200:
                        raise ValueError("Invalid or expired recovery code. Please request a new recovery email.")

                    verify_data = verify_res.json()
                    access_token = verify_data.get("access_token")
                    if not access_token:
                        raise ValueError("Invalid or expired recovery code. Please request a new recovery email.")

                update_res = client.put(
                    f"{self.supabase_url}/auth/v1/user",
                    json={"password": new_password},
                    headers=self._get_headers(access_token)
                )
                if update_res.status_code not in (200, 204):
                    raise ValueError("Unable to update password with the provided recovery credentials.")
        except ValueError:
            raise
        except Exception as e:
            logger.error(f"Password reset error: {e}")
            raise ValueError("Unable to complete password reset right now. Please try again.")

        now = datetime.now().timestamp()
        if clean_email:
            self._store.record_password_reset(clean_email, now)
        return {
            "status": "success",
            "message": "Password reset successfully! Please log in with your new password."
        }

    def update_profile(self, user_dict: Dict[str, Any], full_name: str) -> Tuple[Dict[str, Any], str]:
        """Update the authenticated user's display name / username and refresh their session token."""
        clean_name = (full_name or "").strip()
        if not clean_name or len(clean_name) > 120:
            raise ValueError("Username / Display Name must be between 1 and 120 characters.")
        if any(ord(c) < 32 for c in clean_name):
            raise ValueError("Username / Display Name contains invalid characters.")

        email = str(user_dict.get("email", "")).strip().lower()
        user_id = str(user_dict.get("id", ""))
        sb_access_token = user_dict.get("sb_access_token")

        if self.is_configured():
            if not sb_access_token:
                raise ValueError("Your authentication session cannot update profile metadata. Please log out and log in again.")
            try:
                with httpx.Client(timeout=5.0) as client:
                    auth_res = client.put(
                        f"{self.supabase_url}/auth/v1/user",
                        json={"data": {"full_name": clean_name}},
                        headers=self._get_headers(sb_access_token),
                    )
                    if auth_res.status_code not in (200, 204):
                        err_data = {}
                        try:
                            err_data = auth_res.json()
                        except Exception:
                            pass
                        msg = err_data.get("msg") or err_data.get("error_description") or err_data.get("message") or "Unable to update profile in authentication provider."
                        raise ValueError(msg)

                    # Keep public.profiles table synchronized via owner RLS policy
                    if user_id:
                        try:
                            client.patch(
                                f"{self.supabase_url}/rest/v1/profiles",
                                params={"id": f"eq.{user_id}"},
                                json={"full_name": clean_name, "updated_at": datetime.now().isoformat()},
                                headers=self._get_headers(sb_access_token),
                            )
                        except Exception as e:
                            logger.warning(f"Supabase public.profiles sync notice: {e}")
            except ValueError:
                raise
            except Exception as e:
                logger.error(f"Supabase profile update error: {e}")
                raise ValueError("Unable to update profile right now. Please try again.")

        if email:
            if not self._store.get_account(email):
                self._store.upsert_account({
                    "id": user_id or secrets.token_hex(16),
                    "email": email,
                    "full_name": clean_name,
                    "password_hash": "",
                    "salt": "",
                    "mfa_enabled": bool(user_dict.get("mfa_enabled", False)),
                    "mfa_secret": None,
                    "created_at": user_dict.get("created_at") or datetime.now().isoformat(),
                    "last_login": datetime.now().isoformat(),
                })
            else:
                self._store.update_account_full_name(email, clean_name)

        updated_user = {
            "id": user_id,
            "email": email,
            "full_name": clean_name,
            "mfa_enabled": bool(user_dict.get("mfa_enabled", False)),
            "created_at": user_dict.get("created_at"),
        }
        new_token = self._issue_session_token(updated_user, sb_access_token=sb_access_token)
        return updated_user, new_token

    def change_password(
        self,
        user_dict: Dict[str, Any],
        current_password: str,
        new_password: str,
    ) -> Tuple[Dict[str, Any], str]:
        """Verify current password, update to new password, invalidate older sessions, and issue a fresh token."""
        if not current_password or len(current_password) > 128:
            raise ValueError("Please enter your current password.")
        if not new_password or len(new_password) < 6 or len(new_password) > 128:
            raise ValueError("New password must be between 6 and 128 characters long.")
        if current_password == new_password:
            raise ValueError("New password must be different from your current password.")

        email = str(user_dict.get("email", "")).strip().lower()
        fresh_sb_token = user_dict.get("sb_access_token")

        if self.is_configured():
            try:
                with httpx.Client(timeout=5.0) as client:
                    verify_res = client.post(
                        f"{self.supabase_url}/auth/v1/token?grant_type=password",
                        json={"email": email, "password": current_password},
                        headers=self._get_headers(),
                    )
                    if verify_res.status_code != 200:
                        raise ValueError("Current password is incorrect.")
                    verify_data = verify_res.json() or {}
                    fresh_sb_token = verify_data.get("access_token") or fresh_sb_token

                    update_res = client.put(
                        f"{self.supabase_url}/auth/v1/user",
                        json={"password": new_password},
                        headers=self._get_headers(fresh_sb_token),
                    )
                    if update_res.status_code not in (200, 204):
                        err_data = {}
                        try:
                            err_data = update_res.json()
                        except Exception:
                            pass
                        msg = err_data.get("msg") or err_data.get("error_description") or err_data.get("message") or "Unable to update password."
                        raise ValueError(msg)

                    # Re-acquire fresh JWT aligned with new password when possible
                    relogin_res = client.post(
                        f"{self.supabase_url}/auth/v1/token?grant_type=password",
                        json={"email": email, "password": new_password},
                        headers=self._get_headers(),
                    )
                    if relogin_res.status_code == 200:
                        relogin_data = relogin_res.json() or {}
                        fresh_sb_token = relogin_data.get("access_token") or fresh_sb_token
            except ValueError:
                raise
            except Exception as e:
                logger.error(f"Supabase change password error: {e}")
                raise ValueError("Unable to update password right now. Please try again.")
        else:
            account = self._store.get_account(email)
            if not account or not account.get("password_hash") or not verify_password(current_password, account["password_hash"], account["salt"]):
                raise ValueError("Current password is incorrect.")
            new_hash, new_salt = hash_password(new_password)
            self._store.update_account_password(email, new_hash, new_salt)

        reset_ts = datetime.now().timestamp()
        if email:
            self._store.record_password_reset(email, reset_ts)

        clean_user = {
            "id": str(user_dict.get("id", "")),
            "email": email,
            "full_name": user_dict.get("full_name") or email.split("@")[0].capitalize(),
            "mfa_enabled": bool(user_dict.get("mfa_enabled", False)),
            "created_at": user_dict.get("created_at"),
        }
        new_token = self._issue_session_token(
            clean_user,
            sb_access_token=fresh_sb_token,
            issued_at=reset_ts + 0.05,
        )
        return clean_user, new_token

    def delete_account(
        self,
        user_dict: Dict[str, Any],
        password: str,
        confirmation: str,
        token: Optional[str] = None,
    ) -> Dict[str, str]:
        """Verify user password and confirmation phrase, then permanently purge account and saved data."""
        if (confirmation or "").strip().upper() != "DELETE":
            raise ValueError('Please type "DELETE" to permanently confirm account deletion.')
        if not password or len(password) > 128:
            raise ValueError("Please enter your password to confirm account deletion.")

        email = str(user_dict.get("email", "")).strip().lower()
        user_id = str(user_dict.get("id", "")).strip()
        sb_access_token = user_dict.get("sb_access_token")

        if self.is_configured():
            try:
                with httpx.Client(timeout=5.0) as client:
                    verify_res = client.post(
                        f"{self.supabase_url}/auth/v1/token?grant_type=password",
                        json={"email": email, "password": password},
                        headers=self._get_headers(),
                    )
                    if verify_res.status_code != 200:
                        raise ValueError("Password is incorrect.")
                    verify_data = verify_res.json() or {}
                    sb_access_token = verify_data.get("access_token") or sb_access_token
            except ValueError:
                raise
            except Exception as e:
                logger.error(f"Supabase password verification error during account delete: {e}")
                raise ValueError("Unable to verify your password right now. Please try again.")
        else:
            account = self._store.get_account(email)
            if not account or not account.get("password_hash") or not verify_password(password, account["password_hash"], account["salt"]):
                raise ValueError("Password is incorrect.")

        supabase_deleted, supabase_err = self._store.delete_user_data(
            email=email,
            user_id=user_id,
            supabase_url=self.supabase_url,
            supabase_anon_key=self.supabase_key,
            sb_access_token=sb_access_token,
        )

        if self.is_configured() and not supabase_deleted:
            raise ValueError(
                supabase_err
                or "Unable to delete Supabase authentication user. Configure SUPABASE_SERVICE_ROLE_KEY or apply the updated supabase_schema.sql."
            )

        if token:
            self.logout(token)

        return {
            "status": "success",
            "message": "Your account and all saved evaluations have been permanently deleted.",
        }

    def get_user_by_token(self, token: str) -> Optional[Dict[str, Any]]:
        """Validate session token (encrypted signed session or Supabase JWT) and return user profile."""
        if not token:
            return None

        if token.startswith("sb_v2."):
            return self._verify_session_token(token)

        if token.startswith("eyJ") and self.is_configured():
            try:
                with httpx.Client(timeout=4.0) as client:
                    res = client.get(
                        f"{self.supabase_url}/auth/v1/user",
                        headers=self._get_headers(token)
                    )
                    if res.status_code == 200:
                        data = res.json()
                        email = data.get("email", "").lower()
                        user_meta = data.get("user_metadata", {}) or {}
                        account = self._store.get_account(email)
                        mfa_enabled = bool(account["mfa_enabled"]) if account else bool(user_meta.get("mfa_enabled", False))
                        return {
                            "id": str(data.get("id")),
                            "email": email,
                            "full_name": user_meta.get("full_name") or email.split("@")[0].capitalize(),
                            "mfa_enabled": mfa_enabled,
                            "created_at": data.get("created_at"),
                            "sb_access_token": token,
                        }
            except Exception as e:
                logger.warning(f"Supabase token check: {e}")

        return None

    def exchange_supabase_access_token(self, sb_access_token: str) -> Tuple[Dict[str, Any], Optional[str], Optional[str]]:
        """
        Verify a Supabase Auth redirect access_token (e.g. after email confirmation)
        and issue an application session cookie (or MFA challenge if 2FA is enabled).
        """
        if not self.is_configured():
            raise ValueError("Supabase authentication is not configured.")
        sb_access_token = (sb_access_token or "").strip()
        if not sb_access_token.startswith("eyJ"):
            raise ValueError("Invalid verification token.")

        try:
            with httpx.Client(timeout=5.0) as client:
                res = client.get(
                    f"{self.supabase_url}/auth/v1/user",
                    headers=self._get_headers(sb_access_token),
                )
        except httpx.TimeoutException:
            raise ValueError("Authentication service timed out. Please log in normally.")
        except Exception:
            raise ValueError("Unable to verify confirmation token.")

        if res.status_code != 200:
            raise ValueError("Confirmation link expired or invalid. Please log in with your email and password.")

        data = res.json()
        email = str(data.get("email", "")).strip().lower()
        if not email:
            raise ValueError("Confirmed account has no email address.")

        user_meta = data.get("user_metadata", {}) or {}
        user_id = str(data.get("id") or secrets.token_hex(16))
        full_name = user_meta.get("full_name") or email.split("@")[0].capitalize()
        created_at = data.get("created_at") or datetime.now().isoformat()

        mfa_enabled = False
        mfa_secret = None
        if user_meta.get("mfa_enabled") and user_meta.get("mfa_secret_enc"):
            dec = decrypt_json(user_meta["mfa_secret_enc"], self._signing_key, expected_prefix="mfa_sec")
            if dec and dec.get("email") == email and dec.get("secret"):
                mfa_enabled = True
                mfa_secret = dec["secret"]

        existing = self._store.get_account(email)
        if not mfa_enabled and existing and existing.get("mfa_enabled") and existing.get("mfa_secret"):
            mfa_enabled = True
            mfa_secret = existing["mfa_secret"]

        self._store.upsert_account({
            "id": user_id,
            "email": email,
            "full_name": full_name,
            "password_hash": "",
            "salt": "",
            "mfa_enabled": mfa_enabled,
            "mfa_secret": mfa_secret,
            "created_at": created_at,
            "last_login": datetime.now().isoformat(),
        })

        user_dict = {
            "id": user_id,
            "email": email,
            "full_name": full_name,
            "mfa_enabled": mfa_enabled,
            "created_at": created_at,
        }

        if mfa_enabled and mfa_secret:
            now = datetime.now().timestamp()
            temp_token = encrypt_json(
                {
                    "user_dict": user_dict,
                    "email": email,
                    "mfa_secret": mfa_secret,
                    "exp": now + MFA_CHALLENGE_TTL_SECONDS,
                    "jti": secrets.token_hex(16),
                    "sb_access_token": sb_access_token,
                },
                self._signing_key,
                prefix="mfa_v2",
            )
            return user_dict, None, temp_token

        session_token = self._issue_session_token(user_dict, sb_access_token=sb_access_token)
        return user_dict, session_token, None

    def logout(self, token: str) -> bool:
        """Invalidate session token in persistent revocation store and Supabase Auth."""
        if not token:
            return False

        if token.startswith("sb_v2."):
            payload = decrypt_json(token, self._signing_key, expected_prefix="sb_v2")
            if not payload:
                return False
            jti = payload.get("jti")
            exp = float(payload.get("exp", datetime.now().timestamp() + SESSION_TTL_SECONDS))
            if jti:
                self._store.revoke_jti(jti, exp)
            sb_access_token = payload.get("sb_access_token")
            if sb_access_token and self.is_configured():
                try:
                    with httpx.Client(timeout=3.5) as client:
                        client.post(
                            f"{self.supabase_url}/auth/v1/logout",
                            headers=self._get_headers(sb_access_token)
                        )
                except Exception:
                    pass
            return True

        if token.startswith("eyJ") and self.is_configured():
            try:
                with httpx.Client(timeout=3.5) as client:
                    client.post(
                        f"{self.supabase_url}/auth/v1/logout",
                        headers=self._get_headers(token)
                    )
            except Exception:
                pass

        return True


supabase_service = SupabaseAuthService()
auth_service = supabase_service
