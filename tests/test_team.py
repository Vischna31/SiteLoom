import pytest
from django.contrib.auth.models import User
from django.test import Client
from django.utils import timezone
from datetime import timedelta

from cabinet.invites import hash_token, issue_invite
from cabinet.models import AuditJob, Invite, Membership, Organization
from cabinet.team import ensure_team, issue_missing_invites
from cabinet.worker import process_one


def _login(client, username):
    client.force_login(User.objects.get(username=username))


@pytest.fixture
def team(db):
    ensure_team()
    return Organization.objects.get(slug="team")


@pytest.mark.django_db
def test_team_roles_are_enforced(team):
    lead = Client()
    expert = Client()
    customer = Client()
    _login(lead, "nikita")
    _login(expert, "expert1")
    _login(customer, "customer")

    job = AuditJob.objects.filter(organization=team, fixture_id="edu_02_contradicted").first()
    assert job is not None
    summary = f"/audits/{job.public_id}/summary/"
    assert customer.get(summary).status_code == 200
    assert customer.get(f"/audits/{job.public_id}/export/?format=json").status_code == 200

    denied_start = customer.post(
        "/audits/start/",
        {"mode": "fixture", "profile_id": "edu_center", "fixture_id": "edu_01_confirmed"},
    )
    assert denied_start.status_code == 403
    denied_decision = customer.post(
        f"/audits/{job.public_id}/criteria/EDU_PRICE/decision/",
        {"status": "confirmed", "rationale": "Заказчик не записывает решение.", "revision": "0"},
    )
    assert denied_decision.status_code == 403
    assert customer.post(f"/audits/{job.public_id}/etalon/").status_code == 403
    assert customer.get("/team/").status_code == 403

    started = expert.post(
        "/audits/start/",
        {"mode": "fixture", "profile_id": "edu_center", "fixture_id": "edu_01_confirmed"},
    )
    assert started.status_code == 302
    process_one()
    own = AuditJob.objects.filter(organization=team, fixture_id="edu_01_confirmed").latest("created_at")
    saved = expert.post(
        f"/audits/{own.public_id}/criteria/EDU_PRICE/decision/",
        {"status": "confirmed", "rationale": "Цены на странице и в прайсе совпадают.", "revision": "0"},
    )
    assert saved.status_code == 302
    assert expert.post(f"/audits/{own.public_id}/etalon/").status_code == 403
    assert expert.get("/team/").status_code == 403

    approved = lead.post(f"/audits/{job.public_id}/etalon/")
    assert approved.status_code == 302
    job.refresh_from_db()
    assert job.etalon_approved_by.username == "nikita"
    assert lead.get("/team/").status_code == 200
    assert "Команда" in lead.get("/").content.decode()


@pytest.mark.django_db
def test_invite_sets_password_once(team):
    user = User.objects.get(username="expert2")
    token = issue_invite(user)
    client = Client()
    page = client.get(f"/invite/{token}/")
    assert page.status_code == 200
    assert "expert2" in page.content.decode()
    saved = client.post(
        f"/invite/{token}/",
        {"password": "River-stone-42", "password_confirm": "River-stone-42"},
    )
    assert saved.status_code == 302
    user.refresh_from_db()
    assert user.check_password("River-stone-42")
    again = Client().post(
        f"/invite/{token}/",
        {"password": "Maple-window-19", "password_confirm": "Maple-window-19"},
    )
    assert again.status_code == 400
    user.refresh_from_db()
    assert user.check_password("River-stone-42")


@pytest.mark.django_db
def test_expired_invite_is_rejected(team):
    user = User.objects.get(username="customer")
    token = issue_invite(user)
    Invite.objects.filter(token_hash=hash_token(token)).update(expires_at=timezone.now() - timedelta(minutes=1))
    response = Client().get(f"/invite/{token}/")
    assert response.status_code == 400
    user.refresh_from_db()
    assert not user.has_usable_password()


@pytest.mark.django_db
def test_lead_can_create_member_and_reissue(team):
    lead = Client()
    _login(lead, "nikita")
    created = lead.post("/team/create/", {"username": "expert3", "role": "expert"})
    assert created.status_code == 200
    body = created.content.decode()
    assert "/invite/" in body
    member = User.objects.get(username="expert3")
    assert member.membership.organization_id == team.id
    assert member.membership.role == "expert"
    assert not member.has_usable_password()

    reissued = lead.post("/team/expert1/reissue/")
    assert reissued.status_code == 200
    assert "/invite/" in reissued.content.decode()

    expert = Client()
    _login(expert, "expert1")
    assert expert.post("/team/create/", {"username": "intruder", "role": "expert"}).status_code == 403


@pytest.mark.django_db
def test_self_registration_stays_in_personal_org(team):
    from django.core.cache import cache

    cache.clear()
    client = Client()
    response = client.post(
        "/register/",
        {
            "username": "visitor_one",
            "password": "River-stone-42",
            "password_confirm": "River-stone-42",
        },
    )
    assert response.status_code == 302
    membership = Membership.objects.get(user__username="visitor_one")
    assert membership.organization.slug != "team"
    team_job = AuditJob.objects.filter(organization=team).first()
    assert client.get(f"/audits/{team_job.public_id}/summary/").status_code == 404


@pytest.mark.django_db
def test_api_decision_rejects_short_rationale(team):
    client = Client()
    client.force_login(User.objects.get(username="expert1"))
    job = AuditJob.objects.filter(organization=team, fixture_id="edu_02_contradicted").first()
    response = client.put(
        f"/api/v1/audits/{job.public_id}/criteria/EDU_PRICE/decision",
        data='{"status": "confirmed", "rationale": "коротко"}',
        content_type="application/json",
    )
    assert response.status_code == 400


def test_lead_claim_page_closes_after_password_is_set(team):
    client = Client()
    login_page = client.get("/login/")
    assert login_page.status_code == 200
    assert "/setup/" in login_page.content.decode()
    page = client.get("/setup/")
    assert page.status_code == 200
    assert "nikita" in page.content.decode()
    saved = client.post(
        "/setup/",
        {"password": "River-stone-42", "password_confirm": "River-stone-42"},
    )
    assert saved.status_code == 302
    nikita = User.objects.get(username="nikita")
    assert nikita.check_password("River-stone-42")
    assert Client().get("/setup/").status_code == 404
    again = Client().post(
        "/setup/",
        {"password": "Maple-window-19", "password_confirm": "Maple-window-19"},
    )
    assert again.status_code == 404
    nikita.refresh_from_db()
    assert nikita.check_password("River-stone-42")
    closed_login = Client().get("/login/")
    assert "/setup/" not in closed_login.content.decode()


@pytest.mark.django_db
def test_lead_team_page_shows_pending_invite_links(team):
    nikita = User.objects.get(username="nikita")
    nikita.set_password("River-stone-42")
    nikita.save()
    lead = Client()
    lead.force_login(nikita)
    page = lead.get("/team/")
    assert page.status_code == 200
    body = page.content.decode()
    assert "expert1" in body
    assert "expert2" in body
    assert "customer" in body
    assert "/invite/" in body
    expert = Client()
    expert.force_login(User.objects.get(username="expert1"))
    assert expert.get("/team/").status_code == 403


@pytest.mark.django_db
def test_seed_team_does_not_reset_password(team):
    user = User.objects.get(username="nikita")
    user.set_password("River-stone-42")
    user.save()
    ensure_team()
    user.refresh_from_db()
    assert user.check_password("River-stone-42")
    issued_names = {username for username, _role, _url in issue_missing_invites()}
    assert "nikita" not in issued_names
