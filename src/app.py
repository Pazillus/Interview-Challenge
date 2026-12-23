"""Browser front end (Streamlit): upload an input file, run the solvers, view and download the result.

Start locally with:  streamlit run src/app.py
"""
import hashlib
import queue
import threading
import time
from datetime import datetime
from io import BytesIO
from pathlib import Path
from zipfile import BadZipFile

import altair as alt
import pandas as pd
import streamlit as st
from openpyxl.utils.exceptions import InvalidFileException

import main
from models import ActivityKind, ScheduleEntry
from reader import open_input, read_changeover_matrix, read_line_parameters, read_lots, read_solver
from schedule import build_schedule
from writer import build_workbook, makespan_of, split_into_periods

SAMPLE_INPUT = Path(__file__).resolve().parent.parent / "sample" / "Sample input (invented data).xlsx"
APP_CPSAT_WORKERS = 2
INPUT_ORDER = "Input order"
KIND_COLORS = {ActivityKind.CLEAN.value: "#7F7F7F", ActivityKind.CHANGEOVER.value: "#F4B183"}
TYPE_COLORS = ["#2E75B6", "#70AD47", "#FFC000", "#7030A0", "#C00000", "#00B0F0", "#00897B", "#8FAADC"]


@st.cache_resource
def cpsat_lock() -> threading.Lock:
    """One CP-SAT run at a time for all users, so parallel runs do not share the few CPU cores."""
    return threading.Lock()


def read_input(data: bytes) -> dict:
    """Reads line parameters, matrix, lots and the solver cell from the uploaded bytes."""
    wb = open_input(BytesIO(data))
    line = read_line_parameters(wb)
    matrix = read_changeover_matrix(wb)
    lots = read_lots(wb, matrix)
    try:
        solver_name = read_solver(wb)
    except (KeyError, ValueError):
        solver_name = main.ALL_SOLVERS
    return {"line": line, "matrix": matrix, "lots": lots, "solver_name": solver_name}


def run_cpsat(lots, line, matrix, status) -> list:
    """Runs CP-SAT in a worker thread and shows its progress until it is done."""
    progress = queue.Queue()
    outcome = {}

    def work() -> None:
        try:
            outcome["sequence"] = main.cpsat.plan_sequence(
                lots, line, matrix, main.CPSAT_TIME_LIMIT_S, num_workers=APP_CPSAT_WORKERS,
                report=lambda elapsed_s, makespan_h, bound_h: progress.put((elapsed_s, makespan_h, bound_h)))
            outcome["result"] = main.cpsat.last_result
        except Exception as error:
            outcome["error"] = error

    lock = cpsat_lock()
    if not lock.acquire(blocking=False):
        status.write("Another user is running CP-SAT; waiting for it to finish ...")
        lock.acquire()
    try:
        bar = status.progress(0.0, text=f"CP-SAT running, at most {main.CPSAT_TIME_LIMIT_S} s ...")
        line_text = status.empty()
        worker = threading.Thread(target=work, daemon=True)
        started = time.perf_counter()
        worker.start()
        while worker.is_alive():
            worker.join(timeout=0.5)
            elapsed_s = time.perf_counter() - started
            bar.progress(min(elapsed_s / main.CPSAT_TIME_LIMIT_S, 1.0),
                         text=f"CP-SAT running: {elapsed_s:.0f} of at most {main.CPSAT_TIME_LIMIT_S} s")
            latest = None
            while not progress.empty():
                latest = progress.get()
            if latest:
                line_text.write(f"Best solution so far: {latest[1]:.1f} h, lower bound {latest[2]:.1f} h "
                                f"(found after {latest[0]:.1f} s)")
        bar.empty()
    finally:
        lock.release()

    if "error" in outcome:
        raise outcome["error"]
    result = outcome["result"]
    if result.proven_optimal:
        status.write(f"CP-SAT: optimum proven, {result.makespan_h:.1f} h")
    else:
        status.write(f"CP-SAT: best solution after {main.CPSAT_TIME_LIMIT_S} s: {result.makespan_h:.1f} h, "
                     f"lower bound {result.lower_bound_h:.1f} h (gap {result.makespan_h - result.lower_bound_h:.1f} h)")
    return outcome["sequence"]


def run_solvers(data: dict, solver_names: list[str]) -> dict:
    """Runs the selected solvers one after the other with visible progress."""
    line, matrix, lots = data["line"], data["matrix"], data["lots"]
    input_schedule = build_schedule(lots, line, matrix)
    schedules, runtimes_s = {}, {}
    for name in solver_names:
        with st.status(f"{name} running ...", expanded=True) as status:
            started = time.perf_counter()
            if name == "CP-SAT":
                sequence = run_cpsat(lots, line, matrix, status)
            else:
                sequence = main.SOLVERS[name](lots, line, matrix)
            runtimes_s[name] = time.perf_counter() - started
            schedules[name] = build_schedule(sequence, line, matrix)
            status.update(label=f"{name}: {makespan_of(schedules[name]):.1f} h", state="complete", expanded=False)
    return {"input_schedule": input_schedule, "schedules": schedules, "runtimes_s": runtimes_s, "line": line}


def statistics_table(results: dict) -> pd.DataFrame:
    """Makespan, clean periods and runtime per variant, as in the Statistics tab."""
    variants = {INPUT_ORDER: results["input_schedule"], **results["schedules"]}
    return pd.DataFrame.from_dict({
        name: {
            "Makespan [h]": round(makespan_of(schedule), 1),
            "Clean periods": len(split_into_periods(schedule)),
            "Runtime [ms]": round(results["runtimes_s"][name] * 1000, 1) if name in results["runtimes_s"] else None,
        }
        for name, schedule in variants.items()
    }, orient="index")


def gantt_chart(results: dict) -> alt.Chart:
    """Line Gantt: one row per variant, fills coloured by vial type, cleans and changeovers in their colours."""
    variants = {INPUT_ORDER: results["input_schedule"], **results["schedules"]}
    rows = []
    for name, schedule in variants.items():
        for entry in schedule:
            is_fill = entry.kind is ActivityKind.FILL
            rows.append({
                "Variant": f"{name} ({makespan_of(schedule):.1f} h)",
                "Start": entry.start, "End": entry.end,
                "Block": f"Type {entry.lot.vial_type}" if is_fill else entry.kind.value,
                "Lot": entry.lot.lot_id if entry.lot else "",
                "Hours": round(entry.duration_h, 1),
            })
    frame = pd.DataFrame(rows)
    types = sorted(block for block in frame["Block"].unique() if block.startswith("Type "))
    domain = types + list(KIND_COLORS)
    colors = [TYPE_COLORS[i % len(TYPE_COLORS)] for i in range(len(types))] + list(KIND_COLORS.values())
    return alt.Chart(frame).mark_bar(stroke="white", strokeWidth=0.5).encode(
        x=alt.X("Start:T", title=None),
        x2="End:T",
        y=alt.Y("Variant:N", title=None, sort=list(frame["Variant"].unique()), axis=alt.Axis(labelLimit=260)),
        color=alt.Color("Block:N", scale=alt.Scale(domain=domain, range=colors), legend=alt.Legend(title=None)),
        tooltip=["Variant", "Block", "Lot", "Start", "End", "Hours"],
    ).properties(height=70 * len(variants))


def plan_table(schedule: list[ScheduleEntry]) -> pd.DataFrame:
    """Lot sequence of one schedule with period, start, end and changeover before each lot."""
    rows, period, changeover_before_h = [], 0, 0.0
    for entry in schedule:
        if entry.kind is ActivityKind.CLEAN:
            period += 1
        elif entry.kind is ActivityKind.CHANGEOVER:
            changeover_before_h = entry.duration_h
        else:
            rows.append({"Period": period, "Lot ID": entry.lot.lot_id, "Type": entry.lot.vial_type,
                         "Vials": entry.lot.size_vials, "Start": entry.start, "End": entry.end,
                         "Fill time [h]": round(entry.duration_h, 2), "Changeover before [h]": changeover_before_h})
            changeover_before_h = 0.0
    return pd.DataFrame(rows, index=range(1, len(rows) + 1))


def show_results(results: dict) -> None:
    """Statistics, Gantt, plan tables and the Excel download."""
    st.subheader("Results")
    st.dataframe(statistics_table(results), width="stretch")
    st.altair_chart(gantt_chart(results), width="stretch")
    tabs = st.tabs([INPUT_ORDER, *results["schedules"]])
    for tab, schedule in zip(tabs, [results["input_schedule"], *results["schedules"].values()]):
        with tab:
            st.dataframe(plan_table(schedule), width="stretch")
    st.download_button("Download output Excel file", data=results["excel"], file_name=results["file_name"],
                       mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", type="primary")


def page() -> None:
    """Page layout: input, solver selection, run, results."""
    st.set_page_config(page_title="Filling Line Scheduler", layout="wide")
    st.title("Filling Line Scheduler")
    st.write("Schedules filling lots into clean windows on one filling line and compares the solvers. "
             "Uploaded files are processed in memory only and are not stored.")

    with st.expander("Input file format and sample"):
        st.markdown("- **Input Lots**: Lot ID, Type, Vials, one lot per row from row 2\n"
                    "- **Input Parameter**: named cells Speed, CHT, CD, StartDate, Solver\n"
                    "- **Input Change Over Matrix**: changeover hours from type (rows) to type (columns)")
        if SAMPLE_INPUT.is_file():
            st.download_button("Download sample input (invented data)", SAMPLE_INPUT.read_bytes(),
                               file_name=SAMPLE_INPUT.name)

    uploaded = st.file_uploader("Input Excel file", type=["xlsx", "xlsm"])
    use_sample = st.checkbox("Use the sample input instead", value=uploaded is None and SAMPLE_INPUT.is_file(),
                             disabled=not SAMPLE_INPUT.is_file())
    if uploaded is not None and not use_sample:
        file_name, data_bytes = uploaded.name, uploaded.getvalue()
    elif use_sample:
        file_name, data_bytes = SAMPLE_INPUT.name, SAMPLE_INPUT.read_bytes()
    else:
        st.info("Upload an input file or use the sample input.")
        return

    input_key = hashlib.sha256(data_bytes).hexdigest()
    try:
        data = read_input(data_bytes)
    except (InvalidFileException, BadZipFile):
        st.error(f"{file_name} cannot be opened as an Excel file.")
        return
    except (KeyError, ValueError) as error:
        st.error(f"Error in the input file: {error.args[0]}")
        return

    st.caption(f"{file_name}: {len(data['lots'])} lots, {len({lot.vial_type for lot in data['lots']})} types, "
               f"start {data['line'].start_date:%Y-%m-%d %H:%M}")
    for name, reason in main.UNAVAILABLE_SOLVERS.items():
        st.warning(f"Solver '{name}' is not available: {reason}")

    options = [*main.SOLVERS, main.ALL_SOLVERS]
    default = data["solver_name"] if data["solver_name"] in options else main.ALL_SOLVERS
    solver_name = st.selectbox("Solver", options, index=options.index(default))
    if "CP-SAT" in main.SOLVERS and solver_name in ("CP-SAT", main.ALL_SOLVERS):
        st.caption(f"CP-SAT runs for up to {main.CPSAT_TIME_LIMIT_S} seconds.")

    if st.button("Run", type="primary"):
        solver_names = list(main.SOLVERS) if solver_name == main.ALL_SOLVERS else [solver_name]
        try:
            results = run_solvers(data, solver_names)
        except (KeyError, ValueError, RuntimeError) as error:
            st.error(f"Error: {error.args[0] if error.args else error}")
            return
        buffer = BytesIO()
        build_workbook(results["input_schedule"], results["schedules"], results["line"],
                       results["runtimes_s"]).save(buffer)
        results["excel"] = buffer.getvalue()
        results["file_name"] = f"{Path(file_name).stem}_output_{datetime.now():%Y%m%d_%H%M%S}.xlsx"
        st.session_state["results"] = results
        st.session_state["results_input"] = input_key

    if "results" in st.session_state and st.session_state.get("results_input") == input_key:
        show_results(st.session_state["results"])


page()
