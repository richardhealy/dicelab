from typer.testing import CliRunner

from dicelab.cli import app

runner = CliRunner()


def test_cli_roll_deterministic() -> None:
    a = runner.invoke(app, ["roll", "4d6dl1", "--seed", "42"])
    b = runner.invoke(app, ["roll", "4d6dl1", "--seed", "42"])
    assert a.exit_code == 0
    assert a.stdout == b.stdout
    assert "Total" in a.stdout


def test_cli_distribution() -> None:
    result = runner.invoke(app, ["distribution", "2d6"])
    assert result.exit_code == 0
    assert "mean" in result.stdout.lower()


def test_cli_validate_bad() -> None:
    result = runner.invoke(app, ["validate", "2d6 @"])
    assert result.exit_code == 1
    assert "invalid" in result.stdout.lower()


def test_cli_rejects_zero_sided_die() -> None:
    for command in ("roll", "distribution", "validate"):
        result = runner.invoke(app, [command, "1d0"])
        assert result.exit_code == 1, command
        assert "at least one side" in result.stdout, command


def test_cli_rejects_advantage_on_a_success_pool() -> None:
    for command in ("roll", "distribution", "validate"):
        result = runner.invoke(app, [command, "1d20>=10 adv"])
        assert result.exit_code == 1, command
        assert "cannot be combined" in result.stdout, command


def test_cli_rejects_an_expression_over_the_dice_limit() -> None:
    for command in ("roll", "distribution", "validate"):
        result = runner.invoke(app, [command, "10001d6"])
        assert result.exit_code == 1, command
        assert "at most 10000 dice" in result.stdout, command


def test_cli_distribution_refuses_an_oversized_distribution() -> None:
    result = runner.invoke(app, ["distribution", "1000d1000"])
    assert result.exit_code == 1
    assert "Too large" in result.stdout
    assert runner.invoke(app, ["roll", "1000d1000", "--seed", "1"]).exit_code == 0
