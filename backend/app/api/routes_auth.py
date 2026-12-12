"""
Authentication & RBAC API Routes (/api/v1/auth/*).
"""

import os
from typing import List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.auth.security import (
    ROLE_PERMISSIONS,
    AuthenticatedUser,
    create_access_token,
    ensure_user_with_role,
    get_current_user,
    permissions_for_roles,
    require_permission,
    verify_password,
)
from backend.db.models import Role, User, UserRole
from backend.db.postgres import get_db

router = APIRouter(prefix="/api/v1/auth", tags=["Authentication & RBAC"])


class LoginRequest(BaseModel):
    username: str
    password: str


class RegisterRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=64)
    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=8)
    role: str = Field("VIEWER")


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_id: str
    username: str
    roles: List[str]
    permissions: List[str]


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register_user(
    req: RegisterRequest,
    db: Session = Depends(get_db),
    x_bootstrap_secret: Optional[str] = Header(default=None),
) -> TokenResponse:
    """
    Registers a new user. Privileged roles (ADMIN, SECURITY_OPERATOR, ANALYST)
    require either an existing ADMIN or a matching BASTIONX_BOOTSTRAP_SECRET header.
    """
    role_upper = req.role.upper()
    if role_upper not in ROLE_PERMISSIONS:
        raise HTTPException(status_code=400, detail=f"Invalid role: {req.role}")

    if role_upper != "VIEWER":
        expected_bootstrap = os.getenv("BASTIONX_BOOTSTRAP_SECRET")
        if not expected_bootstrap or x_bootstrap_secret != expected_bootstrap:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Privileged role assignment requires BASTIONX_BOOTSTRAP_SECRET or ADMIN",
            )

    if db.query(User).filter_by(username=req.username).first():
        raise HTTPException(status_code=409, detail="Username already exists")

    user = ensure_user_with_role(db, req.username, req.email, req.password, role_upper)
    roles = [role_upper]
    token = create_access_token(str(user.user_id), user.username, roles)
    return TokenResponse(
        access_token=token,
        user_id=str(user.user_id),
        username=user.username,
        roles=roles,
        permissions=permissions_for_roles(roles),
    )


@router.post("/login", response_model=TokenResponse)
def login(req: LoginRequest, db: Session = Depends(get_db)) -> TokenResponse:
    user = db.query(User).filter_by(username=req.username).first()
    if not user or not verify_password(req.password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
        )
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User account is inactive")

    role_rows = list(
        db.query(Role.role_name)
        .join(UserRole, UserRole.role_id == Role.role_id)
        .filter(UserRole.user_id == user.user_id)
        .all()
    )
    roles = [r[0].upper() for r in role_rows] or ["VIEWER"]
    token = create_access_token(str(user.user_id), user.username, roles)
    return TokenResponse(
        access_token=token,
        user_id=str(user.user_id),
        username=user.username,
        roles=roles,
        permissions=permissions_for_roles(roles),
    )


@router.get("/me", response_model=AuthenticatedUser)
def get_me(user: AuthenticatedUser = Depends(get_current_user)) -> AuthenticatedUser:
    return user


@router.post("/users/{username}/role")
def assign_role(
    username: str,
    role: str,
    db: Session = Depends(get_db),
    _: AuthenticatedUser = Depends(require_permission("users:manage")),
) -> dict:
    role_upper = role.upper()
    if role_upper not in ROLE_PERMISSIONS:
        raise HTTPException(status_code=400, detail=f"Invalid role: {role}")
    user = db.query(User).filter_by(username=username).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    role_obj = db.query(Role).filter_by(role_name=role_upper).first()
    if not role_obj:
        role_obj = Role(role_name=role_upper)
        db.add(role_obj)
        db.flush()
    if not db.query(UserRole).filter_by(user_id=user.user_id, role_id=role_obj.role_id).first():
        db.add(UserRole(user_id=user.user_id, role_id=role_obj.role_id))
    db.commit()
    return {"status": "updated", "username": username, "role": role_upper}
