"""
Unified persistence layer providing:
1. Authenticated symmetric encryption (CTR-HMAC-SHA256) for stateless serverless tokens.
2. Atomic SQLite storage (local fallback & serverless /tmp fallback) for accounts,
   MFA replay state, token revocations, rate limits, guest quotas, and CV evaluations.
3. Direct Supabase PostgREST integration for `public.cv_evaluations`, `public.profiles`,
   and optional service-role `user_mfa_secrets` / `guest_quotas`.
"""

import os
import json
import hmac
import uuid
import base64
import hashlib
import secrets
import sqlite3
import logging
import threading
from datetime import datetime
from typing import Optional, Dict, Any, List, Tuple
import httpx

logger = logging.getLogger("storage")


def is_serverless_env() -> bool:
    return bool(
        os.environ.get("VERCEL") or
        os.environ.get("VERCEL_ENV") or
        os.environ.get("AWS_LAMBDA_FUNCTION_NAME") or
        os.environ.get("LAMBDA_TASK_ROOT")
    )


def resolve_data_dir() -> str:
    backend_dir = os.path.dirname(os.path.abspath(__file__))
    if is_serverless_env():
        tmp_dir = os.path.join("/tmp", "cv_data")
        try:
            os.makedirs(tmp_dir, mode=0o700, exist_ok=True)
            return tmp_dir
        except Exception:
            return "/tmp"

    local_data = os.path.join(backend_dir, "data")
    try:
        os.makedirs(local_data, mode=0o700, exist_ok=True)
        test_file = os.path.join(local_data, ".write_test")
        with open(test_file, "w") as f:
            f.write("ok")
        if os.path.exists(test_file):
            os.remove(test_file)
        return local_data
    except Exception:
        tmp_dir = os.path.join("/tmp", "cv_data")
        try:
            os.makedirs(tmp_dir, mode=0o700, exist_ok=True)
            return tmp_dir
        except Exception:
            return "/tmp"


def b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def b64url_decode(val: str) -> bytes:
    padding = "=" * (-len(val) % 4)
    return base64.urlsafe_b64decode(val + padding)


def encrypt_json(payload: Dict[str, Any], master_key: bytes, prefix: str = "enc_v1") -> str:
    """Encrypt and authenticate a JSON dictionary using CTR-SHA256 + HMAC-SHA256 (Encrypt-then-MAC)."""
    enc_key = hashlib.sha256(master_key + b"|ctr_enc").digest()
    mac_key = hashlib.sha256(master_key + b"|ctr_mac").digest()

    plaintext = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    nonce = secrets.token_bytes(16)

    keystream = bytearray()
    counter = 0
    while len(keystream) < len(plaintext):
        block = hashlib.sha256(enc_key + nonce + counter.to_bytes(4, "big")).digest()
        keystream.extend(block)
        counter += 1

    ciphertext = bytes(a ^ b for a, b in zip(plaintext, keystream[:len(plaintext)]))
    nonce_b64 = b64url_encode(nonce)
    ct_b64 = b64url_encode(ciphertext)
    mac_input = f"{prefix}.{nonce_b64}.{ct_b64}".encode("ascii")
    tag = hmac.new(mac_key, mac_input, hashlib.sha256).digest()
    return f"{prefix}.{nonce_b64}.{ct_b64}.{b64url_encode(tag)}"


def decrypt_json(token: str, master_key: bytes, expected_prefix: str = "enc_v1") -> Optional[Dict[str, Any]]:
    """Verify HMAC tag in constant time and decrypt a token produced by encrypt_json."""
    if not token or not token.startswith(f"{expected_prefix}."):
        return None
    parts = token.split(".")
    if len(parts) != 4:
        return None
    prefix, nonce_b64, ct_b64, tag_b64 = parts
    if prefix != expected_prefix:
        return None
    try:
        enc_key = hashlib.sha256(master_key + b"|ctr_enc").digest()
        mac_key = hashlib.sha256(master_key + b"|ctr_mac").digest()

        mac_input = f"{prefix}.{nonce_b64}.{ct_b64}".encode("ascii")
        expected_tag = hmac.new(mac_key, mac_input, hashlib.sha256).digest()
        provided_tag = b64url_decode(tag_b64)
        if not hmac.compare_digest(expected_tag, provided_tag):
            return None

        nonce = b64url_decode(nonce_b64)
        ciphertext = b64url_decode(ct_b64)

        keystream = bytearray()
        counter = 0
        while len(keystream) < len(ciphertext):
            block = hashlib.sha256(enc_key + nonce + counter.to_bytes(4, "big")).digest()
            keystream.extend(block)
            counter += 1

        plaintext = bytes(a ^ b for a, b in zip(ciphertext, keystream[:len(ciphertext)]))
        data = json.loads(plaintext.decode("utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


class PersistenceStore:
    """
    SQLite-backed atomic persistence store with optional Supabase PostgREST sync.
    """

    def __init__(
        self,
        db_path: Optional[str] = None,
        supabase_url: Optional[str] = None,
        supabase_service_key: Optional[str] = None,
    ):
        data_dir = resolve_data_dir()
        self.db_path = db_path or os.path.join(data_dir, "cv_analyzer.db")
        self._explicit_sb_url = supabase_url
        self._explicit_sb_service_key = supabase_service_key
        self._lock = threading.Lock()
        self._init_db()

    def _service_role_config(self) -> Tuple[str, str]:
        url = (self._explicit_sb_url if self._explicit_sb_url is not None else os.getenv("SUPABASE_URL", "")).strip().rstrip("/")
        skey = (self._explicit_sb_service_key if self._explicit_sb_service_key is not None else os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")).strip()
        return url, skey

    def has_global_store(self) -> bool:
        url, skey = self._service_role_config()
        return bool(url and skey)

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=10.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        with self._lock:
            os.makedirs(os.path.dirname(self.db_path), mode=0o700, exist_ok=True)
            with self._connect() as conn:
                conn.execute("PRAGMA journal_mode=WAL;")
                conn.executescript(
                    """
                    CREATE TABLE IF NOT EXISTS accounts (
                        email TEXT PRIMARY KEY,
                        id TEXT NOT NULL,
                        full_name TEXT NOT NULL,
                        password_hash TEXT DEFAULT '',
                        salt TEXT DEFAULT '',
                        mfa_enabled INTEGER DEFAULT 0,
                        mfa_secret TEXT,
                        last_totp_step INTEGER,
                        created_at TEXT NOT NULL,
                        last_login TEXT
                    );

                    CREATE TABLE IF NOT EXISTS revoked_tokens (
                        jti TEXT PRIMARY KEY,
                        expires_at REAL NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS password_resets (
                        email TEXT PRIMARY KEY,
                        reset_at REAL NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS rate_limit_hits (
                        rate_key TEXT NOT NULL,
                        ts REAL NOT NULL
                    );
                    CREATE INDEX IF NOT EXISTS idx_rate_key_ts ON rate_limit_hits(rate_key, ts);

                    CREATE TABLE IF NOT EXISTS guest_quotas (
                        client_ip TEXT PRIMARY KEY,
                        used INTEGER NOT NULL DEFAULT 0,
                        updated_at REAL NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS cv_evaluations (
                        id TEXT PRIMARY KEY,
                        user_id TEXT NOT NULL,
                        candidate_name TEXT,
                        top_match_title TEXT,
                        top_match_score REAL,
                        primary_domain TEXT,
                        total_skills INTEGER DEFAULT 0,
                        evaluation_json TEXT NOT NULL,
                        created_at TEXT NOT NULL
                    );
                    CREATE INDEX IF NOT EXISTS idx_eval_user_created ON cv_evaluations(user_id, created_at DESC);

                    CREATE TABLE IF NOT EXISTS app_config (
                        key TEXT PRIMARY KEY,
                        value TEXT NOT NULL
                    );

                    CREATE TABLE IF NOT EXISTS mfa_attempts (
                        jti TEXT PRIMARY KEY,
                        attempts INTEGER NOT NULL DEFAULT 0,
                        expires_at REAL NOT NULL
                    );
                    """
                )
            try:
                os.chmod(self.db_path, 0o600)
            except Exception:
                pass

    # --- Accounts & MFA ---
    def get_account(self, email: str) -> Optional[Dict[str, Any]]:
        email = email.strip().lower()
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM accounts WHERE email = ?", (email,)).fetchone()
            return dict(row) if row else None

    def upsert_account(self, account: Dict[str, Any]):
        email = account["email"].strip().lower()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO accounts (email, id, full_name, password_hash, salt, mfa_enabled, mfa_secret, last_totp_step, created_at, last_login)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(email) DO UPDATE SET
                    id = excluded.id,
                    full_name = excluded.full_name,
                    password_hash = excluded.password_hash,
                    salt = excluded.salt,
                    mfa_enabled = excluded.mfa_enabled,
                    mfa_secret = excluded.mfa_secret,
                    last_totp_step = COALESCE(excluded.last_totp_step, accounts.last_totp_step),
                    last_login = excluded.last_login
                """,
                (
                    email,
                    str(account["id"]),
                    account["full_name"],
                    account.get("password_hash", ""),
                    account.get("salt", ""),
                    1 if account.get("mfa_enabled") else 0,
                    account.get("mfa_secret"),
                    account.get("last_totp_step"),
                    account.get("created_at") or datetime.now().isoformat(),
                    account.get("last_login") or datetime.now().isoformat(),
                ),
            )

    def update_mfa(self, email: str, enabled: bool, secret: Optional[str]):
        email = email.strip().lower()
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE accounts SET mfa_enabled = ?, mfa_secret = ? WHERE email = ?",
                (1 if enabled else 0, secret, email),
            )

    def update_account_full_name(self, email: str, full_name: str):
        email = email.strip().lower()
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE accounts SET full_name = ? WHERE email = ?",
                (full_name.strip(), email),
            )

    def update_account_password(self, email: str, password_hash: str, salt: str):
        email = email.strip().lower()
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE accounts SET password_hash = ?, salt = ? WHERE email = ?",
                (password_hash, salt, email),
            )

    def delete_user_data(
        self,
        email: str,
        user_id: str,
        supabase_url: str = "",
        supabase_anon_key: str = "",
        sb_access_token: Optional[str] = None,
    ) -> Tuple[bool, Optional[str]]:
        """
        Purge all stored data for a user in local SQLite and Supabase.
        Returns (supabase_auth_deleted, error_detail_if_supabase_configured).
        """
        clean_email = email.strip().lower()
        clean_uid = str(user_id).strip()
        sb_url, sb_skey = self._service_role_config()
        effective_url = sb_url or supabase_url.strip().rstrip("/")
        supabase_deleted = False
        supabase_err: Optional[str] = None

        if effective_url and sb_skey and clean_uid:
            try:
                srv_headers = self._supabase_headers(sb_skey, sb_skey)
                with httpx.Client(timeout=6.0) as client:
                    # Delete non-cascading tables keyed by email/user_id first
                    if clean_email:
                        client.delete(
                            f"{effective_url}/rest/v1/user_mfa_secrets",
                            params={"email": f"eq.{clean_email}"},
                            headers=srv_headers,
                        )
                        client.delete(
                            f"{effective_url}/rest/v1/password_resets",
                            params={"email": f"eq.{clean_email}"},
                            headers=srv_headers,
                        )
                    client.delete(
                        f"{effective_url}/rest/v1/cv_evaluations",
                        params={"user_id": f"eq.{clean_uid}"},
                        headers=srv_headers,
                    )
                    client.delete(
                        f"{effective_url}/rest/v1/profiles",
                        params={"id": f"eq.{clean_uid}"},
                        headers=srv_headers,
                    )
                    auth_del = client.delete(
                        f"{effective_url}/auth/v1/admin/users/{clean_uid}",
                        headers=srv_headers,
                    )
                    if auth_del.status_code in (200, 204, 404):
                        supabase_deleted = True
                    else:
                        supabase_err = f"Supabase admin delete returned status {auth_del.status_code}."
            except Exception as e:
                logger.warning(f"Supabase admin account deletion notice: {e}")
                supabase_err = "Unable to reach Supabase Admin API."

        if not supabase_deleted and effective_url and supabase_anon_key and sb_access_token:
            try:
                user_headers = self._supabase_headers(supabase_anon_key, sb_access_token)
                with httpx.Client(timeout=6.0) as client:
                    rpc_res = client.post(
                        f"{effective_url}/rest/v1/rpc/delete_own_account",
                        json={},
                        headers=user_headers,
                    )
                    if rpc_res.status_code in (200, 204):
                        supabase_deleted = True
                        supabase_err = None
                    else:
                        supabase_err = (
                            "Account deletion in Supabase requires SUPABASE_SERVICE_ROLE_KEY or running "
                            "the updated supabase_schema.sql (delete_own_account RPC)."
                        )
            except Exception as e:
                logger.warning(f"Supabase self-delete RPC notice: {e}")
                supabase_err = "Unable to execute Supabase account deletion RPC."

        supabase_requested = bool(effective_url and (sb_skey or (supabase_anon_key and sb_access_token)))
        if (not supabase_requested) or supabase_deleted:
            with self._lock, self._connect() as conn:
                if clean_email:
                    conn.execute("DELETE FROM accounts WHERE email = ?", (clean_email,))
                    conn.execute("DELETE FROM password_resets WHERE email = ?", (clean_email,))
                if clean_uid:
                    conn.execute("DELETE FROM cv_evaluations WHERE user_id = ?", (clean_uid,))

        return supabase_deleted, supabase_err

    def get_last_totp_step(self, email: str) -> Optional[int]:
        email = email.strip().lower()
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT last_totp_step FROM accounts WHERE email = ?", (email,)).fetchone()
            return row["last_totp_step"] if row else None

    def set_last_totp_step(self, email: str, step: int):
        email = email.strip().lower()
        with self._lock, self._connect() as conn:
            conn.execute("UPDATE accounts SET last_totp_step = ? WHERE email = ?", (step, email))

        sb_url, sb_skey = self._service_role_config()
        if sb_url and sb_skey:
            try:
                with httpx.Client(timeout=3.5) as client:
                    client.post(
                        f"{sb_url}/rest/v1/user_mfa_secrets",
                        params={"on_conflict": "email"},
                        json={"email": email, "last_totp_step": int(step)},
                        headers={**self._supabase_headers(sb_skey, sb_skey), "Prefer": "resolution=merge-duplicates"},
                    )
            except Exception as e:
                logger.warning(f"Global TOTP step sync notice: {e}")

    def sync_global_mfa_secret(
        self,
        email: str,
        user_id: str,
        enabled: bool,
        secret_enc: Optional[str],
    ):
        sb_url, sb_skey = self._service_role_config()
        if not (sb_url and sb_skey):
            return
        try:
            with httpx.Client(timeout=4.0) as client:
                client.post(
                    f"{sb_url}/rest/v1/user_mfa_secrets",
                    params={"on_conflict": "email"},
                    json={
                        "email": email.strip().lower(),
                        "user_id": str(user_id),
                        "mfa_enabled": bool(enabled),
                        "mfa_secret_enc": secret_enc,
                    },
                    headers={**self._supabase_headers(sb_skey, sb_skey), "Prefer": "resolution=merge-duplicates"},
                )
        except Exception as e:
            logger.warning(f"Global MFA secret sync notice: {e}")

    def get_global_mfa_secret(self, email: str) -> Optional[Dict[str, Any]]:
        sb_url, sb_skey = self._service_role_config()
        if not (sb_url and sb_skey):
            return None
        try:
            with httpx.Client(timeout=3.5) as client:
                res = client.get(
                    f"{sb_url}/rest/v1/user_mfa_secrets",
                    params={"email": f"eq.{email.strip().lower()}", "limit": "1"},
                    headers=self._supabase_headers(sb_skey, sb_skey),
                )
                if res.status_code == 200:
                    rows = res.json()
                    if isinstance(rows, list) and rows:
                        return rows[0]
        except Exception as e:
            logger.warning(f"Global MFA lookup notice: {e}")
        return None

    # --- MFA Challenge Attempt Lockout ---
    def get_mfa_attempts(self, jti: str) -> int:
        if not jti:
            return 0
        sb_url, sb_skey = self._service_role_config()
        if sb_url and sb_skey:
            try:
                with httpx.Client(timeout=3.0) as client:
                    res = client.get(
                        f"{sb_url}/rest/v1/mfa_attempts",
                        params={"jti": f"eq.{jti}", "select": "attempts,expires_at", "limit": "1"},
                        headers=self._supabase_headers(sb_skey, sb_skey),
                    )
                    if res.status_code == 200:
                        rows = res.json()
                        if isinstance(rows, list) and rows:
                            return int(rows[0].get("attempts") or 0)
                        return 0
            except Exception as e:
                logger.warning(f"Global MFA attempt read notice: {e}")

        now = datetime.now().timestamp()
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM mfa_attempts WHERE expires_at < ?", (now,))
            row = conn.execute("SELECT attempts FROM mfa_attempts WHERE jti = ?", (jti,)).fetchone()
            return int(row["attempts"]) if row else 0

    def record_failed_mfa_attempt(self, jti: str, expires_at: float, max_attempts: int = 5) -> int:
        if not jti:
            return 1
        sb_url, sb_skey = self._service_role_config()
        if sb_url and sb_skey:
            try:
                with httpx.Client(timeout=3.5) as client:
                    res = client.post(
                        f"{sb_url}/rest/v1/rpc/increment_mfa_attempt",
                        json={"p_jti": jti, "p_exp": float(expires_at), "p_max": int(max_attempts)},
                        headers=self._supabase_headers(sb_skey, sb_skey),
                    )
                    if res.status_code == 200:
                        rows = res.json()
                        if isinstance(rows, list) and rows:
                            return int(rows[0].get("attempts") or 1)
            except Exception as e:
                logger.warning(f"Global MFA attempt increment notice: {e}")

        now = datetime.now().timestamp()
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM mfa_attempts WHERE expires_at < ?", (now,))
            conn.execute(
                """
                INSERT INTO mfa_attempts (jti, attempts, expires_at)
                VALUES (?, 1, ?)
                ON CONFLICT(jti) DO UPDATE SET
                    attempts = mfa_attempts.attempts + 1,
                    expires_at = MAX(mfa_attempts.expires_at, excluded.expires_at)
                """,
                (jti, float(expires_at)),
            )
            row = conn.execute("SELECT attempts FROM mfa_attempts WHERE jti = ?", (jti,)).fetchone()
            return int(row["attempts"]) if row else 1

    def clear_mfa_attempts(self, jti: str):
        if not jti:
            return
        sb_url, sb_skey = self._service_role_config()
        if sb_url and sb_skey:
            try:
                with httpx.Client(timeout=3.0) as client:
                    client.delete(
                        f"{sb_url}/rest/v1/mfa_attempts",
                        params={"jti": f"eq.{jti}"},
                        headers=self._supabase_headers(sb_skey, sb_skey),
                    )
            except Exception as e:
                logger.warning(f"Global MFA attempt clear notice: {e}")

        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM mfa_attempts WHERE jti = ?", (jti,))

    # --- Token Revocation & Password Reset Timestamps ---
    def revoke_jti(self, jti: str, expires_at: float):
        now = datetime.now().timestamp()
        sb_url, sb_skey = self._service_role_config()
        if sb_url and sb_skey:
            try:
                with httpx.Client(timeout=3.5) as client:
                    client.post(
                        f"{sb_url}/rest/v1/revoked_tokens",
                        params={"on_conflict": "jti"},
                        json={"jti": jti, "expires_at": float(expires_at)},
                        headers={**self._supabase_headers(sb_skey, sb_skey), "Prefer": "resolution=merge-duplicates"},
                    )
            except Exception as e:
                logger.warning(f"Global token revocation notice: {e}")

        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM revoked_tokens WHERE expires_at < ?", (now,))
            conn.execute(
                "INSERT OR REPLACE INTO revoked_tokens (jti, expires_at) VALUES (?, ?)",
                (jti, expires_at),
            )

    def is_jti_revoked(self, jti: str) -> bool:
        sb_url, sb_skey = self._service_role_config()
        if sb_url and sb_skey:
            try:
                with httpx.Client(timeout=3.0) as client:
                    res = client.get(
                        f"{sb_url}/rest/v1/revoked_tokens",
                        params={"jti": f"eq.{jti}", "select": "jti", "limit": "1"},
                        headers=self._supabase_headers(sb_skey, sb_skey),
                    )
                    if res.status_code == 200:
                        rows = res.json()
                        if isinstance(rows, list) and rows:
                            return True
                        return False
            except Exception as e:
                logger.warning(f"Global revocation lookup notice: {e}")

        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT 1 FROM revoked_tokens WHERE jti = ?", (jti,)).fetchone()
            return row is not None

    def record_password_reset(self, email: str, reset_ts: float):
        email = email.strip().lower()
        sb_url, sb_skey = self._service_role_config()
        if sb_url and sb_skey:
            try:
                with httpx.Client(timeout=3.5) as client:
                    client.post(
                        f"{sb_url}/rest/v1/password_resets",
                        params={"on_conflict": "email"},
                        json={"email": email, "reset_at": float(reset_ts)},
                        headers={**self._supabase_headers(sb_skey, sb_skey), "Prefer": "resolution=merge-duplicates"},
                    )
            except Exception as e:
                logger.warning(f"Global password reset record notice: {e}")

        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO password_resets (email, reset_at) VALUES (?, ?)",
                (email, reset_ts),
            )

    def get_password_reset_at(self, email: str) -> Optional[float]:
        email = email.strip().lower()
        sb_url, sb_skey = self._service_role_config()
        if sb_url and sb_skey:
            try:
                with httpx.Client(timeout=3.0) as client:
                    res = client.get(
                        f"{sb_url}/rest/v1/password_resets",
                        params={"email": f"eq.{email}", "select": "reset_at", "limit": "1"},
                        headers=self._supabase_headers(sb_skey, sb_skey),
                    )
                    if res.status_code == 200:
                        rows = res.json()
                        if isinstance(rows, list) and rows:
                            return float(rows[0]["reset_at"])
                        return None
            except Exception as e:
                logger.warning(f"Global password reset lookup notice: {e}")

        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT reset_at FROM password_resets WHERE email = ?", (email,)).fetchone()
            return float(row["reset_at"]) if row else None

    # --- Rate Limiting & Guest Quotas ---
    def check_rate_limit(self, key: str, max_requests: int, window_seconds: int, now: float):
        sb_url, sb_skey = self._service_role_config()
        if sb_url and sb_skey:
            try:
                with httpx.Client(timeout=3.5) as client:
                    res = client.post(
                        f"{sb_url}/rest/v1/rpc/check_and_record_rate_limit",
                        json={"p_key": key, "p_max": int(max_requests), "p_window": int(window_seconds)},
                        headers=self._supabase_headers(sb_skey, sb_skey),
                    )
                    if res.status_code == 200:
                        rows = res.json()
                        if isinstance(rows, list) and rows:
                            row = rows[0]
                            return bool(row["allowed"]), int(row["remaining"]), int(row["retry_after"])
            except Exception as e:
                logger.warning(f"Global rate limit fallback notice: {e}")

        cutoff = now - window_seconds
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM rate_limit_hits WHERE rate_key = ? AND ts <= ?", (key, cutoff))
            rows = conn.execute(
                "SELECT ts FROM rate_limit_hits WHERE rate_key = ? ORDER BY ts ASC",
                (key,),
            ).fetchall()
            if len(rows) >= max_requests:
                oldest = float(rows[0]["ts"])
                retry_after = max(1, int(window_seconds - (now - oldest)) + 1)
                return False, 0, retry_after
            conn.execute("INSERT INTO rate_limit_hits (rate_key, ts) VALUES (?, ?)", (key, now))
            remaining = max_requests - (len(rows) + 1)
            return True, remaining, 0

    def get_guest_used(self, client_ip: str) -> int:
        sb_url, sb_skey = self._service_role_config()
        if sb_url and sb_skey:
            try:
                with httpx.Client(timeout=3.0) as client:
                    res = client.get(
                        f"{sb_url}/rest/v1/guest_quotas",
                        params={"client_ip": f"eq.{client_ip}", "select": "used", "limit": "1"},
                        headers=self._supabase_headers(sb_skey, sb_skey),
                    )
                    if res.status_code == 200:
                        rows = res.json()
                        if isinstance(rows, list) and rows:
                            return int(rows[0].get("used") or 0)
                        return 0
            except Exception as e:
                logger.warning(f"Global guest quota lookup notice: {e}")

        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT used FROM guest_quotas WHERE client_ip = ?", (client_ip,)).fetchone()
            return int(row["used"]) if row else 0

    def increment_guest_used(self, client_ip: str, now: float):
        sb_url, sb_skey = self._service_role_config()
        if sb_url and sb_skey:
            try:
                with httpx.Client(timeout=3.5) as client:
                    res = client.post(
                        f"{sb_url}/rest/v1/rpc/increment_guest_quota",
                        json={"p_ip": client_ip},
                        headers=self._supabase_headers(sb_skey, sb_skey),
                    )
                    if res.status_code == 200:
                        return
            except Exception as e:
                logger.warning(f"Global guest quota increment notice: {e}")

        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO guest_quotas (client_ip, used, updated_at)
                VALUES (?, 1, ?)
                ON CONFLICT(client_ip) DO UPDATE SET
                    used = guest_quotas.used + 1,
                    updated_at = excluded.updated_at
                """,
                (client_ip, now),
            )

    # --- CV Evaluation Persistence (Supabase PostgreSQL + SQLite fallback) ---
    @staticmethod
    def _supabase_headers(anon_key: str, access_token: str) -> Dict[str, str]:
        return {
            "apikey": anon_key,
            "Authorization": f"Bearer {access_token}",
            "Content-Type": "application/json",
        }

    def save_evaluation(
        self,
        user_id: str,
        evaluation: Dict[str, Any],
        supabase_url: str = "",
        supabase_key: str = "",
        sb_access_token: Optional[str] = None,
    ) -> Optional[str]:
        profile = evaluation.get("profile") or {}
        top_matches = evaluation.get("suitable_job_profiles") or []
        top = top_matches[0] if top_matches else {}
        skills_obj = profile.get("skills") or {}
        all_skills = skills_obj.get("all_skills") or []

        record = {
            "user_id": str(user_id),
            "candidate_name": profile.get("full_name") or "Candidate",
            "top_match_title": top.get("title") or "",
            "top_match_score": float(top.get("match_score") or 0),
            "primary_domain": evaluation.get("primary_domain") or "",
            "total_skills": len(all_skills),
            "verified_skills": all_skills[:25],
            "critical_skill_gaps": evaluation.get("critical_skill_gaps") or [],
            "executive_strengths": evaluation.get("general_strengths") or [],
            "career_pathways": evaluation.get("career_pathways") or [],
            "resume_optimization_tips": evaluation.get("resume_optimization_tips") or [],
            "evaluation_data": evaluation,
        }

        if supabase_url and supabase_key and sb_access_token:
            try:
                headers = self._supabase_headers(supabase_key, sb_access_token)
                headers["Prefer"] = "return=representation"
                with httpx.Client(timeout=5.0) as client:
                    res = client.post(
                        f"{supabase_url}/rest/v1/cv_evaluations",
                        json=record,
                        headers=headers,
                    )
                    if res.status_code in (200, 201):
                        rows = res.json()
                        if isinstance(rows, list) and rows:
                            return str(rows[0].get("id"))
            except Exception as e:
                logger.warning(f"Supabase evaluation save skipped (falling back to local store): {e}")

        eval_id = str(uuid.uuid4())
        created_at = datetime.now().isoformat()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO cv_evaluations
                (id, user_id, candidate_name, top_match_title, top_match_score, primary_domain, total_skills, evaluation_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    eval_id,
                    str(user_id),
                    record["candidate_name"],
                    record["top_match_title"],
                    record["top_match_score"],
                    record["primary_domain"],
                    record["total_skills"],
                    json.dumps(evaluation),
                    created_at,
                ),
            )
        return eval_id

    def list_evaluations(
        self,
        user_id: str,
        limit: int = 20,
        supabase_url: str = "",
        supabase_key: str = "",
        sb_access_token: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        if supabase_url and supabase_key and sb_access_token:
            try:
                headers = self._supabase_headers(supabase_key, sb_access_token)
                with httpx.Client(timeout=5.0) as client:
                    res = client.get(
                        f"{supabase_url}/rest/v1/cv_evaluations",
                        params={
                            "select": "id,candidate_name,top_match_title,top_match_score,primary_domain,total_skills,created_at",
                            "order": "created_at.desc",
                            "limit": str(limit),
                        },
                        headers=headers,
                    )
                    if res.status_code == 200:
                        rows = res.json()
                        if isinstance(rows, list):
                            return rows
            except Exception as e:
                logger.warning(f"Supabase list_evaluations notice: {e}")

        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, candidate_name, top_match_title, top_match_score, primary_domain, total_skills, created_at
                FROM cv_evaluations
                WHERE user_id = ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (str(user_id), limit),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_evaluation(
        self,
        eval_id: str,
        user_id: str,
        supabase_url: str = "",
        supabase_key: str = "",
        sb_access_token: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        if supabase_url and supabase_key and sb_access_token:
            try:
                headers = self._supabase_headers(supabase_key, sb_access_token)
                with httpx.Client(timeout=5.0) as client:
                    res = client.get(
                        f"{supabase_url}/rest/v1/cv_evaluations",
                        params={"id": f"eq.{eval_id}", "select": "id,evaluation_data,created_at"},
                        headers=headers,
                    )
                    if res.status_code == 200:
                        rows = res.json()
                        if isinstance(rows, list) and rows:
                            return rows[0].get("evaluation_data")
            except Exception as e:
                logger.warning(f"Supabase get_evaluation notice: {e}")

        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT evaluation_json FROM cv_evaluations WHERE id = ? AND user_id = ?",
                (eval_id, str(user_id)),
            ).fetchone()
            if row:
                return json.loads(row["evaluation_json"])
        return None

    def delete_evaluation(
        self,
        eval_id: str,
        user_id: str,
        supabase_url: str = "",
        supabase_key: str = "",
        sb_access_token: Optional[str] = None,
    ) -> bool:
        if supabase_url and supabase_key and sb_access_token:
            try:
                headers = self._supabase_headers(supabase_key, sb_access_token)
                with httpx.Client(timeout=5.0) as client:
                    res = client.delete(
                        f"{supabase_url}/rest/v1/cv_evaluations",
                        params={"id": f"eq.{eval_id}"},
                        headers=headers,
                    )
                    if res.status_code in (200, 204):
                        return True
            except Exception as e:
                logger.warning(f"Supabase delete_evaluation notice: {e}")

        with self._lock, self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM cv_evaluations WHERE id = ? AND user_id = ?",
                (eval_id, str(user_id)),
            )
            return cur.rowcount > 0

    def get_or_create_local_signing_key(self) -> Optional[bytes]:
        """Return a persistent 32-byte key from SQLite for non-serverless single-host restarts."""
        if is_serverless_env():
            return None
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT value FROM app_config WHERE key = 'local_signing_key'"
            ).fetchone()
            if row and row["value"]:
                try:
                    raw = bytes.fromhex(row["value"])
                    if len(raw) == 32:
                        return raw
                except ValueError:
                    conn.execute("DELETE FROM app_config WHERE key = 'local_signing_key'")
            conn.execute(
                "INSERT OR IGNORE INTO app_config (key, value) VALUES ('local_signing_key', ?)",
                (secrets.token_bytes(32).hex(),),
            )
            row = conn.execute(
                "SELECT value FROM app_config WHERE key = 'local_signing_key'"
            ).fetchone()
            return bytes.fromhex(row["value"])


persistence_store = PersistenceStore()
