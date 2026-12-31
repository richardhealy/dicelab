# DiceLab

A dice-notation service that both **rolls** and **reasons**: parse a dice DSL,
simulate seeded rolls, and compute the *exact* probability distribution of any
expression, behind a fully typed, self-documenting API.

## Why Python

- **A parser/evaluator reads cleanly.** The dice DSL (`2d6kh1`, `4d6dl1`,
  `1d20+5 adv`, `6d10>=7`, exploding `3d6!`) is a small language; the tree-walking
  evaluator is compact and explicit.
- **Exact probability is convolution + combinatorics.** NumPy makes the analytic
  distribution (not sampling) fast and clear.
- **FastAPI is the API story.** Pydantic v2 models, automatic OpenAPI docs, and
  precise validation out of the box.

## The distribution of `4d6dl1`

![4d6dl1 distribution](docs/4d6dl1.png)

## Quickstart

```bash
uv sync
uv run uvicorn dicelab.api.app:app --reload   # API + Swagger at /docs
uv run dicelab roll 4d6dl1 --seed 42          # CLI, no server needed
uv run dicelab distribution 2d6
```

## Supported notation

`NdM`, keep/drop highest/lowest (`kh`/`kl`/`dh`/`dl`), `+ - *` and parentheses,
advantage/disadvantage (`adv`/`dis`), exploding (`!`), reroll-once (`rX`), and
success pools (`>=`/`<=`).

`adv`/`dis` roll one die twice and keep the higher or lower. Written straight
after the die it belongs to that term, so `1d20adv + 5` works and so does
`1d20adv + 1d4`. After a space at the end of the expression it applies to the
expression's only dice term, so `1d20+5 adv` means the same as `1d20adv + 5`
(and is echoed back in that form), while `1d6 + 1d8 adv` is an error. Either way
it needs a single die: `2d20 adv` is an error.

A success pool (`>=`/`<=`) counts every die in its term, so it cannot be combined
with keep/drop or with `adv`/`dis` (which keeps one of two dice): `6d10kh3>=7` and
`1d20>=10 adv` are errors. Pools and advantage can still sit in different terms,
as in `1d20adv + 1d6>=4`.

Keep/drop modifiers apply left to right, each to the dice the previous one kept,
so `4d6kh3kl1` is the lowest of the three highest dice. `kh0` keeps nothing,
`dh0` drops nothing, and a count larger than the pool keeps or drops all of it.
Rolls and exact distributions share this one implementation, so they always agree.

## Limits

Every route and the CLI refuse an expression that is too big to handle safely,
with a 422 (or exit code 1) and a message that names the limit:

| Limit | Value |
|---|---|
| Expression length | 1,000 characters |
| Nesting (parentheses or unary minus) | 50 levels |
| Binary operators (`+ - *`) | 200 |
| Dice rolled, across all terms | 10,000 |
| Sides on one die | 1,000,000 |

Rolling within those limits is always cheap. A distribution can cost far more, so
`/distribution` and `dicelab distribution` also check each step before running it
and refuse one that would need a table of more than 1,000,000 outcomes, take more than about
1e10 multiply-adds in a convolution (about a second; `100d1000` is 5e9 and allowed,
`1000d1000` is 5e11 and refused), pair up more than 2,000,000 outcomes in a product,
or fall back to sampling with more than 100 dice. So `1000d1000` still rolls but
has no distribution. A table has one entry per possible total on its step, so
`1d6 * 1000000` is six entries a million apart and is answered, while
`1d6 * 1000000 + 1d6` needs every whole number over five million and is refused.
The `cdf` lists the totals on that step, so for `2d6 * 2` it has 4, 6, ..., 24.
The values live in `src/dicelab/constants.py`.

Project status and known issues are in [PROGRESS.md](PROGRESS.md); changes are in
[CHANGELOG.md](CHANGELOG.md). How it works and why it is built this way, with real
output and the known limits, is in the project dossier:
[docs/dossier/dicelab-dossier.pdf](docs/dossier/dicelab-dossier.pdf) (source in
[docs/dossier/dossier.md](docs/dossier/dossier.md), rebuilt with `docs/dossier/build.sh`).

## Endpoints

| Method | Path            | Purpose                                                   |
|--------|-----------------|-----------------------------------------------------------|
| POST   | `/roll`         | Seeded roll → deterministic kept/dropped dice and total   |
| POST   | `/distribution` | Exact PMF/CDF/mean/variance/percentiles (`method` field)  |
| POST   | `/validate`     | Parse only → AST or a structured error                    |
| GET    | `/healthz`      | Liveness                                                  |

Rolls and distributions accept an optional `ladder` (a list of rungs, each a comparison,
a threshold and an outcome name, plus a default) that maps a result to an `outcome`
(e.g. botch / success / critical), so dice-pool expressions report a verdict rather than
just a count. `/distribution` also returns the probability of each outcome, and both
echo the ladder back as `systemRules.successLadder`.

## Development

```bash
uv run pytest
uv run ruff check . && uv run ruff format --check .
uv run mypy
uv run python scripts/render_chart.py   # regenerate docs/4d6dl1.png
```

## Logging

The server writes one JSON object per line to stderr, for its own messages and
for uvicorn's. Access lines carry the request as fields:

```json
{"level": "INFO", "logger": "uvicorn.access", "msg": "127.0.0.1:54166 - \"POST /roll HTTP/1.1\" 200", "client": "127.0.0.1:54166", "method": "POST", "path": "/roll", "httpVersion": "1.1", "status": 200}
```

## Docker

```bash
docker build -t dicelab .
docker run --rm -p 8000:8000 dicelab
```
