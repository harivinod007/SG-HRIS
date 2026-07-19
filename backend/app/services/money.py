"""Monetary arithmetic helpers.

Every payroll and claims calculation routes through this module. The rules are frozen in
docs/CONTRACT.md §4:

* ``Decimal`` in services, ``Numeric(12, 2)`` in the database, integer **cents** on the wire.
* ``float`` is never accepted or returned — binary floating point cannot represent 0.10
  exactly, and a cent of drift per payslip compounds into a reconciliation failure.
"""

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

#: Quantum for Singapore dollar amounts.
CENTS = Decimal("0.01")

#: The zero amount, correctly quantised. Prefer this over ``Decimal(0)`` in accumulators.
ZERO = Decimal("0.00")


def round_sgd(amount: Decimal) -> Decimal:
    """Round a Decimal to 2 decimal places using ROUND_HALF_UP.

    Banker's rounding (Python's default) systematically differs from the half-up convention
    used in Singapore payroll, so it is overridden explicitly here.

    Args:
        amount: The amount to round.

    Returns:
        The amount quantised to two decimal places.

    Raises:
        TypeError: If ``amount`` is a float or any non-Decimal numeric type.
    """
    _reject_float(amount)
    return Decimal(amount).quantize(CENTS, rounding=ROUND_HALF_UP)


def to_cents(amount: Decimal) -> int:
    """Convert a Decimal amount to integer cents for the API boundary.

    Args:
        amount: The amount in dollars.

    Returns:
        The amount in whole cents.

    Raises:
        TypeError: If ``amount`` is a float.
    """
    _reject_float(amount)
    return int(round_sgd(amount) * 100)


def from_cents(cents: int) -> Decimal:
    """Convert integer cents back into a Decimal dollar amount.

    Args:
        cents: The amount in whole cents.

    Returns:
        The amount in dollars, quantised to two decimal places.

    Raises:
        TypeError: If ``cents`` is not an integer (a float here is the exact bug this
            module exists to prevent).
    """
    if isinstance(cents, bool) or not isinstance(cents, int):
        raise TypeError(f"Cents must be an int, got {type(cents).__name__}")
    return (Decimal(cents) / 100).quantize(CENTS, rounding=ROUND_HALF_UP)


def parse_money(value: str | int | Decimal) -> Decimal:
    """Parse a monetary value from a safe source type into a quantised Decimal.

    Args:
        value: A string, integer or Decimal amount in dollars.

    Returns:
        The parsed amount, quantised to two decimal places.

    Raises:
        TypeError: If ``value`` is a float.
        ValueError: If ``value`` cannot be parsed as a decimal number.
    """
    _reject_float(value)
    try:
        return round_sgd(Decimal(value))
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(f"Cannot parse {value!r} as a monetary amount") from exc


def _reject_float(value: object) -> None:
    """Raise if a float has leaked into monetary arithmetic.

    Args:
        value: The value to check.

    Raises:
        TypeError: If ``value`` is a float.
    """
    if isinstance(value, float):
        raise TypeError(
            "Monetary values must be Decimal, not float — see docs/CONTRACT.md §4"
        )
