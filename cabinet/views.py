from pathlib import Path

from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.http import Http404, HttpResponse, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods

from audit_core.profile_loader import discover_profiles
from audit_core.statuses import STATUS_LABELS, STATUSES
from cabinet.models import AuditJob, CriterionResult, ManualDecision, DecisionRevision, Membership, Snapshot
from cabinet.roles import TEAM_ROLE_CHOICES, can_approve, can_decide, can_manage_team, can_run, role_label
from cabinet.services import new_public_id, refresh_report
from crawler.url_policy import UrlPolicyError, normalize_public_url
from reports.export import export_html, export_json


def _membership(request):
    membership = getattr(request.user, "membership", None)
    if membership is None:
        raise Http404()
    return membership


def _job(request, public_id: str) -> AuditJob:
    membership = _membership(request)
    try:
        return AuditJob.objects.get(organization=membership.organization, public_id=public_id)
    except AuditJob.DoesNotExist as exc:
        raise Http404() from exc


def login_view(request):
    if request.user.is_authenticated:
        return redirect("home")
    error = ""
    status = 200
    if request.method == "POST":
        from cabinet.auth_limits import clear_login_failures, login_limited, note_login_failure

        username = request.POST.get("username") or ""
        if login_limited(request, username):
            error = "Слишком много попыток входа. Подождите и попробуйте снова."
            status = 429
        else:
            user = authenticate(request, username=username, password=request.POST.get("password"))
            if user:
                clear_login_failures(request, username)
                login(request, user)
                return redirect("home")
            note_login_failure(request, username)
            error = "Неверное имя или пароль."
    from cabinet.team import lead_unclaimed

    return render(
        request,
        "cabinet/login.html",
        {"error": error, "setup_open": lead_unclaimed()},
        status=status,
    )


def setup_view(request):
    from cabinet.auth_limits import note_registration, register_limited
    from cabinet.team import claim_lead, lead_unclaimed

    if not lead_unclaimed():
        raise Http404()
    error = ""
    status = 200
    if request.method == "POST":
        if register_limited(request):
            error = "Слишком много попыток. Подождите и попробуйте снова."
            status = 429
        else:
            note_registration(request)
            try:
                user = claim_lead(
                    request.POST.get("password") or "",
                    request.POST.get("password_confirm") or "",
                )
            except ValidationError as exc:
                error = " ".join(exc.messages)
            else:
                if user is None:
                    raise Http404()
                login(request, user)
                return redirect("home")
            if not lead_unclaimed():
                raise Http404()
    return render(request, "cabinet/setup.html", {"error": error}, status=status)


def invite_view(request, token):
    from cabinet.auth_limits import note_registration, register_limited
    from cabinet.invites import accept_invite, invite_for_token

    invite = invite_for_token(token)
    error = ""
    status = 200
    if invite is None:
        return render(
            request,
            "cabinet/invite.html",
            {"error": "Ссылка недействительна или уже использована.", "invalid": True},
            status=400,
        )
    if request.method == "POST":
        if register_limited(request):
            error = "Слишком много попыток. Подождите и попробуйте снова."
            status = 429
        else:
            note_registration(request)
            try:
                user = accept_invite(
                    token,
                    request.POST.get("password") or "",
                    request.POST.get("password_confirm") or "",
                )
            except ValidationError as exc:
                error = " ".join(exc.messages)
            else:
                login(request, user)
                return redirect("home")
    return render(
        request,
        "cabinet/invite.html",
        {"error": error, "username": invite.user.username, "invalid": False},
        status=status,
    )


def register_view(request):
    if request.user.is_authenticated:
        return redirect("home")
    error = ""
    status = 200
    if request.method == "POST":
        from cabinet.accounts import register_visitor
        from cabinet.auth_limits import note_registration, register_limited

        if register_limited(request):
            error = "Слишком много регистраций. Подождите и попробуйте снова."
            status = 429
        else:
            note_registration(request)
            try:
                user = register_visitor(
                    request.POST.get("username") or "",
                    request.POST.get("password") or "",
                    request.POST.get("password_confirm") or "",
                )
            except ValidationError as exc:
                error = " ".join(exc.messages)
            else:
                login(request, user)
                return redirect("home")
    return render(request, "cabinet/register.html", {"error": error}, status=status)


@require_http_methods(["POST"])
def logout_view(request):
    logout(request)
    return redirect("login")


@login_required
def home(request):
    membership = _membership(request)
    jobs = AuditJob.objects.filter(organization=membership.organization)[:30]
    profiles = discover_profiles(settings.PROFILES_DIR)
    fixtures = sorted(p.name for p in Path(settings.FIXTURES_DIR).iterdir() if (p / "case.yaml").exists())
    return render(
        request,
        "cabinet/home.html",
        {
            "jobs": jobs,
            "profiles": profiles,
            "fixtures": fixtures,
            "role": membership.role,
            "role_label": role_label(membership.role),
            "can_run": can_run(membership.role),
            "can_manage_team": can_manage_team(membership.role),
            "demo_mode": settings.SITELOOM_DEMO,
        },
    )


@login_required
@require_http_methods(["POST"])
def start_audit(request):
    membership = _membership(request)
    if not can_run(membership.role):
        return HttpResponseForbidden("Эта роль не запускает проверки.")
    mode = request.POST.get("mode") or "crawl"
    if settings.SITELOOM_DEMO and mode != "fixture":
        return redirect("home")
    profile_id = request.POST.get("profile_id")
    profiles = {p.profile_id: p for p in discover_profiles(settings.PROFILES_DIR)}
    profile = profiles.get(profile_id)
    if not profile:
        return redirect("home")
    job = AuditJob(
        public_id=new_public_id(),
        organization=membership.organization,
        created_by=request.user,
        profile_id=profile.profile_id,
        profile_version=profile.profile_version,
        note=request.POST.get("note") or "",
        max_pages=max(1, min(int(request.POST.get("max_pages") or 30), 100)),
        max_depth=max(0, min(int(request.POST.get("max_depth") or 3), 6)),
        timeout_sec=max(30, min(int(request.POST.get("timeout_sec") or 180), 600)),
        respect_robots=request.POST.get("respect_robots") != "0",
        mode=mode,
    )
    if mode == "fixture":
        fixture_id = request.POST.get("fixture_id") or ""
        from cabinet.services import active_job_count, resolve_fixture_dir

        if active_job_count(membership.organization) >= 5:
            return redirect("home")
        try:
            case_dir = resolve_fixture_dir(fixture_id)
        except ValueError:
            return redirect("home")
        job.fixture_id = fixture_id
        job.target_url = f"fixture://{fixture_id}"
        from cabinet.pipeline import load_fixture_case

        case = load_fixture_case(case_dir)
        job.profile_id = case["profile_id"]
        job.profile_version = case.get("profile_version") or profile.profile_version
    else:
        from cabinet.services import active_job_count

        if active_job_count(membership.organization) >= 5:
            return redirect("home")
        try:
            url, _ = normalize_public_url(request.POST.get("target_url") or "")
        except UrlPolicyError:
            return render(
                request,
                "cabinet/home.html",
                {
                    "jobs": AuditJob.objects.filter(organization=membership.organization)[:30],
                    "profiles": discover_profiles(settings.PROFILES_DIR),
                    "fixtures": sorted(p.name for p in Path(settings.FIXTURES_DIR).iterdir() if (p / "case.yaml").exists()),
                    "role": membership.role,
                    "role_label": role_label(membership.role),
                    "can_run": can_run(membership.role),
                    "can_manage_team": can_manage_team(membership.role),
                    "demo_mode": settings.SITELOOM_DEMO,
                    "error": "Укажите публичный HTTP(S) адрес без локальных и служебных имён.",
                },
            )
        job.target_url = url
    job.save()
    return redirect("job_progress", public_id=job.public_id)


@login_required
def job_progress(request, public_id):
    job = _job(request, public_id)
    if job.status in {"completed", "completed_with_gaps"}:
        return redirect("job_summary", public_id=job.public_id)
    return render(request, "cabinet/progress.html", {"job": job})


@login_required
def job_progress_fragment(request, public_id):
    job = _job(request, public_id)
    return render(request, "cabinet/progress_fragment.html", {"job": job})


@login_required
@require_http_methods(["POST"])
def cancel_job(request, public_id):
    job = _job(request, public_id)
    membership = _membership(request)
    if not can_run(membership.role):
        return HttpResponseForbidden("Недостаточно прав.")
    if job.status in {"queued", "running"}:
        job.cancel_requested = True
        job.status = "canceling" if job.status == "running" else "canceled"
        job.save(update_fields=["cancel_requested", "status"])
    return redirect("job_progress", public_id=job.public_id)


@login_required
def job_summary(request, public_id):
    job = _job(request, public_id)
    report = job.report or refresh_report(job)
    membership = _membership(request)
    return render(
        request,
        "cabinet/summary.html",
        {
            "job": job,
            "report": report,
            "labels": STATUS_LABELS,
            "can_approve": can_approve(membership.role),
        },
    )


@login_required
def criterion_detail(request, public_id, criterion_id):
    job = _job(request, public_id)
    row = get_object_or_404(CriterionResult, job=job, criterion_id=criterion_id)
    decision = ManualDecision.objects.filter(job=job, criterion_id=criterion_id).first()
    history = decision.history.all() if decision else []
    membership = _membership(request)
    return render(
        request,
        "cabinet/criterion.html",
        {
            "job": job,
            "row": row.payload,
            "decision": decision,
            "history": history,
            "labels": STATUS_LABELS,
            "statuses": STATUSES,
            "can_decide": can_decide(membership.role),
        },
    )


@login_required
@require_http_methods(["POST"])
def save_decision(request, public_id, criterion_id):
    membership = _membership(request)
    if not can_decide(membership.role):
        return HttpResponseForbidden("Решение может записать только эксперт.")
    job = _job(request, public_id)
    get_object_or_404(CriterionResult, job=job, criterion_id=criterion_id)
    status = request.POST.get("status")
    rationale = (request.POST.get("rationale") or "").strip()
    if status not in STATUSES or len(rationale) < 8:
        return redirect("criterion_detail", public_id=public_id, criterion_id=criterion_id)
    current = ManualDecision.objects.filter(job=job, criterion_id=criterion_id).first()
    if_match = request.POST.get("revision")
    if current and if_match and str(current.revision) != str(if_match):
        return HttpResponse("Ревизия устарела", status=412)
    if current:
        current.status = status
        current.rationale = rationale
        current.author = request.user
        current.revision += 1
        current.save()
        DecisionRevision.objects.create(
            decision=current, status=status, rationale=rationale, author=request.user, revision=current.revision
        )
    else:
        current = ManualDecision.objects.create(
            job=job,
            criterion_id=criterion_id,
            status=status,
            rationale=rationale,
            author=request.user,
            revision=1,
        )
        DecisionRevision.objects.create(
            decision=current, status=status, rationale=rationale, author=request.user, revision=1
        )
    refresh_report(job)
    return redirect("criterion_detail", public_id=public_id, criterion_id=criterion_id)


@login_required
def export_report(request, public_id):
    job = _job(request, public_id)
    report = job.report or refresh_report(job)
    fmt = request.GET.get("format") or "html"
    if fmt == "json":
        response = HttpResponse(export_json(report), content_type="application/json; charset=utf-8")
        response["Content-Disposition"] = f'inline; filename="{job.public_id}.json"'
        return response
    response = HttpResponse(export_html(report), content_type="text/html; charset=utf-8")
    response["Content-Disposition"] = f'inline; filename="{job.public_id}.html"'
    from reports.export import export_style_csp

    response["Content-Security-Policy"] = export_style_csp()
    return response


@login_required
def download_snapshot(request, public_id, snapshot_id):
    job = _job(request, public_id)
    snap = get_object_or_404(Snapshot, job=job, snapshot_id=snapshot_id)
    from cabinet.storage import read_snapshot_bytes, snapshot_is_expired

    if snapshot_is_expired(snap):
        raise Http404()
    try:
        data = read_snapshot_bytes(snap)
    except (OSError, ValueError) as exc:
        raise Http404() from exc
    response = HttpResponse(data, content_type="application/octet-stream")
    response["Content-Disposition"] = f'attachment; filename="{snap.snapshot_id}"'
    response["X-Content-Type-Options"] = "nosniff"
    response["Content-Security-Policy"] = "sandbox"
    response["X-Snapshot-SHA256"] = snap.sha256
    return response


@login_required
@require_http_methods(["POST"])
def approve_etalon(request, public_id):
    membership = _membership(request)
    if not can_approve(membership.role):
        return HttpResponseForbidden("Эталон утверждает только ведущий эксперт.")
    job = _job(request, public_id)
    if job.status not in {"completed", "completed_with_gaps"}:
        return redirect("job_summary", public_id=job.public_id)
    from django.utils import timezone

    job.etalon_approved_at = timezone.now()
    job.etalon_approved_by = request.user
    job.save(update_fields=["etalon_approved_at", "etalon_approved_by"])
    return redirect("job_summary", public_id=job.public_id)


def _team_context(request, invite_link="", error=""):
    membership = _membership(request)
    members = (
        Membership.objects.filter(organization=membership.organization)
        .select_related("user")
        .order_by("user__username")
    )
    rows = []
    for item in members:
        rows.append(
            {
                "username": item.user.username,
                "role_label": role_label(item.role),
                "has_password": item.user.has_usable_password(),
            }
        )
    from cabinet.team import pending_invite_links

    pending = pending_invite_links(membership.organization) if membership.role == "lead_expert" else []
    return {
        "members": rows,
        "roles": TEAM_ROLE_CHOICES,
        "invite_link": invite_link,
        "pending_links": pending,
        "error": error,
    }


@login_required
def team_view(request):
    membership = _membership(request)
    if not can_manage_team(membership.role):
        return HttpResponseForbidden("Командой управляет только ведущий эксперт.")
    return render(request, "cabinet/team.html", _team_context(request))


@login_required
@require_http_methods(["POST"])
def team_create(request):
    membership = _membership(request)
    if not can_manage_team(membership.role):
        return HttpResponseForbidden("Командой управляет только ведущий эксперт.")
    from cabinet.team import create_team_member

    try:
        _user, link = create_team_member(
            request.user,
            request.POST.get("username") or "",
            request.POST.get("role") or "",
        )
    except ValueError as exc:
        return render(request, "cabinet/team.html", _team_context(request, error=str(exc)))
    return render(request, "cabinet/team.html", _team_context(request, invite_link=link))


@login_required
@require_http_methods(["POST"])
def team_reissue(request, username):
    membership = _membership(request)
    if not can_manage_team(membership.role):
        return HttpResponseForbidden("Командой управляет только ведущий эксперт.")
    from cabinet.team import reissue_team_invite

    try:
        link = reissue_team_invite(request.user, username)
    except Membership.DoesNotExist:
        return HttpResponseForbidden("Участник не найден.")
    return render(request, "cabinet/team.html", _team_context(request, invite_link=link))
