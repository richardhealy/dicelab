"""A die with zero sides is rejected as invalid input, not a server error."""

import pytest
from fastapi.testclient import TestClient

from dicelab.api.app import create_app

client = TestClient(create_app(), raise_server_exceptions=False)

ZERO_SIDED = ["1d0", "0d0", "2d0 + 1", "1d0!", "1d0kh1", "1d0>=1", "1d0r1"]


@pytest.mark.parametrize("expr", ZERO_SIDED)
@pytest.mark.parametrize("path", ["/roll", "/distribution"])
def test_zero_sided_die_is_422(path: str, expr: str) -> None:
    resp = client.post(path, json={"expression": expr, "seed": 1})
    assert resp.status_code == 422
    assert "at least one side" in resp.json()["detail"]


@pytest.mark.parametrize("expr", ZERO_SIDED)
def test_validate_rejects_zero_sided_die(expr: str) -> None:
    resp = client.post("/validate", json={"expression": expr})
    assert resp.status_code == 200
    body = resp.json()
    assert body["valid"] is False
    assert "at least one side" in body["error"]
    assert body["ast"] is None
