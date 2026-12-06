"""High-precision Decimal arithmetic and configurable output rounding utilities."""

from __future__ import annotations

from contextlib import contextmanager
from decimal import (
    ROUND_HALF_EVEN,
    ROUND_HALF_UP,
    Context,
    Decimal,
    InvalidOperation,
    localcontext,
)
from typing import Iterator

from src.core.enums import RoundingConvention
from src.core.exceptions import ValidationError

WORKING_PRECISION = 28

_ROUNDING_MAP = {
    RoundingConvention.HALF_EVEN: ROUND_HALF_EVEN,
    RoundingConvention.HALF_UP: ROUND_HALF_UP,
}


@contextmanager
def high_precision_context() -> Iterator[Context]:
    """Provide an isolated Decimal context with 28 digits of precision."""
    with localcontext() as ctx:
        ctx.prec = WORKING_PRECISION
        ctx.rounding = ROUND_HALF_EVEN
        yield ctx


def to_decimal(value: Decimal | int | float | str, field_name: str = "value") -> Decimal:
    """Convert a numeric or string value into Decimal safely without silent NaN/Inf."""
    if isinstance(value, Decimal):
        d = value
    elif isinstance(value, bool):
        raise ValidationError(f"{field_name} cannot be a boolean.")
    elif isinstance(value, int):
        d = Decimal(value)
    elif isinstance(value, float):
        d = Decimal(str(value))
    elif isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            raise ValidationError(f"{field_name} cannot be an empty string.")
        try:
            d = Decimal(stripped)
        except InvalidOperation as exc:
            raise ValidationError(f"Invalid decimal value for {field_name}: {value!r}") from exc
    else:
        raise ValidationError(f"Unsupported numeric type for {field_name}: {type(value).__name__}")

    if not d.is_finite():
        raise ValidationError(f"{field_name} must be finite, got {value!r}")
    return d


def quantize_output(
    value: Decimal,
    decimal_places: int = 6,
    rounding: RoundingConvention = RoundingConvention.HALF_EVEN,
) -> Decimal:
    """Apply explicit final-output rounding without mutating intermediate calculations."""
    if decimal_places < 0 or decimal_places > 12:
        raise ValidationError(f"decimal_places must be between 0 and 12, got {decimal_places}")
    quantum = Decimal(1).scaleb(-decimal_places)
    mode = _ROUNDING_MAP[rounding]
    return value.quantize(quantum, rounding=mode)
