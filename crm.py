"""CRM VISIT: customer care / point visit reports, kept in crm.db (SQLite, next to users.db and leave.db)."""
import io
import sqlite3
from datetime import date, datetime

import config
from crm_points import POINTS

DB = config.CRM_DB

RATING = ("Excellent", "Good", "Satisfactory", "Poor")
YESNO = ("Yes", "No")
FLOORS = ("Ground floor", "1st floor", "2nd floor", "3rd floor", "4th floor", "5th floor")       # anything else: "Others", typed by the user
OFFDAY = ("Closed on Friday", "Closed on Friday & Saturday", "Closed on Saturday", "Open all days")
AC_FAN = ("AC & Fan working", "Fan working, no AC", "AC not working", "No AC or Fan")
LINK = ("DDN working", "ISP / Broadband working", "Intranet only", "No connection (modem used)")
MOBILE_NET = ("Excellent", "Good", "Poor", "No signal")
DIVISIONS = ("Barishal", "Chattogram", "Dhaka", "Khulna", "Mymensingh", "Rajshahi", "Rangpur", "Sylhet")
DISTRICTS = {      # division -> its districts
    "Barishal": ("Barguna", "Barishal", "Bhola", "Jhalokati", "Patuakhali", "Pirojpur"),
    "Chattogram": ("Bandarban", "Brahmanbaria", "Chandpur", "Chittagong", "Cox's Bazar", "Cumilla", "Feni", "Khagrachari",
                   "Lakshmipur", "Noakhali", "Rangamati"),
    "Dhaka": ("Dhaka", "Faridpur", "Gazipur", "Gopalganj", "Kishoreganj", "Madaripur", "Manikganj", "Munshiganj",
              "Narayanganj", "Narsingdi", "Rajbari", "Shariatpur", "Tangail"),
    "Khulna": ("Bagerhat", "Chuadanga", "Jashore", "Jhenaidah", "Khulna", "Kushtia", "Magura", "Meherpur", "Narail", "Satkhira"),
    "Mymensingh": ("Jamalpur", "Mymensingh", "Netrokona", "Sherpur"),
    "Rajshahi": ("Bogra", "Chapai Nawabganjj", "Joypurhat", "Naogaon", "Natore", "Pabna", "Rajshahi", "Sirajgonj"),
    "Rangpur": ("Dinajpur", "Gaibandha", "Kurigram", "Lalmonirhat", "Nilphamari", "Panchagarh", "Rangpur", "Thakurgaon"),
    "Sylhet": ("Habiganj", "Moulvibazar", "Sunamganj", "Sylhet"),
}
VISITORS = ("Visitor One", "Visitor Two", "Visitor Three")   # sample names

# (column, Excel heading, kind, allowed values or None)  kind: text | int | date | time | choice | long
FIELDS = (
    ("visit_date", "DATE (DD-MM-YYYY)", "date", None),
    ("visitor", "ZONAL Incharge Name/visitor", "text", None),
    ("mobile4", "Mobile_4 digit", "text", None),
    ("zone", "ZONE", "text", None),
    ("point_name", "Customer care/point Name", "text", None),
    ("incharge_name", "CC/point Incharge Name", "text", None),
    ("total_staff", "Total staff", "int", None),
    ("incharge_present", "Care incharge present?", "choice", YESNO),
    ("present_staff", "no of present staff", "int", None),
    ("address", "Address", "text", None),
    ("division", "DIV", "choice", DIVISIONS),
    ("district", "DIST", "text", None),
    ("upazila", "UPZ", "text", None),
    ("cleaning", "Cleaning Status", "choice", RATING),
    ("seating", "Customer seating status", "choice", RATING),
    ("waiting_seating", "Customer waiting seating status", "choice", RATING),
    ("open_time", "CC open time", "time", None),
    ("close_time", "CC close time", "time", None),
    ("offday", "offday CC open status", "choice", OFFDAY),
    ("floor", "GF/floor-no", "text", None),
    ("ac_fan", "AC/FAN_STATUS", "choice", AC_FAN),
    ("link_status", "DDN/ISP/intranet status", "choice", LINK),
    ("mobile_net", "Mobile Net status", "choice", MOBILE_NET),
    ("banner", "outside Banner/visibility present?", "choice", YESNO),
    ("customer_opinion", "Opinion from a customer", "long", None),
    ("behaviour", "Well behaved/Satisfaction/CC-knowledge", "choice", RATING),
    ("complain_box", "complain box sattus", "choice", YESNO),
    ("overall", "Overall  Observation", "choice", RATING),
    ("remarks", "Remarks", "long", None),
)
COLS = [f[0] for f in FIELDS]
MAXLEN = {"long": 600, "text": 120}
ADDRESS_MAX = 300


def _conn():
    c = sqlite3.connect(DB, timeout=10)
    c.row_factory = sqlite3.Row
    return c


def init():
    with _conn() as c:
        c.execute("CREATE TABLE IF NOT EXISTS visits (id INTEGER PRIMARY KEY AUTOINCREMENT, "
                  + ", ".join(f"{k} TEXT DEFAULT ''" for k in COLS)
                  + ", created_by TEXT, created_name TEXT DEFAULT '', created_at TEXT, updated_at TEXT)")
        c.execute("CREATE INDEX IF NOT EXISTS visits_date ON visits(visit_date)")
        c.execute("CREATE TABLE IF NOT EXISTS visitors (name TEXT PRIMARY KEY)")
        if not c.execute("SELECT 1 FROM visitors").fetchone():
            c.executemany("INSERT INTO visitors VALUES (?)", [(v,) for v in VISITORS])
        # customer care / point list for the dropdown: filled once, then the admin's to change
        if not c.execute("SELECT 1 FROM sqlite_master WHERE name='points'").fetchone():
            c.execute("CREATE TABLE points (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, district TEXT NOT NULL, "
                      "upazila TEXT DEFAULT '', address TEXT DEFAULT '')")
            c.executemany("INSERT INTO points (name, district, upazila, address) VALUES (?,?,?,?)", POINTS)


def points():
    division = {d: v for v, ds in DISTRICTS.items() for d in ds}
    with _conn() as c:
        return [{**dict(r), "division": division.get(r["district"], "")}
                for r in c.execute("SELECT * FROM points ORDER BY district, name COLLATE NOCASE")]


def save_point(f, i=None):
    """Admin adds (no id) or changes one customer care / point."""
    name, district, upazila, address = (" ".join(str(f.get(k) or "").split())[:ADDRESS_MAX if k == "address" else 120]
                                        for k in ("name", "district", "upazila", "address"))
    if not name:
        raise ValueError("Write the customer care / point name.")
    if not any(district in ds for ds in DISTRICTS.values()):
        raise ValueError("Choose the district.")
    with _conn() as c:
        old = c.execute("SELECT name FROM points WHERE id=?", (i,)).fetchone()
        renamed = not old or old["name"].lower() != name.lower()       # the first list has a few names twice
        if renamed and c.execute("SELECT 1 FROM points WHERE lower(name)=lower(?) AND id IS NOT ?", (name, i)).fetchone():
            raise ValueError("This name is already in the list.")
        if i is None:
            c.execute("INSERT INTO points (name, district, upazila, address) VALUES (?,?,?,?)", (name, district, upazila, address))
        elif not c.execute("UPDATE points SET name=?, district=?, upazila=?, address=? WHERE id=?",
                           (name, district, upazila, address, i)).rowcount:
            raise ValueError("This point is no longer in the list.")


def listed(name):
    """True when the name is in the customer care / point list (spaces are tidied the same way as in the form)."""
    with _conn() as c:
        return any(" ".join(r[0].split()) == name for r in c.execute("SELECT name FROM points"))


def delete_point(i):
    with _conn() as c:
        c.execute("DELETE FROM points WHERE id=?", (i,))


def visitors():
    with _conn() as c:
        return [r[0] for r in c.execute("SELECT name FROM visitors ORDER BY name COLLATE NOCASE")]


def clean(f):
    """Checks one submitted form; returns the values to store. Only date, visitor and point name are required."""
    out = {}
    for key, head, kind, allowed in FIELDS:
        v = " ".join(str(f.get(key) if f.get(key) is not None else "").split()) if kind != "long" else str(f.get(key) or "").strip()
        if kind in MAXLEN:
            v = v[:ADDRESS_MAX if key == "address" else MAXLEN[kind]]
        if kind == "int" and v:
            if not v.isdigit() or int(v) > 999:
                raise ValueError(f"{head}: enter a whole number.")
        elif kind == "choice" and v and v not in allowed:
            raise ValueError(f"{head}: choose one of the options.")
        elif kind == "date" and v:
            try:
                d = date.fromisoformat(v)
            except ValueError:
                raise ValueError("Choose the visit date.")
            if d > date.today():
                raise ValueError("The visit date can't be in the future.")
        elif kind == "time" and v:
            try:
                datetime.strptime(v, "%H:%M")
            except ValueError:
                raise ValueError(f"{head}: choose a time.")
        out[key] = v
    if not out["visit_date"]:
        raise ValueError("Choose the visit date.")
    if not out["visitor"]:
        raise ValueError("Write the name of the visitor (zonal incharge).")
    if not out["point_name"]:
        raise ValueError("Write the customer care / point name.")
    if out["mobile4"] and not (out["mobile4"].isdigit() and len(out["mobile4"]) == 4):
        raise ValueError("Mobile (4 digit): type the last 4 digits only.")
    if out["total_staff"] and out["present_staff"] and int(out["present_staff"]) > int(out["total_staff"]):
        raise ValueError("Present staff can't be more than total staff.")
    return out


def add(v, user, user_name):
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    with _conn() as c:
        cur = c.execute(f"INSERT INTO visits ({','.join(COLS)}, created_by, created_name, created_at, updated_at) "
                        f"VALUES ({','.join('?' * len(COLS))},?,?,?,?)",
                        [v[k] for k in COLS] + [user, user_name, now, now])
        c.execute("INSERT OR IGNORE INTO visitors VALUES (?)", (v["visitor"],))
        return cur.lastrowid


def get(i):
    with _conn() as c:
        r = c.execute("SELECT * FROM visits WHERE id=?", (i,)).fetchone()
    return dict(r) if r else None


def update(i, v):
    with _conn() as c:
        c.execute(f"UPDATE visits SET {','.join(k + '=?' for k in COLS)}, updated_at=? WHERE id=?",
                  [v[k] for k in COLS] + [datetime.now().strftime("%Y-%m-%d %H:%M"), i])
        c.execute("INSERT OR IGNORE INTO visitors VALUES (?)", (v["visitor"],))


def delete(i):
    with _conn() as c:
        c.execute("DELETE FROM visits WHERE id=?", (i,))


def rows(d_from="", d_to="", visitor="", q="", limit=2000):
    sql, args = "SELECT * FROM visits WHERE 1=1", []
    if d_from:
        sql += " AND visit_date>=?"; args.append(d_from)
    if d_to:
        sql += " AND visit_date<=?"; args.append(d_to)
    if visitor:
        sql += " AND visitor=?"; args.append(visitor)
    if q:
        like = f"%{q.lower()}%"
        sql += " AND (" + " OR ".join(f"lower({k}) LIKE ?" for k in ("point_name", "incharge_name", "district", "upazila", "address", "remarks", "visitor")) + ")"
        args += [like] * 7
    with _conn() as c:
        return [dict(r) for r in c.execute(sql + " ORDER BY visit_date DESC, id DESC LIMIT ?", args + [limit])]


def summary(d_from="", d_to=""):
    """Per visitor: visits before d_from, visits from d_from to d_to, and the total up to d_to."""
    with _conn() as c:
        before = dict(c.execute("SELECT visitor, COUNT(*) FROM visits WHERE visit_date<? GROUP BY visitor", (d_from,)).fetchall()) if d_from else {}
        sql, args = "SELECT visitor, COUNT(*), COUNT(DISTINCT point_name), MAX(visit_date) FROM visits WHERE 1=1", []
        if d_from:
            sql += " AND visit_date>=?"; args.append(d_from)
        if d_to:
            sql += " AND visit_date<=?"; args.append(d_to)
        inside = {r[0]: (r[1], r[2], r[3]) for r in c.execute(sql + " GROUP BY visitor", args)}
    names = list(dict.fromkeys(visitors() + list(before) + list(inside)))
    out = []
    for n in names:
        i = inside.get(n, (0, 0, ""))
        out.append({"visitor": n, "previous": before.get(n, 0), "between": i[0], "total": before.get(n, 0) + i[0],
                    "points": i[1], "last": i[2]})
    return out


def export_xlsx(items, d_from="", d_to=""):
    import openpyxl
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Info"
    green, thin = PatternFill("solid", fgColor="3F8A1D"), Side(style="thin", color="BBBBBB")
    ws.merge_cells(start_row=1, start_column=1, end_row=2, end_column=len(FIELDS))
    ws["A1"] = "CUSTOMER CARE/POINT VISIT STATUS"
    ws["A1"].font, ws["A1"].alignment = Font(bold=True, size=14), Alignment(horizontal="center", vertical="center")
    for j, f in enumerate(FIELDS, 1):
        c = ws.cell(row=3, column=j, value=f[1])
        c.fill, c.font = green, Font(bold=True, color="FFFFFF")
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for i, r in enumerate(items, 4):
        for j, (key, _h, kind, _a) in enumerate(FIELDS, 1):
            v = r[key]
            if kind == "date" and v:
                v = date.fromisoformat(v)
            elif kind == "int" and v:
                v = int(v)
            elif kind == "time" and v:
                v = datetime.strptime(v, "%H:%M").time()
            c = ws.cell(row=i, column=j, value=v if v != "" else None)
            c.border = Border(top=thin, bottom=thin, left=thin, right=thin)
            c.alignment = Alignment(vertical="center", wrap_text=kind == "long", horizontal="center" if kind in ("int", "date", "time") else None)
            if kind == "date":
                c.number_format = "DD/MM/YYYY"
            elif kind == "time":
                c.number_format = "hh:mm AM/PM"
    for j, f in enumerate(FIELDS, 1):
        ws.column_dimensions[get_column_letter(j)].width = 44 if f[2] == "long" else 20 if f[0] in ("point_name", "address", "visitor", "incharge_name") else 16
    ws.row_dimensions[3].height = 36
    ws.freeze_panes = "A4"
    s = wb.create_sheet("Summary")
    heads = ["ZONAL Incharge Name/visitor", "Previous visited", "Visited in " + (f"{d_from} to {d_to}" if d_from or d_to else "all dates"), "Total visited", "Points visited"]
    for j, h in enumerate(heads, 1):
        c = s.cell(row=2, column=j, value=h)
        c.fill, c.font, c.alignment = green, Font(bold=True, color="FFFFFF"), Alignment(horizontal="center", vertical="center", wrap_text=True)
    data = summary(d_from, d_to)
    for i, r in enumerate(data, 3):
        for j, v in enumerate((r["visitor"], r["previous"], r["between"], r["total"], r["points"]), 1):
            s.cell(row=i, column=j, value=v).alignment = Alignment(horizontal=None if j == 1 else "center")
    t = len(data) + 3
    s.cell(row=t, column=1, value="Total").font = Font(bold=True)
    for j in (2, 3, 4, 5):
        L = get_column_letter(j)
        c = s.cell(row=t, column=j, value=f"=SUM({L}3:{L}{t - 1})")
        c.font, c.alignment = Font(bold=True), Alignment(horizontal="center")
    s.column_dimensions["A"].width = 32
    for L in "BCDE":
        s.column_dimensions[L].width = 22
    s.row_dimensions[2].height = 34
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf
