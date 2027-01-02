"""Проверки ролей кабинета. Старые роли остаются рабочими."""

RUN_ROLES = {"specialist", "admin", "expert", "lead_expert"}
DECIDE_ROLES = {"specialist", "admin", "expert", "lead_expert"}
APPROVE_ROLES = {"admin", "lead_expert"}
TEAM_ROLES = {"admin", "lead_expert"}
READ_ONLY_ROLES = {"manager", "customer"}

ROLE_LABELS = {
    "specialist": "Специалист",
    "manager": "Руководитель",
    "admin": "Администратор",
    "lead_expert": "Ведущий эксперт",
    "expert": "Эксперт",
    "customer": "Заказчик",
}

TEAM_ROLE_CHOICES = [
    ("lead_expert", "Ведущий эксперт"),
    ("expert", "Эксперт"),
    ("customer", "Заказчик"),
]


def can_run(role: str) -> bool:
    return role in RUN_ROLES


def can_decide(role: str) -> bool:
    return role in DECIDE_ROLES


def can_approve(role: str) -> bool:
    return role in APPROVE_ROLES


def can_manage_team(role: str) -> bool:
    return role in TEAM_ROLES


def role_label(role: str) -> str:
    return ROLE_LABELS.get(role, role)
