from decimal import Decimal

import pytest

from import_student_batch import (
    _integer,
    average_to_system_score,
    competency_score,
    normalize_text,
)


def test_average_is_converted_from_twenty_point_scale() -> None:
    assert average_to_system_score("12.52") == Decimal("62.60")
    assert average_to_system_score("18.59") == Decimal("92.95")


def test_competency_levels_have_explicit_numeric_mapping() -> None:
    assert competency_score("Básico") == Decimal("60")
    assert competency_score("Intermedio") == Decimal("80")
    with pytest.raises(ValueError, match="Nivel de competencia"):
        competency_score("Avanzado")


def test_normalize_text_handles_accents_and_case() -> None:
    assert normalize_text("HÍBRIDA") == "hibrida"


def test_integer_rejects_fractional_academic_values() -> None:
    assert _integer(120.0, "Créditos", 2) == 120
    with pytest.raises(ValueError, match="debe ser entero"):
        _integer(120.5, "Créditos", 2)
