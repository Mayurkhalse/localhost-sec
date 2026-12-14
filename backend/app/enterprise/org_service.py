"""
Multi-Tenant Organization & Membership Governance Service (Sprint 08 Phase 2 & 5).
"""

import re
import uuid
from typing import Any, Dict, List

from sqlalchemy.orm import Session

from backend.app.auth.security import ROLE_PERMISSIONS, permissions_for_roles
from backend.app.enterprise.audit_service import audit_service
from backend.db.models import Organization, OrganizationMembership, User

_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,62}[a-z0-9]$")


class OrganizationService:
    """Manages organizations, memberships, and organization-scoped RBAC roles."""

    def create_organization(self, db: Session, slug: str, name: str, actor_username: str) -> Dict[str, Any]:
        norm_slug = slug.strip().lower()
        if not _SLUG_RE.match(norm_slug):
            raise ValueError("Organization slug must be 3..64 lowercase alphanumeric/hyphen characters")
        if db.query(Organization).filter_by(slug=norm_slug).first():
            raise ValueError(f"Organization '{norm_slug}' already exists")

        org = Organization(org_id=uuid.uuid4(), slug=norm_slug, name=name.strip()[:128], status="ACTIVE")
        db.add(org)
        db.commit()
        db.refresh(org)
        audit_service.record_event(
            db,
            tenant_id=norm_slug,
            actor_username=actor_username,
            action="ORGANIZATION_CREATED",
            resource_type="organization",
            resource_id=str(org.org_id),
            after_state={"slug": org.slug, "name": org.name, "status": org.status},
        )
        return {
            "org_id": str(org.org_id),
            "slug": org.slug,
            "name": org.name,
            "status": org.status,
            "created_at": org.created_at.isoformat(),
        }

    def list_organizations(self, db: Session, user_id: str, is_admin: bool = False) -> List[Dict[str, Any]]:
        uid = uuid.UUID(user_id)
        mems = db.query(OrganizationMembership).filter_by(user_id=uid).all()
        mem_by_org = {m.org_id: m for m in mems}
        if is_admin:
            rows = db.query(Organization).order_by(Organization.created_at.desc()).limit(100).all()
        else:
            active_org_ids = [m.org_id for m in mems if m.status == "ACTIVE"]
            rows = (
                db.query(Organization).filter(Organization.org_id.in_(active_org_ids)).all() if active_org_ids else []
            )
        out: List[Dict[str, Any]] = []
        for o in rows:
            m = mem_by_org.get(o.org_id)
            out.append(
                {
                    "org_id": str(o.org_id),
                    "slug": o.slug,
                    "name": o.name,
                    "status": o.status,
                    "membership_role": m.role_name if m else ("ADMIN" if is_admin else None),
                    "membership_status": m.status if m else None,
                    "created_at": o.created_at.isoformat(),
                }
            )
        return out

    def switch_organization(self, db: Session, user_id: str, username: str, org_identifier: str) -> Dict[str, Any]:
        req_org = (org_identifier or "").strip()
        if not req_org:
            raise PermissionError("Organization identifier is required")
        uid = uuid.UUID(user_id)
        org = db.query(Organization).filter_by(slug=req_org.lower()).first()
        if not org:
            try:
                org = db.query(Organization).filter_by(org_id=uuid.UUID(req_org)).first()
            except ValueError:
                org = None
        if not org or org.status != "ACTIVE":
            raise PermissionError("Organization access denied")

        mem = db.query(OrganizationMembership).filter_by(org_id=org.org_id, user_id=uid, status="ACTIVE").first()
        if not mem:
            raise PermissionError("Active organization membership required to switch workspace")

        role_upper = mem.role_name.upper()
        audit_service.record_event(
            db,
            tenant_id=org.slug,
            actor_username=username,
            actor_id=user_id,
            action="ORGANIZATION_SWITCHED",
            resource_type="organization",
            resource_id=str(org.org_id),
            after_state={"slug": org.slug, "role_name": role_upper},
        )
        return {
            "org_id": str(org.org_id),
            "slug": org.slug,
            "name": org.name,
            "status": org.status,
            "role_name": role_upper,
            "permissions": permissions_for_roles([role_upper]),
        }

    def add_or_update_member(
        self,
        db: Session,
        org_identifier: str,
        username: str,
        role_name: str,
        actor_username: str,
    ) -> Dict[str, Any]:
        role_upper = role_name.strip().upper()
        if role_upper not in ROLE_PERMISSIONS:
            raise ValueError(f"Unsupported role '{role_name}'")

        org = db.query(Organization).filter_by(slug=org_identifier.strip().lower()).first()
        if not org:
            try:
                org = db.query(Organization).filter_by(org_id=uuid.UUID(org_identifier.strip())).first()
            except ValueError:
                org = None
        if not org:
            raise KeyError(f"Organization '{org_identifier}' not found")

        user = db.query(User).filter_by(username=username.strip()).first()
        if not user:
            raise KeyError(f"User '{username}' not found")

        mem = db.query(OrganizationMembership).filter_by(org_id=org.org_id, user_id=user.user_id).first()
        before = {"role_name": mem.role_name, "status": mem.status} if mem else {}
        if not mem:
            mem = OrganizationMembership(
                membership_id=uuid.uuid4(),
                org_id=org.org_id,
                user_id=user.user_id,
                role_name=role_upper,
                status="ACTIVE",
            )
            db.add(mem)
        else:
            mem.role_name = role_upper
            mem.status = "ACTIVE"
        db.commit()
        db.refresh(mem)

        audit_service.record_event(
            db,
            tenant_id=org.slug,
            actor_username=actor_username,
            action="MEMBERSHIP_UPDATED",
            resource_type="organization_membership",
            resource_id=str(mem.membership_id),
            before_state=before,
            after_state={"username": user.username, "role_name": mem.role_name, "status": mem.status},
        )
        return {
            "membership_id": str(mem.membership_id),
            "org_id": str(org.org_id),
            "org_slug": org.slug,
            "user_id": str(user.user_id),
            "username": user.username,
            "role_name": mem.role_name,
            "status": mem.status,
        }

    def list_members(self, db: Session, org_slug: str) -> List[Dict[str, Any]]:
        org = db.query(Organization).filter_by(slug=org_slug.strip().lower()).first()
        if not org:
            raise KeyError(f"Organization '{org_slug}' not found")
        mems = db.query(OrganizationMembership).filter_by(org_id=org.org_id, status="ACTIVE").all()
        out: List[Dict[str, Any]] = []
        for m in mems:
            u = db.query(User).filter_by(user_id=m.user_id).first()
            if u:
                out.append(
                    {
                        "membership_id": str(m.membership_id),
                        "user_id": str(u.user_id),
                        "username": u.username,
                        "role_name": m.role_name,
                        "status": m.status,
                    }
                )
        return out


org_service = OrganizationService()
