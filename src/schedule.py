"""Turns a lot sequence into the timed schedule of the filling line."""
from datetime import timedelta

from models import ActivityKind, ChangeoverMatrix, LineParameters, Lot, ScheduleEntry


def changeover_h(previous: Lot | None, lot: Lot, matrix: ChangeoverMatrix) -> float:
    """Changeover time before a lot; after a clean (no predecessor) there is no changeover."""
    if previous is None:
        return 0.0
    return matrix.duration_h(previous.vial_type, lot.vial_type)


def fits_in_clean_window(used_h: float, changeover: float, fill: float, line: LineParameters) -> bool:
    """Checks whether changeover and fill time still fit within the clean hold time."""
    return used_h + changeover + fill <= line.clean_hold_h


def build_schedule(sequence: list[Lot], line: LineParameters, matrix: ChangeoverMatrix) -> list[ScheduleEntry]:
    """Places the lots on the line in the given order.

    The campaign starts and ends with a clean. If the next lot no longer fits
    into the clean hold time, the line is cleaned first.
    """
    entries: list[ScheduleEntry] = []
    t = line.start_date

    def add(kind: ActivityKind, lot: Lot | None, duration_h: float) -> None:
        nonlocal t
        end = t + timedelta(hours=duration_h)
        entries.append(ScheduleEntry(kind, lot, t, end))
        t = end

    add(ActivityKind.CLEAN, None, line.clean_duration_h)
    previous: Lot | None = None
    used_h = 0.0

    for lot in sequence:
        fill = lot.fill_duration_h(line)
        if fill > line.clean_hold_h:
            raise ValueError(f"Lot {lot.lot_id} ({fill:.1f} h) is longer than the clean hold time")

        changeover = changeover_h(previous, lot, matrix)
        if not fits_in_clean_window(used_h, changeover, fill, line):
            add(ActivityKind.CLEAN, None, line.clean_duration_h)
            previous = None
            used_h = 0.0
            changeover = 0.0

        if changeover > 0:
            add(ActivityKind.CHANGEOVER, lot, changeover)
        add(ActivityKind.FILL, lot, fill)
        used_h += changeover + fill
        previous = lot

    add(ActivityKind.CLEAN, None, line.clean_duration_h)
    return entries
