import json
import re

import pytest
from django.contrib.auth.models import User
from django.test import Client
from django.utils import timezone
from datetime import timedelta

from cabinet.models import AuditJob, Membership, Organization, Snapshot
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


def _run_fixture(client, fixture_id, profile_id):
    client.post("/audits/start/", {"mode": "fixture", "profile_id": profile_id, "fixture_id": fixture_id})
    process_one()
    return AuditJob.objects.latest("created_at")


@pytest.mark.django_db
def test_demo_mode_requires_login_and_blocks_crawl(users, settings):
    settings.SITELOOM_DEMO = True
    client = Client()
    response = client.get("/")
    assert response.status_code == 302
    assert response["Location"].startswith("/login/")
    login_page = client.get("/login/")
    assert login_page.status_code == 200
    body = login_page.content.decode()
    assert "Вход в кабинет" in body
    assert "Создать кабинет" in body
    assert "siteloom-demo" not in body
    login(client, "specialist")
    home = client.get("/")
    assert home.status_code == 200
    assert "Офлайн-демо на фикстурах" in home.content.decode()
    crawl = client.post(
        "/audits/start/",
        {"mode": "crawl", "profile_id": "edu_center", "target_url": "https://example.org/"},
    )
    assert crawl.status_code == 302
    assert not AuditJob.objects.filter(mode="crawl").exists()


@pytest.mark.django_db
def test_registration_creates_isolated_cabinet(settings):
    from django.core.cache import cache

    cache.clear()
    settings.SITELOOM_DEMO = True
    first = Client()
    created = first.post(
        "/register/",
        {
            "username": "friend_one",
            "password": "River-stone-42",
            "password_confirm": "River-stone-42",
        },
    )
    assert created.status_code == 302
    home = first.get("/")
    assert home.status_code == 200
    jobs = list(AuditJob.objects.filter(organization__members__user__username="friend_one"))
    assert {job.fixture_id for job in jobs} == {
        "edu_02_contradicted",
        "shop_01_confirmed",
        "housing_01_confirmed",
    }
    assert all(job.status in {"completed", "completed_with_gaps"} for job in jobs)
    public_id = jobs[0].public_id
    assert first.get(f"/audits/{public_id}/summary/").status_code == 200

    second = Client()
    other = second.post(
        "/register/",
        {
            "username": "friend_two",
            "password": "Maple-window-19",
            "password_confirm": "Maple-window-19",
        },
    )
    assert other.status_code == 302
    assert second.get(f"/audits/{public_id}/summary/").status_code == 404
    assert second.get(f"/api/v1/audits/{public_id}").status_code == 404
    own = AuditJob.objects.filter(organization__members__user__username="friend_two")
    assert own.count() == 3
    assert not own.filter(public_id=public_id).exists()


@pytest.mark.django_db
def test_registration_rejects_weak_password_and_rate_limits(settings):
    from django.core.cache import cache

    cache.clear()
    client = Client()
    weak = client.post(
        "/register/",
        {"username": "weak_user", "password": "12345678", "password_confirm": "12345678"},
    )
    assert weak.status_code == 200
    assert "парол" in weak.content.decode().lower() or "распростран" in weak.content.decode().lower()
    assert not User.objects.filter(username="weak_user").exists()

    settings.REGISTER_IP_LIMIT = 1
    cache.clear()
    limited = Client()
    limited.post(
        "/register/",
        {"username": "ab", "password": "River-stone-42", "password_confirm": "River-stone-42"},
    )
    blocked = limited.post(
        "/register/",
        {
            "username": "late_user",
            "password": "River-stone-42",
            "password_confirm": "River-stone-42",
        },
    )
    assert blocked.status_code == 429
    assert not User.objects.filter(username="late_user").exists()


@pytest.mark.django_db
def test_login_rate_limit(users, settings):
    from django.core.cache import cache

    cache.clear()
    settings.LOGIN_FAILURE_LIMIT = 2
    client = Client()
    for _ in range(2):
        failed = client.post("/login/", {"username": "specialist", "password": "wrong-password"})
        assert failed.status_code == 200
    blocked = client.post("/login/", {"username": "specialist", "password": "wrong-password"})
    assert blocked.status_code == 429
    assert "Слишком много попыток" in blocked.content.decode()


def test_demo_allowed_hosts_are_explicit():
    import os
    import subprocess
    import sys

    env = os.environ.copy()
    env["SITELOOM_DEMO"] = "1"
    env["DJANGO_SETTINGS_MODULE"] = "siteloom.settings"
    env["SITELOOM_INLINE_WORKER"] = "0"
    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            "import django; django.setup(); from django.conf import settings; print(','.join(settings.ALLOWED_HOSTS))",
        ],
        cwd="/workspace",
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    hosts = proc.stdout.strip().split(",")
    assert hosts == [
        "siteloom.apps.grok.bot",
        ".vercel.app",
        "127.0.0.1",
        "localhost",
        "testserver",
    ]
    assert "*" not in hosts


def test_settings_import_on_read_only_app_dir(tmp_path):
    import os
    import shutil
    import subprocess
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    app = tmp_path / "app"
    shutil.copytree(
        root,
        app,
        ignore=shutil.ignore_patterns(".git", ".venv", "var", "__pycache__", ".pytest_cache"),
    )
    for path in [app, *app.rglob("*")]:
        path.chmod(path.stat().st_mode & ~0o222)
    env = os.environ.copy()
    env["DJANGO_SETTINGS_MODULE"] = "siteloom.settings"
    env["SITELOOM_DEMO"] = "1"
    env["PYTHONPATH"] = str(app)
    env.pop("DATABASE_URL", None)
    try:
        proc = subprocess.run(
            [
                sys.executable,
                "-c",
                "import django; django.setup(); from django.conf import settings; print(settings.DATA_DIR)",
            ],
            cwd=app,
            env=env,
            capture_output=True,
            text=True,
        )
    finally:
        for path in [app, *app.rglob("*")]:
            path.chmod(path.stat().st_mode | 0o200)
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.strip() == "/tmp/siteloom"


def test_demo_accepts_provider_host_and_rejects_unknown(settings):
    settings.ALLOWED_HOSTS = [
        "siteloom.apps.grok.bot",
        ".vercel.app",
        "127.0.0.1",
        "localhost",
        "testserver",
    ]
    client = Client()
    accepted = client.get("/", HTTP_HOST="siteloom-demo.vercel.app")
    assert accepted.status_code == 302
    assert accepted["Location"].startswith("/login/")
    rejected = client.get("/", HTTP_HOST="evil.example")
    assert rejected.status_code == 400


@pytest.mark.django_db
def test_csp_has_no_unsafe_inline(users):
    client = Client()
    login(client, "specialist")
    response = client.get("/")
    csp = response["Content-Security-Policy"]
    assert "unsafe-inline" not in csp
    assert "script-src 'self'" in csp
    assert "default-src 'self'" in csp


@pytest.mark.django_db
def test_ui_api_exports_share_denominators(users):
    client = Client()
    login(client, "specialist")
    job = _run_fixture(client, "edu_02_contradicted", "edu_center")
    summary = client.get(f"/audits/{job.public_id}/summary/").content.decode()
    api = client.get(f"/api/v1/audits/{job.public_id}").json()
    html_resp = client.get(f"/audits/{job.public_id}/export/?format=html")
    html = html_resp.content.decode()
    assert "unsafe-inline" not in html_resp["Content-Security-Policy"]
    assert "sha256-" in html_resp["Content-Security-Policy"]
    payload = json.loads(client.get(f"/audits/{job.public_id}/export/?format=json").content.decode())
    denom = payload["denominators"]
    assert api["report"]["denominators"] == denom
    needle = f"Подтверждено: {denom['confirmed']} / {denom['applicable']}"
    assert needle in summary
    assert needle in html
    price_ui = client.get(f"/audits/{job.public_id}/criteria/EDU_PRICE/").content.decode()
    assert "Противоречие" in price_ui
    api_price = next(x for x in client.get(f"/api/v1/audits/{job.public_id}/criteria").json() if x["criterion_id"] == "EDU_PRICE")
    json_price = next(x for x in payload["criteria_results"] if x["criterion_id"] == "EDU_PRICE")
    assert api_price["auto_assessment"]["status"] == json_price["auto_assessment"]["status"] == "contradicted"


@pytest.mark.django_db
def test_manager_can_view_but_cannot_decide(users):
    specialist = Client()
    login(specialist, "specialist")
    job = _run_fixture(specialist, "edu_01_confirmed", "edu_center")
    manager = Client()
    login(manager, "manager")
    assert manager.get(f"/audits/{job.public_id}/summary/").status_code == 200
    denied = manager.post(
        f"/audits/{job.public_id}/criteria/EDU_PRICE/decision/",
        {"status": "confirmed", "rationale": "Руководитель не должен писать решение.", "revision": "0"},
    )
    assert denied.status_code == 403


@pytest.mark.django_db
def test_snapshot_requires_auth_and_org(users):
    client = Client()
    login(client, "specialist")
    job = _run_fixture(client, "edu_01_confirmed", "edu_center")
    anon = Client()
    redirect = anon.get(f"/audits/{job.public_id}/snapshots/snap_01/")
    assert redirect.status_code in {302, 404}
    snap = client.get(f"/audits/{job.public_id}/snapshots/snap_01/")
    assert snap.status_code == 200
    assert snap["Content-Disposition"].startswith("attachment")
    assert snap["X-Content-Type-Options"] == "nosniff"
    assert snap["X-Snapshot-SHA256"]
    other = Client()
    login(other, "stranger")
    assert other.get(f"/api/v1/audits/{job.public_id}").status_code == 404
    assert other.get(f"/api/v1/audits/{job.public_id}/snapshots/snap_01/download").status_code == 404


@pytest.mark.django_db
def test_expired_snapshot_is_hidden(users):
    client = Client()
    login(client, "specialist")
    job = _run_fixture(client, "edu_01_confirmed", "edu_center")
    snap = Snapshot.objects.get(job=job, snapshot_id="snap_01")
    snap.expires_at = timezone.now() - timedelta(days=1)
    snap.save(update_fields=["expires_at"])
    assert client.get(f"/audits/{job.public_id}/snapshots/snap_01/").status_code == 404


@pytest.mark.django_db
def test_cancel_queued_job(users):
    client = Client()
    login(client, "specialist")
    client.post("/audits/start/", {"mode": "fixture", "profile_id": "edu_center", "fixture_id": "edu_01_confirmed"})
    job = AuditJob.objects.get()
    assert job.status == "queued"
    resp = client.post(f"/audits/{job.public_id}/cancel/")
    assert resp.status_code == 302
    job.refresh_from_db()
    assert job.status == "canceled"
    process_one()
    job.refresh_from_db()
    assert job.status == "canceled"


@pytest.mark.django_db
def test_xss_quote_is_escaped_in_ui(users):
    client = Client()
    login(client, "specialist")
    job = _run_fixture(client, "edu_01_confirmed", "edu_center")
    row = job.criteria.get(criterion_id="EDU_PRICE")
    payload = dict(row.payload)
    observations = list(payload["auto_assessment"]["supporting_observations"])
    observations[0] = dict(observations[0], quote='<script>alert(1)</script>')
    payload["auto_assessment"]["supporting_observations"] = observations
    row.payload = payload
    row.save(update_fields=["payload"])
    page = client.get(f"/audits/{job.public_id}/criteria/EDU_PRICE/").content.decode()
    assert "<script>alert(1)</script>" not in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page
