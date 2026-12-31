"""Products whose outcomes share a common step are stored on that step.

A product such as ``1d6 * 1000000`` has six outcomes spread over five million
totals. The table keeps one entry per multiple of the step, so it holds six
entries instead of five million, and sums or differences of such tables stay
on a shared step where they can.
"""

from collections.abc import Callable
from fractions import Fraction
from itertools import product

import pytest

from dicelab.dsl.parser import parse
from dicelab.engine.distribution import Distribution, DistributionTooLarge, distribute


def _brute_force(sides: tuple[int, ...], total: Callable[..., int]) -> dict[int, float]:
    """Exact PMF by listing every roll of the given dice."""
    counts: dict[int, int] = {}
    for faces in product(*(range(1, s + 1) for s in sides)):
        t = total(*faces)
        counts[t] = counts.get(t, 0) + 1
    rolls = sum(counts.values())
    return {t: float(Fraction(c, rolls)) for t, c in counts.items()}


def test_scaled_die_is_exact_and_small() -> None:
    result = distribute(parse("1d6 * 1000000"))
    assert result.method == "exact"
    assert result.pmf == pytest.approx({k * 1_000_000: 1 / 6 for k in range(1, 7)})
    assert list(result.cdf) == [k * 1_000_000 for k in range(1, 7)]
    assert result.cdf[3_000_000] == pytest.approx(0.5)
    assert result.mean == pytest.approx(3_500_000)
    assert result.percentiles[50] == 3_000_000


def test_cdf_of_a_scaled_sum_skips_totals_it_cannot_reach() -> None:
    result = distribute(parse("2d6 * 2"))
    assert list(result.cdf) == list(range(4, 25, 2))
    assert result.mean == pytest.approx(14.0)


def test_sum_of_two_scaled_dice_keeps_the_step() -> None:
    result = distribute(parse("1d6 * 1000000 + 1d6 * 1000000"))
    assert list(result.pmf) == [k * 1_000_000 for k in range(2, 13)]
    assert result.pmf[7_000_000] == pytest.approx(6 / 36)


def test_expressions_without_a_product_keep_a_cdf_entry_per_total() -> None:
    # Exploding dice never end on a multiple of 6, but the cdf still lists
    # every total from the lowest to the highest, as it always has.
    result = distribute(parse("1d6!"))
    assert 6 in result.cdf and 6 not in result.pmf
    assert list(result.cdf) == list(range(min(result.cdf), max(result.cdf) + 1))


def test_mixed_steps_too_far_apart_are_still_refused() -> None:
    with pytest.raises(DistributionTooLarge, match="5,000,006 outcomes"):
        distribute(parse("1d6 * 1000000 + 1d6"))


BRUTE_FORCE_CASES: dict[str, tuple[str, tuple[int, ...], Callable[..., int]]] = {
    "scaled": ("1d4 * 3", (4,), lambda a: a * 3),
    "two steps": ("1d4 * 3 + 1d3 * 2", (4, 3), lambda a, b: a * 3 + b * 2),
    "step and plain die": ("1d3 * 4 + 1d2", (3, 2), lambda a, b: a * 4 + b),
    "difference": ("1d3 * 2 - 1d4", (3, 4), lambda a, b: a * 2 - b),
    "negated": ("-(1d3 * 4) + 5", (3,), lambda a: -(a * 4) + 5),
    "same step difference": ("1d3 * 6 - 1d2 * 6", (3, 2), lambda a, b: a * 6 - b * 6),
    "steps 4 and 6": ("1d3 * 4 + 1d3 * 6", (3, 3), lambda a, b: a * 4 + b * 6),
    "product of dice": ("1d4 * 1d3 * 2", (4, 3), lambda a, b: a * b * 2),
    "scaled product": ("(1d2 * 3) * (1d2 * 5)", (2, 2), lambda a, b: a * 3 * (b * 5)),
    "pool scaled": ("2d6>=4 * 10", (6, 6), lambda a, b: 10 * ((a >= 4) + (b >= 4))),
}


@pytest.mark.parametrize(
    ("expr", "sides", "total"), BRUTE_FORCE_CASES.values(), ids=BRUTE_FORCE_CASES.keys()
)
def test_matches_brute_force(expr: str, sides: tuple[int, ...], total: Callable[..., int]) -> None:
    result = distribute(parse(expr))
    assert result.method == "exact"
    assert result.pmf == pytest.approx(_brute_force(sides, total))
    expected_mean = sum(t * p for t, p in _brute_force(sides, total).items())
    assert result.mean == pytest.approx(expected_mean)


def test_from_pairs_finds_the_common_step() -> None:
    d = Distribution.from_pairs({10: 0.25, 30: 0.25, 50: 0.5})
    assert d.step == 20
    assert list(d.outcomes()) == [10, 30, 50]
    assert d.negate().outcomes() == range(-50, -9, 20)


def test_convolving_a_single_outcome_keeps_the_other_step() -> None:
    scaled = Distribution.from_pairs({3: 0.5, 9: 0.5})
    shifted = Distribution.constant(4).convolve(scaled)
    assert shifted.step == 6
    assert dict(shifted.items()) == {7: 0.5, 13: 0.5}
