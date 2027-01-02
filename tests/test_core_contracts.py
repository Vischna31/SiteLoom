from pathlib import Path

from audit_core.evidence import assess
from audit_core.inventory import evaluate as inventory_evaluate
from audit_core.profile_loader import discover_profiles, validate_profile_file
from audit_core.sufficiency import measure


def test_profiles_validate():
    edu = validate_profile_file("profiles/edu_center/v1.0.0.yaml")
    shop = validate_profile_file("profiles/ecommerce/v1.0.0.yaml")
    assert {c.criterion_id for c in edu.criteria} >= {"EDU_PROGRAM", "EDU_DURATION", "EDU_PRICE", "COMMON_ORG_CONTACTS"}
    assert {c.criterion_id for c in shop.criteria} >= {"SHOP_DELIVERY_TERMS", "SHOP_DELIVERY_COST", "SHOP_RETURN_POLICY"}
    third = validate_profile_file("profiles/housing_demo/v1.0.0.yaml")
    assert third.profile_id == "housing_demo"
    ids = {p.profile_id for p in discover_profiles()}
    assert {"edu_center", "ecommerce", "housing_demo"} <= ids


def test_measure_without_45_catalog():
    result = measure(["service", "price_value"], "all", {"doc1": {"service", "price_value"}}, set(), True)
    assert result["state"] == "coherent"
    partial = measure(["a", "b", "c"], "all", {"d1": {"a"}, "d2": {"b"}}, set(), True)
    assert partial["state"] == "partial"


def test_evidence_assess_present_and_conflict():
    present = assess(
        dict(
            key="price",
            scope="yes",
            basis="тест",
            plan_closed=True,
            sources=[
                dict(
                    id="s1",
                    state="read",
                    reason="",
                    facts=[dict(value="45000", link="match", locator="p1", verified=True)],
                )
            ],
        )
    )
    assert present["code"] == "present"
    conflict = assess(
        dict(
            key="price",
            scope="yes",
            basis="тест",
            plan_closed=True,
            sources=[
                dict(
                    id="s1",
                    state="read",
                    reason="",
                    facts=[dict(value="45000", link="match", locator="p1", verified=True)],
                ),
                dict(
                    id="s2",
                    state="read",
                    reason="",
                    facts=[dict(value="52000", link="match", locator="p2", verified=True)],
                ),
            ],
        )
    )
    assert conflict["code"] == "conflict"


def test_inventory_bounds():
    result = inventory_evaluate(
        ["a", "b"],
        [dict(target="a", scope="site", verified=True, outcome="pass")],
        scope="site",
        complete=False,
    )
    assert result["passed"] == 1
    assert result["missing"] == 1


def test_audit_core_has_no_medical_or_network_imports():
    root = Path("audit_core")
    banned_imports = ("django", "httpx", "socket", "urllib.request", "requests")
    banned_text = ("медсайт", "medsite", "пациент", "огрн с привязкой", "приказ минздрава")
    for path in root.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        lowered = text.casefold()
        for token in banned_text:
            assert token not in lowered, f"{path} содержит {token}"
        for line in text.splitlines():
            stripped = line.strip()
            if stripped.startswith("import ") or stripped.startswith("from "):
                for token in banned_imports:
                    assert token not in stripped, f"{path} импортирует {token}"
