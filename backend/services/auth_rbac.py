"""Offline FIR-locked RBAC and HMAC-SHA256 JWT session service (zero cloud auth)."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from dataclasses import dataclass
from typing import Any

from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from backend.config import settings
from backend.db.repository import ForensicRepository

ROLE_PERMISSIONS: dict[str, set[str]] = {
    "officer": {"read", "ingest", "run_pipeline", "adjudicate", "export_dossier"},
    "supervisor": {"read", "ingest", "run_pipeline", "adjudicate", "export_dossier", "manage_users"},
    "auditor": {"read", "export_dossier"},
}

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class SessionPrincipal:
    """Verified offline officer session bound to a specific FIR."""

    badge_id: str
    full_name: str
    role: str
    fir_number: str
    exp: int


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(encoded: str) -> bytes:
    padding = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode(encoded + padding)


def hash_password(password: str, salt: str | None = None) -> tuple[str, str]:
    """Derive a salted PBKDF2-HMAC-SHA256 password hash."""
    salt_hex = salt or secrets.token_hex(16)
    dk = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        bytes.fromhex(salt_hex),
        120_000,
    )
    return salt_hex, dk.hex()


def verify_password(password: str, salt_hex: str, expected_hash: str) -> bool:
    _, computed = hash_password(password, salt=salt_hex)
    return hmac.compare_digest(computed, expected_hash)


def issue_session_token(
    badge_id: str,
    full_name: str,
    role: str,
    fir_number: str,
    ttl_minutes: int | None = None,
) -> str:
    """Mint a compact offline HS256 JWT bound to the officer's badge and FIR."""
    header = {"alg": "HS256", "typ": "JWT"}
    now = int(time.time())
    exp = now + (ttl_minutes or settings.session_ttl_minutes) * 60
    payload = {
        "sub": badge_id,
        "name": full_name,
        "role": role,
        "fir": fir_number,
        "iat": now,
        "exp": exp,
    }
    h_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    p_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{h_b64}.{p_b64}".encode("ascii")
    sig = hmac.new(settings.session_secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{h_b64}.{p_b64}.{_b64url_encode(sig)}"


def verify_session_token(token: str) -> SessionPrincipal:
    """Verify HS256 JWT signature and expiry."""
    try:
        h_b64, p_b64, s_b64 = token.split(".")
        signing_input = f"{h_b64}.{p_b64}".encode("ascii")
        expected_sig = hmac.new(
            settings.session_secret.encode("utf-8"), signing_input, hashlib.sha256
        ).digest()
        provided_sig = _b64url_decode(s_b64)
        if not hmac.compare_digest(expected_sig, provided_sig):
            raise ValueError("Signature mismatch")
        payload: dict[str, Any] = json.loads(_b64url_decode(p_b64).decode("utf-8"))
        if int(payload.get("exp", 0)) < int(time.time()):
            raise ValueError("Token expired")
        return SessionPrincipal(
            badge_id=str(payload["sub"]),
            full_name=str(payload["name"]),
            role=str(payload["role"]),
            fir_number=str(payload["fir"]),
            exp=int(payload["exp"]),
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid or expired offline session token: {exc}",
        ) from exc


def seed_default_demo_users(repo: ForensicRepository) -> None:
    """Seed local offline accounts for the synthetic demo FIR (idempotent)."""
    demo_accounts = [
        ("TN-IO-4421", "Insp. Karthikeyan S.", "officer", "FIR-2026-TR-0891", "viyugam-io-2026"),
        ("TN-DSP-1008", "DSP Meenakshi R.", "supervisor", "FIR-2026-TR-0891", "viyugam-sup-2026"),
        ("TN-AUD-7703", "Forensic Auditor V. Nair", "auditor", "FIR-2026-TR-0891", "viyugam-aud-2026"),
    ]
    for badge_id, full_name, role, fir_no, pwd in demo_accounts:
        if not repo.get_fir_user(badge_id):
            salt, pwd_hash = hash_password(pwd)
            repo.upsert_fir_user(badge_id, full_name, role, fir_no, salt, pwd_hash)


def authenticate_fir_user(
    repo: ForensicRepository, badge_id: str, password: str, fir_number: str
) -> tuple[str, SessionPrincipal]:
    """Authenticate an officer against the local SQLite ledger and lock session to FIR."""
    user = repo.get_fir_user(badge_id)
    if not user or not user["is_active"]:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unknown or inactive badge ID")
    if not verify_password(password, user["password_salt"], user["password_hash"]):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")
    if user["role"] != "supervisor" and user["assigned_fir_number"] != fir_number:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Badge {badge_id} is not authorized for FIR {fir_number}",
        )
    token = issue_session_token(
        badge_id=user["badge_id"],
        full_name=user["full_name"],
        role=user["role"],
        fir_number=fir_number,
    )
    principal = verify_session_token(token)
    return token, principal


def require_permission(permission: str):
    """FastAPI dependency enforcing offline JWT authentication and RBAC permission."""

    def _dependency(
        credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
        x_viyugam_token: str | None = Header(default=None, alias="X-Viyugam-Token"),
    ) -> SessionPrincipal:
        raw_token = credentials.credentials if credentials is not None else x_viyugam_token
        if not raw_token:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Missing Bearer token — FIR-locked login required",
            )
        principal = verify_session_token(raw_token)
        allowed = ROLE_PERMISSIONS.get(principal.role, set())
        if permission not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{principal.role}' lacks permission '{permission}'",
            )
        return principal

    return _dependency
