import pytest

from dicelab.dsl.ast import (
    Advantage,
    BinOp,
    Constant,
    DiceTerm,
    Drop,
    Explode,
    Keep,
    Reroll,
    SuccessPool,
    UnaryOp,
)
from dicelab.dsl.parser import ParseError, parse


def test_precedence() -> None:
    # 1 + 2 * 3 -> 1 + (2*3)
    assert parse("1 + 2 * 3") == BinOp("+", Constant(1), BinOp("*", Constant(2), Constant(3)))


def test_dice_binds_tightest() -> None:
    assert parse("2d6 + 3") == BinOp("+", DiceTerm(2, 6, []), Constant(3))


def test_implicit_count() -> None:
    assert parse("d20") == DiceTerm(1, 20, [])


def test_modifiers() -> None:
    assert parse("4d6dl1") == DiceTerm(4, 6, [Drop("l", 1)])
    assert parse("2d20kh") == DiceTerm(2, 20, [Keep("h", 1)])
    assert parse("3d6!") == DiceTerm(3, 6, [Explode()])
    assert parse("1d6r1") == DiceTerm(1, 6, [Reroll(1)])
    assert parse("6d10>=7") == DiceTerm(6, 10, [SuccessPool(">=", 7)])


def test_trailing_advantage() -> None:
    assert parse("1d20+5 adv") == BinOp("+", DiceTerm(1, 20, [Advantage("adv")]), Constant(5))


def test_postfix_advantage_inside_a_longer_expression() -> None:
    # Written straight after the die, adv/dis belongs to that term, so the
    # expression can go on after it. This is how unparse writes it.
    assert parse("1d20adv + 5") == parse("1d20+5 adv")
    assert parse("1d20dis - 1") == BinOp("-", DiceTerm(1, 20, [Advantage("dis")]), Constant(1))
    assert parse("2 * d20adv") == BinOp("*", Constant(2), DiceTerm(1, 20, [Advantage("adv")]))
    assert parse("(1d20adv)") == DiceTerm(1, 20, [Advantage("adv")])


def test_postfix_advantage_with_another_dice_term() -> None:
    assert parse("1d20adv + 1d4") == BinOp(
        "+", DiceTerm(1, 20, [Advantage("adv")]), DiceTerm(1, 4, [])
    )
    assert parse("1d4 + 1d20adv") == BinOp(
        "+", DiceTerm(1, 4, []), DiceTerm(1, 20, [Advantage("adv")])
    )


def test_postfix_advantage_keeps_modifier_order() -> None:
    assert parse("1d20adv!") == DiceTerm(1, 20, [Advantage("adv"), Explode()])
    assert parse("1d20!adv") == DiceTerm(1, 20, [Explode(), Advantage("adv")])


@pytest.mark.parametrize("expr", ["2d20adv", "2d20 adv", "0d20 adv", "3d6dis + 1"])
def test_advantage_needs_a_single_die(expr: str) -> None:
    with pytest.raises(ParseError, match="single die"):
        parse(expr)


@pytest.mark.parametrize("expr", ["1d20adv adv", "1d20advdis", "1d20dis + 5 adv"])
def test_advantage_at_most_once_per_term(expr: str) -> None:
    with pytest.raises(ParseError, match="at most one"):
        parse(expr)


def test_unary_minus() -> None:
    assert parse("-2d6") == UnaryOp("-", DiceTerm(2, 6, []))


def test_parens() -> None:
    assert parse("2 * (1d6 + 1)") == BinOp(
        "*", Constant(2), BinOp("+", DiceTerm(1, 6, []), Constant(1))
    )


def test_pool_with_keep_is_error() -> None:
    with pytest.raises(ParseError):
        parse("6d10kh3>=7")


@pytest.mark.parametrize(
    "expr",
    [
        "1d20>=10 adv",
        "1d20>=10adv",
        "1d20adv>=10",
        "1d20<=5 dis",
        "1d20dis<=5",
        "1d20>=10 + 2 adv",
        "2 * 1d20adv>=15",
    ],
)
def test_pool_with_advantage_is_error(expr: str) -> None:
    with pytest.raises(ParseError, match="cannot be combined with 'adv'/'dis'"):
        parse(expr)


def test_pool_and_advantage_still_parse_apart() -> None:
    assert parse("1d20>=10") == DiceTerm(1, 20, [SuccessPool(">=", 10)])
    assert parse("1d20adv + 1d6>=4") == BinOp(
        "+", DiceTerm(1, 20, [Advantage("adv")]), DiceTerm(1, 6, [SuccessPool(">=", 4)])
    )


def test_trailing_adv_needs_unique_die() -> None:
    with pytest.raises(ParseError):
        parse("2 + 3 adv")
    with pytest.raises(ParseError):
        parse("1d6 + 1d8 adv")


def test_trailing_garbage_is_error() -> None:
    with pytest.raises(ParseError):
        parse("2d6 3")


@pytest.mark.parametrize(
    "expr", ["1d0", "0d0", "d0", "2d0 + 1", "1d0!", "1d0kh1", "1d0>=1", "1d0r1"]
)
def test_zero_sided_die_is_error(expr: str) -> None:
    with pytest.raises(ParseError, match="at least one side"):
        parse(expr)


def test_one_sided_die_parses() -> None:
    assert parse("3d1") == DiceTerm(3, 1, [])
