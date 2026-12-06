"""Domain-specific exceptions ensuring explicit validation and error reporting."""


class BondEngineError(Exception):
    """Base exception for the bond pricing engine."""


class ValidationError(BondEngineError):
    """Raised when term-sheet, market data, or input parameters fail validation."""


class ConventionError(BondEngineError):
    """Raised when a day-count, calendar, or schedule convention is unsupported or underspecified."""


class ScheduleError(BondEngineError):
    """Raised when coupon or amortization schedule generation is inconsistent or invalid."""


class MarketDataError(BondEngineError):
    """Raised when market data fails schema, freshness, duplicate, or sanity checks."""


class YTMConvergenceError(BondEngineError):
    """Raised when the YTM root-finder cannot bracket or converge within tolerance."""


class ElasticityError(BondEngineError):
    """Raised when demand elasticity inputs violate economic or mathematical bounds."""
