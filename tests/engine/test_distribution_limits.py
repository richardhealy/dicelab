"""The engine's size estimates match what it would actually build."""

import pytest

from dicelab.dsl.parser import parse
from dicelab.engine.distribution import (
    DistributionTooLarge,
    _explode_pmf,
    _explode_span,
    _single_die_pmf,
    distribute,
)


@pytest.mark.parametrize("sides", [2, 3, 6, 20, 100, 1000])
@pytest.mark.parametrize("reroll", [set(), {1}, {2}, {1, 2}])
def test_explode_span_matches_the_exploded_pmf(sides: int, reroll: set[int]) -> None:
    face_pmf = _single_die_pmf(sides, reroll, explode=False)
    assert _explode_span(sides, reroll) == max(_explode_pmf(face_pmf, sides))


def test_too_large_is_a_value_error_with_the_expression_in_it() -> None:
    with pytest.raises(DistributionTooLarge, match="1000d1000"):
        distribute(parse("1000d1000"))
    assert issubclass(DistributionTooLarge, ValueError)


def test_largest_single_die_is_allowed() -> None:
    result = distribute(parse("1d1000000"))
    assert len(result.pmf) == 1_000_000
    assert result.mean == pytest.approx(500_000.5)
