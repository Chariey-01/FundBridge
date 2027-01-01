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
    roster = client.get(f"/api/v1/organizations/{first.json['data']['id']}/members", headers={"Authorization": f"Bearer {member_token}"})
    assert roster.status_code == 200
    assert all("email" not in row for row in roster.json["data"])
    owner_roster = client.get(f"/api/v1/organizations/{first.json['data']['id']}/members", headers=headers)
    assert any(row.get("email") == "member@test" for row in owner_roster.json["data"])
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
    monkeypatch.setenv("SECRET_KEY", "s" * 32)
    monkeypatch.setenv("JWT_SECRET_KEY", "j" * 32)
    monkeypatch.setenv("FRONTEND_ORIGIN", "https://fundbridge.example")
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
    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]


def _submitted_org_campaign(app, client, slug):
    with app.app_context():
        creator = make_user(f"creator-{slug}@test", Role.creator)
        reviewer = make_user(f"reviewer-{slug}@test", Role.reviewer)
        beneficiary = BeneficiaryProfile(display_name="Amina", phone_number=f"+25470000{abs(hash(slug)) % 10000:04d}", country_code="KE")
        db.session.add(beneficiary)
        db.session.commit()
        creator_headers = {"Authorization": f"Bearer {token(app, creator)}"}
        reviewer_headers = {"Authorization": f"Bearer {token(app, reviewer)}"}
        beneficiary_id = beneficiary.id
    org = client.post("/api/v1/organizations", headers=creator_headers, json=org_body(slug)).json["data"]
    created = client.post("/api/v1/campaigns", headers=creator_headers, json={
        "beneficiary_id": beneficiary_id, "title": "Clinic roof", "slug": f"campaign-{slug}",
        "description": "Replace the leaking clinic roof.", "category": "health",
        "goal_amount": "800.00", "goal_currency": "USD", "organization_id": org["id"],
    })
    campaign_id = created.json["data"]["id"]
    assert client.post(f"/api/v1/campaigns/{campaign_id}/submit", headers=creator_headers).status_code == 200
    return org, campaign_id, creator_headers, reviewer_headers


def test_unverified_organization_campaign_is_not_published(app, client):
    org, campaign_id, _, reviewer_headers = _submitted_org_campaign(app, client, "unverified-pub")
    blocked = client.post(f"/api/v1/campaigns/{campaign_id}/review", headers=reviewer_headers, json={"decision": "approve"})
    assert blocked.status_code == 400 and blocked.json["error"]["code"] == "ORGANIZATION_NOT_VERIFIED"
    with app.app_context():
        assert Campaign.query.get(campaign_id).status == CampaignStatus.submitted
    assert client.get("/api/v1/campaigns").json["data"] == []
    assert client.get(f"/api/v1/organizations/{org['id']}/campaigns").json["data"] == []


def test_rejected_organization_campaign_is_not_published(app, client):
    org, campaign_id, _, reviewer_headers = _submitted_org_campaign(app, client, "rejected-pub")
    rejected = client.post(
        f"/api/v1/organizations/{org['id']}/verification",
        headers=reviewer_headers,
        json={"decision": "reject", "reason": "The registration papers do not match."},
    )
    assert rejected.status_code == 200 and rejected.json["data"]["verification_status"] == "rejected"
    blocked = client.post(f"/api/v1/campaigns/{campaign_id}/review", headers=reviewer_headers, json={"decision": "approve"})
    assert blocked.status_code == 400 and blocked.json["error"]["code"] == "ORGANIZATION_NOT_VERIFIED"
    with app.app_context():
        assert Campaign.query.get(campaign_id).status == CampaignStatus.submitted
    public = client.get("/api/v1/campaigns")
    assert public.status_code == 200 and public.json["data"] == []


def test_later_rejection_removes_the_campaign_from_public_without_rewriting_it(app, client):
    org, campaign_id, creator_headers, reviewer_headers = _submitted_org_campaign(app, client, "later-reject")
    verified = client.post(
        f"/api/v1/organizations/{org['id']}/verification", headers=reviewer_headers, json={"decision": "verify"},
    )
    assert verified.status_code == 200
    published = client.post(f"/api/v1/campaigns/{campaign_id}/review", headers=reviewer_headers, json={"decision": "approve"})
    assert published.status_code == 200
    assert [row["id"] for row in client.get("/api/v1/campaigns").json["data"]] == [campaign_id]
    assert client.get(f"/api/v1/campaigns/{campaign_id}").status_code == 200
    rejected = client.post(
        f"/api/v1/organizations/{org['id']}/verification",
        headers=reviewer_headers,
        json={"decision": "reject", "reason": "The certificate does not match.", "internal_note": "File 441."},
    )
    assert rejected.status_code == 200
    assert client.get("/api/v1/campaigns").json["data"] == []
    assert client.get(f"/api/v1/organizations/{org['id']}/campaigns").json["data"] == []
    assert client.get(f"/api/v1/campaigns/{campaign_id}").status_code == 401
    assert client.get(f"/api/v1/campaigns/{campaign_id}", headers=creator_headers).status_code == 200
    assert client.get(f"/api/v1/campaigns/{campaign_id}/funds").status_code == 401
    with app.app_context():
        donor = make_user("later-reject-donor@test", Role.donor)
        db.session.commit()
        donor_headers = {"Authorization": f"Bearer {token(app, donor)}"}
        assert Campaign.query.get(campaign_id).status == CampaignStatus.published
    blocked = client.post(
        "/api/v1/donations/orders",
        headers={**donor_headers, "Idempotency-Key": "later-reject-1"},
        json={"campaign_id": campaign_id, "amount": "10.00", "currency": "USD"},
    )
    assert blocked.status_code == 400 and blocked.json["error"]["code"] == "CAMPAIGN_NOT_AVAILABLE"
    again = client.post(
        f"/api/v1/organizations/{org['id']}/verification", headers=reviewer_headers, json={"decision": "verify"},
    )
    assert again.status_code == 200
    assert [row["id"] for row in client.get("/api/v1/campaigns").json["data"]] == [campaign_id]


def test_member_emails_are_limited_to_owners_and_admins(app, client):
    with app.app_context():
        owner = make_user("email-owner@test", Role.creator)
        admin = make_user("email-admin@test", Role.creator)
        manager = make_user("email-manager@test", Role.creator)
        plain = make_user("email-plain@test", Role.donor)
        db.session.commit()
        owner_headers = {"Authorization": f"Bearer {token(app, owner)}"}
        admin_headers = {"Authorization": f"Bearer {token(app, admin)}"}
        manager_headers = {"Authorization": f"Bearer {token(app, manager)}"}
        plain_headers = {"Authorization": f"Bearer {token(app, plain)}"}
    org = client.post("/api/v1/organizations", headers=owner_headers, json=org_body("email-privacy")).json["data"]
    for email, role in (("email-admin@test", "admin"), ("email-manager@test", "campaign_manager"), ("email-plain@test", "member")):
        assert client.post(f"/api/v1/organizations/{org['id']}/members", headers=owner_headers, json={"email": email, "role": role}).status_code == 201
    for headers in (owner_headers, admin_headers):
        roster = client.get(f"/api/v1/organizations/{org['id']}/members", headers=headers)
        assert roster.status_code == 200
        assert {row["email"] for row in roster.json["data"]} == {"email-owner@test", "email-admin@test", "email-manager@test", "email-plain@test"}
    for headers in (manager_headers,):
        roster = client.get(f"/api/v1/organizations/{org['id']}/members", headers=headers)
        assert roster.status_code == 200
        assert all("email" not in row and "user_id" in row for row in roster.json["data"])
    plain_roster = client.get(f"/api/v1/organizations/{org['id']}/members", headers=plain_headers)
    assert plain_roster.status_code == 200
    assert all("email" not in row and "user_id" not in row for row in plain_roster.json["data"])
    assert {row["role"] for row in plain_roster.json["data"]} == {"owner", "admin", "campaign_manager", "member"}


def test_public_rejection_reason_is_separate_from_internal_note(app, client):
    with app.app_context():
        owner = make_user("note-owner@test", Role.creator)
        reviewer = make_user("note-reviewer@test", Role.reviewer)
        member = make_user("note-member@test", Role.reviewer)
        db.session.commit()
        owner_headers = {"Authorization": f"Bearer {token(app, owner)}"}
        reviewer_headers = {"Authorization": f"Bearer {token(app, reviewer)}"}
        member_headers = {"Authorization": f"Bearer {token(app, member)}"}
    org = client.post("/api/v1/organizations", headers=owner_headers, json=org_body("note-privacy")).json["data"]
    assert client.post(f"/api/v1/organizations/{org['id']}/members", headers=owner_headers, json={"email": "note-member@test", "role": "member"}).status_code == 201
    decision = client.post(
        f"/api/v1/organizations/{org['id']}/verification",
        headers=reviewer_headers,
        json={"decision": "reject", "reason": "Send a clearer registration certificate.", "internal_note": "Registry file 441 does not match the submitted scan."},
    )
    assert decision.status_code == 200
    assert decision.json["data"]["rejection_reason"] == "Send a clearer registration certificate."
    assert decision.json["data"]["internal_review_note"] == "Registry file 441 does not match the submitted scan."
    public = client.get(f"/api/v1/organizations/{org['id']}")
    assert public.json["data"]["rejection_reason"] == "Send a clearer registration certificate."
    assert "internal_review_note" not in public.json["data"]
    owner_view = client.get(f"/api/v1/organizations/{org['id']}", headers=owner_headers)
    assert owner_view.json["data"]["rejection_reason"] == "Send a clearer registration certificate."
    assert "internal_review_note" not in owner_view.json["data"]
    insider = client.get(f"/api/v1/organizations/{org['id']}", headers=member_headers)
    assert "internal_review_note" not in insider.json["data"]
    staff = client.get(f"/api/v1/organizations/{org['id']}", headers=reviewer_headers)
    assert staff.json["data"]["internal_review_note"] == "Registry file 441 does not match the submitted scan."


def _limited_app(limit_name, limit):
    from app import create_app
    app = create_app({
        "TESTING": True,
        "SQLALCHEMY_DATABASE_URI": "sqlite://",
        "SECRET_KEY": "test-secret",
        "JWT_SECRET_KEY": "test-jwt-secret-with-at-least-thirty-two-bytes",
        "PAYPAL_CLIENT_ID": None,
        limit_name: limit,
    })
    ctx = app.app_context()
    ctx.push()
    db.create_all()
    return app, ctx


def test_organization_creation_is_rate_limited():
    app, ctx = _limited_app("ORG_CREATE_LIMIT_PER_ACTOR_PER_HOUR", 2)
    try:
        with app.app_context():
            owner = make_user("limit-owner@test", Role.creator)
            other = make_user("limit-other@test", Role.creator)
            db.session.commit()
            headers = {"Authorization": f"Bearer {token(app, owner)}"}
            other_headers = {"Authorization": f"Bearer {token(app, other)}"}
        client = app.test_client()
        assert client.post("/api/v1/organizations", headers=headers, json=org_body("limit-one")).status_code == 201
        assert client.post("/api/v1/organizations", headers=headers, json=org_body("limit-two")).status_code == 201
        blocked = client.post("/api/v1/organizations", headers=headers, json=org_body("limit-three"))
        assert blocked.status_code == 429 and blocked.json["error"]["code"] == "RATE_LIMITED"
        assert int(blocked.headers["Retry-After"]) > 0
        assert client.post("/api/v1/organizations", headers=other_headers, json=org_body("limit-other")).status_code == 201
    finally:
        db.session.remove()
        db.drop_all()
        ctx.pop()


def test_member_assignment_is_rate_limited():
    app, ctx = _limited_app("ORG_MEMBER_ASSIGN_LIMIT_PER_ACTOR_PER_HOUR", 2)
    try:
        with app.app_context():
            owner = make_user("assign-owner@test", Role.creator)
            first = make_user("assign-one@test", Role.donor)
            second = make_user("assign-two@test", Role.donor)
            third = make_user("assign-three@test", Role.donor)
            db.session.add_all([first, second, third])
            db.session.commit()
            headers = {"Authorization": f"Bearer {token(app, owner)}"}
        client = app.test_client()
        org = client.post("/api/v1/organizations", headers=headers, json=org_body("assign-limit")).json["data"]
        assert client.post(f"/api/v1/organizations/{org['id']}/members", headers=headers, json={"email": "assign-one@test", "role": "member"}).status_code == 201
        assert client.post(f"/api/v1/organizations/{org['id']}/members", headers=headers, json={"email": "assign-two@test", "role": "member"}).status_code == 201
        blocked = client.post(f"/api/v1/organizations/{org['id']}/members", headers=headers, json={"email": "assign-three@test", "role": "member"})
        assert blocked.status_code == 429 and blocked.json["error"]["code"] == "RATE_LIMITED"
        with app.app_context():
            from app.models.organizations import OrganizationMembership
            assert OrganizationMembership.query.filter_by(organization_id=org["id"]).count() == 3
    finally:
        db.session.remove()
        db.drop_all()
        ctx.pop()


def test_vercel_refuses_sqlite(monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.setenv("SECRET_KEY", "s" * 32)
    monkeypatch.setenv("JWT_SECRET_KEY", "j" * 32)
    monkeypatch.setenv("FRONTEND_ORIGIN", "https://fundbridge.example")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("FLASK_ENV", raising=False)
    try:
        Config.validate()
        raised = False
    except RuntimeError as exc:
        raised = "SQLite" in str(exc)
    assert raised

