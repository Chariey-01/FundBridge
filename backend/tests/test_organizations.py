"""Organizations are separate from user accounts. Membership is the authority."""
from app.config import Config, database_url_from_env
from app.extensions import db
from app.models.core import BeneficiaryProfile, Campaign, CampaignStatus, Role, User
from flask_jwt_extended import create_access_token


def token(app, user):
    with app.app_context():
        return create_access_token(identity=user.id)


def make_user(email, role):
    user = User(email=email, role=role)
    user.set_password("x" * 12)
    db.session.add(user)
    return user


def org_body(slug="kisumu-clinic"):
    return {
        "legal_name": "Kisumu Clinic CBO",
        "display_name": "Kisumu Clinic",
        "slug": slug,
        "description": "A community clinic.",
        "country_code": "ke",
    }


def test_person_can_own_two_organizations_and_invite_a_member(app, client):
    with app.app_context():
        owner = make_user("owner@test", Role.creator)
        member = make_user("member@test", Role.donor)
        db.session.commit()
        owner_token = token(app, owner)
        member_token = token(app, member)
    headers = {"Authorization": f"Bearer {owner_token}"}
    first = client.post("/api/v1/organizations", headers=headers, json=org_body("clinic-one"))
    second = client.post("/api/v1/organizations", headers=headers, json=org_body("clinic-two"))
    assert first.status_code == 201 and second.status_code == 201
    assert first.json["data"]["membership"]["role"] == "owner"
    assert first.json["data"]["verification_status"] == "unverified"
    listed = client.get("/api/v1/organizations/me", headers=headers)
    assert listed.status_code == 200
    assert {row["slug"] for row in listed.json["data"]} == {"clinic-one", "clinic-two"}
    invited = client.post(
        f"/api/v1/organizations/{first.json['data']['id']}/members",
        headers=headers,
        json={"email": "member@test", "role": "campaign_manager"},
    )
    assert invited.status_code == 201 and invited.json["data"]["role"] == "campaign_manager"
    outsider = client.get(f"/api/v1/organizations/{first.json['data']['id']}/members", headers={"Authorization": f"Bearer {member_token}"})
    # member was invited to the first org, so they can see that roster
    assert outsider.status_code == 200
    stranger = make_stranger(app)
    hidden = client.get(
        f"/api/v1/organizations/{second.json['data']['id']}/members",
        headers={"Authorization": f"Bearer {stranger}"},
    )
    assert hidden.status_code == 403
    public = client.get(f"/api/v1/organizations/{first.json['data']['id']}")
    assert public.status_code == 200 and "membership" not in public.json["data"]


def make_stranger(app):
    with app.app_context():
        user = make_user("stranger@test", Role.donor)
        db.session.commit()
        return token(app, user)


def test_duplicate_slug_is_rejected(app, client):
    with app.app_context():
        owner = make_user("slug-owner@test", Role.creator)
        db.session.commit()
        headers = {"Authorization": f"Bearer {token(app, owner)}"}
    assert client.post("/api/v1/organizations", headers=headers, json=org_body("same-slug")).status_code == 201
    again = client.post("/api/v1/organizations", headers=headers, json=org_body("same-slug"))
    assert again.status_code == 409 and again.json["error"]["code"] == "SLUG_ALREADY_EXISTS"


def test_campaign_can_be_individual_or_organizational(app, client):
    with app.app_context():
        creator = make_user("creator-org@test", Role.creator)
        donor = make_user("donor-org@test", Role.donor)
        member = make_user("plain-member@test", Role.creator)
        beneficiary = BeneficiaryProfile(display_name="Amina", phone_number="+254700000010", country_code="KE")
        db.session.add(beneficiary)
        db.session.commit()
        creator_token = token(app, creator)
        donor_token = token(app, donor)
        member_token = token(app, member)
        beneficiary_id = beneficiary.id
    headers = {"Authorization": f"Bearer {creator_token}"}
    org = client.post("/api/v1/organizations", headers=headers, json=org_body("campaign-org")).json["data"]
    client.post(
        f"/api/v1/organizations/{org['id']}/members",
        headers=headers,
        json={"email": "plain-member@test", "role": "member"},
    )
    payload = {
        "beneficiary_id": beneficiary_id,
        "title": "School fees",
        "slug": "school-fees",
        "description": "Fees for the next school term.",
        "category": "education",
        "goal_amount": "250.00",
        "goal_currency": "USD",
    }
    individual = client.post("/api/v1/campaigns", headers=headers, json=payload)
    assert individual.status_code == 201 and individual.json["data"]["organization_id"] is None
    denied = client.post("/api/v1/campaigns", headers={"Authorization": f"Bearer {donor_token}"}, json={**payload, "slug": "donor-slug", "organization_id": org["id"]})
    assert denied.status_code == 403
    member_denied = client.post(
        "/api/v1/campaigns",
        headers={"Authorization": f"Bearer {member_token}"},
        json={**payload, "slug": "member-slug", "organization_id": org["id"]},
    )
    assert member_denied.status_code == 403
    outsider = client.post("/api/v1/campaigns", headers=headers, json={**payload, "slug": "outsider-slug", "organization_id": "missing"})
    assert outsider.status_code == 400 and outsider.json["error"]["code"] == "ORGANIZATION_NOT_FOUND"
    owned = client.post("/api/v1/campaigns", headers=headers, json={**payload, "slug": "org-fees", "organization_id": org["id"]})
    assert owned.status_code == 201 and owned.json["data"]["organization_id"] == org["id"]
    with app.app_context():
        stored = Campaign.query.filter_by(slug="org-fees").one()
        assert stored.organization_id == org["id"] and stored.creator_id is not None


def test_org_member_cannot_review_that_organizations_campaign(app, client):
    with app.app_context():
        creator = make_user("org-creator@test", Role.creator)
        insider = make_user("insider-reviewer@test", Role.reviewer)
        outsider = make_user("outsider-reviewer@test", Role.reviewer)
        beneficiary = BeneficiaryProfile(display_name="Otieno", phone_number="+254700000011", country_code="KE")
        db.session.add(beneficiary)
        db.session.commit()
        creator_headers = {"Authorization": f"Bearer {token(app, creator)}"}
        insider_headers = {"Authorization": f"Bearer {token(app, insider)}"}
        outsider_headers = {"Authorization": f"Bearer {token(app, outsider)}"}
        beneficiary_id = beneficiary.id
    org = client.post("/api/v1/organizations", headers=creator_headers, json=org_body("review-org")).json["data"]
    client.post(f"/api/v1/organizations/{org['id']}/members", headers=creator_headers, json={"email": "insider-reviewer@test", "role": "member"})
    created = client.post("/api/v1/campaigns", headers=creator_headers, json={
        "beneficiary_id": beneficiary_id, "title": "Clinic roof", "slug": "clinic-roof",
        "description": "Replace the leaking clinic roof.", "category": "health",
        "goal_amount": "800.00", "goal_currency": "USD", "organization_id": org["id"],
    })
    campaign_id = created.json["data"]["id"]
    assert client.post(f"/api/v1/campaigns/{campaign_id}/submit", headers=creator_headers).status_code == 200
    blocked = client.post(f"/api/v1/campaigns/{campaign_id}/review", headers=insider_headers, json={"decision": "approve"})
    assert blocked.status_code == 403 and blocked.json["error"]["code"] == "SELF_REVIEW_FORBIDDEN"
    self_org = client.post(f"/api/v1/organizations/{org['id']}/verification", headers=insider_headers, json={"decision": "verify"})
    assert self_org.status_code == 403
    verified = client.post(f"/api/v1/organizations/{org['id']}/verification", headers=outsider_headers, json={"decision": "verify"})
    assert verified.status_code == 200 and verified.json["data"]["verification_status"] == "verified"
    published = client.post(f"/api/v1/campaigns/{campaign_id}/review", headers=outsider_headers, json={"decision": "approve"})
    assert published.status_code == 200 and published.json["data"]["status"] == "published"
    listed = client.get(f"/api/v1/organizations/{org['id']}/campaigns")
    assert listed.status_code == 200 and [row["id"] for row in listed.json["data"]] == [campaign_id]
    with app.app_context():
        assert Campaign.query.get(campaign_id).status == CampaignStatus.published


def test_production_refuses_sqlite_and_rewrites_postgres_urls(monkeypatch):
    monkeypatch.setenv("FLASK_ENV", "production")
    monkeypatch.setenv("SECRET_KEY", "secret")
    monkeypatch.setenv("JWT_SECRET_KEY", "jwt-secret")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    try:
        Config.validate()
        raised = False
    except RuntimeError:
        raised = True
    assert raised
    monkeypatch.setenv("DATABASE_URL", "sqlite:///fundbridge.db")
    try:
        Config.validate()
        raised = False
    except RuntimeError as exc:
        raised = "PostgreSQL" in str(exc)
    assert raised
    monkeypatch.setenv("DATABASE_URL", "postgres://user:pass@localhost:5432/fundbridge")
    Config.validate()
    assert database_url_from_env() == "postgresql+psycopg://user:pass@localhost:5432/fundbridge"
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://user:pass@localhost/fundbridge")
    assert database_url_from_env() == "postgresql+psycopg://user:pass@localhost/fundbridge"


def test_health_reports_database_and_security_headers(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json["data"] == {"status": "ok", "database": "up"}
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
