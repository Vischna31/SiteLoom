"""Одноразовые ссылки для установки пароля. В базе хранится только хеш."""

from __future__ import annotations

import hashlib
import secrets
from datetime import timedelta

from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from cabinet.models import Invite

INVITE_TTL = timedelta(days=7)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def issue_invite(user: User, created_by: User | None = None) -> str:
    token = secrets.token_urlsafe(32)
    now = timezone.now()
    Invite.objects.filter(user=user, used_at__isnull=True).update(used_at=now, delivery_token="")
    Invite.objects.create(
        user=user,
        token_hash=hash_token(token),
        delivery_token=token,
        created_by=created_by,
        expires_at=now + INVITE_TTL,
    )
    return token


def invite_for_token(token: str) -> Invite | None:
    if not token or len(token) > 128:
        return None
    invite = Invite.objects.select_related("user").filter(token_hash=hash_token(token)).first()
    if invite is None or invite.used_at is not None or invite.expires_at <= timezone.now():
        return None
    if not invite.user.is_active:
        return None
    return invite


def accept_invite(token: str, password: str, password_confirm: str) -> User:
    if password != password_confirm:
        raise ValidationError("Пароли не совпадают.")
    with transaction.atomic():
        invite = (
            Invite.objects.select_for_update()
            .select_related("user")
            .filter(token_hash=hash_token(token or ""))
            .first()
        )
        if invite is None or invite.used_at is not None or invite.expires_at <= timezone.now():
            raise ValidationError("Ссылка недействительна или уже использована.")
        user = invite.user
        validate_password(password, user=user)
        user.set_password(password)
        user.save(update_fields=["password"])
        invite.used_at = timezone.now()
        invite.delivery_token = ""
        invite.save(update_fields=["used_at", "delivery_token"])
        return user


def active_invite(user: User) -> Invite | None:
    return (
        Invite.objects.filter(user=user, used_at__isnull=True, expires_at__gt=timezone.now())
        .order_by("-created_at")
        .first()
    )
