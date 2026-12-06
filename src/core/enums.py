"""Financial conventions and core enumerations for the bond pricing engine."""

from enum import Enum, IntEnum


class CouponFrequency(IntEnum):
    """Supported coupon payment frequencies per year."""

    ZERO = 0
    ANNUAL = 1
    SEMIANNUAL = 2
    QUARTERLY = 4
    MONTHLY = 12


class DayCountConvention(str, Enum):
    """Explicit day-count fraction conventions."""

    ACT_ACT_ISDA = "ACT/ACT_ISDA"
    ACT_ACT_ICMA = "ACT/ACT_ICMA"
    ACT_360 = "ACT/360"
    ACT_365F = "ACT/365F"
    THIRTY_360_US = "30/360_US"
    THIRTY_E_360 = "30E/360"


class BusinessDayConvention(str, Enum):
    """Business-day date adjustment rules."""

    UNADJUSTED = "UNADJUSTED"
    FOLLOWING = "FOLLOWING"
    MODIFIED_FOLLOWING = "MODIFIED_FOLLOWING"
    PRECEDING = "PRECEDING"


class HolidayCalendarName(str, Enum):
    """Built-in deterministic holiday calendars."""

    NONE = "NONE"
    WEEKEND_ONLY = "WEEKEND_ONLY"
    US_SIFMA = "US_SIFMA"
    INDIA_NSE = "INDIA_NSE"
    TARGET = "TARGET"


class CompoundingConvention(str, Enum):
    """Discounting compounding conventions."""

    PERIODIC = "PERIODIC"
    CONTINUOUS = "CONTINUOUS"
    ANNUAL = "ANNUAL"


class RoundingConvention(str, Enum):
    """Configurable output currency rounding modes."""

    HALF_EVEN = "HALF_EVEN"
    HALF_UP = "HALF_UP"


class StubType(str, Enum):
    """Schedule stub period classification."""

    NONE = "NONE"
    SHORT_FIRST = "SHORT_FIRST"
    LONG_FIRST = "LONG_FIRST"
    SHORT_LAST = "SHORT_LAST"
    LONG_LAST = "LONG_LAST"


class ElasticityClassification(str, Enum):
    """Price elasticity of demand regimes."""

    ELASTIC = "ELASTIC"
    UNIT_ELASTIC = "UNIT_ELASTIC"
    INELASTIC = "INELASTIC"
    PERFECTLY_INELASTIC = "PERFECTLY_INELASTIC"
