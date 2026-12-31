"""Engine-wide tuning constants."""

EXPLODE_EPSILON: float = 1e-12
MAX_EXPLODE_DEPTH: int = 100
DEFAULT_PERCENTILES: tuple[int, ...] = (5, 25, 50, 75, 95)

# Request limits. Parse limits apply to every route and the CLI; the
# distribution limits apply only when computing a distribution.
MAX_EXPRESSION_LENGTH: int = 1000
MAX_NESTING_DEPTH: int = 50
# Binary operators (+, -, *) per expression. Tree walks recurse once per
# operator, and a flat chain of about 450 hits Python's recursion limit.
MAX_OPERATORS: int = 200
# Dice one expression may roll, across all its terms (bounds roll time and
# the size of a roll response).
MAX_DICE: int = 10_000
MAX_SIDES: int = 1_000_000
# Most entries a distribution table may hold (1d1000000 is exactly this). A
# table has one entry per possible total on its step, so 1d6 * 1000000 needs
# six while 1d6 * 1000000 + 1d6 needs one per integer, over five million.
MAX_DISTRIBUTION_OUTCOMES: int = 1_000_000
# Multiply-adds one convolution may take; 1e10 is about a second on a laptop.
MAX_CONVOLUTION_WORK: int = 10_000_000_000
# Outcome pairs one product (*) may combine, in a Python loop.
MAX_PRODUCT_PAIRS: int = 2_000_000
# Dice in an expression whose distribution falls back to sampling (each
# sample rolls them all; 100d6kh3 takes about 4.5 s).
MAX_SAMPLED_DICE: int = 100
