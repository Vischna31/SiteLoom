"""Регистрация посетителя: свой пользователь, своя организация, демо-отчёты."""

from __future__ import annotations

import re
import uuid

from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction

from cabinet.models import AuditJob, Membership, Organization
from cabinet.services import new_public_id, run_job

USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{3,32}$")

DEMO_CASES = [
    ("edu_center", "edu_02_contradicted"),
    ("ecommerce", "shop_01_confirmed"),
    ("housing_demo", "housing_01_confirmed"),
]


def seed_demo_reports(user: User) -> list[AuditJob]:
    membership = Membership.objects.get(user=user)
    created = []
    for profile_id, fixture_id in DEMO_CASES:
        existing = AuditJob.objects.filter(
            organization=membership.organization,
            fixture_id=fixture_id,
            status__in=["completed", "completed_with_gaps"],
        ).first()
        if existing:
            created.append(existing)
            continue
        job = AuditJob.objects.create(
            public_id=new_public_id(),
            organization=membership.organization,
            created_by=user,
            profile_id=profile_id,
            profile_version="1.0.0",
            target_url=f"fixture://{fixture_id}",
            mode="fixture",
            fixture_id=fixture_id,
            note="Демо на вымышленных материалах",
        )
        run_job(job.id)
        job.refresh_from_db()
        created.append(job)
    return created


def register_visitor(username: str, password: str, password_confirm: str) -> User:
    username = (username or "").strip()
    if not USERNAME_RE.fullmatch(username):
        raise ValidationError("Имя: 3–32 символа, латиница, цифры и подчёркивание.")
    if password != password_confirm:
        raise ValidationError("Пароли не совпадают.")
    if User.objects.filter(username__iexact=username).exists():
        raise ValidationError("Это имя уже занято.")
    candidate = User(username=username)
    validate_password(password, user=candidate)
    with transaction.atomic():
        user = User.objects.create_user(username=username, password=password)
        user.is_staff = False
        user.is_superuser = False
        user.save(update_fields=["is_staff", "is_superuser"])
        org = Organization.objects.create(
            name=f"Кабинет {username}",
            slug="u-" + uuid.uuid4().hex[:12],
        )
        Membership.objects.create(user=user, organization=org, role="specialist")
    seed_demo_reports(user)
    return user
