from decimal import Decimal
from types import SimpleNamespace

from app.models.enums import ValidationStatus
from app.services.compatibility import calculate_weighted_compatibility


def _requirement(name: str, weight: str, minimum: str, group: str | None = None):
    return SimpleNamespace(
        competency_id=name,
        competency=SimpleNamespace(name=name),
        weight=Decimal(weight),
        minimum_score=Decimal(minimum),
        is_mandatory=True,
        alternative_group=group,
    )


def test_weighted_compatibility_uses_shared_alternative_group_formula() -> None:
    requirements = [
        _requirement("Python", "0.5", "60"),
        _requirement("SQL", "0.25", "70", "database"),
        _requirement("Excel", "0.25", "70", "database"),
    ]
    assessments = {
        "Python": (Decimal("80"), ValidationStatus.VERIFIED, True, "staff_review"),
        "SQL": (Decimal("90"), ValidationStatus.VERIFIED, True, "staff_review"),
    }

    score, matched, missing, hard_fail, review_required, provisional = (
        calculate_weighted_compatibility(requirements, assessments)
    )

    assert score == Decimal("85.00")
    assert matched == ["Python", "SQL"]
    assert missing == []
    assert hard_fail is False
    assert review_required is False
    assert provisional is False


def test_unverified_mandatory_competency_requires_review() -> None:
    requirements = [_requirement("Python", "1", "60")]

    _score, _matched, _missing, hard_fail, review_required, provisional = (
        calculate_weighted_compatibility(requirements, {})
    )

    assert hard_fail is False
    assert review_required is True
    assert provisional is False


def test_student_self_report_contributes_only_to_provisional_compatibility() -> None:
    requirements = [_requirement("Python", "1", "60")]
    assessments = {
        "Python": (
            Decimal("85"),
            ValidationStatus.PENDING,
            False,
            "student_self_report",
        )
    }

    score, matched, missing, hard_fail, review_required, provisional = (
        calculate_weighted_compatibility(requirements, assessments)
    )

    assert score == Decimal("85.00")
    assert matched == []
    assert missing == ["Python"]
    assert hard_fail is False
    assert review_required is True
    assert provisional is True


def test_operational_level_equivalence_contributes_provisionally() -> None:
    requirements = [
        _requirement("Python", "0.5", "60"),
        _requirement("SQL", "0.25", "60", "database"),
        _requirement("Excel", "0.25", "60", "database"),
    ]
    assessments = {
        "Python": (
            Decimal("80"),
            ValidationStatus.PENDING,
            False,
            "Equivalencia operativa por nivel",
        ),
        "SQL": (
            Decimal("60"),
            ValidationStatus.PENDING,
            False,
            "Equivalencia operativa por nivel",
        ),
    }

    score, matched, missing, hard_fail, review_required, provisional = (
        calculate_weighted_compatibility(requirements, assessments)
    )

    assert score == Decimal("70.00")
    assert matched == []
    assert missing == ["Python", "SQL", "Excel"]
    assert hard_fail is False
    assert review_required is True
    assert provisional is True


def test_pending_score_without_source_metadata_remains_unverified() -> None:
    requirements = [_requirement("Python", "1", "60")]
    assessments = {
        "Python": (Decimal("85"), ValidationStatus.PENDING, False),
    }

    score, _matched, _missing, hard_fail, review_required, provisional = (
        calculate_weighted_compatibility(requirements, assessments)
    )

    assert score == Decimal("0.00")
    assert hard_fail is False
    assert review_required is True
    assert provisional is False


def test_other_pending_assessments_do_not_influence_provisional_score() -> None:
    requirements = [_requirement("Python", "1", "60")]
    assessments = {
        "Python": (
            Decimal("85"),
            ValidationStatus.PENDING,
            False,
            "staff_entry",
        )
    }

    score, _matched, _missing, hard_fail, review_required, provisional = (
        calculate_weighted_compatibility(requirements, assessments)
    )

    assert score == Decimal("0.00")
    assert hard_fail is False
    assert review_required is True
    assert provisional is False
