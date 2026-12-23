"""Greedy heuristic: packs the lots period by period into the clean windows and returns a sequence."""
from models import ChangeoverMatrix, LineParameters, Lot
from schedule import changeover_h, fits_in_clean_window


def plan_sequence(lots: list[Lot], line: LineParameters, matrix: ChangeoverMatrix) -> list[Lot]:
    """Returns the lot sequence; the periods are created afterwards in build_schedule.

    Per period: start with the largest open lot, then append lots of the same type,
    otherwise the fitting lot of another type that leaves the smallest remaining gap.
    """
    open_lots = sorted(lots, key=lambda lot: lot.fill_duration_h(line), reverse=True)
    sequence: list[Lot] = []

    while open_lots:
        current = open_lots.pop(0)
        sequence.append(current)
        used_h = current.fill_duration_h(line)

        while True:
            candidate = largest_fitting_lot_of_type(open_lots, current, used_h, line, matrix)
            if candidate is None:
                candidate = best_fitting_lot_of_other_type(open_lots, current, used_h, line, matrix)
            if candidate is None:
                break

            used_h += changeover_h(current, candidate, matrix) + candidate.fill_duration_h(line)
            open_lots.remove(candidate)
            sequence.append(candidate)
            current = candidate

    return sequence


def fits_after(previous: Lot, lot: Lot, used_h: float, line: LineParameters, matrix: ChangeoverMatrix) -> bool:
    """Does the lot including its changeover still fit into the current period?"""
    return fits_in_clean_window(used_h, changeover_h(previous, lot, matrix), lot.fill_duration_h(line), line)


def remaining_gap_h(previous: Lot, lot: Lot, used_h: float, line: LineParameters, matrix: ChangeoverMatrix) -> float:
    """Time left in the window after appending the lot including its changeover."""
    return line.clean_hold_h - used_h - changeover_h(previous, lot, matrix) - lot.fill_duration_h(line)


def largest_fitting_lot_of_type(open_lots: list[Lot], previous: Lot, used_h: float,
                                line: LineParameters, matrix: ChangeoverMatrix) -> Lot | None:
    """Largest open lot of the predecessor's type that still fits (open_lots is sorted descending)."""
    for lot in open_lots:
        if lot.vial_type == previous.vial_type and fits_after(previous, lot, used_h, line, matrix):
            return lot
    return None


def best_fitting_lot_of_other_type(open_lots: list[Lot], previous: Lot, used_h: float,
                                   line: LineParameters, matrix: ChangeoverMatrix) -> Lot | None:
    """Largest fitting lot per other type; of those, the one leaving the smallest gap."""
    largest_per_type: dict[str, Lot] = {}
    for lot in open_lots:
        if lot.vial_type == previous.vial_type or lot.vial_type in largest_per_type:
            continue
        if fits_after(previous, lot, used_h, line, matrix):
            largest_per_type[lot.vial_type] = lot

    if not largest_per_type:
        return None
    return min(largest_per_type.values(), key=lambda lot: remaining_gap_h(previous, lot, used_h, line, matrix))
