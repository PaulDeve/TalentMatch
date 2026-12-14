from datetime import date
from decimal import Decimal

import pytest

from import_company_batch import _boolean, _duration_weeks, _minimum_average


def test_duration_months_convert_to_weeks() -> None:
    assert _duration_weeks("3 meses", 2) == 12


def test_minimum_average_uses_twenty_point_scale() -> None:
    assert _minimum_average("Promedio mínimo 13.5", 2) == Decimal("67.5")


def test_boolean_flags_accept_excel_values() -> None:
    assert _boolean("1", "Obligatorio", 2) is True
    assert _boolean("0", "Obligatorio", 2) is False
    assert _boolean(True, "Obligatorio", 2) is True
    assert _boolean(False, "Obligatorio", 2) is False
    with pytest.raises(ValueError, match="debe indicar"):
        _boolean("maybe", "Obligatorio", 2)
