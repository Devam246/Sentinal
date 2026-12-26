"""Exact USD amounts. The wire format has at most seven whole digits."""

import re

MAX_CENTS = 100_000_000
MAX_BALANCE = 1_000_000_000_000


def parse_cents(value: str) -> int:
    if not re.fullmatch(r"(?:0|[1-9][0-9]{0,6})(?:\.[0-9]{1,2})?", value):
        raise ValueError("Invalid USD decimal")
    whole, _, fraction = value.partition(".")
    cents = int(whole) * 100 + int(fraction.ljust(2, "0"))
    if not 1 <= cents <= MAX_CENTS:
        raise ValueError("Amount out of range")
    return cents
