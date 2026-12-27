"""LEAVE tab: employee profile (designation, department) and leave records, kept in leave.db."""
import os, sqlite3
from datetime import date, timedelta
import config, users

DB = os.path.join(config.BASE_DIR, "leave.db")     # keep this file when you redeploy
TOTAL = 20
DEFAULT_ADDRESS = "Head Office, Dhaka"   # shown for every department until the admin changes it
FIRST_DEPTS = ("Planning & Implementation", "IT & Billing")     # later edited from the Admin tab
KINDS = ("Casual", "Medical", "Others")
SPECIAL = ("Maternity", "Paternity", "Study", "Hajj", "Others")   # not cut from the 20 days
WEEKEND = (4, 5)                                        # Friday, Saturday

def _conn():
    c = sqlite3.connect(DB, timeout=10)
    c.row_factory = sqlite3.Row
    return c

def init():
    with _conn() as c:
        if not c.execute("SELECT 1 FROM sqlite_master WHERE name='departments'").fetchone():
            c.execute("CREATE TABLE departments (name TEXT PRIMARY KEY)")
            c.executemany("INSERT INTO departments VALUES (?)", [(d,) for d in FIRST_DEPTS])
        c.execute("""CREATE TABLE IF NOT EXISTS profile (msisdn TEXT PRIMARY KEY, name TEXT DEFAULT '',
            designation TEXT DEFAULT '', department TEXT DEFAULT '', opening INTEGER DEFAULT 0, opening_year INTEGER DEFAULT 0)""")
        c.execute("""CREATE TABLE IF NOT EXISTS leaves (id INTEGER PRIMARY KEY, msisdn TEXT, name TEXT, designation TEXT,
            department TEXT, kind TEXT, special TEXT, details TEXT, d_from TEXT, d_to TEXT, days INTEGER, station TEXT,
            station_days INTEGER, address TEXT, phone2 TEXT, comment TEXT, approver TEXT, applied_on TEXT,
            prev_from TEXT, prev_to TEXT, taken_before INTEGER, status TEXT DEFAULT 'active')""")
        c.execute("CREATE TABLE IF NOT EXISTS dept_address (name TEXT PRIMARY KEY, address TEXT NOT NULL)")
        if "dept_address" not in [r[1] for r in c.execute("PRAGMA table_info(leaves)")]:
            c.execute("ALTER TABLE leaves ADD COLUMN dept_address TEXT DEFAULT ''")
        c.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        if "approver_title" not in [r[1] for r in c.execute("PRAGMA table_info(leaves)")]:
            c.execute("ALTER TABLE leaves ADD COLUMN approver_title TEXT DEFAULT ''")
        if not c.execute("SELECT 1 FROM sqlite_master WHERE name='designations'").fetchone():
            c.execute("CREATE TABLE designations (name TEXT PRIMARY KEY)")
            used = [r[0] for r in c.execute("SELECT DISTINCT designation FROM profile WHERE designation<>''")]
            first = list(FIRST_DESIGS)
            first[-1:-1] = [x for x in used if x not in first]        # keep what was already typed, "Others" stays last
            c.executemany("INSERT INTO designations VALUES (?)", [(x,) for x in first])
        # yearly leave per person (NULL = the default TOTAL); each form keeps the number it was made with
        if "quota" not in [r[1] for r in c.execute("PRAGMA table_info(profile)")]:
            c.execute("ALTER TABLE profile ADD COLUMN quota INTEGER")
        if "quota" not in [r[1] for r in c.execute("PRAGMA table_info(leaves)")]:
            c.execute(f"ALTER TABLE leaves ADD COLUMN quota INTEGER DEFAULT {TOTAL}")

FIRST_DESIGS = ("Project Director", "General Manager", "Additional General Manager", "DPD", "Deputy General Manager",
                "Senior Manager", "APD", "Manager", "Deputy Manager", "Assistant Manager", "Medical officer", "Caretaker",
                "Cook", "Driver", "Technician", "Others")
TABLES = {"department": "departments", "designation": "designations"}

BOSS = "Deputy General Manager"

def addresses():
    """{department: address} for every department (the default where the admin hasn't set one)."""
    with _conn() as c:
        own = dict(c.execute("SELECT name, address FROM dept_address").fetchall())
    return {d: own.get(d) or DEFAULT_ADDRESS for d in depts()}

def address_of(dept):
    return addresses().get(dept) or DEFAULT_ADDRESS

def set_address(dept, address):
    dept, address = str(dept or "").strip(), " ".join(str(address or "").split())[:160]
    if dept not in depts():
        raise ValueError("Choose a department.")
    with _conn() as c:
        if address and address != DEFAULT_ADDRESS:
            c.execute("INSERT OR REPLACE INTO dept_address VALUES (?, ?)", (dept, address))
        else:
            c.execute("DELETE FROM dept_address WHERE name=?", (dept,))

def approver_pick():
    """True: the leave form has a designation dropdown under 'Approved by'."""
    with _conn() as c:
        r = c.execute("SELECT value FROM settings WHERE key='approver_pick'").fetchone()
    return not r or r[0] == "1"

def set_approver_pick(on):
    with _conn() as c:
        c.execute("INSERT OR REPLACE INTO settings VALUES ('approver_pick', ?)", ("1" if on else "0",))

def titles():
    have = desigs()
    return have if BOSS in have else [BOSS] + have

def names(kind):
    with _conn() as c:
        return [r[0] for r in c.execute(f"SELECT name FROM {TABLES[kind]} ORDER BY rowid")]

def depts():
    return names("department")

def desigs():
    return names("designation")

def edit_list(kind, old, new):
    """Add (no old), rename (both) or delete (no new) a designation or department."""
    if kind not in TABLES:
        raise ValueError("Unknown list.")
    table = TABLES[kind]
    old, new = str(old or "").strip(), str(new or "").strip()[:60]
    have = names(kind)
    if (old and old not in have) or not (old or new):
        raise ValueError(f"Type the {kind} name.")
    if new and new != old and new.lower() in [x.lower() for x in have if x != old]:
        raise ValueError(f"This {kind} is already in the list.")
    with _conn() as c:
        if not old:
            c.execute(f"INSERT INTO {table} VALUES (?)", (new,))
        elif new:
            c.execute(f"UPDATE {table} SET name=? WHERE name=?", (new, old))
            c.execute(f"UPDATE profile SET {kind}=? WHERE {kind}=?", (new, old))
            if kind == "department":
                c.execute("UPDATE dept_address SET name=? WHERE name=?", (new, old))
        else:
            if c.execute(f"SELECT 1 FROM profile WHERE {kind}=?", (old,)).fetchone():
                raise ValueError(f"Some users have this {kind}. Change theirs first, then delete it.")
            if len(have) == 1:
                raise ValueError(f"Keep at least one {kind}.")
            c.execute(f"DELETE FROM {table} WHERE name=?", (old,))
            if kind == "department":
                c.execute("DELETE FROM dept_address WHERE name=?", (old,))

def profiles():
    with _conn() as c:
        return {r["msisdn"]: dict(r) for r in c.execute("SELECT * FROM profile")}

def set_profile(n, field, value):
    value = str(value or "").strip()[:60]
    if field not in ("name", "designation", "department", "opening", "quota"):
        raise ValueError("Unknown field.")
    if field in TABLES and value and value not in names(field):
        raise ValueError(f"Unknown {field}.")
    with _conn() as c:
        c.execute("INSERT OR IGNORE INTO profile (msisdn) VALUES (?)", (n,))
        if field == "quota":
            used = taken(c, n, date.today().year)
            if not (value.isdigit() and int(value) <= 365):
                raise ValueError("Total leave must be 0 to 365.")
            if int(value) < used:
                raise ValueError(f"{used} day(s) are already taken this year. Total leave can't be less than that.")
            c.execute("UPDATE profile SET quota=? WHERE msisdn=?", (int(value), n))
        elif field == "opening":
            top = quota(c, n)
            if not (value.isdigit() and int(value) <= top):
                raise ValueError(f"Opening leave taken must be 0 to {top}.")
            c.execute("UPDATE profile SET opening=?, opening_year=? WHERE msisdn=?", (int(value), date.today().year, n))
        else:
            c.execute(f"UPDATE profile SET {field}=? WHERE msisdn=?", (value, n))   # field is checked above

def move(old, new):
    """The admin changed a user's mobile number: keep their profile and history."""
    if old != new:
        with _conn() as c:
            c.execute("DELETE FROM profile WHERE msisdn=?", (new,))
            for t in ("profile", "leaves"):
                c.execute(f"UPDATE {t} SET msisdn=? WHERE msisdn=?", (new, old))

def person(n):
    p = profiles().get(n, {})
    name = next((u["name"] for u in users.list_users() if u["number"] == n), "") or p.get("name", "")
    if n == users.admin_number():
        name = p.get("name", "") or name
    return {"number": n, "name": name, "designation": p.get("designation", ""), "department": p.get("department", "")}

def quota(c, n):
    r = c.execute("SELECT quota FROM profile WHERE msisdn=?", (n,)).fetchone()
    return TOTAL if not r or r["quota"] is None else r["quota"]

def taken(c, n, year):
    p = c.execute("SELECT opening, opening_year FROM profile WHERE msisdn=?", (n,)).fetchone()
    used = c.execute("""SELECT COALESCE(SUM(days),0) FROM leaves WHERE msisdn=? AND status='active'
                        AND special='' AND substr(d_from,1,4)=?""", (n, str(year))).fetchone()[0]
    return used + (p["opening"] if p and p["opening_year"] == year else 0)

def previous(c, n):
    return c.execute("SELECT d_from, d_to FROM leaves WHERE msisdn=? AND status='active' ORDER BY d_from DESC LIMIT 1", (n,)).fetchone()

def summary(n, year):
    with _conn() as c:
        t, q = taken(c, n, year), quota(c, n)
        return {"total": q, "taken": t, "left": q - t, "prev": previous(c, n)}

def working_days(a, b):
    return sum((a + timedelta(i)).weekday() not in WEEKEND for i in range((b - a).days + 1))

def apply(n, f):
    text = lambda k, size=200: str(f.get(k) or "").strip()[:size]
    who = person(n)
    if not (who["name"] and who["designation"] and who["department"]):
        raise ValueError("Your name, designation or department is missing. Ask the admin to add it.")
    if not (text("d_from") and text("d_to")):
        raise ValueError("Fill in Leave Required: choose the from and to dates.")
    if not str(f.get("days") or "").strip():
        raise ValueError("Fill in Number of Days Leave Seeking.")
    try:
        a, b = date.fromisoformat(text("d_from")), date.fromisoformat(text("d_to"))
        days = int(f.get("days") or 0)
        station_days = int(f.get("station_days") or 0)
    except ValueError:
        raise ValueError("Check the dates and the number of days.")
    span = (b - a).days + 1
    kind, special, station, approver = text("kind"), text("special"), text("station"), text("approver")
    if span < 1 or a.year != b.year:
        raise ValueError("'To' must be on or after 'From', in the same year. Apply separately for each year.")
    if not 1 <= days <= span:
        raise ValueError(f"Number of days must be 1 to {span}.")
    if kind not in KINDS or (special and special not in SPECIAL) or station not in ("Yes", "No") or approver not in depts():
        raise ValueError("Choose the leave type, station leave and approver.")
    if special == "Others":
        note = " ".join(text("special_note", 60).split())
        if not note:
            raise ValueError("Write the reason for the other special leave.")
        special = f"Others ({note})"
    if station == "No":
        station_days = 0
    elif not 0 <= station_days <= span:
        raise ValueError(f"Station leave days must be 0 to {span}.")
    title = (text("approver_title") if approver_pick() else "") or BOSS
    if title != BOSS and title not in titles():
        raise ValueError("Choose the approver's designation.")
    with _conn() as c:
        c.execute("BEGIN IMMEDIATE")          # two quick clicks can't both pass the checks
        if c.execute("SELECT 1 FROM leaves WHERE msisdn=? AND status='active' AND d_from<=? AND d_to>=?",
                     (n, b.isoformat(), a.isoformat())).fetchone():
            raise ValueError("You already have leave on some of these dates.")
        t, q = taken(c, n, a.year), quota(c, n)
        if not special and days > q - t:
            raise ValueError(f"Only {q - t} day(s) left for {a.year}.")
        p = previous(c, n)
        row = dict(msisdn=n, name=who["name"], designation=who["designation"], department=who["department"],
                   kind=kind, special=special, details=text("details"), d_from=a.isoformat(), d_to=b.isoformat(),
                   days=days, station=station, station_days=station_days, address=text("address"),
                   phone2=text("phone2", 20), comment=text("comment"), approver=approver,
                   applied_on=date.today().isoformat(), prev_from=p["d_from"] if p else "",
                   prev_to=p["d_to"] if p else "", taken_before=t, approver_title=title,
                   dept_address=address_of(who["department"]), quota=q)
        return c.execute(f"INSERT INTO leaves ({','.join(row)}) VALUES ({','.join('?' * len(row))})", list(row.values())).lastrowid

def rows(n=None, year=None, dept=None):
    q, args = "SELECT * FROM leaves WHERE 1=1", []
    for sql, v in (("msisdn=?", n), ("substr(d_from,1,4)=?", year and str(year)), ("department=?", dept)):
        if v:
            q, args = f"{q} AND {sql}", args + [v]
    with _conn() as c:
        return c.execute(q + " ORDER BY d_from DESC, id DESC", args).fetchall()

def get(i):
    with _conn() as c:
        return c.execute("SELECT * FROM leaves WHERE id=?", (i,)).fetchone()

def cancel(i):
    with _conn() as c:
        return c.execute("UPDATE leaves SET status='cancelled' WHERE id=? AND status='active'", (i,)).rowcount

def update(i, f):
    """Admin changes an existing leave: type, dates, days, details or status. Returns (old, new)."""
    text = lambda k, size=200: str(f.get(k) or "").strip()[:size]
    try:
        a, b = date.fromisoformat(text("d_from")), date.fromisoformat(text("d_to"))
        days = int(f.get("days") or 0)
    except ValueError:
        raise ValueError("Check the dates and the number of days.")
    span = (b - a).days + 1
    kind, special, status = text("kind"), text("special"), text("status")
    if span < 1 or a.year != b.year:
        raise ValueError("'To' must be on or after 'From', in the same year.")
    if not 1 <= days <= span:
        raise ValueError(f"Number of days must be 1 to {span}.")
    if kind not in KINDS or (special and special not in SPECIAL) or status not in ("active", "cancelled"):
        raise ValueError("Choose the leave type and status.")
    if special == "Others":
        note = " ".join(text("special_note", 60).split())
        if not note:
            raise ValueError("Write the reason for the other special leave.")
        special = f"Others ({note})"
    with _conn() as c:
        c.execute("BEGIN IMMEDIATE")
        old = c.execute("SELECT * FROM leaves WHERE id=?", (i,)).fetchone()
        if not old:
            raise ValueError("This leave doesn't exist.")
        n = old["msisdn"]
        same_year = old["d_from"][:4] == str(a.year)
        t = taken(c, n, a.year)
        if old["status"] == "active" and not old["special"] and same_year:
            t -= old["days"]                  # don't count this leave against itself
        if status == "active":
            if c.execute("SELECT 1 FROM leaves WHERE msisdn=? AND id<>? AND status='active' AND d_from<=? AND d_to>=?",
                         (n, i, b.isoformat(), a.isoformat())).fetchone():
                raise ValueError("This person already has leave on some of these dates.")
            q = quota(c, n)
            if not special and days > q - t:
                raise ValueError(f"Only {q - t} day(s) left for {a.year}.")
        c.execute("""UPDATE leaves SET kind=?, special=?, details=?, d_from=?, d_to=?, days=?, status=?, taken_before=?
                     WHERE id=?""", (kind, special, text("details"), a.isoformat(), b.isoformat(), days, status,
                                     old["taken_before"] if same_year else t, i))
    return dict(old), dict(get(i))

def balances(year, dept=None):
    numbers = list(dict.fromkeys([users.admin_number()] + [u["number"] for u in users.list_users()]))
    out = []
    for n in numbers:
        who = person(n)
        if not dept or who["department"] == dept:
            out.append({**who, **summary(n, year)})
    return out
