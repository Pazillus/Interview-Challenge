"""Writes the schedules as an Excel file (input, plans, statistics, Gantt charts, charts)."""
from datetime import datetime, timedelta
from pathlib import Path

from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.chart.marker import DataPoint
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from models import ActivityKind, LineParameters, ScheduleEntry

HEADER_FILL = PatternFill("solid", fgColor="1F4E78")
HEADER_FONT = Font(bold=True, color="FFFFFF")
PERIOD_FILL = PatternFill("solid", fgColor="DDEBF7")
DATETIME_FORMAT = "[$-409]ddd yyyy-mm-dd hh:mm"

PLAN_COLUMNS = [
    ("Pos", 6),
    ("Period", 9),
    ("Lot ID", 9),
    ("Type", 6),
    ("Vials", 12),
    ("Start", 21),
    ("End", 21),
    ("Fill time [h]", 12),
    ("Changeover before [h]", 14),
]
KPI_COLUMN = 11

KIND_COLORS = {
    ActivityKind.CLEAN: "7F7F7F",
    ActivityKind.CHANGEOVER: "F4B183",
    ActivityKind.FILL: "2E75B6",
}
TYPE_COLORS = ["2E75B6", "70AD47", "FFC000", "7030A0", "C00000", "00B0F0", "00897B", "8FAADC"]
REST_COLOR = "BFBFBF"
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

SLOT_H = 0.5
GANTT_FIRST_COLUMN = 4
LINE_GANTT_FIRST_COLUMN = 2
CHART_COLUMN_STEP = 10
CHART_DATA_FIRST_COLUMN = 80
CHART_DATA_COLUMN_STEP = 20


def write_output(input_path: str, input_schedule: list[ScheduleEntry],
                 solver_schedules: dict[str, list[ScheduleEntry]], line: LineParameters,
                 runtimes_s: dict[str, float]) -> Path:
    """Creates the output Excel file next to the input file and returns its path."""
    workbook = build_workbook(input_schedule, solver_schedules, line, runtimes_s)
    path = output_path(input_path)
    try:
        workbook.save(path)
    except PermissionError:
        path = ask_save_path(path)
        workbook.save(path)
    return path


def build_workbook(input_schedule: list[ScheduleEntry], solver_schedules: dict[str, list[ScheduleEntry]],
                   line: LineParameters, runtimes_s: dict[str, float]) -> Workbook:
    """Builds the output workbook in memory.

    solver_schedules holds the schedule of each solver that ran (name -> schedule), runtimes_s its runtime.
    Tabs: Input, Plan_<solver>, Statistics (only with several solvers), Gantt Line, Charts, Gantt_<solver>.
    """
    workbook = Workbook()
    colors = type_colors(input_schedule)

    input_sheet = workbook.active
    input_sheet.title = "Input"
    write_plan_sheet(input_sheet, input_schedule)

    for name, schedule in solver_schedules.items():
        write_plan_sheet(workbook.create_sheet(f"Plan_{name}"), schedule)

    if len(solver_schedules) > 1:
        write_statistics_sheet(workbook.create_sheet("Statistics"), input_schedule, solver_schedules, runtimes_s)

    variants = {"Input order": input_schedule, **solver_schedules}
    write_line_gantt_sheet(workbook.create_sheet("Gantt Line"), variants, colors)
    write_chart_sheet(workbook.create_sheet("Charts"), variants, line, colors)

    for name, schedule in solver_schedules.items():
        write_gantt_sheet(workbook.create_sheet(f"Gantt_{name}"), schedule)
    return workbook


def output_path(input_path: str) -> Path:
    """Output file name: input name + '_output_' + timestamp, in the folder of the input file."""
    source = Path(input_path)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return source.with_name(f"{source.stem}_output_{timestamp}.xlsx")


def ask_save_path(suggested: Path) -> Path:
    """Asks for a target in a save dialog when the input folder is not writable."""
    from tkinter import Tk, filedialog

    root = Tk()
    root.withdraw()
    chosen = filedialog.asksaveasfilename(
        initialfile=suggested.name,
        defaultextension=".xlsx",
        filetypes=[("Excel", "*.xlsx")],
    )
    root.destroy()
    if not chosen:
        raise PermissionError(f"No write permission for {suggested} and no other location selected")
    return Path(chosen)


def write_plan_sheet(sheet: Worksheet, schedule: list[ScheduleEntry]) -> None:
    """Writes the lot sequence as a list with the KPIs next to it."""
    write_header(sheet)

    row = 2
    period = 0
    changeover_before_h = 0.0
    for entry in schedule:
        if entry.kind is ActivityKind.CLEAN:
            period += 1
        elif entry.kind is ActivityKind.CHANGEOVER:
            changeover_before_h = entry.duration_h
        else:
            write_lot_row(sheet, row, row - 1, period, entry, changeover_before_h)
            row += 1
            changeover_before_h = 0.0

    write_kpis(sheet, schedule)


def write_header(sheet: Worksheet) -> None:
    """Header row of the lot list with column widths."""
    for column, (title, width) in enumerate(PLAN_COLUMNS, start=1):
        cell = sheet.cell(row=1, column=column, value=title)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", wrap_text=True)
        sheet.column_dimensions[cell.column_letter].width = width
    sheet.row_dimensions[1].height = 30
    sheet.freeze_panes = "A2"


def write_lot_row(sheet: Worksheet, row: int, position: int, period: int,
                  fill_entry: ScheduleEntry, changeover_before_h: float) -> None:
    """One row per lot; periods shaded alternately light blue and white."""
    lot = fill_entry.lot
    values = [
        position,
        period,
        lot.lot_id,
        lot.vial_type,
        lot.size_vials,
        fill_entry.start,
        fill_entry.end,
        round(fill_entry.duration_h, 2),
        changeover_before_h or None,
    ]
    for column, value in enumerate(values, start=1):
        cell = sheet.cell(row=row, column=column, value=value)
        if period % 2 == 1:
            cell.fill = PERIOD_FILL
        if column <= 4:
            cell.alignment = Alignment(horizontal="center")

    sheet.cell(row=row, column=5).number_format = "#,##0"
    sheet.cell(row=row, column=6).number_format = DATETIME_FORMAT
    sheet.cell(row=row, column=7).number_format = DATETIME_FORMAT
    sheet.cell(row=row, column=8).number_format = "0.00"


def schedule_kpis(schedule: list[ScheduleEntry]) -> list[tuple[str, object, str | None]]:
    """KPIs of a schedule as (name, value, unit); used by the plan tabs."""
    changeovers = [e for e in schedule if e.kind is ActivityKind.CHANGEOVER]
    cleans = [e for e in schedule if e.kind is ActivityKind.CLEAN]
    fills = [e for e in schedule if e.kind is ActivityKind.FILL]
    plan_start = schedule[0].start
    plan_end = schedule[-1].end

    return [
        ("Changeovers", len(changeovers), "count"),
        ("Changeover time", sum(e.duration_h for e in changeovers), "h"),
        ("Cleans", len(cleans), "count"),
        ("Total cleaning time", sum(e.duration_h for e in cleans), "h"),
        ("Total fill time", round(sum(e.duration_h for e in fills), 1), "h"),
        ("Makespan", round((plan_end - plan_start).total_seconds() / 3600, 1), "h"),
        ("Plan start", plan_start, None),
        ("Plan end", plan_end, None),
    ]


def write_kpis(sheet: Worksheet, schedule: list[ScheduleEntry]) -> None:
    """KPI block to the right of the lot list."""
    kpis = schedule_kpis(schedule)

    for column in range(KPI_COLUMN, KPI_COLUMN + 3):
        sheet.cell(row=1, column=column).fill = HEADER_FILL
    title = sheet.cell(row=1, column=KPI_COLUMN, value="KPIs")
    title.font = HEADER_FONT

    for row, (name, value, unit) in enumerate(kpis, start=2):
        sheet.cell(row=row, column=KPI_COLUMN, value=name)
        value_cell = sheet.cell(row=row, column=KPI_COLUMN + 1, value=value)
        value_cell.alignment = Alignment(horizontal="right")
        if isinstance(value, datetime):
            value_cell.number_format = "yyyy-mm-dd hh:mm"
        sheet.cell(row=row, column=KPI_COLUMN + 2, value=unit)

    sheet.column_dimensions["K"].width = 24
    sheet.column_dimensions["L"].width = 15
    sheet.column_dimensions["M"].width = 8


def write_statistics_sheet(sheet: Worksheet, input_schedule: list[ScheduleEntry],
                           solver_schedules: dict[str, list[ScheduleEntry]], runtimes_s: dict[str, float]) -> None:
    """Solver comparison: makespan, number of clean periods and runtime."""
    variants = {"Input order": input_schedule, **solver_schedules}
    rows = [
        ("Makespan", "h", {name: round(makespan_of(s), 1) for name, s in variants.items()}),
        ("Clean periods", "count", {name: len(split_into_periods(s)) for name, s in variants.items()}),
        ("Runtime", "ms", {name: round(seconds * 1000, 1) for name, seconds in runtimes_s.items()}),
    ]

    headers = ["KPI", "Unit", *variants]
    for column, title in enumerate(headers, start=1):
        cell = sheet.cell(row=1, column=column, value=title)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", wrap_text=True)
        sheet.column_dimensions[cell.column_letter].width = 26 if column == 1 else (9 if column == 2 else 20)

    for row, (kpi_name, unit, values) in enumerate(rows, start=2):
        sheet.cell(row=row, column=1, value=kpi_name)
        sheet.cell(row=row, column=2, value=unit)
        for column, name in enumerate(variants, start=3):
            sheet.cell(row=row, column=column, value=values.get(name))

    sheet.freeze_panes = "C2"


def makespan_of(schedule: list[ScheduleEntry]) -> float:
    """Makespan of a schedule in hours."""
    return (schedule[-1].end - schedule[0].start).total_seconds() / 3600


def type_colors(schedule: list[ScheduleEntry]) -> dict[str, str]:
    """Fixed colour per vial type, assigned alphabetically."""
    types = sorted({e.lot.vial_type for e in schedule if e.lot is not None})
    return {vial_type: TYPE_COLORS[i % len(TYPE_COLORS)] for i, vial_type in enumerate(types)}


def split_into_periods(schedule: list[ScheduleEntry]) -> list[list[ScheduleEntry]]:
    """Splits the schedule at the cleans into periods (without the cleans themselves)."""
    periods: list[list[ScheduleEntry]] = []
    for entry in schedule:
        if entry.kind is ActivityKind.CLEAN:
            periods.append([])
        else:
            periods[-1].append(entry)
    return [period for period in periods if period]


def slot_count(plan_start: datetime, plan_end: datetime) -> int:
    """Number of half-hour cells covering the time span."""
    hours = (plan_end - plan_start).total_seconds() / 3600
    return int(-(-hours // SLOT_H))


def slots_of(entry: ScheduleEntry, plan_start: datetime) -> range:
    """Cell indices whose centre lies within the entry."""
    start_h = (entry.start - plan_start).total_seconds() / 3600
    end_h = (entry.end - plan_start).total_seconds() / 3600
    first = int(start_h / SLOT_H + 0.5)
    last = int(end_h / SLOT_H + 0.5)
    return range(first, last)


def write_time_header(sheet: Worksheet, plan_start: datetime, slots: int, first_column: int) -> None:
    """Row 1: day (across all cells of the day), row 2: hour (across two cells)."""
    day_first_column = first_column
    for slot in range(slots):
        column = first_column + slot
        sheet.column_dimensions[get_column_letter(column)].width = 1.4
        time = plan_start + timedelta(hours=slot * SLOT_H)

        is_new_day = slot == 0 or time.date() != (time - timedelta(hours=SLOT_H)).date()
        if is_new_day:
            if slot > 0:
                sheet.merge_cells(start_row=1, start_column=day_first_column, end_row=1, end_column=column - 1)
            day_first_column = column
            day_cell = sheet.cell(row=1, column=column, value=f"{WEEKDAYS[time.weekday()]} {time:%Y-%m-%d}")
            day_cell.font = Font(bold=True)

        if time.minute == 0:
            hour_cell = sheet.cell(row=2, column=column, value=time.hour)
            hour_cell.font = Font(size=7)
            hour_cell.alignment = Alignment(horizontal="center")
            if slot + 1 < slots:
                sheet.merge_cells(start_row=2, start_column=column, end_row=2, end_column=column + 1)

    sheet.merge_cells(start_row=1, start_column=day_first_column, end_row=1, end_column=first_column + slots - 1)


def paint_entry(sheet: Worksheet, row: int, entry: ScheduleEntry, plan_start: datetime,
                first_column: int, color: str, label: str | None = None) -> None:
    """Colours the cells of an entry; optionally with a label in the first cell."""
    fill = PatternFill("solid", fgColor=color)
    for i, slot in enumerate(slots_of(entry, plan_start)):
        cell = sheet.cell(row=row, column=first_column + slot)
        cell.fill = fill
        if i == 0:
            cell.border = Border(left=Side(style="medium", color="FFFFFF"))
            if label:
                cell.value = label
                cell.font = Font(size=8, bold=True, color="FFFFFF")


def write_legend(sheet: Worksheet, first_row: int, items: list[tuple[str, str]], text_column: int) -> None:
    """Colour legend: colour cell in column text_column - 1, text next to it."""
    for row, (text, color) in enumerate(items, start=first_row):
        sheet.cell(row=row, column=text_column - 1).fill = PatternFill("solid", fgColor=color)
        sheet.cell(row=row, column=text_column, value=text)


def write_gantt_sheet(sheet: Worksheet, schedule: list[ScheduleEntry]) -> None:
    """Gantt from the product view: cleans at the top, below one row per lot."""
    plan_start = schedule[0].start
    slots = slot_count(plan_start, schedule[-1].end)
    write_time_header(sheet, plan_start, slots, GANTT_FIRST_COLUMN)

    for column, (title, width) in enumerate([("Lot", 10), ("Type", 5), ("Per.", 5)], start=1):
        sheet.cell(row=3, column=column, value=title).font = Font(bold=True)
        sheet.column_dimensions[get_column_letter(column)].width = width
    sheet.cell(row=4, column=1, value="Clean").font = Font(bold=True)

    lot_row = 4
    period = 0
    current_lot_id = None
    for entry in schedule:
        if entry.kind is ActivityKind.CLEAN:
            period += 1
            paint_entry(sheet, 4, entry, plan_start, GANTT_FIRST_COLUMN, KIND_COLORS[entry.kind])
            continue
        if entry.lot.lot_id != current_lot_id:
            lot_row += 1
            current_lot_id = entry.lot.lot_id
            sheet.cell(row=lot_row, column=1, value=entry.lot.lot_id)
            sheet.cell(row=lot_row, column=2, value=entry.lot.vial_type)
            sheet.cell(row=lot_row, column=3, value=period)
        paint_entry(sheet, lot_row, entry, plan_start, GANTT_FIRST_COLUMN, KIND_COLORS[entry.kind])

    sheet.freeze_panes = sheet.cell(row=4, column=GANTT_FIRST_COLUMN)
    write_legend(sheet, lot_row + 2, [("Fill", KIND_COLORS[ActivityKind.FILL]),
                                      ("Changeover", KIND_COLORS[ActivityKind.CHANGEOVER]),
                                      ("Clean", KIND_COLORS[ActivityKind.CLEAN])], text_column=2)


def write_line_gantt_sheet(sheet: Worksheet, variants: dict[str, list[ScheduleEntry]],
                           colors: dict[str, str]) -> None:
    """Gantt from the equipment view: one row per variant on a shared time axis."""
    plan_start = min(schedule[0].start for schedule in variants.values())
    plan_end = max(schedule[-1].end for schedule in variants.values())
    write_time_header(sheet, plan_start, slot_count(plan_start, plan_end), LINE_GANTT_FIRST_COLUMN)
    sheet.column_dimensions["A"].width = 40

    for row, (name, schedule) in enumerate(variants.items(), start=4):
        makespan_h = (schedule[-1].end - schedule[0].start).total_seconds() / 3600
        sheet.cell(row=row, column=1, value=f"Filling Line – {name} ({makespan_h:.1f} h)").font = Font(bold=True)
        sheet.row_dimensions[row].height = 28
        for entry in schedule:
            if entry.kind is ActivityKind.FILL:
                paint_entry(sheet, row, entry, plan_start, LINE_GANTT_FIRST_COLUMN,
                            colors[entry.lot.vial_type], label=entry.lot.lot_id)
            else:
                paint_entry(sheet, row, entry, plan_start, LINE_GANTT_FIRST_COLUMN, KIND_COLORS[entry.kind])

    sheet.freeze_panes = sheet.cell(row=4, column=LINE_GANTT_FIRST_COLUMN)
    legend = [(f"Type {vial_type}", color) for vial_type, color in colors.items()]
    legend += [("Changeover", KIND_COLORS[ActivityKind.CHANGEOVER]), ("Clean", KIND_COLORS[ActivityKind.CLEAN])]
    for row, (text, color) in enumerate(legend, start=len(variants) + 6):
        sheet.cell(row=row, column=1, value=text)
        sheet.cell(row=row, column=2).fill = PatternFill("solid", fgColor=color)
        sheet.cell(row=row, column=3).fill = PatternFill("solid", fgColor=color)


def write_chart_sheet(sheet: Worksheet, variants: dict[str, list[ScheduleEntry]],
                      line: LineParameters, colors: dict[str, str]) -> None:
    """Two charts per variant stacked, variants side by side, all on the same scale."""
    fills = [e for schedule in variants.values() for e in schedule if e.kind is ActivityKind.FILL]
    lot_axis_max = (int(max(e.duration_h for e in fills) // 10) + 1) * 10
    period_axis_max = line.clean_hold_h + 10

    for index, (title, schedule) in enumerate(variants.items()):
        anchor_column = get_column_letter(2 + index * CHART_COLUMN_STEP)
        data_column = CHART_DATA_FIRST_COLUMN + index * CHART_DATA_COLUMN_STEP
        write_variant_summary(sheet, title, schedule, anchor_column)
        lot_chart = lot_duration_chart(sheet, title, schedule, colors, data_column, lot_axis_max)
        sheet.add_chart(lot_chart, f"{anchor_column}3")
        period_chart = period_load_chart(sheet, title, schedule, line, colors, data_column, period_axis_max)
        sheet.add_chart(period_chart, f"{anchor_column}20")

    legend = [(f"Type {vial_type}", color) for vial_type, color in colors.items()]
    legend += [("Changeover", KIND_COLORS[ActivityKind.CHANGEOVER]), ("Remaining time to clean hold", REST_COLOR)]
    write_legend(sheet, 37, legend, text_column=3)


def write_variant_summary(sheet: Worksheet, title: str, schedule: list[ScheduleEntry], anchor_column: str) -> None:
    """Title and KPI line above the charts of a variant."""
    changeovers = [e for e in schedule if e.kind is ActivityKind.CHANGEOVER]
    cleans = [e for e in schedule if e.kind is ActivityKind.CLEAN]
    makespan_h = (schedule[-1].end - schedule[0].start).total_seconds() / 3600
    sheet[f"{anchor_column}1"] = title
    sheet[f"{anchor_column}1"].font = Font(bold=True, size=13)
    sheet[f"{anchor_column}2"] = (f"{len(cleans)} cleans · {len(changeovers)} changeovers "
                                  f"({sum(e.duration_h for e in changeovers):g} h) · makespan {makespan_h:.1f} h")
    sheet[f"{anchor_column}2"].font = Font(size=10, color="595959")


def lot_duration_chart(sheet: Worksheet, title: str, schedule: list[ScheduleEntry], colors: dict[str, str],
                       data_column: int, axis_max: float) -> BarChart:
    """One bar per lot in schedule order, coloured by type (one data column per type)."""
    types = list(colors)
    fills = [e for e in schedule if e.kind is ActivityKind.FILL]

    sheet.cell(row=2, column=data_column, value="Lot")
    for i, vial_type in enumerate(types, start=1):
        sheet.cell(row=2, column=data_column + i, value=f"Type {vial_type}")
    for row, entry in enumerate(fills, start=3):
        sheet.cell(row=row, column=data_column, value=entry.lot.lot_id)
        sheet.cell(row=row, column=data_column + 1 + types.index(entry.lot.vial_type), value=round(entry.duration_h, 2))

    chart = BarChart()
    chart.type = "col"
    chart.grouping = "stacked"
    chart.overlap = 100
    chart.gapWidth = 40
    chart.title = f"Fill time per lot – {title}"
    chart.y_axis.title = "Hours"
    chart.add_data(Reference(sheet, min_col=data_column + 1, max_col=data_column + len(types),
                             min_row=2, max_row=2 + len(fills)), titles_from_data=True)
    chart.set_categories(Reference(sheet, min_col=data_column, min_row=3, max_row=2 + len(fills)))
    for series, vial_type in zip(chart.series, types):
        series.graphicalProperties.solidFill = colors[vial_type]
        series.graphicalProperties.line.noFill = True
    format_chart(chart, axis_max)
    chart.legend.position = "b"
    return chart


def period_load_chart(sheet: Worksheet, title: str, schedule: list[ScheduleEntry], line: LineParameters,
                      colors: dict[str, str], data_column: int, axis_max: float) -> BarChart:
    """Stacked bar per period: lots by type, changeovers, remaining time to the clean hold time."""
    periods = split_into_periods(schedule)
    blocks_per_period = []
    for period in periods:
        blocks = [(round(e.duration_h, 2),
                   colors[e.lot.vial_type] if e.kind is ActivityKind.FILL else KIND_COLORS[e.kind])
                  for e in period]
        used_h = sum(e.duration_h for e in period)
        blocks.append((round(line.clean_hold_h - used_h, 2), REST_COLOR))
        blocks_per_period.append(blocks)
    block_count = max(len(blocks) for blocks in blocks_per_period)

    lot_count = sum(1 for e in schedule if e.kind is ActivityKind.FILL)
    header_row = lot_count + 5
    sheet.cell(row=header_row, column=data_column, value="Period")
    for i in range(block_count):
        sheet.cell(row=header_row, column=data_column + 1 + i, value=f"Block {i + 1}")
    for row, blocks in enumerate(blocks_per_period, start=header_row + 1):
        sheet.cell(row=row, column=data_column, value=f"P{row - header_row}")
        for i, (hours, _) in enumerate(blocks):
            sheet.cell(row=row, column=data_column + 1 + i, value=hours)

    chart = BarChart()
    chart.type = "col"
    chart.grouping = "stacked"
    chart.overlap = 100
    chart.gapWidth = 60
    chart.title = f"Load per period – {title}"
    chart.y_axis.title = "Hours"
    chart.add_data(Reference(sheet, min_col=data_column + 1, max_col=data_column + block_count,
                             min_row=header_row, max_row=header_row + len(periods)), titles_from_data=True)
    chart.set_categories(Reference(sheet, min_col=data_column, min_row=header_row + 1,
                                   max_row=header_row + len(periods)))
    for block_index, series in enumerate(chart.series):
        series.graphicalProperties.line.solidFill = "FFFFFF"
        for period_index, blocks in enumerate(blocks_per_period):
            if block_index < len(blocks):
                point = DataPoint(idx=period_index)
                point.graphicalProperties.solidFill = blocks[block_index][1]
                point.graphicalProperties.line.solidFill = "FFFFFF"
                series.dPt.append(point)
    format_chart(chart, axis_max)
    chart.legend = None
    return chart


def format_chart(chart: BarChart, axis_max: float) -> None:
    """Shared size and fixed y-scale so that all variants are comparable."""
    chart.y_axis.scaling.min = 0
    chart.y_axis.scaling.max = axis_max
    chart.x_axis.delete = False
    chart.y_axis.delete = False
    chart.height = 8
    chart.width = 17
