"""Data classes for lots, line parameters and the changeover matrix."""
from dataclasses import dataclass
from datetime import datetime
from enum import Enum


@dataclass(frozen=True)
class LineParameters:
    """Fixed parameters of the filling line (sheet 'Input Parameter')."""

    speed_vpm: float
    clean_hold_h: float
    clean_duration_h: float
    start_date: datetime


@dataclass(frozen=True)
class Lot:
    """A filling lot (one row of the sheet 'Input Lots')."""

    lot_id: str
    vial_type: str
    size_vials: int

    def fill_duration_h(self, line: LineParameters) -> float:
        """Fill time of this lot in hours on the given line."""
        return self.size_vials / line.speed_vpm / 60


class ChangeoverMatrix:
    """Changeover times between two consecutive vial types (row = from, column = to)."""

    def __init__(self, durations_h: dict[tuple[str, str], float]):
        self._durations_h = dict(durations_h)

    def has_type(self, vial_type: str) -> bool:
        """Checks whether the type appears as a from-type in the matrix."""
        return any(from_type == vial_type for from_type, _ in self._durations_h)

    def duration_h(self, from_type: str, to_type: str) -> float:
        """Changeover time in hours from from_type to to_type."""
        try:
            return self._durations_h[(from_type, to_type)]
        except KeyError:
            raise KeyError(f"No changeover from '{from_type}' to '{to_type}' in the matrix") from None


class ActivityKind(Enum):
    """Kind of an entry in the line schedule."""

    CLEAN = "Clean"
    CHANGEOVER = "Changeover"
    FILL = "Fill"


@dataclass(frozen=True)
class ScheduleEntry:
    """A time block on the filling line: clean, changeover or filling a lot."""

    kind: ActivityKind
    lot: Lot | None
    start: datetime
    end: datetime

    @property
    def duration_h(self) -> float:
        """Duration of the block in hours."""
        return (self.end - self.start).total_seconds() / 3600
