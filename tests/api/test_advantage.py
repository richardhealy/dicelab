"""adv/dis: the echoed expression parses back, and misuse is a 422, not a 500."""

import pytest
from fastapi.testclient import TestClient

from dicelab.api.app import create_app

client = TestClient(create_app(), raise_server_exceptions=False)

TRAILING = ["1d20+5 adv", "1d20 - 1 dis", "2 * 1d20 + 3 adv", "-1d20 adv"]


@pytest.mark.parametrize("expression", TRAILING)
def test_roll_echo_of_trailing_advantage_rolls_the_same(expression: str) -> None:
    first = client.post("/roll", json={"expression": expression, "seed": 11})
    assert first.status_code == 200
    again = client.post("/roll", json={"expression": first.json()["expression"], "seed": 11})
    assert again.status_code == 200
    assert again.json()["total"] == first.json()["total"]
    assert again.json()["expression"] == first.json()["expression"]


@pytest.mark.parametrize("expression", TRAILING)
def test_distribution_echo_of_trailing_advantage_matches(expression: str) -> None:
    first = client.post("/distribution", json={"expression": expression})
    assert first.status_code == 200
    again = client.post("/distribution", json={"expression": first.json()["expression"]})
    assert again.status_code == 200
    assert again.json()["pmf"] == first.json()["pmf"]


@pytest.mark.parametrize("expression", TRAILING)
def test_validate_normalized_of_trailing_advantage_is_valid(expression: str) -> None:
    first = client.post("/validate", json={"expression": expression}).json()
    again = client.post("/validate", json={"expression": first["normalized"]}).json()
    assert again["valid"] is True
    assert again["ast"] == first["ast"]


def test_echo_text_for_trailing_advantage() -> None:
    body = client.post("/roll", json={"expression": "1d20+5 adv", "seed": 1}).json()
    assert body["expression"] == "1d20adv + 5"


MANY_DICE = ["2d20 adv", "2d20adv", "0d20 adv", "3d6dis + 1"]


@pytest.mark.parametrize("expression", MANY_DICE)
@pytest.mark.parametrize("path", ["/roll", "/distribution"])
def test_advantage_on_more_than_one_die_is_422(path: str, expression: str) -> None:
    resp = client.post(path, json={"expression": expression, "seed": 1})
    assert resp.status_code == 422
    assert "single die" in resp.json()["detail"]


@pytest.mark.parametrize("expression", MANY_DICE)
def test_validate_rejects_advantage_on_more_than_one_die(expression: str) -> None:
    body = client.post("/validate", json={"expression": expression}).json()
    assert body["valid"] is False
    assert "single die" in body["error"]


POOL_WITH_ADVANTAGE = ["1d20>=10 adv", "1d20adv>=10", "1d20<=5 dis"]


@pytest.mark.parametrize("expression", POOL_WITH_ADVANTAGE)
@pytest.mark.parametrize("path", ["/roll", "/distribution"])
def test_advantage_on_a_success_pool_is_422(path: str, expression: str) -> None:
    resp = client.post(path, json={"expression": expression, "seed": 1})
    assert resp.status_code == 422
    assert "cannot be combined with 'adv'/'dis'" in resp.json()["detail"]


@pytest.mark.parametrize("expression", POOL_WITH_ADVANTAGE)
def test_validate_rejects_advantage_on_a_success_pool(expression: str) -> None:
    body = client.post("/validate", json={"expression": expression}).json()
    assert body["valid"] is False
    assert "cannot be combined with 'adv'/'dis'" in body["error"]
