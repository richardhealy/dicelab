"""Recursive-descent parser: tokens -> typed AST."""

from __future__ import annotations

from dicelab.constants import (
    MAX_DICE,
    MAX_EXPRESSION_LENGTH,
    MAX_NESTING_DEPTH,
    MAX_OPERATORS,
    MAX_SIDES,
)
from dicelab.dsl.ast import (
    Advantage,
    AdvKind,
    BinOp,
    Constant,
    DiceTerm,
    Drop,
    Explode,
    Keep,
    Modifier,
    Node,
    Reroll,
    SuccessPool,
    UnaryOp,
)
from dicelab.dsl.lexer import tokenize
from dicelab.dsl.tokens import Token, TokenType

_KEEP_DROP = {TokenType.KH, TokenType.KL, TokenType.DH, TokenType.DL}


class ParseError(ValueError):
    """Raised on malformed dice notation."""


class _Parser:
    def __init__(self, tokens: list[Token]) -> None:
        self._tokens = tokens
        self._i = 0
        self._depth = 0
        self._operators = 0
        self._dice_total = 0

    @property
    def _cur(self) -> Token:
        return self._tokens[self._i]

    def _eat(self, ttype: TokenType) -> Token:
        tok = self._cur
        if tok.type is not ttype:
            raise ParseError(f"Expected {ttype.name} at position {tok.pos}, got {tok.type.name}")
        self._i += 1
        return tok

    def _accept(self, ttype: TokenType) -> Token | None:
        if self._cur.type is ttype:
            tok = self._cur
            self._i += 1
            return tok
        return None

    def parse(self) -> Node:
        node = self._expr()
        # adv/dis after a space, at the end, is the trailing keyword for the
        # whole expression ("1d20+5 adv"). Written straight after a die it is
        # read as a term postfix by _modifiers instead ("1d20adv + 5").
        if self._cur.type is TokenType.ADV:
            self._i += 1
            node = _apply_trailing_advantage(node, "adv")
        elif self._cur.type is TokenType.DIS:
            self._i += 1
            node = _apply_trailing_advantage(node, "dis")
        if self._cur.type is not TokenType.EOF:
            raise ParseError(f"Unexpected {self._cur.type.name} at position {self._cur.pos}")
        return node

    def _count_operator(self, tok: Token) -> None:
        self._operators += 1
        if self._operators > MAX_OPERATORS:
            raise ParseError(
                f"Expression has more than {MAX_OPERATORS} operators (+, -, *) "
                f"at position {tok.pos}"
            )

    def _expr(self) -> Node:
        node = self._term()
        while self._cur.type in (TokenType.PLUS, TokenType.MINUS):
            tok = self._cur
            self._count_operator(tok)
            self._i += 1
            node = BinOp("+" if tok.type is TokenType.PLUS else "-", node, self._term())
        return node

    def _term(self) -> Node:
        node = self._factor()
        while self._cur.type is TokenType.STAR:
            self._count_operator(self._cur)
            self._eat(TokenType.STAR)
            node = BinOp("*", node, self._factor())
        return node

    def _enter(self, tok: Token) -> None:
        # Each level of parentheses or unary minus is a level of recursion
        # here and in every tree walk after it, so deep nesting is refused
        # before it can hit Python's recursion limit.
        self._depth += 1
        if self._depth > MAX_NESTING_DEPTH:
            raise ParseError(
                f"Expression nests more than {MAX_NESTING_DEPTH} levels deep "
                f"(parentheses or unary minus) at position {tok.pos}"
            )

    def _factor(self) -> Node:
        tok = self._accept(TokenType.MINUS)
        if tok is not None:
            self._enter(tok)
            node: Node = UnaryOp("-", self._factor())
            self._depth -= 1
            return node
        return self._atom()

    def _atom(self) -> Node:
        tok = self._accept(TokenType.LPAREN)
        if tok is not None:
            self._enter(tok)
            inner = self._expr()
            self._eat(TokenType.RPAREN)
            self._depth -= 1
            return inner
        if self._cur.type is TokenType.D:
            return self._dice(count=1)
        num = self._eat(TokenType.NUMBER)
        following = self._cur
        if following.type is TokenType.D:
            return self._dice(count=int(num.value))
        return Constant(int(num.value))

    def _dice(self, count: int) -> DiceTerm:
        d_tok = self._eat(TokenType.D)
        self._dice_total += count
        if self._dice_total > MAX_DICE:
            raise ParseError(
                f"An expression rolls at most {MAX_DICE} dice, "
                f"got {self._dice_total} by position {d_tok.pos}"
            )
        sides_tok = self._eat(TokenType.NUMBER)
        sides = int(sides_tok.value)
        if sides < 1:
            raise ParseError(
                f"A die needs at least one side, got d{sides} at position {sides_tok.pos}"
            )
        if sides > MAX_SIDES:
            raise ParseError(
                f"A die has at most {MAX_SIDES} sides, got d{sides} at position {sides_tok.pos}"
            )
        modifiers = self._modifiers()
        _validate_modifiers(count, sides, modifiers)
        return DiceTerm(count, sides, modifiers)

    def _touches_previous(self, tok: Token) -> bool:
        """True if tok follows the previous token with no space between them."""
        prev = self._tokens[self._i - 1]
        return tok.pos == prev.pos + len(prev.value)

    def _modifiers(self) -> list[Modifier]:
        mods: list[Modifier] = []
        while True:
            tok = self._cur
            if tok.type in _KEEP_DROP:
                self._i += 1
                if self._cur.type is TokenType.NUMBER:
                    k = int(self._cur.value)
                    self._i += 1
                else:
                    k = 1
                if tok.type is TokenType.KH:
                    mods.append(Keep("h", k))
                elif tok.type is TokenType.KL:
                    mods.append(Keep("l", k))
                elif tok.type is TokenType.DH:
                    mods.append(Drop("h", k))
                else:
                    mods.append(Drop("l", k))
            elif tok.type is TokenType.BANG:
                self._i += 1
                mods.append(Explode())
            elif tok.type is TokenType.R:
                self._i += 1
                mods.append(Reroll(int(self._eat(TokenType.NUMBER).value)))
            elif tok.type is TokenType.GE:
                self._i += 1
                mods.append(SuccessPool(">=", int(self._eat(TokenType.NUMBER).value)))
            elif tok.type is TokenType.LE:
                self._i += 1
                mods.append(SuccessPool("<=", int(self._eat(TokenType.NUMBER).value)))
            elif tok.type in (TokenType.ADV, TokenType.DIS) and self._touches_previous(tok):
                self._i += 1
                mods.append(Advantage("adv" if tok.type is TokenType.ADV else "dis"))
            else:
                return mods


def _validate_modifiers(count: int, sides: int, mods: list[Modifier]) -> None:
    has_pool = any(isinstance(m, SuccessPool) for m in mods)
    has_keepdrop = any(isinstance(m, (Keep, Drop)) for m in mods)
    if has_pool and has_keepdrop:
        raise ParseError("Success pools (>=, <=) cannot be combined with keep/drop")
    advantages = sum(isinstance(m, Advantage) for m in mods)
    # adv/dis is sugar for keep-highest/lowest of two dice, so the keep/drop
    # rule applies: a pool would count both dice instead of the kept one.
    if has_pool and advantages:
        raise ParseError("Success pools (>=, <=) cannot be combined with 'adv'/'dis'")
    if advantages > 1:
        raise ParseError(f"A dice term takes at most one 'adv'/'dis', got {advantages} on d{sides}")
    if advantages and count != 1:
        raise ParseError(f"'adv'/'dis' applies to a single die, got {count}d{sides}")


def _count_dice_terms(node: Node) -> int:
    match node:
        case DiceTerm():
            return 1
        case BinOp(_, left, right):
            return _count_dice_terms(left) + _count_dice_terms(right)
        case UnaryOp(_, operand):
            return _count_dice_terms(operand)
        case Constant():
            return 0


def _apply_trailing_advantage(node: Node, kind: AdvKind) -> Node:
    if _count_dice_terms(node) != 1:
        raise ParseError("Trailing 'adv'/'dis' requires exactly one dice term")
    return _attach_advantage(node, kind)


def _attach_advantage(node: Node, kind: AdvKind) -> Node:
    match node:
        case DiceTerm(count, sides, modifiers):
            with_advantage: list[Modifier] = [*modifiers, Advantage(kind)]
            _validate_modifiers(count, sides, with_advantage)
            return DiceTerm(count, sides, with_advantage)
        case BinOp(op, left, right):
            if _count_dice_terms(left) == 1:
                return BinOp(op, _attach_advantage(left, kind), right)
            return BinOp(op, left, _attach_advantage(right, kind))
        case UnaryOp(op, operand):
            return UnaryOp(op, _attach_advantage(operand, kind))
        case Constant():
            raise ParseError("Trailing 'adv'/'dis' requires exactly one dice term")


def parse(text: str) -> Node:
    if len(text) > MAX_EXPRESSION_LENGTH:
        raise ParseError(
            f"Expression is {len(text)} characters long; the limit is {MAX_EXPRESSION_LENGTH}"
        )
    return _Parser(tokenize(text)).parse()
