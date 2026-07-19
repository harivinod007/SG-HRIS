"""Overtime pay computation.

The hourly rate is derived from an employee's monthly basic salary divided by
``statutory_config.STANDARD_MONTHLY_HOURS``, and the classification multiplier comes from
``statutory_config.OVERTIME_MULTIPLIERS`` — no statutory constant is hard-coded here.
"""

from decimal import Decimal
from typing import NamedTuple

from app.services import statutory_config
from app.services.money import ZERO, round_sgd

#: Precision the derived hourly rate is stored at (matches OvertimeRequest.hourly_rate,
#: a Numeric(12, 4) column — finer than the 2dp used for the resulting payslip amount).
_HOURLY_RATE_QUANTUM = Decimal("0.0001")


class OvertimeResult(NamedTuple):
    """The computed pay for one overtime claim.

    Attributes:
        hourly_rate: The derived hourly rate, in dollars, at 4dp precision.
        multiplier: The multiplier applied for the overtime classification.
        amount: The overtime pay, in dollars, rounded to 2dp.
    """

    hourly_rate: Decimal
    multiplier: Decimal
    amount: Decimal


def compute_overtime(
    hours: Decimal, overtime_class: str, monthly_salary: Decimal
) -> OvertimeResult:
    """Compute overtime pay for one claim.

    Args:
        hours: Overtime hours claimed. Must not be negative.
        overtime_class: One of ``statutory_config.OVERTIME_MULTIPLIERS`` keys (``NORMAL``,
            ``REST_DAY``, ``PUBLIC_HOLIDAY``).
        monthly_salary: The employee's monthly basic salary, in dollars.

    Returns:
        The computed :class:`OvertimeResult`.

    Raises:
        ValueError: If ``hours`` is negative or ``overtime_class`` is not a recognised
            classification.
    """
    if hours < 0:
        raise ValueError(f"Overtime hours cannot be negative, got {hours}")
    if overtime_class not in statutory_config.OVERTIME_MULTIPLIERS:
        raise ValueError(f"Unknown overtime classification: {overtime_class!r}")

    multiplier = statutory_config.OVERTIME_MULTIPLIERS[overtime_class]
    if monthly_salary <= ZERO or statutory_config.STANDARD_MONTHLY_HOURS <= ZERO:
        hourly_rate = ZERO
    else:
        hourly_rate = (
            monthly_salary / statutory_config.STANDARD_MONTHLY_HOURS
        ).quantize(_HOURLY_RATE_QUANTUM)

    amount = round_sgd(hourly_rate * multiplier * hours)
    return OvertimeResult(hourly_rate=hourly_rate, multiplier=multiplier, amount=amount)
