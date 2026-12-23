"""Greedy followed by a hill climb (AI-generated), for direct comparison with greedy.py."""
from itertools import combinations

import greedy
from models import ActivityKind, ChangeoverMatrix, LineParameters, Lot
from schedule import build_schedule, changeover_h

Periods = list[list[Lot]]


def plan_sequence(lots: list[Lot], line: LineParameters, matrix: ChangeoverMatrix) -> list[Lot]:
    """Starts from the greedy sequence and improves it as long as a move saves hours.

    Each round evaluates all moves (move a lot, swap two lots, move a type block)
    and applies only the best one. Every candidate is scored with the real schedule
    from build_schedule, so the result is never worse than greedy.
    """
    sequence = greedy.plan_sequence(lots, line, matrix)
    best_h = makespan_h(sequence, line, matrix)

    while True:
        periods = periods_of(sequence, line, matrix)
        best_move = None
        for candidate in neighbours(periods, line, matrix):
            candidate_sequence = [lot for period in candidate for lot in period]
            candidate_h = makespan_h(candidate_sequence, line, matrix)
            if candidate_h < best_h - 1e-9:
                best_h, best_move = candidate_h, candidate_sequence
        if best_move is None:
            return sequence
        sequence = best_move


def makespan_h(sequence: list[Lot], line: LineParameters, matrix: ChangeoverMatrix) -> float:
    """Makespan of the schedule that build_schedule builds from this sequence."""
    entries = build_schedule(sequence, line, matrix)
    return (entries[-1].end - entries[0].start).total_seconds() / 3600


def periods_of(sequence: list[Lot], line: LineParameters, matrix: ChangeoverMatrix) -> Periods:
    """Splits the sequence into periods exactly as build_schedule creates them."""
    periods: Periods = []
    for entry in build_schedule(sequence, line, matrix):
        if entry.kind is ActivityKind.CLEAN:
            periods.append([])
        elif entry.kind is ActivityKind.FILL:
            periods[-1].append(entry.lot)
    return [period for period in periods if period]


def group_by_type(period: list[Lot]) -> list[Lot]:
    """Orders a period by type: largest type group first, large before small within a group."""
    groups: dict[str, list[Lot]] = {}
    for lot in period:
        groups.setdefault(lot.vial_type, []).append(lot)
    ordered = sorted(groups.values(), key=lambda group: -sum(lot.size_vials for lot in group))
    return [lot for group in ordered for lot in sorted(group, key=lambda lot: -lot.size_vials)]


def period_load_h(period: list[Lot], line: LineParameters, matrix: ChangeoverMatrix) -> float:
    """Fill time plus changeovers of a period."""
    fill_h = sum(lot.fill_duration_h(line) for lot in period)
    changeovers = sum(changeover_h(previous, lot, matrix) for previous, lot in zip(period, period[1:]))
    return fill_h + changeovers


def neighbours(periods: Periods, line: LineParameters, matrix: ChangeoverMatrix):
    """All feasible neighbour plans: move a lot, swap two lots, move a type block."""
    for source, target, leaving, arriving in moves(periods):
        candidate = [list(period) for period in periods]
        candidate[source] = group_by_type([lot for lot in candidate[source] if lot not in leaving] + arriving)
        candidate[target] = group_by_type([lot for lot in candidate[target] if lot not in arriving] + leaving)
        if all(period_load_h(candidate[i], line, matrix) <= line.clean_hold_h for i in (source, target)):
            yield [period for period in candidate if period]


def moves(periods: Periods):
    """Yields all moves as (source period, target period, lots from source, lots from target)."""
    count = len(periods)
    for source in range(count):
        for lot in periods[source]:
            for target in range(count):
                if target != source:
                    yield source, target, [lot], []

    for source, target in combinations(range(count), 2):
        for lot_a in periods[source]:
            for lot_b in periods[target]:
                yield source, target, [lot_a], [lot_b]

    for source in range(count):
        for vial_type in {lot.vial_type for lot in periods[source]}:
            block = [lot for lot in periods[source] if lot.vial_type == vial_type]
            if len(block) < 2:
                continue
            for target in range(count):
                if target != source:
                    yield source, target, block, []
