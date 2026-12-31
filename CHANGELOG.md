# Changelog

## 2027-01-01

### Fixed

- `1d6 * 1000000` was refused by `/distribution` and `dicelab distribution`
  (422, exit 1) as "would cover 5,000,001 outcomes", because the table was
  dense over every integer in its range. A `Distribution` now carries a step:
  a product is stored on the largest step that reaches all of its totals, and
  two tables are added on their greatest common step. `1d6 * 1000000` answers
  with six outcomes a million apart and `1d6 * 1000000 + 1d6 * 1000000` with
  eleven. `1d6 * 1000000 + 1d6` is still refused, now as 5,000,006 outcomes
  for `'+'`, because the plain d6 brings the step back to 1.

### Changed

- The `cdf` of a product whose totals share a step lists only those totals:
  `2d6 * 2` gives 11 entries (4, 6, ..., 24) instead of 21. Responses for
  expressions without such a product are byte for byte the same as before.

### Added

- Tests: `tests/engine/test_strided_products.py` (17, ten of them against a
  brute-force count over every roll) and one in
  `tests/engine/test_distribution.py`; the API limit case for products is now
  `1d6 * 1000000 + 1d6`. 289 to 307 tests. The dossier is updated to match.

## 2026-12-30

### Fixed

- Requests had no size limit. Deep nesting or a long chain of operators
  (`"(" * 400 + "1" + ")" * 400`, 900 unary minuses, `1+1+...` with 499 plus
  signs) hit Python's recursion limit and answered 500, and some distributions
  tied up a worker for 20 s or more (`1000d1000`, `1000d6kh3`,
  `1d1000000 + 1d1000000`). Parsing now refuses an expression over 1,000
  characters, nested more than 50 levels, with more than 200 operators, more
  than 10,000 dice in total or a die over 1,000,000 sides. The distribution
  engine refuses, before running it, any step that would cover more than
  1,000,000 outcomes, take more than 1e10 multiply-adds in a convolution, pair
  up more than 2,000,000 outcomes in a product, or sample with more than 100
  dice (new `DistributionTooLarge`). The API answers 422 and the CLI exits 1,
  with a message that names the limit. Rolls are unaffected within the parse
  limits, so `1000d1000` still rolls.

### Added

- README: a Limits section. Tests: `tests/api/test_limits.py` and
  `tests/engine/test_distribution_limits.py` (50 and 26 tests, with two
  more in `tests/test_cli.py`; 211 to 289 in all).

## 2026-12-26

### Added

- Project dossier in `docs/dossier/`: `dossier.md`, `dicelab-dossier.pdf`
  (9 pages, A4), a component map and a distribution-engine diagram (Mermaid
  sources and PNGs) and `build.sh` to regenerate the PDF. The walkthrough uses
  real output from the CLI and the API.

### Changed

- README: links the dossier, and the success ladder paragraph now names the
  request field `ladder` (it said `successLadder`, which only appears in the
  echoed `systemRules`).
- PROGRESS.md: records that requests have no size limit as a known issue.

## 2026-12-25

### Fixed

- Structured logging did not reach the server's own logs. `configure_logging()`
  set a JSON format on the root logger, but uvicorn sets up its `uvicorn`,
  `uvicorn.error` and `uvicorn.access` loggers (own handlers, no propagation)
  before it imports the app, so a real run printed only uvicorn's plain text
  (`INFO:     127.0.0.1:54052 - "POST /roll HTTP/1.1" 200 OK`). The format was
  also a hand-written template, so any message with a quote or newline in it
  (every access line has quotes) would have come out as broken JSON.
  `configure_logging()` now takes over the three uvicorn loggers by name, and a
  `JsonFormatter` builds each line with `json.dumps`, so every line the server
  writes is one JSON object. Access lines also carry `client`, `method`,
  `path`, `httpVersion` and `status` as separate fields, and a traceback stays
  on its line in an `exc` field.

### Added

- `tests/api/test_logging.py`: quotes, newlines and tracebacks give one valid
  JSON line; access lines get the request fields; the uvicorn loggers use the
  JSON handler; and a real `uvicorn` subprocess, sent a `/roll` request,
  writes nothing but JSON lines.

## 2026-12-21

### Fixed

- Advantage on a success pool counted both dice. `1d20>=10 adv` was accepted,
  but `adv` becomes "roll two dice, keep the higher" and the pool then counted
  successes on both of them, so a single d20 with advantage could score 2:
  `/distribution` gave mean 1.1 where one die with advantage would give
  0.7975, and `/roll` could return a total of 2. The design spec defines
  `adv`/`dis` as sugar for `2dM kh1`/`2dM kl1` and does not allow keep/drop on a
  pool, so the parser now refuses the combination in every form (`1d20>=10
  adv`, `1d20>=10adv`, `1d20adv>=10`, `1d20<=5 dis`, `1d20>=10 + 2 adv`) with
  "Success pools (>=, <=) cannot be combined with 'adv'/'dis'". `/roll` and
  `/distribution` answer 422, `/validate` reports the expression as invalid
  and the CLI exits 1. A pool and advantage in different terms
  (`1d20adv + 1d6>=4`) still work.

### Added

- `tests/dsl/test_parser.py`: seven forms of a pool with `adv`/`dis` are a
  `ParseError`; a pool and advantage in separate terms still parse.
- `tests/api/test_advantage.py`: a pool with advantage is a 422 on `/roll` and
  `/distribution` and invalid on `/validate`.
- `tests/test_cli.py`: `roll`, `distribution` and `validate` exit 1 on
  `1d20>=10 adv`.

## 2026-12-15

### Fixed

- Trailing advantage echoed as text that did not parse. `1d20+5 adv` was
  rolled correctly, but `/roll` and `/distribution` echoed `1d20adv + 5` (and
  `/validate` normalised to it), and sending that back answered 422
  "Unexpected PLUS". The design spec allows `adv`/`dis` as a term postfix, but
  the parser only read them at the very end of the expression. Now `adv` or
  `dis` written straight after a die is part of that term, so `1d20adv + 5`
  and `1d20adv + 1d4` parse, and every echoed expression parses back to the
  same tree. With a space before it at the end (`1d20+5 adv`) it is still the
  trailing keyword, so `1d6 + 1d8 adv` is still an error.
- Advantage on more than one die was a server error. `2d20 adv`, `0d20 adv`
  and `3d6dis + 1` passed `/validate`, then `/roll` and `/distribution`
  answered 500 because the normaliser raised `ValueError`. The parser now
  refuses them ("'adv'/'dis' applies to a single die, got 2d20"), so both
  endpoints answer 422 and the CLI prints "Invalid expression". A second
  `adv`/`dis` on the same term (`1d20adv adv`, `1d20dis + 5 adv`) is also a
  parse error.

### Added

- `tests/dsl/test_parser.py`: postfix `adv`/`dis` inside longer expressions,
  next to another dice term and next to other modifiers; advantage on more than
  one die, or twice on one term, is a `ParseError`.
- `tests/dsl/test_ast_roundtrip.py`: the generated-tree round-trip property
  now includes single-die `adv`/`dis` terms anywhere in the tree.
- `tests/api/test_advantage.py`: echoes of trailing advantage roll, distribute
  and validate the same as the original; advantage on more than one die is a
  422 on `/roll` and `/distribution` and invalid on `/validate`.

## 2026-12-10

### Fixed

- A die with zero sides crashed the service. `/validate` accepted `1d0`, but
  `/roll` and `/distribution` answered 500 for it, and the same happened with
  `2d0+1`, `1d0!`, `1d0kh1` and `1d0r1`. `0d0` rolled a total of 0 but its
  distribution was a 500, and `1d0>=1` was the other way round. `dicelab roll
  1d0` printed a `ValueError` traceback. The parser now refuses any `dN` with
  N below 1 ("A die needs at least one side, got d0 at position 2"), so both
  endpoints answer 422, `/validate` reports the expression as invalid and the
  CLI exits 1 with "Invalid expression". One-sided dice (`3d1`) still work.

### Added

- `tests/dsl/test_parser.py`: zero-sided dice in eight forms are a
  `ParseError`; `3d1` still parses.
- `tests/api/test_zero_sides.py`: `/roll` and `/distribution` answer 422 and
  `/validate` answers `valid: false` for seven zero-sided expressions.
- `tests/test_cli.py`: `roll`, `distribution` and `validate` exit 1 on `1d0`.

## 2026-11-09

### Fixed

- The exact distribution of a term with no dice was wrong. `0d6` always rolls
  0, but `/distribution` reported the distribution of `1d6` (mean 3.5), so the
  two engines disagreed about the same expression. The same happened inside
  larger expressions and with explode or reroll: `2+0d6` gave mean 5.5
  (it always totals 2) and `0d6!` gave the exploding-d6 curve (mean 4.2).
  The convolution loop started from one die and added `count - 1` more; it
  now starts from a total of 0 and adds `count` dice, so `0dN` is always 0.
  Keep/drop terms (`0d6kh1`) and success pools (`0d6>=4`) were already right.

### Added

- `tests/engine/test_distribution.py`: zero-dice terms, alone and inside an
  expression, with and without modifiers.
- `tests/engine/test_distribution_props.py`: a Hypothesis test that rolls
  generated terms (0 to 4 dice, with explode, reroll, keep/drop or a success
  pool) and checks that every seeded roll total is an outcome in the exact
  distribution.
- `tests/api/test_distribution_route.py`: `/distribution` and `/roll` agree
  on `0d6`.

## 2026-11-08

### Fixed

- `unparse` dropped every pair of parentheses, so the expression the service
  echoed back could mean something else. The rolled total and the
  distribution were right (the parsed tree was right), but the text was not:
  - `(1d6+2)*3` came back as `1d6 + 2 * 3`. With seed 42, `/roll` gave 24
    for the original and 12 for the echoed text.
  - `2-(3-4)` came back as `2 - 3 - 4` (3 against -5), and `-(1d6+2)` as
    `-1d6 + 2`.

  This affected `expression` from `/roll` and `/distribution`, `normalized`
  from `/validate` and the CLI's `dicelab validate`. `unparse` now adds
  parentheses where the tree needs them: around a looser operation inside a
  tighter one, and around a right operand of the same precedence, because the
  parser groups `+`, `-` and `*` from the left. Expressions that never needed
  parentheses (`4d6dl1 + 2`, `1d20 + 5`) are echoed as before.

### Added

- `tests/dsl/test_ast.py`: unparse cases where parentheses must stay and
  where they should be dropped.
- `tests/dsl/test_ast_roundtrip.py`: a Hypothesis test that generates parsed
  trees (sums, differences, products, negation, dice with keep/drop) and
  checks that `parse(unparse(tree)) == tree`.
- `tests/api/test_expression_echo.py`: sending back the echoed expression
  gives the same AST from `/validate`, the same seeded total from `/roll`
  and the same distribution from `/distribution`.

## 2026-10-06

### Fixed

- `/roll` and `/distribution` disagreed on some keep/drop terms, so the exact
  distribution described a different roll from the one the service made. Each
  engine had its own keep/drop code, and both used `[-k:]` slices that go wrong
  when `k` is 0 or larger than the number of dice:
  - `4d6dh0` rolled 0 (every die dropped) while its distribution had a mean of 14.
  - `4d6kh0` kept all four dice in both engines instead of none.
  - `4d6dh5` rolled 0 while its distribution kept three dice (mean 8.76).
  - Chained modifiers such as `4d6dh1dh1` or `4d6kh3kl1` were applied left to
    right by the distribution engine but all against the original dice by the
    roll engine, so `4d6dh1dh1` rolled totals up to 18 that the distribution
    gave zero probability.

  Both engines now call one function, `dicelab.engine.keepdrop.kept_indices`.
  Modifiers apply left to right, each to the dice the previous one kept, and
  `k` is clamped to the dice still in play. Seeded results for single-modifier
  terms with `1 <= k <= count` (such as `4d6dl1` or advantage) are unchanged.

### Added

- `tests/engine/test_keep_drop.py`: the keep/drop rules for `k = 0`, `k` larger
  than the pool and chained modifiers; roll/distribution agreement on those
  cases; and a Hypothesis test that checks the exact keep/drop distribution
  against a brute-force enumeration of every face tuple through the roll engine.
- `PROGRESS.md` and this changelog.
