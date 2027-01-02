"""When an organization campaign is publicly published.

Draft and submit are allowed while the organization is unverified. Public
publication requires ``verification_status == "verified"`` at the moment of the
request, not only at the earlier approval. There is no approved exception.

Rejecting the organization later does not rewrite the campaign row and does not
reverse ledger entries. It does remove the campaign from public lists, public
detail, public funds, search and new donation orders until the organization is
verified again. Individual campaigns (no organization) are unchanged.
"""
from sqlalchemy import or_

from app.extensions import db
from app.models.core import Campaign, CampaignStatus
from app.models.organizations import Organization


def is_publicly_published(campaign) -> bool:
    if campaign is None or campaign.status != CampaignStatus.published:
        return False
    if not campaign.organization_id:
        return True
    org = db.session.get(Organization, campaign.organization_id)
    return org is not None and org.verification_status == "verified"


def restrict_to_public_campaigns(query):
    verified_ids = db.session.query(Organization.id).filter(Organization.verification_status == "verified")
    return query.filter(or_(Campaign.organization_id.is_(None), Campaign.organization_id.in_(verified_ids)))
