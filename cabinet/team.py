"""Общая команда SiteLoom и выпуск ссылок-приглашений."""

from __future__ import annotations

import os

from django.contrib.auth.models import User
from django.db import transaction

from cabinet.accounts import USERNAME_RE, seed_demo_reports
from cabinet.invites import active_invite, issue_invite
from cabinet.models import Membership, Organization
from cabinet.roles import TEAM_ROLE_CHOICES

TEAM_SLUG = "team"
TEAM_NAME = "Команда SiteLoom"
TEAM_ACCOUNTS = [
    ("nikita", "lead_expert"),
    ("expert1", "expert"),
    ("expert2", "expert"),
    ("customer", "customer"),
]
TEAM_ROLES = {role for role, _label in TEAM_ROLE_CHOICES}


def public_base_url() -> str:
    configured = os.environ.get("SITELOOM_PUBLIC_URL", "").strip().rstrip("/")
    if configured:
        return configured
    return "https://siteloom.apps.grok.bot"


def invite_url(token: str) -> str:
    return f"{public_base_url()}/invite/{token}/"


def ensure_team() -> Organization:
    org, _ = Organization.objects.get_or_create(slug=TEAM_SLUG, defaults={"name": TEAM_NAME})
    if org.name != TEAM_NAME:
        org.name = TEAM_NAME
        org.save(update_fields=["name"])
    lead = None
    for username, role in TEAM_ACCOUNTS:
        user, created = User.objects.get_or_create(
            username=username,
            defaults={"is_staff": False, "is_superuser": False},
        )
        user.is_staff = False
        user.is_superuser = False
        if created:
            user.set_unusable_password()
        user.save()
        Membership.objects.update_or_create(user=user, defaults={"organization": org, "role": role})
        if username == "nikita":
            lead = user
    if lead is not None:
        seed_demo_reports(lead)
    return org


def lead_unclaimed() -> bool:
    user = User.objects.filter(username="nikita", is_active=True).first()
    return user is not None and not user.has_usable_password()


def claim_lead(password: str, password_confirm: str) -> User | None:
    from django.contrib.auth.password_validation import validate_password
    from django.core.exceptions import ValidationError
    from django.utils import timezone

    from cabinet.models import Invite

    if password != password_confirm:
        raise ValidationError("Пароли не совпадают.")
    with transaction.atomic():
        user = User.objects.select_for_update().filter(username="nikita", is_active=True).first()
        if user is None or user.has_usable_password():
            return None
        validate_password(password, user=user)
        user.set_password(password)
        user.save(update_fields=["password"])
        Invite.objects.filter(user=user, used_at__isnull=True).update(
            used_at=timezone.now(),
            delivery_token="",
        )
        return user


def pending_invite_links(organization) -> list[dict]:
    rows = []
    members = Membership.objects.filter(organization=organization).select_related("user").order_by("user__username")
    for item in members:
        if item.user.username == "nikita" or item.user.has_usable_password():
            continue
        invite = active_invite(item.user)
        if invite is None or not invite.delivery_token:
            token = issue_invite(item.user)
        else:
            token = invite.delivery_token
        rows.append({"username": item.user.username, "url": invite_url(token)})
    return rows


def issue_missing_invites() -> list[tuple[str, str, str]]:
    issued = []
    for username, role in TEAM_ACCOUNTS:
        user = User.objects.get(username=username)
        if user.has_usable_password() or active_invite(user) is not None:
            continue
        token = issue_invite(user)
        issued.append((username, role, invite_url(token)))
    return issued


def create_team_member(actor: User, username: str, role: str) -> tuple[User, str]:
    username = (username or "").strip()
    if not USERNAME_RE.fullmatch(username):
        raise ValueError("Имя: 3–32 символа, латиница, цифры и подчёркивание.")
    if role not in TEAM_ROLES:
        raise ValueError("Неизвестная роль.")
    if User.objects.filter(username__iexact=username).exists():
        raise ValueError("Это имя уже занято.")
    membership = actor.membership
    with transaction.atomic():
        user = User.objects.create_user(username=username)
        user.set_unusable_password()
        user.is_staff = False
        user.is_superuser = False
        user.save()
        Membership.objects.create(user=user, organization=membership.organization, role=role)
        token = issue_invite(user, created_by=actor)
    return user, invite_url(token)


def reissue_team_invite(actor: User, username: str) -> str:
    membership = Membership.objects.select_related("user").get(
        user__username=username,
        organization=actor.membership.organization,
    )
    token = issue_invite(membership.user, created_by=actor)
    return invite_url(token)
