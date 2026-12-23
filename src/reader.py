"""Reads parameters, changeover matrix and lots from the input Excel file."""
from datetime import datetime

from openpyxl import load_workbook
from openpyxl.workbook.workbook import Workbook

from models import ChangeoverMatrix, LineParameters, Lot


def open_input(path: str) -> Workbook:
    """Opens the input Excel file with calculated values instead of formulas."""
    return load_workbook(path, data_only=True)


def _named_value(wb: Workbook, name: str):
    """Returns the value of the cell the Excel name points to."""
    if name not in wb.defined_names:
        raise KeyError(f"Excel name '{name}' is missing in the input file")
    sheet, cell = next(wb.defined_names[name].destinations)
    return wb[sheet][cell].value


def read_line_parameters(wb: Workbook) -> LineParameters:
    """Reads speed, clean hold time, cleaning duration and plan start via their Excel names."""
    start_date = _named_value(wb, "StartDate")
    if not isinstance(start_date, datetime):
        raise ValueError(f"StartDate must be a date and time, found: {start_date!r}")
    return LineParameters(
        speed_vpm=float(_named_value(wb, "Speed")),
        clean_hold_h=float(_named_value(wb, "CHT")),
        clean_duration_h=float(_named_value(wb, "CD")),
        start_date=start_date,
    )



def read_solver(wb: Workbook) -> str:
    """Reads the selected solver (Excel name 'Solver')."""
    solver = _named_value(wb, "Solver")
    if solver is None or not str(solver).strip():
        raise ValueError("No solver selected in the input file")
    return str(solver).strip()

def read_changeover_matrix(wb: Workbook) -> ChangeoverMatrix:
    """Reads the changeover times from 'Input Change Over Matrix' (row = from type, column = to type).

    The types are in row 1 from B1 and in column A from A2; the first empty cell ends the list.
    """
    ws = wb["Input Change Over Matrix"]
    durations_h: dict[tuple[str, str], float] = {}

    row = 2
    from_type = ws.cell(row=row, column=1).value
    while from_type is not None:
        col = 2
        to_type = ws.cell(row=1, column=col).value
        while to_type is not None:
            cell = ws.cell(row=row, column=col)
            if cell.value is None:
                raise ValueError(f"Changeover from '{from_type}' to '{to_type}' is missing (cell {cell.coordinate})")
            durations_h[(str(from_type), str(to_type))] = float(cell.value)
            col += 1
            to_type = ws.cell(row=1, column=col).value
        row += 1
        from_type = ws.cell(row=row, column=1).value

    return ChangeoverMatrix(durations_h)


def read_lots(wb: Workbook, matrix: ChangeoverMatrix) -> list[Lot]:
    """Reads all lots from 'Input Lots' starting at row 2 until column A is empty.

    Every lot type must appear in the changeover matrix.
    """
    ws = wb["Input Lots"]
    lots: list[Lot] = []

    row = 2
    lot_id = ws.cell(row=row, column=1).value
    while lot_id is not None:
        vial_type = ws.cell(row=row, column=2).value
        size = ws.cell(row=row, column=3).value
        if vial_type is None or size is None:
            raise ValueError(f"Lot '{lot_id}' (row {row}): Type or Size is missing")
        if not matrix.has_type(str(vial_type)):
            raise ValueError(f"Lot '{lot_id}' (row {row}): type '{vial_type}' is missing in the changeover matrix")
        lots.append(Lot(lot_id=str(lot_id), vial_type=str(vial_type), size_vials=int(size)))
        row += 1
        lot_id = ws.cell(row=row, column=1).value

    return lots
