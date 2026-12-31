---
pagetitle: "dicelab: project dossier"
lang: en-GB
---

```{=html}
<section class="title-page">
  <p class="kicker">Project dossier</p>
  <h1 class="doc-title">dicelab</h1>
  <p class="one-liner">A dice-notation service that both rolls and reasons: it parses a small dice language, makes seeded, reproducible rolls and computes the exact probability distribution of any expression, behind a typed, self-documenting HTTP API and a command-line tool.</p>
  <div class="byline">
    <img class="avatar" src="assets/author.jpg" alt="Richard Fernandez">
    <div>
      <p class="author">Richard Fernandez</p>
      <p class="date">1 January 2027</p>
    </div>
  </div>
  <p class="stack-line">Python 3.12 · FastAPI · Pydantic v2 · NumPy · Typer + Rich · uv · Hypothesis</p>
</section>
```

## 1. Summary

dicelab takes dice notation such as `4d6dl1`, `1d20+5 adv` or `6d10>=7` and does two things with it. It rolls the expression with a seed, so the same request always gives the same dice and reports which dice were kept and which were dropped. And it computes the expression's full probability distribution (probability of each total, cumulative probabilities, mean, variance and percentiles) by calculation rather than by simulation. A result can also be mapped to a named outcome such as "failure", "success" or "critical" through a success ladder.

It is for anyone building a tabletop or game tool who needs dice rolls they can reproduce in a test and odds they can show a player. The engine is plain Python with no web framework in it; a FastAPI service (`/roll`, `/distribution`, `/validate`, `/healthz`) and a Typer command-line tool are thin layers over it. The repository is about 1,480 lines of source and 1,440 lines of tests (307 tests).

## 2. The problem

A game designer is deciding how much advantage should be worth. A player needs 15 or more to succeed and 20 or more for a critical. Is rolling a d20 twice and keeping the higher die better or worse than a flat bonus, and by how much? A roller that just produces a number cannot answer that. Rolling it ten thousand times gets close, but the answer wobbles from run to run and a designer cannot quote it as fact.

Real tools run into a few more problems:

- **Rolls that cannot be replayed.** A bug report that says "the player rolled 2 and the game said success" is hard to chase if the roll cannot be repeated. A seeded roll that reports every die, kept or dropped, can be.
- **Two engines that disagree.** If the code that rolls dice and the code that computes odds implement "keep the highest three" separately, they drift apart. The odds screen then describes a game that the roller does not play.
- **Loose notation.** Dice languages have awkward corners: `1d0`, `2d20 adv`, keep/drop combined with a success count, a modifier that belongs to one die or to the whole expression. Without firm rules these produce server errors or quietly wrong answers.
- **A verdict, not just a number.** Games care about outcomes (botch, success, critical), so the result needs to say which band it fell in, and the odds need to be given per band.

## 3. The approach

The service is a pure function of its input: no database, no sessions, nothing remembered between requests. The parts are:

1. **One parser, one typed tree.** A hand-written lexer and recursive-descent parser turn notation into a tree of dataclasses (`Constant`, `DiceTerm`, `BinOp`, `UnaryOp`, with modifiers on each dice term). The parser enforces the rules about which combinations make sense, so the engines only ever see valid trees, and invalid input is a structured error rather than a crash.
2. **Desugar before evaluating.** Advantage and disadvantage are rewritten as "roll two, keep the highest (or lowest) one" before either engine runs, so neither engine needs special cases for them.
3. **Two engines, shared pieces.** The roll engine walks the tree with a seeded `random.Random`. The distribution engine walks the same tree with probability tables. Keep/drop selection lives in one module that both call, so they cannot disagree.
4. **Exact first, sampled when it has to.** Distributions are calculated with NumPy convolution and combinatorics. Where exact enumeration would be too large (keep/drop on many dice with many sides), the engine falls back to sampling and says so in a `method: "sampled"` field.
5. **Thin adapters.** FastAPI and the CLI only parse input, call the engine and format the answer. Results are Pydantic models that serialise to camelCase JSON, so the API's OpenAPI schema and the `/docs` page come from the same types the engine returns.

### Alternatives considered

| Option | Why it was not chosen |
|---|---|
| Simulation only (roll many times and count) | Simple and handles anything, but noisy and slow to converge on tail probabilities. It is kept as the fallback for cases exact calculation cannot handle, and the response says when it was used. |
| A parser generator (Lark, PLY) | The grammar is small: numbers, `d`, a handful of modifiers and four operators. A recursive-descent parser of about 210 lines gives exact control over error messages and positions without an extra dependency. |
| Exact rational arithmetic (`fractions.Fraction`) | Truly exact, but much slower on large convolutions and awkward to send as JSON. NumPy floats keep the sums at 1 to within about 1e-9, which the tests check. |
| A hosted calculator such as AnyDice | Good for one-off questions, but it is a separate language and a web page, not a typed API a game can call, and it does not roll. |
| Separate roll and odds implementations | The obvious way to start, and the cause of one of the first bugs fixed here (keep/drop behaved differently in the two engines). They now share one implementation. |

## 4. How it works

### Component map

The package is split into `dsl/` (text to tree), `engine/` (tree to answers) and the adapters. Neither `dsl/` nor `engine/` imports FastAPI; `engine/result.py` uses Pydantic for its result models so the API can return them as they are.

| Area | Where it lives | Main pieces |
|---|---|---|
| Notation | `src/dicelab/dsl/` | `lexer.py` (`tokenize`), `parser.py` (`parse`, `ParseError`, combination rules), `ast.py` (node dataclasses, `unparse`, `ast_to_dict`), `normalize.py` (advantage as keep-one-of-two) |
| Rolling | `src/dicelab/engine/roll.py` | `roll(node, seed, ladder)`: seeded evaluation, kept and dropped dice per term |
| Distributions | `src/dicelab/engine/distribution.py` | `Distribution` (offset plus NumPy array), `distribute(...)`, keep/drop enumeration, sampling fallback |
| Shared rules | `src/dicelab/engine/keepdrop.py`, `engine/result.py` | `kept_indices`, `RollResult`, `DistributionResult`, `SuccessLadder`, `derive_outcome` |
| HTTP API | `src/dicelab/api/` | `routes.py`, `models.py`, `app.py` (`create_app`), `logging.py` (JSON log lines, uvicorn's included) |
| Command line | `src/dicelab/cli.py` | `dicelab roll`, `dicelab distribution`, `dicelab validate` |

![Modules and their main imports. The distribution engine calls the roll engine only for its sampling fallback.](diagrams/components.png){width=100%}

### From text to tree

`tokenize` turns the string into tokens with positions, and `parse` builds the tree. The parser is where the notation's rules live:

- A die needs at least one side, so `1d0` is a parse error (HTTP 422), not a crash.
- `adv`/`dis` needs exactly one die. Written straight after a die (`1d20adv + 5`) it belongs to that term; after a space at the end (`1d20+5 adv`) it applies to the expression's only dice term, and is an error if there is more than one.
- A success pool (`>=`, `<=`) counts every die in its term, so it cannot be combined with keep/drop or with advantage, which keep a subset.
- Keep/drop modifiers apply left to right, each to the dice the previous one kept, and the count is clamped (`kh0` keeps nothing; a count larger than the pool keeps or drops all of it).
- Size limits (values in `constants.py`): at most 1,000 characters, 50 levels of parentheses or unary minus, 200 binary operators, 10,000 dice across the expression and 1,000,000 sides on a die. Every later step walks the tree recursively, so the nesting and operator caps keep it well inside Python's recursion limit; without them 400 nested parentheses or a chain of 499 additions answered 500.

`unparse` prints a tree back as notation, keeping exactly the parentheses the tree needs. The API echoes that form, and a round-trip property test checks that it parses back to the same tree.

### Computing a distribution

![How `distribute()` handles each kind of node.](diagrams/distribution.png){width=62%}

A `Distribution` is an integer offset, a step and a NumPy array of probabilities, one per total on that step (`offset`, `offset + step`, and so on). Dice give a step of 1; a product can give a larger one, so `1d6 * 1000000` is a table of six entries one million apart rather than five million entries that are mostly zero. For each dice term the engine first builds the single-die table: a reroll-once modifier moves the rerolled faces' share evenly across all faces, and an exploding die adds the chain of maximum faces until the remaining probability falls below 1e-12. Then:

- **No modifier:** the single-die table is convolved with itself once per die, starting from "no dice, total 0" so that `0d6` is 0, as it rolls.
- **Success pool:** each die hits with probability *p*, so the count of hits is binomial.
- **Keep/drop:** the engine enumerates every sorted combination of faces (multisets, not ordered rolls), weights each by the number of orderings that produce it, and applies the shared `kept_indices`. If there would be more than 200,000 combinations it raises internally and the whole expression is sampled instead: 100,000 rolls with seeds 0 to 99,999, reported as `method: "sampled"`.

Addition is a convolution, subtraction a convolution with the right-hand side reversed, and multiplication combines every pair of outcomes and stores the result on the largest step that reaches all of them. Two tables on different steps are spread onto their greatest common step before they are added, so `1d6 * 1000000 + 1d6 * 1000000` stays on a step of one million while `1d6 * 1000000 + 1d6` falls back to a step of 1.

Before each of those steps the engine works out how big the result will be and how much arithmetic it needs, and raises `DistributionTooLarge` (a 422) if the table would need more than 1,000,000 entries, take more than 1e10 multiply-adds in a convolution (about a second here), pair up more than 2,000,000 outcomes in a product, or sample an expression with more than 100 dice. Building a term's table one die at a time costs about *f*² × *n*²/2 multiply-adds for *n* dice of *f* faces, so `100d1000` (5e9) is computed and `1000d1000` (5e11) is refused before any work is done. An exploding die's range is worked out from the same arithmetic as its table, so `1d1000000!` is refused without building three million entries.

The final table gives the mean, variance, standard deviation, cumulative distribution, requested percentiles and, if a ladder was sent, the probability of each outcome.

### Rolling

`roll()` desugars the tree, then walks it with `random.Random(seed)`. Each dice term records its faces, kept dice, dropped dice and value; for a success pool the "kept" dice are the hits and the value is their count. The total is then passed through the success ladder: rungs are checked in order and the first match names the outcome, otherwise the ladder's default.

## 5. Key decisions and trade-offs

- **Refuse ambiguous combinations rather than guess.** `1d20>=10 adv` used to count successes on both dice, so one d20 with advantage could score 2. It is now a parse error, as keep/drop on a pool already was. The cost is a 422 for an expression some users might expect to work; defining it (success if the kept die meets the threshold) is left as a possible feature.
- **Whitespace decides where advantage applies.** `1d6 + 1d8adv` gives the d8 advantage, while `1d6 + 1d8 adv` is an error because the trailing form needs a single dice term. This keeps the echoed form (`1d20adv + 5`) parseable, at the price of a rule users have to learn.
- **Floats, not fractions.** Probabilities are float64, so an answer can read `0.20249999999999996` rather than `0.2025`. Clients that display odds should round.
- **"Exact" has two small asterisks.** An exploding die's tail is cut off at 1e-12 of probability, yet the result still says `exact`. And the roll engine stops an explosion chain after 100 extra dice (`MAX_EXPLODE_DEPTH`), a cap the distribution does not model. Both effects are far below anything a game would notice.
- **Sampling is honest but slower.** The fallback is clearly labelled, but 100,000 rolls take seconds: on this Mac `dicelab distribution 20d20kh1` took 2.0 s against 0.3 s for the exact `10d6kh3`.
- **Limit the cost of a step, not the request's wall time.** The distribution checks estimate size and arithmetic before each step instead of running under a timeout, so a refused request costs milliseconds and needs no thread or process to cancel. The costs: the thresholds are tuned to one laptop, a long sum of large terms is refused only once the running total gets too big (about 1.6 s of work first), and a sampled distribution just under the 100-dice limit still takes about 4.5 s. Because a table is dense on its step, a sum that mixes steps far apart is refused although its answer is small: `1d6 * 1000000 + 1d6` has 36 outcomes but needs a step of 1 over five million totals.
- **No state, no cache.** Every request is computed from scratch. That keeps the service simple and easy to reason about; caching repeated expressions is a listed stretch goal.
- **Structured logs.** Every log line, uvicorn's access lines included, is one JSON object, built with `json.dumps` so quotes in a request line cannot break it. Access lines carry method, path and status as fields.

## 6. In use

Everything below was run against the code in this repository on 26 December 2026, apart from the size-limit examples, which were run on 30 December 2026, and the product example, run on 1 January 2027.

A seeded roll from the command line, with no server:

```
$ uv run dicelab roll 4d6dl1 --seed 42
     Roll: 4d6dl1
┏━━━━━━━━━━━┳━━━━━━━━━┓
┃ Kept      ┃ Dropped ┃
┡━━━━━━━━━━━╇━━━━━━━━━┩
│ [6, 1, 6] │ [1]     │
└───────────┴─────────┘
Total: 13
```

The exact distribution of the same expression (the classic "roll four, drop the lowest" for ability scores):

```
$ uv run dicelab distribution 4d6dl1
4d6dl1  (method: exact)
mean=12.2446  stddev=2.8468
   3 █  0.08%
   4 █  0.31%
   5 ██  0.77%
   6 █████  1.62%
   7 █████████  2.93%
   8 ██████████████  4.78%
   9 █████████████████████  7.02%
  10 ████████████████████████████  9.41%
  11 ██████████████████████████████████ 11.42%
  12 ███████████████████████████████████████ 12.89%
  13 ████████████████████████████████████████ 13.27%
  14 █████████████████████████████████████ 12.35%
  15 ██████████████████████████████ 10.11%
  16 ██████████████████████  7.25%
  17 █████████████  4.17%
  18 █████  1.62%
```

The designer's question from section 2, through the HTTP API with a success ladder (15 or more is a success, 20 or more a critical). `POST /roll` with `{"expression": "1d20adv + 5", "seed": 7, "ladder": {...}}` answered 200 with (ladder echo trimmed):

```json
{
 "expression": "1d20adv + 5",
 "total": 16,
 "keptRolls": [11],
 "droppedRolls": [5],
 "rolls": [{"notation": "2d20kh1", "faces": [11, 5], "kept": [11],
            "dropped": [5], "value": 11}],
 "seed": 7,
 "outcome": "success"
}
```

`POST /distribution` with the same ladder gave the odds, with and without advantage:

| Expression | Method | Mean | Failure | Success | Critical |
|---|---|---|---|---|---|
| `1d20 + 5` | exact | 15.5 | 45.0% | 25.0% | 30.0% |
| `1d20adv + 5` | exact | 18.825 | 20.25% | 28.75% | 51.0% |

So advantage lifts the chance of 15 or more from 55% to 79.75% and makes a critical more likely than not. The percentiles for the advantage roll were 10, 16, 20, 23 and 25 at the 5th, 25th, 50th, 75th and 95th.

Invalid input is reported, not crashed on:

```
$ uv run dicelab validate "6d10kh3>=7"
Invalid expression: Success pools (>=, <=) cannot be combined with keep/drop
(exit code 1)

POST /validate {"expression": "2d20 adv"}
200 {"valid": false, "normalized": null, "ast": null,
     "error": "'adv'/'dis' applies to a single die, got 2d20"}

POST /roll {"expression": "1d0"}
422 {"detail": "A die needs at least one side, got d0 at position 2"}
```

Requests over the size limits are refused with the limit in the message. `1000d1000` still rolls (a total of 509,286 with seed 3) but has no distribution:

```
POST /distribution {"expression": "1000d1000"}
422 {"detail": "Distribution too costly: 1000d1000 needs about 5.0e+11
     multiply-adds; the limit is 1.0e+10"}

POST /roll {"expression": "10001d6"}
422 {"detail": "An expression rolls at most 10000 dice, got 10001 by position 5"}

POST /distribution {"expression": "1000d6kh3"}
422 {"detail": "Distribution too costly: this expression is too large to compute
     exactly, and sampling would roll all 1000 of its dice 100,000 times;
     sampling is limited to 100 dice"}

$ uv run dicelab distribution 1000d1000
Too large: Distribution too costly: 1000d1000 needs about 5.0e+11 multiply-adds;
the limit is 1.0e+10
(exit code 1)
```

A product whose outcomes share a step keeps a table of one entry per outcome, so this one answers at once (on `main` before 1 January 2027 it was refused as five million outcomes):

```
$ uv run dicelab distribution "1d6 * 1000000"
1d6 * 1000000  (method: exact)
mean=3500000.0000  stddev=1707825.1277
1000000 ████████████████████████████████████████ 16.67%
2000000 ████████████████████████████████████████ 16.67%
3000000 ████████████████████████████████████████ 16.67%
4000000 ████████████████████████████████████████ 16.67%
5000000 ████████████████████████████████████████ 16.67%
6000000 ████████████████████████████████████████ 16.67%
```

Some timings from the command line (wall clock, including Python start-up of about 0.3 s): `10d6kh3` exact in 0.31 s, `1000d6` exact in 0.55 s, `4000d6` exact in 0.88 s, and `20d20kh1` sampled in 2.03 s.

## 7. Quality

The suite has **307 tests, all passing** in about 7 seconds: 138 for the HTTP API, 61 for the notation layer, 99 for the engines and 9 for the CLI and smoke checks. `ruff check`, `ruff format --check` and `mypy --strict` are clean, and GitHub Actions runs all four on every push and pull request; the latest run on `main` passed.

What the tests pin down:

- **Property tests with Hypothesis** in three files: generated expressions have probabilities that sum to 1; generated keep/drop terms have the same distribution as a brute-force count over every possible roll; every seeded roll total is an outcome the distribution allows; and parsing, printing and parsing again gives the same tree, including trees that need parentheses.
- **Rolls agree with distributions.** The analytic mean of `4d6dl1` must match the mean of 50,000 seeded rolls, and edge cases of keep/drop (`kh0`, counts larger than the pool, chained modifiers) must give the same kept dice in both engines.
- **Each fixed bug has a regression test:** keep/drop behaving differently in the two engines, lost parentheses in the echo, `0d6` reporting a mean of 3.5, zero-sided dice causing a 500, advantage written after a die failing to parse, advantage on a pool counting two dice, the server's logs not being JSON, oversized requests causing a 500 or a stalled worker, and `1d6 * 1000000` being refused. Products on a step are also checked against a brute-force count over every roll for ten small expressions that mix steps, differences, negation and success pools. The limit tests check each limit just over (refused, and refused within 5 s) and at its value (still served), and that the exploding-die range estimate matches the table the engine builds. The logging test starts a real uvicorn process and parses every line it writes.
- **The API contract:** an OpenAPI test checks that `/openapi.json` and `/docs` are served, and request and response shapes are checked per route.

Against the design spec's definition of done: the PMF of `4d6dl1` sums to 1 and its mean matches a simulation (with 50,000 rolls rather than the million the spec names); seeded `/roll` is deterministic and reports kept and dropped dice; `/docs` renders the typed API; ruff, mypy and pytest with Hypothesis are green in CI; and the engine runs from the CLI with no server. Milestones M0 to M6 are done. M7 (package and ship) has its Dockerfile and README chart but no tagged release.

## 8. Status and limits

**Works today.** The full notation (`NdM`, keep/drop highest and lowest, `+ - *` and parentheses, advantage and disadvantage, exploding dice, reroll-once, success pools), seeded rolls, exact distributions with a labelled sampling fallback, success ladders and outcome probabilities, the HTTP API with OpenAPI docs, the CLI, size limits with a clear 422, JSON logging and a multi-stage Docker image.

**Not done yet, and known limits.**

- The size limits bound the work in one request (at most about 4.5 s, for a sampled distribution near the 100-dice limit), not the number of requests: there is no authentication or rate limiting.
- A sum that mixes steps far apart is refused because each table is dense on its step (`1d6 * 1000000 + 1d6`). A fully sparse table would lift that.
- Exploding dice are cut off at 1e-12 of probability in distributions and after 100 extra dice in rolls (section 5).
- Advantage on a success pool is refused rather than defined.
- Reroll is once only, on the listed faces; there is no "reroll until" form.
- No tagged release, no PyPI package, no `compare` endpoint and no caching (the last three are stretch goals in the spec).

**Next steps.** Tag a first release to close M7; then the stretch goals, starting with a `compare` endpoint that puts two distributions side by side (the advantage table above, as one call).

## 9. Stack and links

**Built with:** Python 3.12, FastAPI 0.138, Pydantic 2.13, NumPy 2.5, Typer 0.26 and Rich 15 for the CLI, uvicorn 0.49. Managed with uv (`uv.lock` committed). Development: pytest 9, Hypothesis 6, ruff 0.15, mypy 2.1 in strict mode, pre-commit, GitHub Actions.

**In the repository:**

- `README.md`: overview, notation rules, quickstart, limits, endpoints and the `4d6dl1` chart
- `PROGRESS.md`: milestone status, definition of done and known issues
- `CHANGELOG.md`: dated changes
- `Dockerfile`: multi-stage, uv-based image serving the API on port 8000
- `scripts/render_chart.py`: regenerates `docs/4d6dl1.png`
- `docs/dossier/`: this document's source, diagrams and build script (`build.sh`)
