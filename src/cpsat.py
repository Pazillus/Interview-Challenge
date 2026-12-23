"""Solver "CP-SAT": exact model with Google OR-Tools.

For each clean period the model decides which lots it contains and in which
order the types run. Lots of one type run as a block within a period. Times are
integers in hundredths of an hour; fill and changeover times are rounded up so
that no period exceeds the clean hold time.
"""
import math
from collections.abc import Callable
from dataclasses import dataclass

from ortools.sat.python import cp_model

from models import ChangeoverMatrix, LineParameters, Lot
from schedule import build_schedule

UNITS_PER_H = 100


@dataclass(frozen=True)
class SolveResult:
    """Result of the last run: proven optimal?, model value and lower bound in hours."""
    proven_optimal: bool
    makespan_h: float
    lower_bound_h: float


last_result: SolveResult | None = None


ProgressReport = Callable[[float, float, float], None]


def print_progress(elapsed_s: float, makespan_h: float, lower_bound_h: float) -> None:
    """Default progress report: one console line per improved solution."""
    print(f"  {elapsed_s:5.1f} s: solution {makespan_h:.1f} h, lower bound {lower_bound_h:.1f} h", flush=True)


class ProgressReporter(cp_model.CpSolverSolutionCallback):
    """Reports every improved solution with time, makespan and current lower bound."""

    def __init__(self, fixed_h: float, report: ProgressReport):
        super().__init__()
        self.fixed_h = fixed_h
        self.report = report

    def on_solution_callback(self) -> None:
        makespan_h = self.fixed_h + self.objective_value / UNITS_PER_H
        lower_bound_h = self.fixed_h + self.best_objective_bound / UNITS_PER_H
        self.report(self.wall_time, makespan_h, lower_bound_h)


def to_units(duration_h: float) -> int:
    """Hours as whole hundredths of an hour, rounded up."""
    return math.ceil(round(duration_h * UNITS_PER_H, 6))


def period_count_of(lots: list[Lot], line: LineParameters, matrix: ChangeoverMatrix) -> int:
    """Upper bound for the number of periods: as many as the input order already needs."""
    cleans = sum(1 for entry in build_schedule(lots, line, matrix) if entry.lot is None)
    return cleans - 1


def plan_sequence(lots: list[Lot], line: LineParameters, matrix: ChangeoverMatrix,
                  time_limit_s: float, num_workers: int = 8,
                  report: ProgressReport = print_progress) -> list[Lot]:
    """Searches the sequence with minimal makespan within the time limit."""
    global last_result
    types = sorted({lot.vial_type for lot in lots})
    lots_of_type = {t: [lot for lot in lots if lot.vial_type == t] for t in types}
    fill = {lot.lot_id: to_units(lot.fill_duration_h(line)) for lot in lots}
    changeover = {(a, b): to_units(matrix.duration_h(a, b)) for a in types for b in types}
    capacity = math.floor(round(line.clean_hold_h * UNITS_PER_H, 6))
    clean = to_units(line.clean_duration_h)
    periods = range(period_count_of(lots, line, matrix))

    model = cp_model.CpModel()
    assigned = {(lot.lot_id, p): model.new_bool_var(f"x_{lot.lot_id}_{p}") for lot in lots for p in periods}
    type_used = {(t, p): model.new_bool_var(f"type_{t}_{p}") for t in types for p in periods}
    period_used = [model.new_bool_var(f"period_{p}") for p in periods]
    first = {(t, p): model.new_bool_var(f"first_{t}_{p}") for t in types for p in periods}
    last = {(t, p): model.new_bool_var(f"last_{t}_{p}") for t in types for p in periods}
    follows = {(a, b, p): model.new_bool_var(f"follows_{a}_{b}_{p}")
               for a in types for b in types if a != b for p in periods}

    for lot in lots:
        model.add_exactly_one(assigned[lot.lot_id, p] for p in periods)

    period_changeovers = []
    for p in periods:
        lot_count = {t: sum(assigned[lot.lot_id, p] for lot in lots_of_type[t]) for t in types}
        for t in types:
            for lot in lots_of_type[t]:
                model.add_implication(assigned[lot.lot_id, p], type_used[t, p])
            model.add(lot_count[t] >= 1).only_enforce_if(type_used[t, p])
            model.add_implication(type_used[t, p], period_used[p])
        model.add_bool_or(type_used[t, p] for t in types).only_enforce_if(period_used[p])

        # Type order as a circuit: node 0 = clean, nodes 1..n = types.
        node = {t: i for i, t in enumerate(types, start=1)}
        arcs = [(0, 0, period_used[p].Not())]
        for t in types:
            arcs.append((node[t], node[t], type_used[t, p].Not()))
            arcs.append((0, node[t], first[t, p]))
            arcs.append((node[t], 0, last[t, p]))
        for a in types:
            for b in types:
                if a != b:
                    arcs.append((node[a], node[b], follows[a, b, p]))
        model.add_circuit(arcs)

        within_types = sum(changeover[t, t] * (lot_count[t] - type_used[t, p]) for t in types)
        between_types = sum(changeover[a, b] * follows[a, b, p] for a in types for b in types if a != b)
        fill_time = sum(fill[lot.lot_id] * assigned[lot.lot_id, p] for lot in lots)
        model.add(fill_time + within_types + between_types <= capacity)
        period_changeovers.append(within_types + between_types)

    for p in periods[1:]:
        model.add_implication(period_used[p], period_used[p - 1])

    model.minimize(clean * sum(period_used) + sum(period_changeovers))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit_s
    solver.parameters.num_workers = num_workers
    fixed_h = line.clean_duration_h + sum(lot.fill_duration_h(line) for lot in lots)
    status = solver.solve(model, ProgressReporter(fixed_h, report))
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        raise RuntimeError(f"CP-SAT found no solution ({solver.status_name(status)})")

    last_result = SolveResult(
        proven_optimal=status == cp_model.OPTIMAL,
        makespan_h=fixed_h + solver.objective_value / UNITS_PER_H,
        lower_bound_h=fixed_h + solver.best_objective_bound / UNITS_PER_H,
    )

    sequence = []
    for p in periods:
        if not solver.value(period_used[p]):
            continue
        current = next(t for t in types if solver.value(first[t, p]))
        while current is not None:
            members = [lot for lot in lots_of_type[current] if solver.value(assigned[lot.lot_id, p])]
            sequence.extend(sorted(members, key=lambda lot: lot.size_vials, reverse=True))
            current = next((b for b in types if b != current and solver.value(follows[current, b, p])), None)
    return sequence
