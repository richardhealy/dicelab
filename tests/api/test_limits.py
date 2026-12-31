"""Request limits: oversized expressions are a 422, never a 500 or a stalled worker."""

import time

import pytest
from fastapi.testclient import TestClient

from dicelab.api.app import create_app
from dicelab.constants import (
    MAX_DICE,
    MAX_EXPRESSION_LENGTH,
    MAX_NESTING_DEPTH,
    MAX_OPERATORS,
    MAX_SIDES,
)

client = TestClient(create_app(), raise_server_exceptions=False)

# Each of these used to reach Python's recursion limit (a 500).
TOO_DEEP = {
    "parentheses": "(" * 400 + "1" + ")" * 400,
    "unary minus": "-" * 900 + "1",
    "operator chain": "1" + "+1" * 499,
}

OVER_PARSE_LIMITS = {
    "length": "1" * (MAX_EXPRESSION_LENGTH + 1),
    "nesting": "(" * (MAX_NESTING_DEPTH + 1) + "1" + ")" * (MAX_NESTING_DEPTH + 1),
    "operators": "1" + "+1" * (MAX_OPERATORS + 1),
    "dice": f"{MAX_DICE + 1}d6",
    "dice across terms": f"{MAX_DICE}d6 + 1d6",
    "sides": f"1d{MAX_SIDES + 1}",
}

AT_PARSE_LIMITS = {
    "length": "1" + " " * (MAX_EXPRESSION_LENGTH - 1),
    "nesting": "(" * MAX_NESTING_DEPTH + "1d6" + ")" * MAX_NESTING_DEPTH,
    "operators": "1d6" + "+1" * MAX_OPERATORS,
    "dice": f"{MAX_DICE}d6",
    "dice across terms": f"{MAX_DICE // 2}d6 + {MAX_DICE // 2}d6",
    "sides": f"1d{MAX_SIDES}",
}

# Each of these parses but took 20 s or more (or would allocate gigabytes)
# in /distribution before the engine checked size and cost first.
OVER_DISTRIBUTION_LIMITS = {
    "convolution work": "1000d1000",
    "sum of big dice": "1d1000000 + 1d1000000",
    "exploding big die": "1d1000000!",
    "product range": "1d6 * 1000000 + 1d6",
    "product pairs": "1d100 * 1d100 * 1d100 * 1d100",
    "sampled dice": "1000d6kh3",
}


@pytest.mark.parametrize("expr", TOO_DEEP.values(), ids=TOO_DEEP.keys())
@pytest.mark.parametrize("path", ["/roll", "/distribution"])
def test_deep_expression_is_422_not_500(path: str, expr: str) -> None:
    resp = client.post(path, json={"expression": expr})
    assert resp.status_code == 422


@pytest.mark.parametrize("expr", TOO_DEEP.values(), ids=TOO_DEEP.keys())
def test_validate_reports_deep_expression(expr: str) -> None:
    resp = client.post("/validate", json={"expression": expr})
    assert resp.status_code == 200
    assert resp.json()["valid"] is False


@pytest.mark.parametrize("expr", OVER_PARSE_LIMITS.values(), ids=OVER_PARSE_LIMITS.keys())
@pytest.mark.parametrize("path", ["/roll", "/distribution"])
def test_over_parse_limit_is_422(path: str, expr: str) -> None:
    resp = client.post(path, json={"expression": expr})
    assert resp.status_code == 422
    detail = resp.json()["detail"]
    assert any(word in detail for word in ("at most", "more than", "limit"))


@pytest.mark.parametrize("expr", OVER_PARSE_LIMITS.values(), ids=OVER_PARSE_LIMITS.keys())
def test_validate_reports_parse_limit(expr: str) -> None:
    body = client.post("/validate", json={"expression": expr}).json()
    assert body["valid"] is False
    assert body["error"]


@pytest.mark.parametrize("expr", AT_PARSE_LIMITS.values(), ids=AT_PARSE_LIMITS.keys())
def test_at_parse_limit_still_rolls(expr: str) -> None:
    resp = client.post("/roll", json={"expression": expr, "seed": 1})
    assert resp.status_code == 200


@pytest.mark.parametrize("expr", OVER_DISTRIBUTION_LIMITS.values(), ids=OVER_DISTRIBUTION_LIMITS)
def test_over_distribution_limit_is_422_and_quick(expr: str) -> None:
    start = time.perf_counter()
    resp = client.post("/distribution", json={"expression": expr})
    elapsed = time.perf_counter() - start
    assert resp.status_code == 422
    assert resp.json()["detail"].startswith("Distribution too")
    # The checks run before the expensive step; refusals take milliseconds.
    # The bound is loose so a slow CI runner does not make this flaky.
    assert elapsed < 5.0


@pytest.mark.parametrize("expr", OVER_DISTRIBUTION_LIMITS.values(), ids=OVER_DISTRIBUTION_LIMITS)
def test_over_distribution_limit_still_rolls(expr: str) -> None:
    resp = client.post("/roll", json={"expression": expr, "seed": 7})
    assert resp.status_code == 200


@pytest.mark.parametrize("expr", ["4000d6", "100d100", "1d1000 * 1d1000", "20d6kh3"])
def test_large_but_allowed_distributions_still_compute(expr: str) -> None:
    resp = client.post("/distribution", json={"expression": expr})
    assert resp.status_code == 200
    assert resp.json()["method"] == "exact"


def test_sampled_distribution_within_dice_limit_still_computes() -> None:
    resp = client.post("/distribution", json={"expression": "10d20kh3"})
    assert resp.status_code == 200
    assert resp.json()["method"] == "sampled"
