import pytest

from sentinel.domain.money import parse_cents


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("0.01", 1),
        ("10", 1000),
        ("10.0", 1000),
        ("10.00", 1000),
        ("1000000.00", 100000000),
        ("0.1", 10),
    ],
)
def test_exact(value, expected):
    assert parse_cents(value) == expected


@pytest.mark.parametrize(
    "value",
    [
        "",
        "0",
        "0.00",
        "-1",
        "+10",
        " 10",
        "1e4",
        "001",
        "1.000",
        "0.009",
        "1.",
        "1,00",
        ".5",
        "NaN",
        "Infinity",
        "１２",
        "1000000.01",
        "1\n",
        "9" * 5000,
    ],
)
def test_invalid(value):
    with pytest.raises(ValueError):
        parse_cents(value)
