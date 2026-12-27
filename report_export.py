"""Excel (.xlsx) and CSV downloads for the SIM report tabs: info block, table, TOTAL row."""
import csv
import io
import re
from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

GREEN, GREEN_SOFT, GREY = "3F8A1D", "EAF6E2", "D9DEE3"
_thin = Side(style="thin", color=GREY)
BORDER = Border(left=_thin, right=_thin, top=_thin, bottom=_thin)
TOTAL_BORDER = Border(left=_thin, right=_thin, top=Side(style="medium", color=GREEN), bottom=Side(style="medium", color=GREEN))


def _nice(iso):
    return datetime.strptime(iso, "%Y-%m-%d").strftime("%d %b %Y")


def info_block(rep, period, start, end, filters, n_rows):
    return [("View", "Month-wise" if period == "month" else "Day-wise"),
            (rep["date_label"], f"{_nice(start)} to {_nice(end)}"), ("Filters", filters or "None"),
            ("Rows", n_rows), ("Downloaded", datetime.now().strftime("%d %b %Y, %H:%M"))]


def totals(cols, rows, numeric):
    t = [int(round(sum(float(r[i] or 0) for r in rows))) if c in numeric else "" for i, c in enumerate(cols)]
    first = next((i for i, c in enumerate(cols) if c not in numeric), 0)
    t[first] = "TOTAL"
    return t


def _date(col, v):
    try:
        if col == "MONTH":
            return datetime.strptime(str(v), "%Y-%m")
        if col == "DAY":
            return datetime.strptime(str(v), "%d/%m/%Y")
    except ValueError:
        pass
    return v


def build_xlsx(rep, period, start, end, filters, cols, rows, numeric, headings):
    wb = Workbook()
    ws = wb.active
    ws.title = rep["label"][:31]
    ws["A1"] = rep["title"]
    ws["A1"].font = Font(bold=True, size=16, color=GREEN)
    ws.row_dimensions[1].height = 26
    r = 2
    for k, v in info_block(rep, period, start, end, filters, len(rows)):
        r += 1
        ws.cell(r, 1, k).font = Font(bold=True, color="555555")
        c = ws.cell(r, 2, v)
        c.alignment = Alignment(horizontal="left")
        if k == "Rows":
            c.number_format = "#,##0"
    hdr = r + 2
    heads = [headings.get(c, c) for c in cols]
    for j, c in enumerate(cols, 1):
        cell = ws.cell(hdr, j, heads[j - 1])
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor=GREEN)
        cell.alignment = Alignment(horizontal="right" if c in numeric else "left", vertical="center", wrap_text=True)
        cell.border = BORDER
    ws.row_dimensions[hdr].height = 24
    row_n = hdr
    for k, row in enumerate(rows):
        row_n += 1
        for j, (c, v) in enumerate(zip(cols, row), 1):
            if c in numeric:
                cell = ws.cell(row_n, j, v if v != "" else None)
                cell.number_format = "#,##0"
                cell.alignment = Alignment(horizontal="right")
            else:
                v = _date(c, v)
                cell = ws.cell(row_n, j, v)
                if isinstance(v, datetime):
                    cell.number_format = "mmm yyyy" if c == "MONTH" else "dd mmm yyyy"
                    cell.alignment = Alignment(horizontal="left")
                else:
                    cell.number_format = "@"       # SIM numbers stay text: no 8.8E+18, no lost zeros
            cell.border = BORDER
            if k % 2:
                cell.fill = PatternFill("solid", fgColor="F7FAF5")
    tot = totals(cols, rows, numeric)
    row_n += 1
    for j, (c, v) in enumerate(zip(cols, tot), 1):
        cell = ws.cell(row_n, j, v if v != "" else None)
        cell.font = Font(bold=True, color="1F4D0E")
        cell.fill = PatternFill("solid", fgColor=GREEN_SOFT)
        cell.border = TOTAL_BORDER
        if c in numeric:
            cell.number_format = "#,##0"
            cell.alignment = Alignment(horizontal="right")
    for j, c in enumerate(cols, 1):
        longest = max([len(heads[j - 1]), len(f"{tot[j - 1]:,}" if isinstance(tot[j - 1], int) else str(tot[j - 1]))] +
                      [len(f"{x[j - 1]:,.0f}" if c in numeric and isinstance(x[j - 1], (int, float)) else str(x[j - 1])) for x in rows[:2000]])
        ws.column_dimensions[get_column_letter(j)].width = max(13, min(longest + 4, 48))
    ws.column_dimensions["A"].width = max(ws.column_dimensions["A"].width, 20)
    ws.freeze_panes = ws.cell(hdr + 1, 1)
    ws.auto_filter.ref = f"A{hdr}:{get_column_letter(len(cols))}{max(row_n - 1, hdr)}"
    ws.sheet_view.showGridLines = False
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_title_rows = f"{hdr}:{hdr}"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _text(v):
    s = str(v)
    if re.fullmatch(r"\d{10,}|\d{4}-\d{2}|\d{2}/\d{2}/\d{4}", s):
        return f'="{s}"'                    # keeps Excel from turning it into a date or 1.2E+15
    return "'" + s if s and s[0] in "=+@" else s


def build_csv(rep, period, start, end, filters, cols, rows, numeric, headings):
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\r\n")
    w.writerow([rep["title"]])
    for k, v in info_block(rep, period, start, end, filters, len(rows)):
        w.writerow([k, f'="{v}"' if k == "Downloaded" else v])
    w.writerow([])
    w.writerow([headings.get(c, c) for c in cols])
    for row in rows:
        w.writerow([v if c in numeric else _text(v) for c, v in zip(cols, row)])
    w.writerow(totals(cols, rows, numeric))
    return ("\ufeff" + out.getvalue()).encode("utf-8")
