"""Revenue downloads: a formatted Excel file (.xlsx) and a tidy CSV.

Both have the same layout: a small info block (what was searched), the table with readable headings,
a TOTAL row, and - for "All sites total" - a second list that shows which sites make up the total."""
import csv
import io
import re
from datetime import datetime

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

PERIOD_TEXT = {"month": "Month-wise", "day": "Day-wise"}
SCOPE_TEXT = {"per_site": "Each site", "all": "All sites total", "combined": "Selected sites total"}
HEADINGS = {"SITE_ID": "Site ID", "MONTH": "Month", "DAY": "Date", "NO_OF_DAYS": "Days with data",
            "TOTAL_REVENUE": "Total revenue", "AVG_REV": "Avg. Rev", "VOICE_REVENUE": "Voice revenue",
            "DATA_REVENUE": "Data revenue", "SMS_REVENUE": "SMS revenue"}
NUM_COLS = ("NO_OF_DAYS", "TOTAL_REVENUE", "AVG_REV", "VOICE_REVENUE", "DATA_REVENUE", "SMS_REVENUE")
MONEY_COLS = ("TOTAL_REVENUE", "VOICE_REVENUE", "DATA_REVENUE", "SMS_REVENUE")

GREEN, GREEN_SOFT, GREY = "3F8A1D", "EAF6E2", "D9DEE3"
_thin = Side(style="thin", color=GREY)
BORDER = Border(left=_thin, right=_thin, top=_thin, bottom=_thin)
TOTAL_BORDER = Border(left=_thin, right=_thin, top=Side(style="medium", color=GREEN), bottom=Side(style="medium", color=GREEN))


def _nice_date(iso):
    return datetime.strptime(iso, "%Y-%m-%d").strftime("%d %b %Y")


def _info(meta, n_rows, filters, n_sites=None):
    sites = SCOPE_TEXT.get(meta["scope"], meta["scope"])
    if meta["scope"] == "all" and n_sites is not None:
        sites += f" ({n_sites:,} sites)"
    elif meta["scope"] == "per_site":
        sites += f" ({len(meta['sites']):,} Site ID{'s' if len(meta['sites']) != 1 else ''} searched)"
    return [("View", PERIOD_TEXT.get(meta["period"], meta["period"])),
            ("Sites", sites),
            ("Date range", f"{_nice_date(meta['start'])} to {_nice_date(meta['end'])}"),
            ("Filters", filters or "None"),
            ("Rows", n_rows),
            ("Downloaded", datetime.now().strftime("%d %b %Y, %H:%M"))]


def _totals(cols, rows, scope, with_days):
    """Sum of every money column. 'Days with data' is added up only where that makes sense (all sites total)."""
    out = []
    for i, c in enumerate(cols):
        if c in MONEY_COLS:
            out.append(int(round(sum(float(r[i] or 0) for r in rows))))
        elif c == "NO_OF_DAYS":
            out.append(int(round(sum(float(r[i] or 0) for r in rows))) if with_days else "")
        else:
            out.append("")
    if "AVG_REV" in cols and "NO_OF_DAYS" in cols:      # average over the whole range, not a sum of averages
        days = sum(float(r[cols.index("NO_OF_DAYS")] or 0) for r in rows)
        out[cols.index("AVG_REV")] = int(round(out[cols.index("TOTAL_REVENUE")] / days)) if days else ""
    first_text = next((i for i, c in enumerate(cols) if c not in NUM_COLS), 0)
    out[first_text] = "TOTAL"
    return out


def _to_date(col, v):
    """Month '2026-11' -> 1 Nov 2026, Day '03/12/2026' -> 3 Dec 2026 (real Excel dates, so they sort properly)."""
    try:
        if col == "MONTH":
            return datetime.strptime(str(v), "%Y-%m")
        if col == "DAY":
            return datetime.strptime(str(v), "%d/%m/%Y")
    except ValueError:
        pass
    return v


# ------------------------------------------------------------------ Excel
def _sheet_table(ws, start_row, cols, rows, total, date_formats):
    """Writes header + rows + total row at start_row. Returns (header_row, last_data_row, total_row)."""
    hdr = start_row
    for j, c in enumerate(cols, 1):
        cell = ws.cell(hdr, j, HEADINGS.get(c, c))
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor=GREEN)
        cell.alignment = Alignment(horizontal="right" if c in NUM_COLS else "left", vertical="center", wrap_text=True)
        cell.border = BORDER
    ws.row_dimensions[hdr].height = 22
    r = hdr
    for k, row in enumerate(rows):
        r += 1
        for j, (c, v) in enumerate(zip(cols, row), 1):
            if c in NUM_COLS:
                cell = ws.cell(r, j, v if v != "" else None)
                cell.number_format = "#,##0"
                cell.alignment = Alignment(horizontal="right")
            else:
                v = _to_date(c, v)
                cell = ws.cell(r, j, v)
                if isinstance(v, datetime):
                    cell.number_format = date_formats[c]
                    cell.alignment = Alignment(horizontal="left")
                else:
                    cell.number_format = "@"          # IDs stay text: no 4.7E+14, no lost leading zeros
            cell.border = BORDER
            if k % 2:
                cell.fill = PatternFill("solid", fgColor="F7FAF5")
    r += 1
    for j, (c, v) in enumerate(zip(cols, total), 1):
        cell = ws.cell(r, j, v if v != "" else None)
        cell.font = Font(bold=True, color="1F4D0E")
        cell.fill = PatternFill("solid", fgColor=GREEN_SOFT)
        cell.border = TOTAL_BORDER
        if c in NUM_COLS:
            cell.number_format = "#,##0"
            cell.alignment = Alignment(horizontal="right")
    return hdr, hdr + len(rows), r


def _widths(ws, cols, rows, total, headings, first_col=1, min_w=12):
    for j, c in enumerate(cols, first_col):
        longest = len(headings[j - first_col])
        for v in [t[j - first_col] for t in rows] + [total[j - first_col]]:
            s = f"{v:,.0f}" if isinstance(v, (int, float)) and c in NUM_COLS else str(v)
            longest = max(longest, len(s))
        ws.column_dimensions[get_column_letter(j)].width = max(min_w, min(longest + 4, 45))


def _title(ws, text, info):
    ws["A1"] = text
    ws["A1"].font = Font(bold=True, size=16, color=GREEN)
    ws.row_dimensions[1].height = 26
    r = 2
    for k, v in info:
        r += 1
        ws.cell(r, 1, k).font = Font(bold=True, color="555555")
        c = ws.cell(r, 2, v)
        c.alignment = Alignment(horizontal="left")
        if k == "Rows":
            c.number_format = "#,##0"
    return r + 2          # one blank line, then the table


def _finish(ws, hdr, last, ncols):
    ws.freeze_panes = ws.cell(hdr + 1, 1)
    ws.auto_filter.ref = f"A{hdr}:{get_column_letter(ncols)}{max(last, hdr)}"
    ws.sheet_view.showGridLines = False
    ws.page_setup.orientation = "landscape"
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_title_rows = f"{hdr}:{hdr}"


def build_xlsx(meta, cols, rows, filters="", site_cols=None, site_rows=None, sites_truncated=False):
    wb = Workbook()
    ws = wb.active
    ws.title = "Revenue"
    n_sites = len(site_rows) if site_rows is not None else None
    total = _totals(cols, rows, meta["scope"], with_days=meta["scope"] == "all")
    start = _title(ws, "Site Revenue Report", _info(meta, len(rows), filters, n_sites))
    hdr, last, _ = _sheet_table(ws, start, cols, rows, total, {"MONTH": "mmm yyyy", "DAY": "dd mmm yyyy"})
    _widths(ws, cols, rows, total, [HEADINGS.get(c, c) for c in cols])
    ws.column_dimensions["A"].width = max(ws.column_dimensions["A"].width, 18)
    _finish(ws, hdr, last, len(cols))

    if site_rows is not None:                   # "All sites total": which sites are inside the total
        s2 = wb.create_sheet("Sites included")
        st = _totals(site_cols, site_rows, "per_site", with_days=False)
        info = [("Report", "Sites included in the all-sites total"),
                ("Date range", f"{_nice_date(meta['start'])} to {_nice_date(meta['end'])}"),
                ("Sites", n_sites)]
        if sites_truncated:
            info.append(("Note", "List is cut off at the row limit, so it does not add up to the full total."))
        first = _title(s2, "Sites included", info)
        s2["B5"].number_format = "#,##0"
        h2, l2, _ = _sheet_table(s2, first, site_cols, site_rows, st, {})
        _widths(s2, site_cols, site_rows, st, [HEADINGS.get(c, c) for c in site_cols])
        _finish(s2, h2, l2, len(site_cols))

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ------------------------------------------------------------------ CSV
def _text(v):
    """Keep things Excel would otherwise 'help' with (dates, long numbers) as plain text."""
    s = str(v)
    if re.fullmatch(r"\d{10,}|\d{4}-\d{2}|\d{2}/\d{2}/\d{4}", s):
        return f'="{s}"'
    return "'" + s if s[:1] in "=+@" else s


def build_csv(meta, cols, rows, filters="", site_cols=None, site_rows=None, sites_truncated=False):
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\r\n")
    n_sites = len(site_rows) if site_rows is not None else None
    w.writerow(["Site Revenue Report"])
    for k, v in _info(meta, len(rows), filters, n_sites):
        w.writerow([k, f'="{v}"' if k == "Downloaded" else v])
    w.writerow([])

    def table(c, r, tot):
        w.writerow([HEADINGS.get(x, x) for x in c])
        for row in r:
            w.writerow([v if x in NUM_COLS else _text(v) for x, v in zip(c, row)])
        w.writerow(tot)

    table(cols, rows, _totals(cols, rows, meta["scope"], with_days=meta["scope"] == "all"))
    if site_rows is not None:
        w.writerow([])
        w.writerow([f"Sites included in the total ({n_sites:,})"])
        if sites_truncated:
            w.writerow(["Note: list is cut off at the row limit"])
        table(site_cols, site_rows, _totals(site_cols, site_rows, "per_site", with_days=False))
    return ("\ufeff" + out.getvalue()).encode("utf-8")