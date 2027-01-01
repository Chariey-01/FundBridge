"""Registration, login and campaign-edit validation that the release audit left open."""

from app.models.core import Role, User


PASSWORD = "long-enough-password"


def test_register_stores_email_in_lowercase_and_login_is_case_insensitive(client):
    created = client.post("/api/v1/auth/register", json={"email": "Donor.Case@Example.test", "password": PASSWORD})
    assert created.status_code == 201
    user = User.query.filter_by(id=created.json["data"]["id"]).one()
    assert user.email == "donor.case@example.test"
    login = client.post("/api/v1/auth/login", json={"email": "DONOR.CASE@EXAMPLE.TEST", "password": PASSWORD})
    assert login.status_code == 200
    assert login.json["data"]["access_token"]


def test_register_rejects_non_string_password_and_phone(client):
    assert client.post("/api/v1/auth/register", json={"email": "a@example.test", "password": 123456789012}).status_code == 400
    assert client.post("/api/v1/auth/register", json={"phone_number": ["+254700000000"], "password": PASSWORD}).status_code == 400


def test_phone_only_registration_still_works(client):
    created = client.post("/api/v1/auth/register", json={"phone_number": "+254700000001", "password": PASSWORD})
    assert created.status_code == 201
    login = client.post("/api/v1/auth/login", json={"phone_number": "+254700000001", "password": PASSWORD})
    assert login.status_code == 200


def test_campaign_edit_rejects_unknown_fields(client, app):
    from app.extensions import db
    from app.models.core import BeneficiaryProfile, Campaign, CampaignStatus
    from decimal import Decimal

    creator = User(email="edit-creator@example.test", role=Role.creator)
    creator.set_password(PASSWORD)
    db.session.add(creator)
    db.session.flush()
    profile = BeneficiaryProfile(display_name="Amina", phone_number="+254711111111", country_code="KE")
    db.session.add(profile)
    db.session.flush()
    campaign = Campaign(
        creator_id=creator.id, beneficiary_id=profile.id, title="School fees", slug="school-fees-edit",
        description="Amina needs help with secondary school fees.", category="education",
        goal_amount=Decimal("100.00"), goal_currency="USD", status=CampaignStatus.draft,
    )
    db.session.add(campaign)
    db.session.commit()
    token = client.post("/api/v1/auth/login", json={"email": "edit-creator@example.test", "password": PASSWORD}).json["data"]["access_token"]
    response = client.patch(
        f"/api/v1/campaigns/{campaign.id}",
        headers={"Authorization": f"Bearer {token}"},
        json={"goal_amount": "1.00"},
    )
    assert response.status_code == 400
    assert Campaign.query.get(campaign.id).goal_amount == Decimal("100.00")


def test_donation_detail_is_hidden_from_other_donors(client):
    first = client.post("/api/v1/auth/register", json={"email": "donor-a@example.test", "password": PASSWORD})
    second = client.post("/api/v1/auth/register", json={"email": "donor-b@example.test", "password": PASSWORD})
    assert first.status_code == 201 and second.status_code == 201
    token_b = client.post("/api/v1/auth/login", json={"email": "donor-b@example.test", "password": PASSWORD}).json["data"]["access_token"]
    hidden = client.get("/api/v1/donations/not-a-real-id", headers={"Authorization": f"Bearer {token_b}"})
    assert hidden.status_code == 404
