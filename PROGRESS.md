# Progress

Last updated: 2027-01-01

## Milestones

| #  | Milestone               | Status | Notes |
|----|-------------------------|--------|-------|
| M0 | Project scaffold        | Done   | uv, `src/` layout, ruff, `mypy --strict`, pre-commit, GitHub Actions CI |
| M1 | Lexer + parser          | Done   | Typed AST; round-trip property tests over paren-free strings and over generated trees that need parentheses |
| M2 | Roll evaluator          | Done   | Seeded rolls, kept/dropped dice, `RollResult` |
| M3 | Exact distribution      | Done   | Convolution, keep/drop enumeration, pools, explode, reroll; falls back to sampling with `method: "sampled"` |
| M4 | Outcome + successLadder | Done   | `successLadder` maps a total to an `outcome` |
| M5 | FastAPI surface         | Done   | `/roll`, `/distribution`, `/validate`, `/healthz`, OpenAPI test |
| M6 | CLI                     | Done   | `dicelab roll`, `distribution`, `validate` |
| M7 | Package + ship          | Mostly | Dockerfile and README chart are in; no tagged release yet |

## Definition of done

1. `4d6dl1` PMF sums to 1 and its mean matches a simulation: tested, but the
   simulation is 50,000 seeded rolls rather than the 1e6 the spec mentions.
2. Seeded `/roll` is deterministic and reports kept and dropped dice: tested.
3. `/docs` renders the typed API: tested (`/docs` and `/openapi.json` return 200).
4. ruff, `mypy --strict` and pytest (with Hypothesis) are green in CI.
5. The engine runs from the CLI with no server: tested.

## Recent changes

- 2027-01-01: a distribution table now has a step as well as an offset, so a
  product whose totals share a step stores one entry per total.
  `1d6 * 1000000` (refused since 2026-12-30 as five million outcomes) answers
  with six, and `1d6 * 1000000 + 1d6 * 1000000` with eleven. The `cdf` of such
  a product lists only the totals on its step (`2d6 * 2` gives 4, 6, ..., 24
  instead of every number from 4 to 24); every other response is unchanged
  (20 expressions compared byte for byte against main). See CHANGELOG.md.
- 2026-12-26: added the project dossier (docs/dossier/: dossier.md, a 9-page
  PDF, two Mermaid diagrams and build.sh), with real CLI and API output. The
  README now links it and names the request field `ladder` correctly (it said
  `successLadder`, which is only the name in the echoed `systemRules`).
- 2026-12-25: structured logging now covers the server's own output. Uvicorn
  configures its loggers before importing the app, so the old JSON format
  never applied to them and a real run printed plain text; the format was
  also a template that broke on quotes. Every line is now one JSON object
  (built with `json.dumps`), and access lines carry method, path and status
  as fields. A test runs a real uvicorn process and parses every line. See
  CHANGELOG.md.
- 2026-12-21: advantage or disadvantage on a success pool (`1d20>=10 adv`,
  `1d20adv>=10`, `1d20<=5 dis`) is now a parse error, the same as keep/drop
  with a pool. It used to count successes on both dice, so one d20 with
  advantage could score 2 (`/distribution` mean 1.1). `/roll` and
  `/distribution` answer 422, `/validate` reports it as invalid and the CLI
  exits 1. See CHANGELOG.md.
- 2026-12-30: requests have limits. Parsing refuses an expression over 1,000
  characters, nested more than 50 levels, with more than 200 operators, more
  than 10,000 dice or a die over 1,000,000 sides, and the distribution engine
  checks the size and cost of each step before running it. Every case answers
  422 (exit 1 in the CLI) instead of a 500 from Python's recursion limit or a
  worker tied up for 20 s or more (`1000d1000`, `1000d6kh3`). See the README's
  Limits section and CHANGELOG.md.
- 2026-12-15: `adv`/`dis` written straight after a die is a term postfix, as
  the design spec says, so the echoed form of trailing advantage
  (`1d20adv + 5`) parses back. Advantage on more than one die (`2d20 adv`) is
  now a parse error instead of a 500. See CHANGELOG.md.
- 2026-12-10: a die with zero sides (`1d0`, `0d0`, `2d0+1`, `1d0!` and so
  on) is now a parse error. `/roll` and `/distribution` answer 422 instead
  of 500, `/validate` reports it as invalid, and the CLI prints "Invalid
  expression" and exits 1 instead of a traceback. See CHANGELOG.md.
- 2026-11-09: the exact distribution of a term with no dice is a total of 0,
  as the roll engine already gave, instead of the distribution of one die
  (`0d6` reported mean 3.5). A new property test checks that every seeded
  roll total is an outcome in the distribution. See CHANGELOG.md.
- 2026-11-08: `unparse` keeps the parentheses a tree needs, so the
  `expression` echoed by `/roll` and `/distribution` and `normalized` from
  `/validate` parse back to the expression that was sent. See CHANGELOG.md.
- 2026-10-06: keep/drop now behaves the same in the roll and distribution
  engines (one shared implementation). See CHANGELOG.md.

## Known issues

- The limits bound the work per request, not the number of requests. The
  slowest request still allowed is a sampled distribution near the 100-dice
  limit (`100d6kh3` takes about 4.5 s), and a long sum of large terms can run
  for about 1.6 s before it is refused. There is still no rate limiting.
- A sum that mixes steps far apart is still refused: `1d6 * 1000000 + 1d6`
  has 36 outcomes, but on a step of 1 its table spans five million totals.
  A fully sparse table would lift that. (`1d6 * 1000000` on its own was fixed
  on 2027-01-01.)

Advantage on a success pool (which counted both dice) was
fixed on 2026-12-21 by refusing the combination. Defining pools with advantage
(one die rolled twice, success if the kept die meets the threshold, mean
0.7975 for `1d20>=10 adv`) would be a separate feature.

## Next

- Tag a first release (M7).
- Stretch goals from the spec: a `compare` endpoint, distribution caching,
  publishing the engine to PyPI.
