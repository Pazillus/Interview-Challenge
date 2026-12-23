# Filling Line Scheduler

Schedules filling lots into clean windows on one filling line and compares several
planning engines. Input and output are Excel files, so the plan can be used by a
manufacturing team without any code.

The problem: the line must be cleaned (24 h) before use and again at the latest 120 h
after each clean. Changing between lots takes 4 h for the same vial type and 8 h for a
different type. Lots cannot be split. Goal: finish all lots as early as possible.

## Engines
- **Greedy** (`src/greedy.py`): starts each clean period with the largest open lot, adds
  the largest fitting lot of the same type, otherwise the lot of another type that leaves
  the smallest gap, otherwise cleans.
- **Greedy AI Improved** (`src/greedy_ai_improved.py`): local search on top of the greedy
  result (move a lot, swap two lots, move a type block).
- **CP-SAT** (`src/cpsat.py`): exact model with Google OR-Tools; assigns lots to clean
  periods and orders the types inside each period. Time limit `CPSAT_TIME_LIMIT_S` in
  `src/main.py` (60 s).

All engines return only a lot sequence; `src/schedule.py` turns any sequence into the
timed schedule, so every engine is evaluated the same way.

## Requirements
- Windows with 64-bit Python 3.10 to 3.14 (https://www.python.org/downloads/).
  During installation, keep "py launcher" selected or tick "Add python.exe to PATH".
- Internet access on the first start (installs the packages openpyxl and ortools).

## Quick start (Windows)
1. Download the repository (green button "Code", then "Download ZIP") and extract the
   whole ZIP to a normal folder.
2. Double-click `Start.bat`. Windows may show a SmartScreen warning for downloaded
   scripts; choose "More info" and "Run anyway" only if you trust the source.
3. On the first start the tool creates a virtual environment `.venv` in its folder and
   installs the packages. This takes about a minute.
4. Select an input file in the dialog, e.g. `sample\Sample input (invented data).xlsx`,
   or drop an Excel file onto `Start.bat`.
5. The window shows the progress and stays open at the end. CP-SAT runs for up to
   60 seconds. The output is a new file `<input name>_output_<timestamp>.xlsx`
   next to the input file. The input file itself is never changed.

## Folders
- `sample/`  sample input with invented data
- `src/`     Python code: main, models, reader, schedule, writer, app (browser version),
             and the engines greedy, greedy_ai_improved, cpsat

## Input file
- Sheet "Input Lots": Lot ID, Type, Vials, one lot per row from row 2.
- Sheet "Input Parameter": named cells Speed (vials per minute), CHT (clean hold time),
  CD (clean duration), StartDate and Solver.
- Sheet "Input Change Over Matrix": changeover hours from type (rows) to type (columns).
  A new vial type is added in the type list (table in "Input Parameter", column A from row 9);
  the matrix headers extend automatically, then enter its changeover hours in the new row and column.
- Solver: "Greedy", "Greedy AI Improved", "CP-SAT" or "All". With more than one solver
  the output contains a "Statistics" tab comparing makespan, clean periods and runtime.

## Output file
- Input: the lots in the given order, as a baseline
- Plan_<solver>: the schedule with start and end of each lot, changeovers and KPIs
- Statistics: makespan, clean periods and runtime of all variants
- Gantt Line: all variants on one time axis
- Charts: fill time per lot and load per clean period
- Gantt_<solver>: one row per lot in half-hour steps

## Command line (alternative)
```
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python src\main.py "sample\Sample input (invented data).xlsx"
```
Without a path, the file dialog opens.

## Browser version (Streamlit)
`src/app.py` is a small web front end for the same engines: upload an input file,
choose a solver, view statistics, Gantt chart and plans, and download the output Excel
file. Uploaded files are processed in memory only.

Run locally:
```
pip install -r src\requirements.txt
streamlit run src\app.py
```
On Streamlit Community Cloud, use `src/app.py` as the main file path; the
dependencies are taken from `src/requirements.txt`.

## Note on CP-SAT
CP-SAT needs the package `ortools`. If it is missing, or if Windows blocks the OR-Tools
library when loading it (e.g. WinError 4551 from an application control policy), the
other engines still run: with "All" a note gives the reason, with "CP-SAT" alone the
program stops with a message.

## Use of AI
Parts of this code were written with an AI assistant (Claude, Anthropic) from my
specifications. For further details please read the last section of "Filling Line Scheduling - Solution Overview.docx"
