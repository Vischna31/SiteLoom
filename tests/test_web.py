import json

import pytest
from django.contrib.auth.models import User
from django.test import Client

from cabinet.models import AuditJob, Membership, Organization
from cabinet.worker import process_one


@pytest.fixture
def users(db):
    org = Organization.objects.create(name="Демо", slug="demo")
    other = Organization.objects.create(name="Другая", slug="other")
    specialist = User.objects.create_user("specialist")
    manager = User.objects.create_user("manager")
    stranger = User.objects.create_user("stranger")
    specialist.set_unusable_password()
    manager.set_unusable_password()
    stranger.set_unusable_password()
    specialist.save()
    manager.save()
    stranger.save()
    Membership.objects.create(user=specialist, organization=org, role="specialist")
    Membership.objects.create(user=manager, organization=org, role="manager")
    Membership.objects.create(user=stranger, organization=other, role="specialist")
    return specialist, manager, stranger


def login(client, username):
    from django.contrib.auth.models import User

    client.force_login(User.objects.get(username=username))


@pytest.mark.django_db
def test_fixture_audit_ui_and_decision(users):
    client = Client()
    login(client, "specialist")
    home = client.get("/")
    assert home.status_code == 200
    assert "Новый аудит сайта" in home.content.decode()
    resp = client.post(
        "/audits/start/",
        {"mode": "fixture", "profile_id": "edu_center", "fixture_id": "edu_01_confirmed"},
    )
    assert resp.status_code == 302
    job = AuditJob.objects.get()
    process_one()
    job.refresh_from_db()
    assert job.status in {"completed", "completed_with_gaps"}
    summary = client.get(f"/audits/{job.public_id}/summary/")
    assert summary.status_code == 200
    body = summary.content.decode()
    assert "Подтверждено:" in body
    detail = client.get(f"/audits/{job.public_id}/criteria/EDU_PRICE/")
    assert detail.status_code == 200
    assert "45 000" in detail.content.decode() or "Python-аналитик" in detail.content.decode()
    saved = client.post(
        f"/audits/{job.public_id}/criteria/EDU_PRICE/decision/",
        {"status": "confirmed", "rationale": "Цены на странице и в прайсе совпадают.", "revision": "0"},
    )
    assert saved.status_code == 302
    html = client.get(f"/audits/{job.public_id}/export/?format=html")
    js = client.get(f"/audits/{job.public_id}/export/?format=json")
    assert html.status_code == 200
    payload = json.loads(js.content.decode())
    price = next(x for x in payload["criteria_results"] if x["criterion_id"] == "EDU_PRICE")
    assert price["auto_assessment"]["status"] == "confirmed"
    assert price["human_decision"]["status"] == "confirmed"
    snap = client.get(f"/audits/{job.public_id}/snapshots/snap_01/")
    assert snap.status_code == 200
    assert snap["Content-Disposition"].startswith("attachment")


@pytest.mark.django_db
def test_foreign_job_is_404(users):
    client = Client()
    login(client, "specialist")
    client.post("/audits/start/", {"mode": "fixture", "profile_id": "edu_center", "fixture_id": "edu_01_confirmed"})
    process_one()
    job = AuditJob.objects.get()
    other = Client()
    login(other, "stranger")
    assert other.get(f"/audits/{job.public_id}/summary/").status_code == 404
    assert other.get(f"/audits/{job.public_id}/snapshots/snap_01/").status_code == 404


@pytest.mark.django_db
def test_api_idempotency_and_if_match(users):
    client = Client()
    login(client, "specialist")
    headers = {"HTTP_IDEMPOTENCY_KEY": "key-1"}
    body = {
        "profile_id": "edu_center",
        "profile_version": "1.0.0",
        "target_url": "fixture://edu_02_contradicted",
        "mode": "fixture",
        "fixture_id": "edu_02_contradicted",
    }
    first = client.post("/api/v1/audits", data=json.dumps(body), content_type="application/json", **headers)
    second = client.post("/api/v1/audits", data=json.dumps(body), content_type="application/json", **headers)
    assert first.status_code == 201
    assert second.status_code == 200
    assert first.json()["audit_id"] == second.json()["audit_id"]
    process_one()
    audit_id = first.json()["audit_id"]
    bad = dict(body, fixture_id="edu_01_confirmed")
    conflict = client.post("/api/v1/audits", data=json.dumps(bad), content_type="application/json", **headers)
    assert conflict.status_code == 409
    put = client.put(
        f"/api/v1/audits/{audit_id}/criteria/EDU_PRICE/decision",
        data=json.dumps({"status": "contradicted", "rationale": "В PDF другая цена за тот же курс."}),
        content_type="application/json",
        HTTP_IF_MATCH='"rev-0"',
    )
    # first decision has no If-Match requirement when revision is absent; create then stale
    assert put.status_code in {200, 412}
    stale = client.put(
        f"/api/v1/audits/{audit_id}/criteria/EDU_PRICE/decision",
        data=json.dumps({"status": "confirmed", "rationale": "Повтор без актуальной ревизии."}),
        content_type="application/json",
        HTTP_IF_MATCH='"rev-0"',
    )
    assert stale.status_code == 412


@pytest.mark.django_db
def test_manager_cannot_start(users):
    client = Client()
    login(client, "manager")
    resp = client.post("/audits/start/", {"mode": "fixture", "profile_id": "edu_center", "fixture_id": "edu_01_confirmed"})
    assert resp.status_code == 403
