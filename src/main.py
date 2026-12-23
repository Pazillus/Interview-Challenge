"""Entry point: read the input, plan, write the schedule."""
import argparse
import time
from functools import partial
from pathlib import Path
from zipfile import BadZipFile

from openpyxl.utils.exceptions import InvalidFileException

import greedy
import greedy_ai_improved
from reader import open_input, read_changeover_matrix, read_line_parameters, read_lots, read_solver
from schedule import build_schedule
from writer import write_output

try:
    import cpsat
    CPSAT_UNAVAILABLE_REASON = None
except ImportError:
    cpsat = None
    CPSAT_UNAVAILABLE_REASON = "OR-Tools is not installed (pip install ortools)"
except OSError as error:
    cpsat = None
    CPSAT_UNAVAILABLE_REASON = f"OR-Tools could not be loaded, Windows blocked the library ({error})"

CPSAT_TIME_LIMIT_S = 60

SOLVERS = {
    "Greedy": greedy.plan_sequence,
    "Greedy AI Improved": greedy_ai_improved.plan_sequence,
}
if cpsat is not None:
    SOLVERS["CP-SAT"] = partial(cpsat.plan_sequence, time_limit_s=CPSAT_TIME_LIMIT_S)
UNAVAILABLE_SOLVERS = {} if cpsat is not None else {"CP-SAT": CPSAT_UNAVAILABLE_REASON}
ALL_SOLVERS = "All"
INPUT_SUFFIXES = (".xlsx", ".xlsm")


def select_solvers(name: str) -> list[str]:
    """Returns the solvers to run: a single one, or all available ones for 'All'."""
    if name == ALL_SOLVERS:
        for unavailable, reason in UNAVAILABLE_SOLVERS.items():
            print(f"Note: solver '{unavailable}' is left out of the comparison: {reason}")
        return list(SOLVERS)
    if name in SOLVERS:
        return [name]
    if name in UNAVAILABLE_SOLVERS:
        raise RuntimeError(f"Solver '{name}' is not available: {UNAVAILABLE_SOLVERS[name]}")
    allowed = ", ".join([*SOLVERS, *UNAVAILABLE_SOLVERS, ALL_SOLVERS])
    raise ValueError(f"Unknown solver '{name}' (allowed: {allowed})")


def print_cpsat_result() -> None:
    """Shows whether CP-SAT proved the optimum or only returns the best solution within the time limit."""
    result = cpsat.last_result
    if result.proven_optimal:
        print(f"CP-SAT: optimum proven, {result.makespan_h:.1f} h")
    else:
        gap_h = result.makespan_h - result.lower_bound_h
        print(f"CP-SAT: best solution after {CPSAT_TIME_LIMIT_S} s: {result.makespan_h:.1f} h, "
              f"lower bound {result.lower_bound_h:.1f} h (gap {gap_h:.1f} h)")


def ask_input_path() -> str:
    """Asks for the input Excel file in a file dialog when no path was given at start."""
    from tkinter import Tk, filedialog

    print("Please select the input Excel file in the dialog ...", flush=True)
    root = Tk()
    root.attributes("-alpha", 0.0)
    root.attributes("-topmost", True)
    root.lift()
    root.focus_force()
    root.update()
    chosen = filedialog.askopenfilename(
        parent=root,
        title="Select input Excel file",
        filetypes=[("Excel", "*.xlsx *.xlsm")],
    )
    root.destroy()
    if not chosen:
        raise SystemExit("Cancelled: no input Excel file selected")
    return chosen


def check_input_path(path: str) -> None:
    """Stops with a clear message if the input is not an existing Excel file."""
    if not Path(path).is_file():
        raise SystemExit(f"Error: file not found: {path}")
    if Path(path).suffix.lower() not in INPUT_SUFFIXES:
        raise SystemExit(f"Error: {path} is not an Excel file ({', '.join(INPUT_SUFFIXES)})")


def main() -> None:
    """Reads the input Excel file, creates the schedules and writes the output next to the input."""
    parser = argparse.ArgumentParser(description="Filling Line Scheduler")
    parser.add_argument("input", nargs="?",
                        help="path to the input Excel file, e.g. input/Solution 2.xlsx; without a path a dialog opens")
    args = parser.parse_args()
    input_path = args.input or ask_input_path()
    check_input_path(input_path)
    print(f"Input: {input_path}")

    try:
        wb = open_input(input_path)
        line = read_line_parameters(wb)
        matrix = read_changeover_matrix(wb)
        lots = read_lots(wb, matrix)
        solver_name = read_solver(wb)
    except (InvalidFileException, BadZipFile) as error:
        raise SystemExit(f"Error: {input_path} cannot be opened as an Excel file ({error})")
    except (KeyError, ValueError) as error:
        raise SystemExit(f"Error in the input Excel file: {error.args[0]}")
    try:
        solver_names = select_solvers(solver_name)
    except (ValueError, RuntimeError) as error:
        raise SystemExit(f"Error: {error}")

    # total_fill_h = sum(lot.fill_duration_h(line) for lot in lots)
    # print(f"Line: {line.speed_vpm:g} vpm, Clean {line.clean_duration_h:g} h, Clean Hold {line.clean_hold_h:g} h, Start {line.start_date:%Y-%m-%d %H:%M}")
    # print(f"Lots:  {len(lots)}, total fill time {total_fill_h:.1f} h")

    input_schedule = build_schedule(lots, line, matrix)
    for entry in input_schedule:
        lot_id = entry.lot.lot_id if entry.lot else ""
        print(f"  {entry.kind.value:<10} {lot_id:<4} {entry.start:%d %b %H:%M} - {entry.end:%d %b %H:%M}  {entry.duration_h:6.1f} h")

    solver_schedules = {}
    runtimes_s = {}
    for name in solver_names:
        if name == "CP-SAT":
            print(f"CP-SAT running, at most {CPSAT_TIME_LIMIT_S} s; there may be quiet periods between improvements ...", flush=True)
        else:
            print(f"{name} running ...", flush=True)
        started = time.perf_counter()
        sequence = SOLVERS[name](lots, line, matrix)
        runtimes_s[name] = time.perf_counter() - started
        solver_schedules[name] = build_schedule(sequence, line, matrix)
        if name == "CP-SAT":
            print_cpsat_result()

    print("Writing output Excel file ...", flush=True)
    output_file = write_output(input_path, input_schedule, solver_schedules, line, runtimes_s)
    for name, schedule in solver_schedules.items():
        makespan_h = (schedule[-1].end - schedule[0].start).total_seconds() / 3600
        print(f"Solver: {name:<20} {makespan_h:.1f} h")
    print(f"Output: {output_file}")


if __name__ == "__main__":
    main()
