"""
Authentication and Role-Based Access Control (RBAC) for BastionX.
Provides PBKDF2-HMAC-SHA256 password hashing, HS256 signed JWT tokens with expiration,
deny-by-default FastAPI dependencies, and fine-grained permission checks.
"""

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
import uuid
from typing import Callable, Dict, List, Optional, Set

from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.db.models import Organization, OrganizationMembership, Role, User, UserRole
from backend.db.postgres import get_db

# Ephemeral fallback secret per process when BASTIONX_AUTH_SECRET is not configured
_RUNTIME_EPHEMERAL_SECRET = secrets.token_hex(32)

ROLE_PERMISSIONS: Dict[str, Set[str]] = {
    "ADMIN": {
        "cyber_range:create",
        "cyber_range:control",
        "telemetry:view",
        "incidents:view",
        "defense:propose",
        "approval:decide",
        "intelligence:manage",
        "users:manage",
        "organization:view",
        "organization:manage",
        "members:view",
        "members:manage",
        "investigations:view",
        "investigations:create",
        "investigations:assign",
        "investigations:manage",
        "evidence:view",
        "evidence:manage",
        "threat_hunting:run",
        "detection_rules:view",
        "detection_rules:manage",
        "audit:view",
        "retention:manage",
        "defense:recommend",
        "defense:approve",
        "defense:execute",
    },
    "SECURITY_OPERATOR": {
        "cyber_range:create",
        "cyber_range:control",
        "telemetry:view",
        "incidents:view",
        "defense:propose",
        "approval:decide",
        "intelligence:manage",
        "organization:view",
        "members:view",
        "investigations:view",
        "investigations:create",
        "investigations:assign",
        "investigations:manage",
        "evidence:view",
        "evidence:manage",
        "threat_hunting:run",
        "detection_rules:view",
        "detection_rules:manage",
        "audit:view",
        "defense:recommend",
        "defense:approve",
        "defense:execute",
    },
    "ANALYST": {
        "telemetry:view",
        "incidents:view",
        "defense:propose",
        "organization:view",
        "members:view",
        "investigations:view",
        "investigations:create",
        "investigations:assign",
        "evidence:view",
        "evidence:manage",
        "threat_hunting:run",
        "detection_rules:view",
        "audit:view",
        "defense:recommend",
    },
    "VIEWER": {
        "telemetry:view",
        "incidents:view",
        "organization:view",
        "investigations:view",
        "evidence:view",
        "detection_rules:view",
    },
}

_bearer_scheme = HTTPBearer(auto_error=False)


class AuthenticatedUser(BaseModel):
    user_id: str
    username: str
    roles: List[str]
    permissions: List[str]
    tenant_id: str = "default"
    org_id: Optional[str] = None


def is_production_mode() -> bool:
    env = (os.getenv("BASTIONX_ENV") or os.getenv("ENVIRONMENT") or "development").strip().lower()
    return env in ("production", "prod")


def validate_auth_configuration() -> None:
    """Fails safely in production if BASTIONX_AUTH_SECRET is missing or too short."""
    if is_production_mode():
        secret = os.getenv("BASTIONX_AUTH_SECRET", "")
        if len(secret) < 32:
            raise RuntimeError("BASTIONX_AUTH_SECRET (>=32 chars) is mandatory in production mode")


def _get_signing_key() -> bytes:
    secret = os.getenv("BASTIONX_AUTH_SECRET")
    if secret:
        return secret.encode("utf-8")
    if is_production_mode():
        raise RuntimeError("BASTIONX_AUTH_SECRET is mandatory in production mode")
    return _RUNTIME_EPHEMERAL_SECRET.encode("utf-8")


def hash_password(password: str) -> str:
    if not password or len(password) < 8:
        raise ValueError("Password must be at least 8 characters")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 200_000)
    return f"pbkdf2_sha256${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, salt_hex, digest_hex = stored_hash.split("$", 2)
        if scheme != "pbkdf2_sha256":
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 200_000)
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(data: str) -> bytes:
    pad = "=" * (-len(data) % 4)
    return base64.urlsafe_b64decode(data + pad)


def create_access_token(
    user_id: str,
    username: str,
    roles: List[str],
    ttl_seconds: int = 3600,
) -> str:
    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": user_id,
        "username": username,
        "roles": [r.upper() for r in roles],
        "iat": now,
        "exp": now + ttl_seconds,
    }
    h_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    p_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{h_b64}.{p_b64}".encode("ascii")
    sig = hmac.new(_get_signing_key(), signing_input, hashlib.sha256).digest()
    return f"{h_b64}.{p_b64}.{_b64url_encode(sig)}"


def decode_access_token(token: str) -> Dict[str, object]:
    try:
        parts = token.split(".")
        if len(parts) != 3:
            raise ValueError("Malformed JWT")
        h_b64, p_b64, s_b64 = parts
        header = json.loads(_b64url_decode(h_b64).decode("utf-8"))
        if not isinstance(header, dict) or header.get("alg") != "HS256" or header.get("typ") != "JWT":
            raise ValueError("Unsupported JWT algorithm or type")
        signing_input = f"{h_b64}.{p_b64}".encode("ascii")
        expected_sig = hmac.new(_get_signing_key(), signing_input, hashlib.sha256).digest()
        actual_sig = _b64url_decode(s_b64)
        if not hmac.compare_digest(actual_sig, expected_sig):
            raise ValueError("Invalid token signature")
        payload = json.loads(_b64url_decode(p_b64).decode("utf-8"))
        if int(payload.get("exp", 0)) <= int(time.time()):
            raise ValueError("Token expired")
        return payload
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid or expired authentication token: {exc}",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc


def permissions_for_roles(roles: List[str]) -> List[str]:
    perms: Set[str] = set()
    for role in roles:
        perms |= ROLE_PERMISSIONS.get(role.upper(), set())
    return sorted(perms)


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer_scheme),
    x_organization_id: Optional[str] = Header(default=None, alias="X-Organization-ID"),
    db: Session = Depends(get_db),
) -> AuthenticatedUser:
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )
    payload = decode_access_token(credentials.credentials)
    user_id_str = str(payload.get("sub", ""))
    username = str(payload.get("username", ""))
    raw_roles = payload.get("roles", [])
    roles = [str(r).upper() for r in (raw_roles if isinstance(raw_roles, list) else [])]

    # Verify user still exists & active if present in DB
    try:
        uid = uuid.UUID(user_id_str)
        user_row = db.query(User).filter_by(user_id=uid).first()
        if user_row is not None and not user_row.is_active:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User account is inactive")
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid subject ID") from exc

    tenant_id = str(payload.get("tenant_id") or "default").strip() or "default"
    org_id: Optional[str] = None
    eff_roles = list(roles)

    if x_organization_id:
        req_org = x_organization_id.strip()
        org_row = db.query(Organization).filter_by(slug=req_org).first()
        if not org_row:
            try:
                org_row = db.query(Organization).filter_by(org_id=uuid.UUID(req_org)).first()
            except ValueError:
                org_row = None
        if not org_row or org_row.status != "ACTIVE":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Organization access denied")
        mem = db.query(OrganizationMembership).filter_by(org_id=org_row.org_id, user_id=uid, status="ACTIVE").first()
        if not mem:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not an active member of organization")
        tenant_id = org_row.slug
        org_id = str(org_row.org_id)
        eff_roles = [mem.role_name.upper()]
    else:
        # Derive default org if user has an active organization membership;
        # if the token or user had org memberships and none are active, fail closed (revoked/suspended).
        active_mem = db.query(OrganizationMembership).filter_by(user_id=uid, status="ACTIVE").first()
        if active_mem:
            org_row = db.query(Organization).filter_by(org_id=active_mem.org_id).first()
            if not org_row or org_row.status != "ACTIVE":
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Organization is not active")
            tenant_id = org_row.slug
            org_id = str(org_row.org_id)
            eff_roles = [active_mem.role_name.upper()]
        else:
            any_mem = db.query(OrganizationMembership).filter_by(user_id=uid).first()
            if any_mem is not None or tenant_id != "default":
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Organization membership revoked or suspended",
                )

    return AuthenticatedUser(
        user_id=user_id_str,
        username=username,
        roles=eff_roles,
        permissions=permissions_for_roles(eff_roles),
        tenant_id=tenant_id,
        org_id=org_id,
    )


def require_permission(permission: str) -> Callable[[AuthenticatedUser], AuthenticatedUser]:
    """Deny-by-default FastAPI dependency enforcing RBAC permission."""

    def _checker(user: AuthenticatedUser = Depends(get_current_user)) -> AuthenticatedUser:
        if permission not in user.permissions:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Permission denied: missing '{permission}'",
            )
        return user

    return _checker


def ensure_user_with_role(
    db: Session,
    username: str,
    email: str,
    password: str,
    role_name: str,
) -> User:
    """Helper to create or fetch a user with a given RBAC role (no hardcoded default passwords)."""
    role_upper = role_name.upper()
    if role_upper not in ROLE_PERMISSIONS:
        raise ValueError(f"Unsupported role: {role_name}")

    role = db.query(Role).filter_by(role_name=role_upper).first()
    if not role:
        role = Role(role_name=role_upper)
        db.add(role)
        db.flush()

    user = db.query(User).filter_by(username=username).first()
    if not user:
        user = User(
            username=username,
            email=email,
            password_hash=hash_password(password),
            is_active=True,
        )
        db.add(user)
        db.flush()
    if not db.query(UserRole).filter_by(user_id=user.user_id, role_id=role.role_id).first():
        db.add(UserRole(user_id=user.user_id, role_id=role.role_id))
    db.commit()
    db.refresh(user)
    return user
