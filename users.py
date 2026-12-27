"""Who can sign in and which tabs they can see. Stored in a small SQLite file (users.db).
There is one MAIN admin (config.ADMIN_NUMBER, or the one chosen with 'Change admin number'); it is never
stored in the user list and cannot be removed. Any user in the list can also be made an ADMIN: an admin sees
every tab and can manage users, but cannot remove the main admin."""
import base64
import hashlib
import sqlite3
import threading
import time
from datetime import datetime

from cryptography.fernet import Fernet, InvalidToken
from werkzeug.security import check_password_hash, generate_password_hash

import config
from utility import normalize_msisdn

TABS = ("voice", "data", "revenue", "chnl", "dlr", "zone", "dereg", "active", "alarm", "crm", "mela", "leave")      # also the order of the tabs
TAB_LABELS = {"voice": "Voice", "data": "Data", "revenue": "Revenue", "chnl": "Chnl-Total SIM Activation",
              "dlr": "DLR wise SIM Activation", "zone": "Zone (DLR) wise SIM Activation", "dereg": "SIM Dereg",
              "active": "Active Subs", "alarm": "ALARM", "leave": "LEAVE", "crm": "CRM VISIT", "mela": "MELA SIM SALE"}
# the long names are split over two lines in the Admin table (narrow columns); the tab bar uses the one-line name
TAB_HEADS = {"chnl": "Chnl-Total\nSIM Activation", "dlr": "DLR wise\nSIM Activation", "dereg": "SIM\nDereg",
             "active": "Active\nSubs", "alarm": "ALARM", "zone": "Zone (DLR) wise\nSIM Activation",
             "crm": "CRM\nVISIT", "mela": "MELA\nSIM SALE"}
_CONFIG_ADMIN = normalize_msisdn(config.ADMIN_NUMBER)    # used until the admin is changed from the Admin tab

_lock = threading.Lock()

AUTH_METHODS = ("otp", "password")
_fails = {}            # msisdn -> {"n": wrong password count, "until": lock end time}


class AuthError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message, self.status = message, status


def _conn():
    c = sqlite3.connect(config.USERS_DB, timeout=10)
    c.row_factory = sqlite3.Row
    return c


def admin_number():
    """The current admin: the one chosen in the Admin tab, otherwise config.ADMIN_NUMBER."""
    with _conn() as c:
        r = c.execute("SELECT value FROM settings WHERE key='admin'").fetchone()
    return r["value"] if r else _CONFIG_ADMIN


def init():
    with _lock, _conn() as c:
        c.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        # sign-in method per number: 'otp' (SMS code, the default when there is no row) or 'password'
        c.execute("CREATE TABLE IF NOT EXISTS auth (msisdn TEXT PRIMARY KEY, method TEXT NOT NULL DEFAULT 'otp', pw_hash TEXT NOT NULL DEFAULT '')")
        if "username" not in [r[1] for r in c.execute("PRAGMA table_info(auth)")]:       # admins sign in with username + password
            c.execute("ALTER TABLE auth ADD COLUMN username TEXT NOT NULL DEFAULT ''")
        if "pw_enc" not in [r[1] for r in c.execute("PRAGMA table_info(auth)")]:     # so the main admin can read it back
            c.execute("ALTER TABLE auth ADD COLUMN pw_enc TEXT NOT NULL DEFAULT ''")
        c.execute("""CREATE TABLE IF NOT EXISTS users (
                       msisdn TEXT PRIMARY KEY, name TEXT NOT NULL DEFAULT '',
                       tabs TEXT NOT NULL, added_at TEXT NOT NULL, added_by TEXT NOT NULL DEFAULT '',
                       is_admin INTEGER NOT NULL DEFAULT 0)""")
        if "is_admin" not in [r[1] for r in c.execute("PRAGMA table_info(users)")]:     # older users.db: add the column once
            c.execute("ALTER TABLE users ADD COLUMN is_admin INTEGER NOT NULL DEFAULT 0")
        if c.execute("PRAGMA user_version").fetchone()[0] == 0:      # first run: copy the old list once
            now = datetime.now().strftime("%Y-%m-%d %H:%M")
            for item in config.ALLOWED_NUMBERS:
                num, name = (item, "") if isinstance(item, str) else (item[0], item[1])
                try:
                    n = normalize_msisdn(num)
                except ValueError:
                    continue
                if n != _CONFIG_ADMIN:
                    c.execute("INSERT OR IGNORE INTO users (msisdn, name, tabs, added_at, added_by) VALUES (?,?,?,?,?)",
                              (n, name, "voice", now, "config"))
            c.execute("PRAGMA user_version = 1")
    main = admin_number()
    with _lock, _conn() as c:
        c.execute("UPDATE users SET is_admin=0")
        if not c.execute("SELECT 1 FROM settings WHERE key='admin_default_pw'").fetchone():   # once: admin / 1234
            c.execute("INSERT OR REPLACE INTO auth (msisdn, method, pw_hash, username, pw_enc) VALUES (?, 'password', ?, 'admin', ?)",
                      (main, generate_password_hash("1234"), _seal("1234")))
            c.execute("INSERT INTO settings VALUES ('admin_default_pw', 'done')")


def _clean_tabs(tabs):
    got = [t for t in TABS if t in (tabs or [])]          # keeps the fixed order, drops unknown names
    if not got:
        raise ValueError("Give this user access to at least one tab.")
    return got


def _row(r):
    admin = False                       # there is only one admin: the admin number
    return {"number": r["msisdn"], "name": r["name"], "admin": admin,
            "tabs": list(TABS) if admin else r["tabs"].split(","),
            "added_at": r["added_at"], "added_by": r["added_by"]}


def access(msisdn, as_user=False):
    """None if the number may not sign in, else {'admin': bool, 'main': bool, 'tabs': [...]}."""
    main = msisdn == admin_number()
    if main and not as_user:
        return {"admin": True, "main": True, "tabs": list(TABS)}
    with _conn() as c:
        r = c.execute("SELECT * FROM users WHERE msisdn=?", (msisdn,)).fetchone()
    if not r:                  # the admin number without its own user row: every normal tab
        return {"admin": False, "main": False, "tabs": list(TABS)} if main else None
    u = _row(r)
    return {"admin": u["admin"], "main": False, "tabs": u["tabs"]}


def auth_methods():
    """{msisdn: 'password'} for every number that signs in with a password (the rest use the SMS code)."""
    with _conn() as c:
        return {r["msisdn"]: "password" for r in c.execute("SELECT msisdn FROM auth WHERE method='password' AND pw_hash<>''")}


def auth_method(msisdn):
    with _conn() as c:
        r = c.execute("SELECT method, pw_hash FROM auth WHERE msisdn=?", (msisdn,)).fetchone()
    return "password" if r and r["method"] == "password" and r["pw_hash"] else "otp"


def _box():
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(str(config.SECRET_KEY).encode()).digest()))


def _seal(password):
    return _box().encrypt(password.encode()).decode()


def read_password(msisdn):
    """The password as it was set, or "" when it was set before this feature (or SECRET_KEY has changed)."""
    with _conn() as c:
        r = c.execute("SELECT pw_enc FROM auth WHERE msisdn=? AND method='password'", (msisdn,)).fetchone()
    try:
        return _box().decrypt(r["pw_enc"].encode()).decode() if r and r["pw_enc"] else ""
    except Exception:           # InvalidToken: saved under an older key
        return ""


def usernames():
    with _conn() as c:
        return {r["msisdn"]: r["username"] for r in c.execute("SELECT msisdn, username FROM auth WHERE username<>''")}


def login_username(msisdn):
    """The username this number must type at sign-in: only admins who have one set."""
    acc = access(msisdn)
    return usernames().get(msisdn, "") if acc and acc["admin"] else ""


def _check_pw(password):
    if len(password) < config.PW_MIN_LENGTH:
        raise ValueError(f"The password needs at least {config.PW_MIN_LENGTH} characters.")
    if len(password) > 128:
        raise ValueError("The password is too long (128 characters at most).")


def validate_auth(n, method, password=None):
    """Raises ValueError if this sign-in change isn't allowed. Used before anything is saved."""
    if method not in AUTH_METHODS:
        raise ValueError("Choose SMS code or Password.")
    if method == "password":
        if password:
            _check_pw(password)
        else:
            with _conn() as c:
                r = c.execute("SELECT pw_hash FROM auth WHERE msisdn=?", (n,)).fetchone()
            if not (r and r["pw_hash"]):
                raise ValueError("Type a password for this user.")


def set_auth(raw_number, method, password=None, username=None):
    """Set how a number signs in. method 'password' needs a password the first time; after that a blank password
    keeps the current one. method 'otp' removes the stored password."""
    n = normalize_msisdn(raw_number)
    if not access(n):
        raise LookupError("This number isn't in the list.")
    password = (password or "").strip() if password is not None else None
    validate_auth(n, method, password)
    name = "admin" if access(n)["admin"] else ""
    if name and method != "password":
        raise ValueError("The admin signs in with username and password.")
    with _lock, _conn() as c:
        if method == "otp":
            c.execute("INSERT OR REPLACE INTO auth (msisdn, method, pw_hash, username) VALUES (?, 'otp', '', '')", (n,))
        elif password:
            c.execute("INSERT OR REPLACE INTO auth (msisdn, method, pw_hash, username, pw_enc) VALUES (?, 'password', ?, ?, ?)", (n, generate_password_hash(password), name, _seal(password)))
        else:
            c.execute("UPDATE auth SET method='password', username=? WHERE msisdn=?", (name, n))
        _fails.pop(n, None)
    return n


def verify_password(msisdn, password, username=""):
    """Raises AuthError on a wrong password; after PW_MAX_ATTEMPTS wrong tries the number is locked for a while."""
    now = time.time()
    with _lock:
        f = _fails.setdefault(msisdn, {"n": 0, "until": 0})
        if now < f["until"]:
            raise AuthError(f"Too many wrong passwords. Try again in {int((f['until'] - now) // 60) + 1} minute(s).", 429)
    with _conn() as c:
        r = c.execute("SELECT pw_hash FROM auth WHERE msisdn=? AND method='password'", (msisdn,)).fetchone()
    ok = bool(r and r["pw_hash"] and check_password_hash(r["pw_hash"], password or ""))
    need = login_username(msisdn)
    if need and (username or "").strip().lower() != need.lower():
        ok = False
    with _lock:
        if ok:
            _fails.pop(msisdn, None)
            return
        f["n"] += 1
        left = config.PW_MAX_ATTEMPTS - f["n"]
        if left <= 0:
            f.update(n=0, until=now + config.PW_LOCK_SECONDS)
            raise AuthError(f"Too many wrong passwords. Try again in {config.PW_LOCK_SECONDS // 60} minutes.", 429)
        raise AuthError(f"Wrong {'username or password' if need else 'password'}. {left} attempt{'s' if left != 1 else ''} left.", 401)


def list_users():
    main = admin_number()
    pw = auth_methods()
    with _lock, _conn() as c:
        out = [_row(r) for r in c.execute("SELECT * FROM users ORDER BY added_at, msisdn")]
    for u in out:
        u["auth"] = pw.get(u["number"], "otp")
        u["username"] = usernames().get(u["number"], "")
        if u["number"] == main:         # admin's own user row signs in by SMS OTP
            u["auth"], u["username"] = "otp", ""
    return out


def add(raw_number, name, tabs, by, admin=False, auth="otp", password=None):
    n = normalize_msisdn(raw_number)
    own = n == admin_number()      # the admin may also be listed once as a user
    if own:
        auth = "otp"               # never touch the admin password
    tabs = list(TABS) if admin else _clean_tabs(tabs)
    password = (password or "").strip()
    if auth == "password":
        if not password:
            raise ValueError("Type a password for this user, or choose SMS code.")
        _check_pw(password)
    elif auth != "otp":
        raise ValueError("Choose SMS code or Password.")
    with _lock, _conn() as c:
        if c.execute("SELECT 1 FROM users WHERE msisdn=?", (n,)).fetchone():
            raise ValueError("This number is already in the list. Change its tabs in the table below.")
        c.execute("INSERT INTO users (msisdn, name, tabs, added_at, added_by, is_admin) VALUES (?,?,?,?,?,?)",
                  (n, (name or "").strip()[:60], ",".join(tabs), datetime.now().strftime("%Y-%m-%d %H:%M"), by, int(bool(admin))))
        if auth == "password":
            c.execute("INSERT OR REPLACE INTO auth (msisdn, method, pw_hash, pw_enc) VALUES (?, 'password', ?, ?)", (n, generate_password_hash(password), _seal(password)))
        elif not own:
            c.execute("DELETE FROM auth WHERE msisdn=?", (n,))
    return n, tabs


def update(raw_number, tabs=None, name=None, new_number=None, admin=None):
    """Change a user's tabs, name, mobile number and/or admin rights. Returns (final_number, tabs_or_None)."""
    n = normalize_msisdn(raw_number)
    if n == admin_number() and new_number and normalize_msisdn(new_number) != n:
        raise ValueError("The admin's own user row keeps the admin number.")
    with _lock, _conn() as c:
        if not c.execute("SELECT 1 FROM users WHERE msisdn=?", (n,)).fetchone():
            raise LookupError("This number isn't in the list.")
        if admin is not None:
            c.execute("UPDATE users SET is_admin=? WHERE msisdn=?", (int(bool(admin)), n))
        if tabs is not None:
            tabs = _clean_tabs(tabs)
            c.execute("UPDATE users SET tabs=? WHERE msisdn=?", (",".join(tabs), n))
        if name is not None:
            c.execute("UPDATE users SET name=? WHERE msisdn=?", (name.strip()[:60], n))
        if new_number:
            m = normalize_msisdn(new_number)
            if m != n and m == admin_number():
                raise ValueError("This is the admin number. It can't be used for another user.")
            if m != n:
                if c.execute("SELECT 1 FROM users WHERE msisdn=?", (m,)).fetchone():
                    raise ValueError("That number is already in the list.")
                c.execute("UPDATE users SET msisdn=? WHERE msisdn=?", (m, n))   # old number can no longer sign in
                c.execute("DELETE FROM auth WHERE msisdn=?", (m,))
                c.execute("UPDATE auth SET msisdn=? WHERE msisdn=?", (m, n))    # password / SMS choice moves with the user
                n = m
    return n, tabs


def remove(raw_number):
    n = normalize_msisdn(raw_number)
    with _lock, _conn() as c:
        if c.execute("DELETE FROM users WHERE msisdn=?", (n,)).rowcount == 0:
            raise LookupError("This number isn't in the list.")
        if n != admin_number():
            c.execute("DELETE FROM auth WHERE msisdn=?", (n,))
    return n


def check_new_admin(raw_number):
    n = normalize_msisdn(raw_number)
    if n == admin_number():
        raise ValueError("This number is already the admin.")
    return n


def transfer_admin(new_number):
    """Make new_number the admin. The previous admin stays in the list as a normal user with all tabs
    (so nobody is locked out); the new admin is taken out of the user list."""
    new = normalize_msisdn(new_number)
    with _lock, _conn() as c:
        old = admin_number()
        if new == old:
            raise ValueError("This number is already the admin.")
        c.execute("DELETE FROM users WHERE msisdn=?", (new,))
        c.execute("INSERT OR IGNORE INTO users (msisdn, name, tabs, added_at, added_by, is_admin) VALUES (?,?,?,?,?,0)",
                  (old, "Former admin", ",".join(TABS), datetime.now().strftime("%Y-%m-%d %H:%M"), "transfer"))
        c.execute("INSERT OR REPLACE INTO settings VALUES ('admin', ?)", (new,))
        c.execute("DELETE FROM auth WHERE msisdn=?", (new,))
        c.execute("UPDATE auth SET msisdn=? WHERE msisdn=?", (new, old))   # the admin password goes with the role
    return old, new