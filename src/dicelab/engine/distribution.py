"""Exact probability distributions over integer outcomes (NumPy-backed)."""

from __future__ import annotations

import operator
from collections import Counter
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from itertools import combinations_with_replacement
from math import comb, factorial, gcd, prod
from typing import Literal

import numpy as np
import numpy.typing as npt

from dicelab.constants import (
    DEFAULT_PERCENTILES,
    EXPLODE_EPSILON,
    MAX_CONVOLUTION_WORK,
    MAX_DISTRIBUTION_OUTCOMES,
    MAX_PRODUCT_PAIRS,
    MAX_SAMPLED_DICE,
)
from dicelab.dsl.ast import (
    BinOp,
    Constant,
    DiceTerm,
    Drop,
    Explode,
    Keep,
    Node,
    Reroll,
    SuccessPool,
    UnaryOp,
    unparse,
)
from dicelab.dsl.normalize import normalize
from dicelab.engine.keepdrop import kept_indices
from dicelab.engine.result import (
    DistributionResult,
    SuccessLadder,
    SystemRules,
    derive_outcome,
)

_KEEPDROP_COMBO_CAP = 200_000


@dataclass(frozen=True)
class Distribution:
    """A probability table over ``offset, offset + step, offset + 2 * step, ...``.

    Dice give a step of 1. A product can give a larger one (``1d6 * 1000000``
    has outcomes one million apart), and keeping that step keeps the table at
    one entry per possible total instead of one per integer in its range.
    """

    offset: int
    probs: npt.NDArray[np.float64]
    step: int = 1

    @classmethod
    def constant(cls, value: int) -> Distribution:
        return cls(value, np.array([1.0], dtype=np.float64))

    @classmethod
    def uniform_die(cls, sides: int) -> Distribution:
        if sides < 1:
            raise ValueError("dice must have >= 1 side")
        return cls(1, np.full(sides, 1.0 / sides, dtype=np.float64))

    @staticmethod
    def common_step(outcomes: dict[int, float]) -> int:
        """The largest step that reaches every given outcome from the lowest."""
        lo = min(outcomes)
        step = 0
        for outcome in outcomes:
            step = gcd(step, outcome - lo)
        return step or 1

    @staticmethod
    def table_size(outcomes: dict[int, float]) -> int:
        """Entries from_pairs would allocate for these outcomes."""
        return (max(outcomes) - min(outcomes)) // Distribution.common_step(outcomes) + 1

    @classmethod
    def from_pairs(cls, pairs: dict[int, float]) -> Distribution:
        if not pairs:
            raise ValueError("empty distribution")
        lo, step = min(pairs), cls.common_step(pairs)
        probs = np.zeros(cls.table_size(pairs), dtype=np.float64)
        for outcome, prob in pairs.items():
            probs[(outcome - lo) // step] += prob
        return cls(lo, probs, step).normalized()

    def normalized(self) -> Distribution:
        total = float(self.probs.sum())
        if total <= 0:
            raise ValueError("distribution has no probability mass")
        return Distribution(self.offset, self.probs / total, self.step)

    def outcomes(self) -> range:
        return range(self.offset, self.offset + len(self.probs) * self.step, self.step)

    @property
    def lattice_step(self) -> int:
        """The step that matters when combining tables: 0 for a single outcome."""
        return self.step if len(self.probs) > 1 else 0

    def length_on_step(self, step: int) -> int:
        """Entries this table needs on a finer step (which must divide this one)."""
        if len(self.probs) == 1:
            return 1
        return (len(self.probs) - 1) * (self.step // step) + 1

    def on_step(self, step: int) -> npt.NDArray[np.float64]:
        """This table spread onto a finer step, with zeros between its entries."""
        if len(self.probs) == 1 or step == self.step:
            return self.probs
        probs = np.zeros(self.length_on_step(step), dtype=np.float64)
        probs[:: self.step // step] = self.probs
        return probs

    def sum_step(self, other: Distribution) -> int:
        """The step of the sum of this table and another."""
        return gcd(self.lattice_step, other.lattice_step) or 1

    def items(self) -> Iterator[tuple[int, float]]:
        for outcome, prob in zip(self.outcomes(), self.probs, strict=True):
            if prob > 0.0:
                yield outcome, float(prob)

    def mean(self) -> float:
        return float(np.dot(np.asarray(self.outcomes(), dtype=np.float64), self.probs))

    def variance(self) -> float:
        xs = np.asarray(self.outcomes(), dtype=np.float64)
        mean = float(np.dot(xs, self.probs))
        return float(np.dot((xs - mean) ** 2, self.probs))

    def stddev(self) -> float:
        return float(np.sqrt(self.variance()))

    def cdf(self) -> dict[int, float]:
        cumulative = np.cumsum(self.probs)
        return {outcome: float(c) for outcome, c in zip(self.outcomes(), cumulative, strict=True)}

    def percentile(self, p: int) -> int:
        target = p / 100.0
        cumulative = np.cumsum(self.probs)
        idx = int(np.searchsorted(cumulative, target, side="left"))
        idx = min(idx, len(self.probs) - 1)
        return self.offset + idx * self.step

    def convolve(self, other: Distribution) -> Distribution:
        step = self.sum_step(other)
        probs = np.convolve(self.on_step(step), other.on_step(step))
        return Distribution(self.offset + other.offset, probs, step)

    def negate(self) -> Distribution:
        highest = self.offset + (len(self.probs) - 1) * self.step
        return Distribution(-highest, self.probs[::-1].copy(), self.step)

    def pair_up(self, other: Distribution, op: Callable[[int, int], int]) -> dict[int, float]:
        """Every outcome of ``op`` on one outcome of each table, with its probability."""
        pairs: dict[int, float] = {}
        for oa, pa in self.items():
            for ob, pb in other.items():
                key = op(oa, ob)
                pairs[key] = pairs.get(key, 0.0) + pa * pb
        return pairs

    def combine(self, other: Distribution, op: Callable[[int, int], int]) -> Distribution:
        return Distribution.from_pairs(self.pair_up(other, op))


class _Intractable(Exception):
    """Raised when exact enumeration would be too large; triggers sampling."""


class DistributionTooLarge(ValueError):
    """Raised before a distribution step whose size or cost is over the limits.

    The checks run before the expensive step, so a refused request costs
    little. The API answers 422 and the CLI exits 1.
    """


def _check_outcomes(what: str, outcomes: int) -> None:
    if outcomes > MAX_DISTRIBUTION_OUTCOMES:
        raise DistributionTooLarge(
            f"Distribution too large: {what} would cover {outcomes:,} outcomes; "
            f"the limit is {MAX_DISTRIBUTION_OUTCOMES:,}"
        )


def _check_work(what: str, work: int) -> None:
    if work > MAX_CONVOLUTION_WORK:
        raise DistributionTooLarge(
            f"Distribution too costly: {what} needs about {work:.1e} multiply-adds; "
            f"the limit is {MAX_CONVOLUTION_WORK:.1e}"
        )


def _explode_span(sides: int, reroll: set[int]) -> int:
    """Highest total an exploding die reaches in _explode_pmf, without building it."""
    # The same float arithmetic as _single_die_pmf and _explode_pmf, so the
    # number of rounds matches theirs exactly.
    reroll_mass = sum(1.0 / sides for face in sorted(reroll) if 1 <= face <= sides)
    p_max = (0.0 if sides in reroll else 1.0 / sides) + reroll_mass * (1.0 / sides)
    rounds = 0
    carry = 1.0
    while carry >= EXPLODE_EPSILON:
        rounds += 1
        carry *= p_max
        if p_max == 0.0:
            break
    return rounds * sides


def _single_die_pmf(sides: int, reroll: set[int], explode: bool) -> dict[int, float]:
    base = {face: 1.0 / sides for face in range(1, sides + 1)}
    if reroll:
        reroll_mass = sum(base[f] for f in range(1, sides + 1) if f in reroll)
        base = {
            face: (0.0 if face in reroll else base[face]) + reroll_mass * (1.0 / sides)
            for face in range(1, sides + 1)
        }
    if explode and sides >= 2:
        base = _explode_pmf(base, sides)
    return base


def _explode_pmf(face_pmf: dict[int, float], sides: int) -> dict[int, float]:
    p_max = face_pmf[sides]
    pmf: dict[int, float] = {}
    carry = 1.0
    accumulated = 0
    while carry >= EXPLODE_EPSILON:
        for face, prob in face_pmf.items():
            if face != sides:
                pmf[accumulated + face] = pmf.get(accumulated + face, 0.0) + carry * prob
        accumulated += sides
        carry *= p_max
        if p_max == 0.0:
            break
    pmf[accumulated] = pmf.get(accumulated, 0.0) + carry
    return pmf


def _pool_hit(face: int, pool: SuccessPool) -> bool:
    return face >= pool.threshold if pool.compare == ">=" else face <= pool.threshold


def _term_distribution(term: DiceTerm) -> Distribution:
    reroll = {m.value for m in term.modifiers if isinstance(m, Reroll)}
    explode = any(isinstance(m, Explode) for m in term.modifiers)
    if explode and term.sides >= 2:
        _check_outcomes(f"one die of {unparse(term)}", _explode_span(term.sides, reroll))
    face_pmf = _single_die_pmf(term.sides, reroll, explode)

    pool = next((m for m in term.modifiers if isinstance(m, SuccessPool)), None)
    if pool is not None:
        p = sum(prob for face, prob in face_pmf.items() if _pool_hit(face, pool))
        n = term.count
        pairs = {k: comb(n, k) * (p**k) * ((1 - p) ** (n - k)) for k in range(n + 1)}
        return Distribution.from_pairs(pairs)

    if any(isinstance(m, (Keep, Drop)) for m in term.modifiers):
        return _keep_drop_distribution(term, face_pmf)

    # Start from "no dice, total 0" so that 0dN is always 0, as it rolls.
    single = Distribution.from_pairs(face_pmf)
    # Adding die i (0-based) convolves a running table of i*(f-1)+1 entries
    # with the f entries of one die.
    n, f = term.count, len(single.probs)
    _check_outcomes(unparse(term), n * (f - 1) + 1)
    _check_work(unparse(term), f * (n + (f - 1) * n * (n - 1) // 2))
    result = Distribution.constant(0)
    for _ in range(term.count):
        result = result.convolve(single)
    return result


def _keep_drop_distribution(term: DiceTerm, face_pmf: dict[int, float]) -> Distribution:
    faces = sorted(face_pmf)
    support = len(faces)
    if comb(term.count + support - 1, term.count) > _KEEPDROP_COMBO_CAP:
        raise _Intractable
    pairs: dict[int, float] = {}
    fact_n = factorial(term.count)
    for combo in combinations_with_replacement(faces, term.count):
        counts = Counter(combo)
        multiplicity = fact_n
        for c in counts.values():
            multiplicity //= factorial(c)
        prob = multiplicity * prod(face_pmf[f] ** c for f, c in counts.items())
        kept_sum = sum(combo[i] for i in kept_indices(combo, term.modifiers))
        pairs[kept_sum] = pairs.get(kept_sum, 0.0) + prob
    return Distribution.from_pairs(pairs)


def _dist(node: Node) -> Distribution:
    match node:
        case Constant(value):
            return Distribution.constant(value)
        case DiceTerm():
            return _term_distribution(node)
        case UnaryOp(_, operand):
            return _dist(operand).negate()
        case BinOp(op, left, right):
            ld = _dist(left)
            rd = _dist(right)
            sizes = f"{len(ld.probs):,} and {len(rd.probs):,}"
            what = f"'{op}' of distributions with {sizes} outcomes"
            if op in ("+", "-"):
                # Tables on different steps are spread onto their common step
                # first, so the sizes that count are the spread ones.
                step = ld.sum_step(rd)
                la, lb = ld.length_on_step(step), rd.length_on_step(step)
                _check_outcomes(what, la + lb - 1)
                _check_work(what, la * lb)
                return ld.convolve(rd if op == "+" else rd.negate())
            pairs = int(np.count_nonzero(ld.probs)) * int(np.count_nonzero(rd.probs))
            if pairs > MAX_PRODUCT_PAIRS:
                raise DistributionTooLarge(
                    f"Distribution too costly: {what} pairs up {pairs:,} outcomes; "
                    f"the limit is {MAX_PRODUCT_PAIRS:,}"
                )
            products = ld.pair_up(rd, operator.mul)
            _check_outcomes(what, Distribution.table_size(products))
            return Distribution.from_pairs(products)


def _dice_rolled(node: Node) -> int:
    match node:
        case DiceTerm(count, _, _):
            return count
        case BinOp(_, left, right):
            return _dice_rolled(left) + _dice_rolled(right)
        case UnaryOp(_, operand):
            return _dice_rolled(operand)
        case Constant():
            return 0


def _sample(node: Node, samples: int, seed: int) -> Distribution:
    from dicelab.engine.roll import roll

    counts: dict[int, float] = {}
    for i in range(samples):
        total = roll(node, seed=seed + i).total
        counts[total] = counts.get(total, 0.0) + 1.0
    return Distribution.from_pairs(counts)


def _outcome_probabilities(
    dist: Distribution, ladder: SuccessLadder | None
) -> dict[str, float] | None:
    if ladder is None:
        return None
    buckets: dict[str, float] = {}
    for outcome, prob in dist.items():
        label = derive_outcome(outcome, ladder)
        if label is not None:
            buckets[label] = buckets.get(label, 0.0) + prob
    return buckets


def distribute(
    node: Node,
    ladder: SuccessLadder | None = None,
    percentiles: tuple[int, ...] = DEFAULT_PERCENTILES,
    samples: int = 100_000,
    seed: int = 0,
) -> DistributionResult:
    normalized = normalize(node)
    method: Literal["exact", "sampled"]
    try:
        dist = _dist(normalized).normalized()
        method = "exact"
    except _Intractable:
        dice = _dice_rolled(normalized)
        if dice > MAX_SAMPLED_DICE:
            raise DistributionTooLarge(
                f"Distribution too costly: this expression is too large to compute exactly, "
                f"and sampling would roll all {dice} of its dice {samples:,} times; "
                f"sampling is limited to {MAX_SAMPLED_DICE} dice"
            ) from None
        dist = _sample(normalized, samples, seed)
        method = "sampled"
    return DistributionResult(
        expression=unparse(node),
        method=method,
        mean=dist.mean(),
        variance=dist.variance(),
        stddev=dist.stddev(),
        pmf=dict(dist.items()),
        cdf=dist.cdf(),
        percentiles={p: dist.percentile(p) for p in percentiles},
        outcome_probabilities=_outcome_probabilities(dist, ladder),
        system_rules=SystemRules(success_ladder=ladder),
    )
