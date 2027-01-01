"""Organizations are first-class owners of campaigns.

An organization is not a user account. ``created_by_user_id`` records who opened
the profile; membership rows are the authority for who may act for it. A person
may belong to many organizations, and an organization may have many members.
"""
import enum

from app.extensions import db
from app.models.core import Timestamped, uuid_str


class OrganizationRole(str, enum.Enum):
    owner = "owner"
    admin = "admin"
    campaign_manager = "campaign_manager"
    member = "member"


CAMPAIGN_ROLES = frozenset({OrganizationRole.owner.value, OrganizationRole.admin.value, OrganizationRole.campaign_manager.value})
MEMBER_ADMIN_ROLES = frozenset({OrganizationRole.owner.value, OrganizationRole.admin.value})


class Organization(Timestamped, db.Model):
    __tablename__ = "organization"
    id = db.Column(db.String(36), primary_key=True, default=uuid_str)
    legal_name = db.Column(db.String(200), nullable=False)
    display_name = db.Column(db.String(160), nullable=False)
    slug = db.Column(db.String(180), unique=True, nullable=False)
    description = db.Column(db.Text, nullable=False)
    country_code = db.Column(db.String(2), nullable=False)
    verification_status = db.Column(db.String(32), nullable=False, default="unverified")
    # Public explanation shown on the organization profile. Not the reviewer's private note.
    rejection_reason = db.Column(db.String(500), nullable=True)
    # Reviewer-only. Never included in a public or member response.
    internal_review_note = db.Column(db.String(2000), nullable=True)
    created_by_user_id = db.Column(db.String(36), db.ForeignKey("user.id"), nullable=False, index=True)


class OrganizationMembership(Timestamped, db.Model):
    __tablename__ = "organization_membership"
    id = db.Column(db.String(36), primary_key=True, default=uuid_str)
    organization_id = db.Column(db.String(36), db.ForeignKey("organization.id"), nullable=False, index=True)
    user_id = db.Column(db.String(36), db.ForeignKey("user.id"), nullable=False, index=True)
    role = db.Column(db.String(32), nullable=False)
    status = db.Column(db.String(24), nullable=False, default="active")
    __table_args__ = (db.UniqueConstraint("organization_id", "user_id", name="uq_organization_membership_org_user"),)
