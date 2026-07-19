"""Shared schema primitives: the money type, the page envelope and error bodies."""

from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Generic, TypeVar

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field

T = TypeVar("T")


def _coerce_to_cents(value: object) -> object:
    """Normalise a monetary value to integer cents.

    Handles both directions of the boundary unambiguously, because the two directions use
    different types:

    * Reading from the ORM yields a ``Decimal`` in **dollars** -> multiplied by 100.
    * Reading from a client request yields an ``int`` in **cents** -> passed through.

    Args:
        value: The incoming value.

    Returns:
        The value in integer cents.

    Raises:
        ValueError: If a float is supplied. Floats cannot represent cents exactly and are
            forbidden at this boundary by docs/CONTRACT.md §4.
    """
    if isinstance(value, bool):
        raise ValueError("A boolean is not a monetary value")
    if isinstance(value, float):
        raise ValueError(
            "Monetary values must be sent as integer cents, not a float — "
            "see docs/CONTRACT.md §4"
        )
    if isinstance(value, Decimal):
        return int((value * 100).to_integral_value(rounding=ROUND_HALF_UP))
    return value


#: A monetary amount as integer cents. This is the ONLY money type on the API boundary.
MoneyCents = Annotated[int, BeforeValidator(_coerce_to_cents)]


class Page(BaseModel, Generic[T]):
    """A paginated collection envelope.

    Attributes:
        items: The rows on this page.
        total: Total rows matching the query across all pages.
        page: The 1-based page number.
        size: The requested page size.
    """

    model_config = ConfigDict(from_attributes=True)

    items: list[T]
    total: int
    page: int = 1
    size: int = 50

    @property
    def pages(self) -> int:
        """Return the total number of pages, at least 1."""
        if self.size <= 0:
            return 1
        return max(1, -(-self.total // self.size))


class ErrorResponse(BaseModel):
    """The uniform error body returned with every non-2xx response."""

    detail: str


class MessageResponse(BaseModel):
    """A simple acknowledgement body for actions with no resource to return."""

    detail: str


class PaginationParams(BaseModel):
    """Common pagination query parameters.

    Attributes:
        page: The 1-based page number.
        size: Rows per page, capped at 200 to bound response size.
    """

    page: int = Field(default=1, ge=1)
    size: int = Field(default=50, ge=1, le=200)

    @property
    def offset(self) -> int:
        """Return the SQL offset for this page."""
        return (self.page - 1) * self.size
