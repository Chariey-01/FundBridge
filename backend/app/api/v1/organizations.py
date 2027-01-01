"""Organization profile and membership routes.

Organizations are not user accounts. Authority comes from membership rows.
"""
import re

from flask import g, request
from flask_jwt_extended import get_jwt_identity, verify_jwt_in_request
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.integrations.http_envelope import error
from app.models.core import AuditLog, Role, User, uuid_str
from app.models.organizations import CAMPAIGN_ROLES, MEMBER_ADMIN_ROLES, Organization, OrganizationMembership, OrganizationRole
from app.security.auth import current_user, roles_allowed


def _body():
    value = request.get_json(silent=True)
    if not isinstance(value, dict):
        raise ValueError("VALIDATION_ERROR")
    return value


def active_membership(organization_id, user_id):
    return OrganizationMembership.query.filter_by(
        organization_id=organization_id, user_id=user_id, status="active"
    ).first()


def require_org_role(organization_id, user_id, allowed):
    membership = active_membership(organization_id, user_id)
    if not membership or membership.role not in allowed:
        raise PermissionError("FORBIDDEN")
    return membership


def optional_user():
    """Return the caller when a valid token is present; anonymous when it is not."""
    verify_jwt_in_request(optional=True)
    identity = get_jwt_identity()
    if not identity:
        return None
    user = db.session.get(User, identity)
    if not user or user.status != "active":
        return None
    return user


def serialize_organization(org, *, membership=None, include_internal=False):
    """Public profile. `rejection_reason` is the explanation meant to be shown.

    `internal_review_note` is omitted unless the caller is a platform reviewer or
    admin who is not a member of this organization.
    """
    data = {
        "id": org.id,
        "legal_name": org.legal_name,
        "display_name": org.display_name,
        "slug": org.slug,
        "description": org.description,
        "country_code": org.country_code,
        "verification_status": org.verification_status,
        "rejection_reason": org.rejection_reason,
    }
    if membership is not None:
        data["membership"] = {"role": membership.role, "status": membership.status}
    if include_internal:
        data["internal_review_note"] = org.internal_review_note
    return data


def can_see_internal_note(actor, membership):
    return actor is not None and membership is None and actor.role in (Role.reviewer, Role.admin)


def require_verified_for_publication(organization_id):
    """Organization campaigns may be drafted and submitted while unverified.

    They must not become public unless the organization is exactly `verified`.
    Unverified and rejected are both refused. There is no publication exception.
    Campaigns with no organization are unchanged.
    """
    if not organization_id:
        return
    org = db.session.get(Organization, organization_id)
    if org is None or org.verification_status != "verified":
        raise ValueError("ORGANIZATION_NOT_VERIFIED")


def _bounded_text(value, limit):
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise ValueError("VALIDATION_ERROR")
    text = value.strip()
    if not text:
        return None
    if len(text) > limit:
        raise ValueError("VALIDATION_ERROR")
    return text



def register(api, ok):
    @api.post("/organizations")
    def create_organization():
        user = current_user()
        data = _body()
        legal = (data.get("legal_name") or "").strip()
        display = (data.get("display_name") or "").strip()
        slug = (data.get("slug") or "").strip().lower()
        description = (data.get("description") or "").strip()
        country = (data.get("country_code") or "").strip().upper()
        if not (3 <= len(legal) <= 200 and 3 <= len(display) <= 160 and re.fullmatch(r"[a-z0-9-]{3,180}", slug) and re.fullmatch(r"[A-Z]{2}", country)):
            raise ValueError("VALIDATION_ERROR")
        if len(description) > 4000:
            raise ValueError("VALIDATION_ERROR")
        org = Organization(
            id=uuid_str(), legal_name=legal, display_name=display, slug=slug, description=description,
            country_code=country, verification_status="unverified", created_by_user_id=user.id,
        )
        membership = OrganizationMembership(organization_id=org.id, user_id=user.id, role=OrganizationRole.owner.value, status="active")
        db.session.add(org)
        db.session.add(membership)
        db.session.add(AuditLog(actor_id=user.id, action="organization.created", resource_type="organization", resource_id=org.id))
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            return error("SLUG_ALREADY_EXISTS", "An organization already uses this slug.", 409)
        return ok(serialize_organization(org, membership=membership), 201)

    @api.get("/organizations/me")
    def my_organizations():
        user = current_user()
        rows = (
            db.session.query(Organization, OrganizationMembership)
            .join(OrganizationMembership, OrganizationMembership.organization_id == Organization.id)
            .filter(OrganizationMembership.user_id == user.id, OrganizationMembership.status == "active")
            .order_by(Organization.display_name.asc())
            .all()
        )
        return ok([serialize_organization(org, membership=membership) for org, membership in rows])

    @api.get("/organizations/<org_id>")
    def get_organization(org_id):
        org = Organization.query.get_or_404(org_id)
        actor = optional_user()
        membership = active_membership(org.id, actor.id) if actor else None
        return ok(serialize_organization(
            org, membership=membership, include_internal=can_see_internal_note(actor, membership),
        ))

    @api.get("/organizations/<org_id>/members")
    def list_members(org_id):
        user = current_user()
        Organization.query.get_or_404(org_id)
        viewer = require_org_role(org_id, user.id, CAMPAIGN_ROLES | {"member"})
        include_email = viewer.role in MEMBER_ADMIN_ROLES
        # Ordinary members do not receive account identifiers. Campaign managers
        # still need user ids to coordinate work, but not email addresses.
        include_user_id = include_email or viewer.role == OrganizationRole.campaign_manager.value
        rows = (
            db.session.query(OrganizationMembership, User)
            .join(User, User.id == OrganizationMembership.user_id)
            .filter(OrganizationMembership.organization_id == org_id, OrganizationMembership.status == "active")
            .all()
        )
        roster = []
        for member, account in rows:
            item = {"role": member.role, "status": member.status}
            if include_user_id:
                item["user_id"] = member.user_id
            if include_email:
                item["email"] = account.email
            roster.append(item)
        return ok(roster)

    @api.post("/organizations/<org_id>/members")
    def add_member(org_id):
        user = current_user()
        Organization.query.get_or_404(org_id)
        require_org_role(org_id, user.id, MEMBER_ADMIN_ROLES)
        data = _body()
        role = (data.get("role") or "").strip()
        if role not in {item.value for item in OrganizationRole}:
            raise ValueError("VALIDATION_ERROR")
        email = (data.get("email") or "").strip().lower()
        target = User.query.filter(func.lower(User.email) == email).first() if email else None
        if not target or target.status != "active":
            raise ValueError("USER_NOT_FOUND")
        if target.id == user.id:
            raise ValueError("VALIDATION_ERROR")
        existing = OrganizationMembership.query.filter_by(organization_id=org_id, user_id=target.id).first()
        if existing and existing.role == OrganizationRole.owner.value and role != OrganizationRole.owner.value:
            owners = OrganizationMembership.query.filter_by(
                organization_id=org_id, role=OrganizationRole.owner.value, status="active"
            ).count()
            if owners <= 1:
                raise ValueError("LAST_OWNER")
        if existing:
            existing.role = role
            existing.status = "active"
            membership = existing
        else:
            membership = OrganizationMembership(organization_id=org_id, user_id=target.id, role=role, status="active")
            db.session.add(membership)
        db.session.add(AuditLog(
            actor_id=user.id, action="organization.member_assigned", resource_type="organization", resource_id=org_id,
            metadata_json={"user_id": target.id, "role": role},
        ))
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            raise ValueError("VALIDATION_ERROR")
        return ok({"user_id": target.id, "role": membership.role, "status": membership.status}, 201)

    @api.post("/organizations/<org_id>/verification")
    @roles_allowed(Role.reviewer, Role.admin)
    def review_organization(org_id):
        org = Organization.query.get_or_404(org_id)
        if active_membership(org.id, g.current_user.id):
            raise PermissionError("SELF_REVIEW_FORBIDDEN")
        data = _body()
        decision = data.get("decision")
        if decision == "verify":
            org.verification_status = "verified"
            org.rejection_reason = None
            org.internal_review_note = _bounded_text(data.get("internal_note"), 2000)
        elif decision == "reject":
            reason = _bounded_text(data.get("reason"), 500)
            if reason is None or len(reason) < 3:
                raise ValueError("VALIDATION_ERROR")
            org.verification_status = "rejected"
            org.rejection_reason = reason
            org.internal_review_note = _bounded_text(data.get("internal_note"), 2000)
        else:
            raise ValueError("VALIDATION_ERROR")
        db.session.add(AuditLog(
            actor_id=g.current_user.id, action=f"organization.review_{decision}", resource_type="organization", resource_id=org.id,
        ))
        db.session.commit()
        return ok(serialize_organization(org, include_internal=True))
