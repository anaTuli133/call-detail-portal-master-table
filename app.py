import logging
from datetime import datetime, timedelta
from functools import wraps

from flask import (Flask, Response, jsonify, redirect, render_template, request,
                   session, url_for)

import alarm
import config
import otp
import report_export
import reports
import revenue_export
import io
from datetime import date
import openpyxl
from flask import send_file
import crm
import leave
import re
import users
from markupsafe import escape as _escape
from utility import (add_avg_revenue, REVENUE_PERIODS, REVENUE_SCOPES, fetch_data, fetch_revenue,
                     fetch_revenue_sites, fetch_voice, normalize_msisdn, numbers_from_file,
                     parse_range, parse_sites, parse_typed_numbers, sites_from_file)

app = Flask(__name__)
app.secret_key = config.SECRET_KEY
app.config["MAX_CONTENT_LENGTH"] = config.MAX_UPLOAD_MB * 1024 * 1024
app.permanent_session_lifetime = timedelta(hours=config.SESSION_HOURS)

users.init()
leave.init()
crm.init()

audit = logging.getLogger("audit")
audit.setLevel(logging.INFO)
_h = logging.FileHandler(config.AUDIT_LOG, encoding="utf-8")
_h.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
audit.addHandler(_h)

PAGES = [  # (key, label, endpoint, url arguments) in the order the tabs are shown
    ("voice", "Voice", "voice_page", {}),
    ("data", "Data", "data_page", {}),
    ("revenue", "Revenue", "revenue_page", {}),
    ("chnl", users.TAB_LABELS["chnl"], "report_page", {"key": "chnl"}),
    ("zone", users.TAB_LABELS["zone"], "report_page", {"key": "zone"}),
    ("dlr", users.TAB_LABELS["dlr"], "report_page", {"key": "dlr"}),
    ("dereg", "SIM Dereg", "report_page", {"key": "dereg"}),
    ("active", users.TAB_LABELS["active"], "active_page", {}),
    ("alarm", users.TAB_LABELS["alarm"], "alarm_page", {"key": "2g"}),
    ("crm", "CRM VISIT", "crm_page", {}),
    ("mela", "MELA SIM SALE", "mela_page", {}),
    ("leave", "LEAVE", "leave_page", {}),
    ("admin", "Admin", "admin_page", {}),
]


SIM_KEYS = ("chnl", "zone", "dlr")     # shown as ONE tab, "SIM Activation", with the three reports inside it


def build_nav(keys):
    """Tab bar: Chnl / DLR / Zone are folded into a single 'SIM Activation' tab (opens the first one the user may see).
    The Admin page still lists them separately, so access is still given per report."""
    nav, sim_done = [], False
    for k, label, ep, kw in PAGES:
        if k not in keys:
            continue
        if k in SIM_KEYS:
            if not sim_done:
                nav.append(("sim", "SIM Activation", url_for(ep, **kw)))
                sim_done = True
            continue
        nav.append((k, label, url_for(ep, **kw)))
    return nav


def mask(n: str) -> str:
    return n[:5] + "•" * (len(n) - 8) + n[-3:]


def current():
    """Live access record of the signed-in user (so removing someone takes effect at once)."""
    n = session.get("user")
    acc = users.access(n, as_user=bool(session.get("as_user"))) if n else None
    return (n, acc) if acc else (None, None)


def allowed_keys(acc):
    return list(acc["tabs"]) + (["admin"] if acc["admin"] else [])


def guard(key=None):
    """key=None: any signed-in user.  key='voice'|'data'|'revenue': needs that tab.  key='admin': admin only."""
    def deco(view):
        @wraps(view)
        def wrapped(*a, **kw):
            n, acc = current()
            is_api = request.path.startswith("/api/")
            if not acc:
                session.clear()
                if is_api:
                    return jsonify(error="Your session has expired. Sign in again."), 401
                return redirect(url_for("login"))
            if key and key not in allowed_keys(acc):
                if is_api:
                    return jsonify(error="You don't have access to this section."), 403
                return redirect(url_for("index"))
            return view(*a, **kw)
        return wrapped
    return deco


@app.context_processor
def inject_user():
    n, acc = current()
    if not acc:
        return {}
    keys = allowed_keys(acc)
    return {"me_short": n[-4:], "me_avatar": n[-2:],
            "nav": build_nav(keys)}


# ---------------- sign in (OTP) ----------------
def admin_ip_blocked(n):
    """True if n is the admin number and this PC is not in config.ADMIN_ALLOWED_IPS."""
    return bool(config.ADMIN_ALLOWED_IPS) and n == users.admin_number() \
        and request.remote_addr not in config.ADMIN_ALLOWED_IPS


@app.route("/login")
def login():
    return redirect(url_for("login_page", who="user"))


@app.route("/login/<any(user, admin):who>")
def login_page(who):
    if current()[1]:
        return redirect(url_for("index"))
    if who == "admin" and admin_ip_blocked(users.admin_number()):
        return redirect(url_for("login_page", who="user"))
    return render_template("login.html", who=who, otp_length=config.OTP_LENGTH,
                           resend=config.OTP_RESEND_SECONDS)


@app.route("/auth/request", methods=["POST"])
def auth_request():
    """Users: SMS OTP (always allowed) or password (only if the admin set one). Admin "forgot password": a code to the admin number."""
    body = request.get_json(silent=True) or {}
    admin = bool(body.get("admin"))
    try:
        n = users.admin_number() if admin else normalize_msisdn(body.get("number"))
    except ValueError as e:
        return jsonify(error=str(e)), 400
    if admin and admin_ip_blocked(n):
        audit.info("ADMIN-BLOCKED ip=%s", request.remote_addr)
        return jsonify(error="Admin sign-in isn't allowed from this PC."), 403
    if not users.access(n):
        audit.info("DENIED ip=%s number=%s", request.remote_addr, n)
        return jsonify(error="This number doesn't have access to the portal."), 403
    if body.get("method") == "password":
        if n == users.admin_number():
            return jsonify(error="For user sign-in with the admin number, use SMS OTP."), 400
        if users.auth_method(n) != "password":
            return jsonify(error="No password is set for this number. Use SMS OTP."), 400
        return jsonify(ok=True, number=n)
    try:
        otp.issue(n)
    except otp.OtpError as e:
        return jsonify(error=e.message), e.status
    reply = dict(ok=True, masked=mask(n), resend=config.OTP_RESEND_SECONDS)
    if not admin:                       # the admin number itself is never sent to the sign-in page
        reply["number"] = n
    return jsonify(reply)


@app.route("/auth/verify", methods=["POST"])
def auth_verify():
    body = request.get_json(silent=True) or {}
    admin = bool(body.get("admin"))
    try:
        n = users.admin_number() if admin else normalize_msisdn(body.get("number"))
    except ValueError as e:
        return jsonify(error=str(e)), 400
    if admin and admin_ip_blocked(n):
        audit.info("ADMIN-BLOCKED ip=%s", request.remote_addr)
        return jsonify(error="Admin sign-in isn't allowed from this PC."), 403
    if not users.access(n):
        return jsonify(error="This number doesn't have access to the portal."), 403
    method = "otp" if body.get("code") else "password"
    if method == "password" and not admin and n == users.admin_number():
        return jsonify(error="For user sign-in with the admin number, use SMS OTP."), 400
    try:
        if method == "otp":
            otp.verify(n, body.get("code"))
        elif users.auth_method(n) != "password":
            return jsonify(error="No password is set for this number. Use SMS OTP."), 400
        else:
            users.verify_password(n, str(body.get("password") or ""), str(body.get("username") or ""))
    except users.AuthError as e:
        audit.info("LOGIN-FAIL ip=%s number=%s method=password", request.remote_addr, n)
        return jsonify(error=e.message), e.status
    except otp.OtpError as e:
        return jsonify(error=e.message), e.status
    session.clear()
    session.permanent = True
    session["user"] = n
    session["as_user"] = not admin
    audit.info("LOGIN ip=%s user=%s method=%s", request.remote_addr, n, method)
    return jsonify(ok=True, admin=admin)


@app.route("/logout")
def logout():
    who = "admin" if session.get("user") == users.admin_number() and not session.get("as_user") else "user"
    session.clear()
    return redirect(url_for("login_page", who=who))


# ---------------- pages ----------------
@app.route("/")
@guard()
def index():
    _, acc = current()
    keys = allowed_keys(acc)
    for k, _label, ep, kw in PAGES:
        if k in keys:
            return redirect(url_for(ep, **kw))
    return redirect(url_for("logout"))


@app.route("/voice")
@guard("voice")
def voice_page():
    return render_template("search.html", tab="voice", title="Voice", excel=True)


@app.route("/data")
@guard("data")
def data_page():
    return render_template("search.html", tab="data", title="Data", excel=True)


@app.route("/revenue")
@guard("revenue")
def revenue_page():
    return render_template("revenue.html", title="Revenue")


@app.route("/report/<key>")
@guard()
def report_page(key):
    rep = reports.REPORTS.get(key)
    if not rep:
        return redirect(url_for("index"))
    if key not in allowed_keys(current()[1]):
        return redirect(url_for("index"))
    keys = allowed_keys(current()[1])
    sim_tabs = [(k, reports.REPORTS[k]["label"], url_for("report_page", key=k)) for k in SIM_KEYS if k in keys]
    return render_template("report.html", title="SIM Activation" if key in SIM_KEYS else rep["label"],
                           rep=rep, key=key, sim_tabs=sim_tabs if key in SIM_KEYS else [])


@app.route("/active")
@guard("active")
def active_page():
    return render_template("active.html", title="Active Subs")


@app.route("/alarm")
@guard("alarm")
def alarm_index():
    return redirect(url_for("alarm_page", key="2g"))


@app.route("/alarm/<key>")
@guard("alarm")
def alarm_page(key):
    rep = alarm.ALARMS.get(key)
    if not rep:
        return redirect(url_for("alarm_index"))
    sub_tabs = [(k, a["label"], url_for("alarm_page", key=k)) for k, a in alarm.ALARMS.items()]
    return render_template("alarm.html", title="ALARM", rep=rep, key=key, sub_tabs=sub_tabs)


@app.route("/admin")
@guard("admin")
def admin_page():
    return render_template("admin.html", title="Admin", admin_number=users.admin_number(), O=crm, points=crm.points(),
                           tabs=[(t, users.TAB_LABELS[t], users.TAB_HEADS.get(t, users.TAB_LABELS[t])) for t in users.TABS])


# ---------------- search APIs ----------------
@app.errorhandler(413)
def too_large(_e):
    return jsonify(error=f"File is too large. The limit is {config.MAX_UPLOAD_MB} MB."), 413


@app.route("/api/extract-numbers", methods=["POST"])
@guard()
def api_extract_numbers():
    _, acc = current()
    if not ({"voice", "data"} & set(acc["tabs"])):
        return jsonify(error="You don't have access to this section."), 403
    f = request.files.get("file")
    if not f or not f.filename:
        return jsonify(error="Choose a .txt, .csv or .xlsx file."), 400
    try:
        numbers, ignored = numbers_from_file(f.filename, f.read())
    except ValueError as e:
        return jsonify(error=str(e)), 400
    if not numbers:
        return jsonify(error="No valid mobile numbers found in this file."), 400
    if len(numbers) > config.MAX_NUMBERS:
        return jsonify(error=f"This file has {len(numbers)} numbers. The limit is {config.MAX_NUMBERS} per search."), 400
    audit.info("UPLOAD user=%s ip=%s file=%s numbers=%d", session["user"],
               request.remote_addr, f.filename, len(numbers))
    return jsonify(numbers=numbers, ignored=ignored)


@app.route("/api/extract-sites", methods=["POST"])
@guard("revenue")
def api_extract_sites():
    f = request.files.get("file")
    if not f or not f.filename:
        return jsonify(error="Choose a .txt, .csv or .xlsx file."), 400
    try:
        sites, ignored = sites_from_file(f.filename, f.read())
    except ValueError as e:
        return jsonify(error=str(e)), 400
    if not sites:
        return jsonify(error="No Site IDs found in this file."), 400
    if len(sites) > config.MAX_SITES:
        return jsonify(error=f"This file has {len(sites)} Site IDs. The limit is {config.MAX_SITES} per search."), 400
    audit.info("UPLOAD-SITES user=%s ip=%s file=%s sites=%d", session["user"],
               request.remote_addr, f.filename, len(sites))
    return jsonify(sites=sites, ignored=ignored)


def _log_search(tab, extra, items, d1, d2):
    audit.info("SEARCH tab=%s %suser=%s ip=%s count=%d items=%s range=%s..%s", tab, extra,
               session["user"], request.remote_addr, len(items),
               ",".join(items[:20]) + ("..." if len(items) > 20 else ""), d1.date(), d2.date())


def _db_error(e):
    app.logger.exception("query failed")
    return jsonify(error=f"Couldn't fetch data from the database: {e}"), 500


@app.route("/api/voice/search", methods=["POST"])
@guard("voice")
def api_voice_search():
    body = request.get_json(silent=True) or {}
    direction = body.get("direction", "outgoing")
    if direction not in ("outgoing", "incoming"):
        return jsonify(error="Choose Outgoing or Incoming."), 400
    try:
        msisdns = parse_typed_numbers(body.get("numbers"))
        d1, d2 = parse_range(body.get("start"), body.get("end"))
    except ValueError as e:
        return jsonify(error=str(e)), 400
    _log_search("voice", f"dir={direction} ", msisdns, d1, d2)
    try:
        cols, rows, truncated = fetch_voice(direction, msisdns, d1, d2)
    except Exception as e:
        return _db_error(e)
    return jsonify(numbers=msisdns, direction=direction, start=body["start"], end=body["end"],
                   columns=cols, rows=rows, truncated=truncated, max_rows=config.MAX_ROWS)


@app.route("/api/data/search", methods=["POST"])
@guard("data")
def api_data_search():
    body = request.get_json(silent=True) or {}
    try:
        msisdns = parse_typed_numbers(body.get("numbers"))
        d1, d2 = parse_range(body.get("start"), body.get("end"))
    except ValueError as e:
        return jsonify(error=str(e)), 400
    _log_search("data", "", msisdns, d1, d2)
    try:
        cols, rows, truncated = fetch_data(msisdns, d1, d2)
    except Exception as e:
        return _db_error(e)
    return jsonify(numbers=msisdns, start=body["start"], end=body["end"],
                   columns=cols, rows=rows, truncated=truncated, max_rows=config.MAX_ROWS)


@app.route("/api/revenue/search", methods=["POST"])
@guard("revenue")
def api_revenue_search():
    body = request.get_json(silent=True) or {}
    period, scope = body.get("period", "month"), body.get("scope", "per_site")
    if period not in REVENUE_PERIODS or scope not in REVENUE_SCOPES:
        return jsonify(error="Choose Month-wise or Day-wise, and which sites to include."), 400
    try:
        sites = [] if scope == "all" else parse_sites(body.get("sites"))
        d1, d2 = parse_range(body.get("start"), body.get("end"))
    except ValueError as e:
        return jsonify(error=str(e)), 400
    _log_search("revenue", f"period={period} scope={scope} ", sites or ["ALL"], d1, d2)
    try:
        cols, rows, truncated = fetch_revenue(period, scope, sites, d1, d2)
        if scope == "all" and period == "month":
            cols, rows = add_avg_revenue(cols, rows, d1, d2)
    except Exception as e:
        return _db_error(e)
    return jsonify(period=period, scope=scope, sites=sites, start=body["start"], end=body["end"],
                   columns=cols, rows=rows, truncated=truncated, max_rows=config.MAX_ROWS)


@app.route("/api/revenue/export", methods=["POST"])
@guard("revenue")
def api_revenue_export():
    """Excel / CSV download of the revenue table. Runs the search again on the server, so the file always
    matches the database; 'text' and 'site' are the same filters the person had on screen."""
    body = request.get_json(silent=True) or {}
    period, scope, fmt = body.get("period", "month"), body.get("scope", "per_site"), body.get("fmt", "xlsx")
    if period not in REVENUE_PERIODS or scope not in ("per_site", "all") or fmt not in ("xlsx", "csv"):
        return jsonify(error="Choose Month-wise or Day-wise, and which sites to include."), 400
    try:
        sites = [] if scope == "all" else parse_sites(body.get("sites"))
        d1, d2 = parse_range(body.get("start"), body.get("end"))
    except ValueError as e:
        return jsonify(error=str(e)), 400
    _log_search("revenue", f"export={fmt} period={period} scope={scope} ", sites or ["ALL"], d1, d2)
    text = str(body.get("text") or "").strip()[:100]
    site = str(body.get("site") or "").strip()[:40]
    try:
        cols, rows, _ = fetch_revenue(period, scope, sites, d1, d2)
        if scope == "all" and period == "month":
            cols, rows = add_avg_revenue(cols, rows, d1, d2)
        site_cols = site_rows = None
        sites_cut = False
        if scope == "all":
            site_cols, site_rows, sites_cut = fetch_revenue_sites(d1, d2)
    except Exception as e:
        return _db_error(e)
    i_site = cols.index("SITE_ID")
    if site:
        rows = [r for r in rows if str(r[i_site]) == site]
    if text:
        rows = [r for r in rows if any(text.lower() in str(v).lower() for v in r)]
    filters = "; ".join(f for f in (f'Search "{text}"' if text else "", f"Site ID {site}" if site else "") if f)
    meta = {"period": period, "scope": scope, "sites": sites, "start": body["start"], "end": body["end"]}
    build = revenue_export.build_xlsx if fmt == "xlsx" else revenue_export.build_csv
    data = build(meta, cols, rows, filters, site_cols, site_rows, sites_cut)
    mime = ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" if fmt == "xlsx"
            else "text/csv; charset=utf-8")
    name = f"site_revenue_{period}_{scope}_{body['start']}_to_{body['end']}.{fmt}"
    return Response(data, mimetype=mime, headers={"Content-Disposition": f'attachment; filename="{name}"'})


def _report_request(key):
    """Common checks for the SIM report APIs. Returns (rep, period, d1, d2, error_response)."""
    rep = reports.REPORTS.get(key)
    if not rep:
        return None, None, None, None, (jsonify(error="Unknown report."), 404)
    if key not in allowed_keys(current()[1]):
        return None, None, None, None, (jsonify(error="You don't have access to this section."), 403)
    body = request.get_json(silent=True) or {}
    period = body.get("period", "month")
    if period not in ("month", "day"):
        return None, None, None, None, (jsonify(error="Choose Month-wise or Day-wise."), 400)
    try:
        d1, d2 = parse_range(body.get("start"), body.get("end"))
    except ValueError as e:
        return None, None, None, None, (jsonify(error=str(e)), 400)
    return rep, period, d1, d2, None


@app.route("/api/report/<key>/search", methods=["POST"])
@guard()
def api_report_search(key):
    rep, period, d1, d2, err = _report_request(key)
    if err:
        return err
    _log_search(key, f"period={period} ", [], d1, d2)
    try:
        res = reports.run(key, period, d1, d2)
    except Exception as e:
        return _db_error(e)
    return jsonify(**res, period=period, start=d1.strftime("%Y-%m-%d"), end=d2.strftime("%Y-%m-%d"),
                   max_rows=config.MAX_ROWS)


@app.route("/api/report/<key>/export", methods=["POST"])
@guard()
def api_report_export(key):
    rep, period, d1, d2, err = _report_request(key)
    if err:
        return err
    body = request.get_json(silent=True) or {}
    fmt = body.get("fmt", "xlsx")
    if fmt not in ("xlsx", "csv"):
        return jsonify(error="Choose Excel or CSV."), 400
    text = str(body.get("text") or "").strip()[:100]
    _log_search(key, f"export={fmt} period={period} ", [], d1, d2)
    try:
        res = reports.run(key, period, d1, d2)
    except Exception as e:
        return _db_error(e)
    rows = res["rows"]
    if text:
        rows = [r for r in rows if any(text.lower() in str(v).lower() for v in r)]
    start, end = d1.strftime("%Y-%m-%d"), d2.strftime("%Y-%m-%d")
    build = report_export.build_xlsx if fmt == "xlsx" else report_export.build_csv
    data = build(rep, period, start, end, f'Search "{text}"' if text else "", res["columns"], rows, res["numeric"], reports.HEADINGS)
    mime = ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" if fmt == "xlsx"
            else "text/csv; charset=utf-8")
    return Response(data, mimetype=mime, headers={
        "Content-Disposition": f'attachment; filename="{key}_{period}_{start}_to_{end}.{fmt}"'})


@app.route("/api/alarm/<key>/search", methods=["POST"])
@guard("alarm")
def api_alarm_search(key):
    rep = alarm.ALARMS.get(key)
    if not rep:
        return jsonify(error="Unknown alarm report."), 404
    body = request.get_json(silent=True) or {}
    try:
        d1, d2 = alarm.parse_range(body.get("start"), body.get("end"))
    except ValueError as e:
        return jsonify(error=str(e)), 400
    _log_search("alarm", f"report={key} ", [], d1, d2)
    try:
        cols, rows, truncated = alarm.fetch(key, d1, d2)
    except Exception as e:
        return _db_error(e)
    return jsonify(report=key, label=rep["label"], start=body["start"], end=body["end"],
                   columns=cols, rows=rows, truncated=truncated, max_rows=config.MAX_ROWS)


_active_cache = {"at": None, "count": None}


@app.route("/api/active/count", methods=["POST"])
@guard("active")
def api_active_count():
    """Active subscribers right now. The query is heavy, so a result younger than 5 minutes is reused unless
    'fresh' is sent (the Refresh button)."""
    fresh = bool((request.get_json(silent=True) or {}).get("fresh"))
    now = datetime.now()
    if fresh or not _active_cache["at"] or (now - _active_cache["at"]).total_seconds() > 300:
        audit.info("ACTIVE-SUBS user=%s ip=%s", session["user"], request.remote_addr)
        try:
            _active_cache.update(count=reports.active_subscribers(), at=now)
        except Exception as e:
            return _db_error(e)
    return jsonify(count=_active_cache["count"], as_of=_active_cache["at"].strftime("%d %b %Y, %H:%M"))


@app.route("/api/revenue/site", methods=["POST"])
@guard("revenue")
def api_revenue_site():
    """One site's own revenue for the same period and dates as an 'All sites total' search (site check box)."""
    body = request.get_json(silent=True) or {}
    period = body.get("period", "month")
    if period not in REVENUE_PERIODS:
        return jsonify(error="Choose Month-wise or Day-wise."), 400
    try:
        sites = parse_sites(body.get("site"))
        d1, d2 = parse_range(body.get("start"), body.get("end"))
    except ValueError as e:
        return jsonify(error=str(e)), 400
    if len(sites) != 1:
        return jsonify(error="Enter one Site ID."), 400
    _log_search("revenue", f"site-check period={period} ", sites, d1, d2)
    try:
        cols, rows, _ = fetch_revenue(period, "per_site", sites, d1, d2)
    except Exception as e:
        return _db_error(e)
    return jsonify(site=sites[0], columns=cols, rows=[list(r) for r in rows])


# ---------------- admin API ----------------
def _admin_error(e):
    return jsonify(error=str(e.args[0] if isinstance(e, LookupError) else e)), (404 if isinstance(e, LookupError) else 400)


@app.route("/api/admin/users", methods=["GET"])
@guard("admin")
def api_admin_list():
    return jsonify(admin=users.admin_number(), admin_auth=users.auth_method(users.admin_number()),
                   admin_username=users.usernames().get(users.admin_number(), ""),
                   users=users.list_users(), tabs=list(users.TABS),
                   profiles=leave.profiles(), depts=leave.depts(), desigs=leave.desigs(),
                   approver_pick=leave.approver_pick(), addresses=leave.addresses(), default_address=leave.DEFAULT_ADDRESS,
                   you=session["user"], main=session["user"] == users.admin_number())


@app.route("/api/admin/users", methods=["POST"])
@guard("admin")
def api_admin_add():
    body = request.get_json(silent=True) or {}
    try:
        n, tabs = users.add(body.get("number"), body.get("name"), body.get("tabs"), session["user"],
                            admin=False, auth=body.get("auth") or "otp",
                            password=body.get("password"))
    except ValueError as e:
        return _admin_error(e)
    audit.info("ADMIN add user=%s tabs=%s admin=%s auth=%s by=%s ip=%s", n, ",".join(tabs), bool(body.get("admin")), body.get("auth") or "otp", session["user"], request.remote_addr)
    return jsonify(ok=True), 201


@app.route("/api/admin/users/<number>", methods=["PUT"])
@guard("admin")
def api_admin_update(number):
    body = request.get_json(silent=True) or {}
    try:
        if "admin" in body and users.normalize_msisdn(number) == session["user"]:
            raise ValueError("You can't change your own admin rights. Ask another admin.")
        n, tabs = users.update(number, tabs=body.get("tabs"), name=body.get("name"),
                               new_number=body.get("new_number"),
                               admin=None)
    except (ValueError, LookupError) as e:
        return _admin_error(e)
    leave.move(users.normalize_msisdn(number), n)
    audit.info("ADMIN update user=%s was=%s tabs=%s admin=%s by=%s ip=%s", n, number, ",".join(tabs) if tabs else "-", body.get("admin", "-"), session["user"], request.remote_addr)
    return jsonify(ok=True)


@app.route("/api/admin/auth/<number>", methods=["PUT"])
@guard("admin")
def api_admin_auth(number):
    """Choose how a number signs in (SMS code or password) and set / change its password. The password itself is
    never shown again. Only the main admin can change the main admin's own sign-in."""
    body = request.get_json(silent=True) or {}
    try:
        n = users.normalize_msisdn(number)
        if n == users.admin_number() and session["user"] != n:
            return jsonify(error="Only the main admin can change the main admin's sign-in."), 403
        users.set_auth(n, body.get("auth"), body.get("password"), body.get("username"))
    except (ValueError, LookupError) as e:
        return _admin_error(e)
    audit.info("ADMIN auth user=%s method=%s password_set=%s by=%s ip=%s", n, body.get("auth"), bool(body.get("password")), session["user"], request.remote_addr)
    return jsonify(ok=True)


@app.route("/api/admin/users/<number>", methods=["DELETE"])
@guard("admin")
def api_admin_remove(number):
    try:
        if users.normalize_msisdn(number) == session["user"] != users.admin_number():
            raise ValueError("You can't remove yourself.")
        n = users.remove(number)
    except (ValueError, LookupError) as e:
        return _admin_error(e)
    audit.info("ADMIN remove user=%s by=%s ip=%s", n, session["user"], request.remote_addr)
    return jsonify(ok=True)


@app.route("/api/admin/transfer/request", methods=["POST"])
@guard("admin")
def api_admin_transfer_request():
    if session["user"] != users.admin_number():
        return jsonify(error="Only the main admin can change the main admin number."), 403
    try:
        n = users.check_new_admin((request.get_json(silent=True) or {}).get("number"))
        otp.issue(n)                       # SMS code goes to the NEW number, proving it is correct and reachable
    except ValueError as e:
        return jsonify(error=str(e)), 400
    except otp.OtpError as e:
        return jsonify(error=e.message), e.status
    session["pending_admin"] = n
    audit.info("ADMIN transfer-request new=%s by=%s ip=%s", n, session["user"], request.remote_addr)
    return jsonify(ok=True, masked=mask(n))


@app.route("/api/admin/transfer/confirm", methods=["POST"])
@guard("admin")
def api_admin_transfer_confirm():
    if session["user"] != users.admin_number():
        return jsonify(error="Only the main admin can change the main admin number."), 403
    n = session.get("pending_admin")
    if not n:
        return jsonify(error="Send the code to the new number first."), 400
    try:
        otp.verify(n, (request.get_json(silent=True) or {}).get("code"))
        old, new = users.transfer_admin(n)
    except ValueError as e:
        return jsonify(error=str(e)), 400
    except otp.OtpError as e:
        return jsonify(error=e.message), e.status
    session.pop("pending_admin", None)
    audit.info("ADMIN transfer old=%s new=%s ip=%s", old, new, request.remote_addr)
    return jsonify(ok=True)


@app.route("/api/admin/profile/<number>", methods=["PUT"])
@guard("admin")
def api_admin_profile(number):
    body = request.get_json(silent=True) or {}
    try:
        n = users.normalize_msisdn(number)
        leave.set_profile(n, body.get("field"), body.get("value"))
    except ValueError as e:
        return _admin_error(e)
    audit.info("ADMIN profile user=%s field=%s by=%s ip=%s", n, body.get("field"), session["user"], request.remote_addr)
    return jsonify(ok=True)


@app.route("/api/admin/approver", methods=["PUT"])
@guard("admin")
def api_admin_approver():
    on = bool((request.get_json(silent=True) or {}).get("on"))
    leave.set_approver_pick(on)
    audit.info("ADMIN approver-dropdown on=%s by=%s ip=%s", on, session["user"], request.remote_addr)
    return jsonify(ok=True)


@app.route("/api/admin/address", methods=["PUT"])
@guard("admin")
def api_admin_address():
    body = request.get_json(silent=True) or {}
    try:
        leave.set_address(body.get("department"), body.get("address"))
    except ValueError as e:
        return _admin_error(e)
    audit.info("ADMIN dept-address dept=%r by=%s ip=%s", body.get("department"), session["user"], request.remote_addr)
    return jsonify(ok=True)


@app.route("/api/admin/lists", methods=["POST"])
@guard("admin")
def api_admin_lists():
    body = request.get_json(silent=True) or {}
    try:
        leave.edit_list(body.get("kind"), body.get("old"), body.get("new"))
    except ValueError as e:
        return _admin_error(e)
    audit.info("ADMIN %s old=%r new=%r by=%s ip=%s", body.get("kind"), body.get("old"), body.get("new"), session["user"], request.remote_addr)
    return jsonify(ok=True)


@app.route("/api/admin/password/<number>", methods=["GET"])
@guard("admin")
def api_admin_password(number):
    if session["user"] != users.admin_number():
        return jsonify(error="Only the main admin can see passwords."), 403
    try:
        n = users.normalize_msisdn(number)
    except ValueError as e:
        return _admin_error(e)
    audit.info("ADMIN password-view user=%s by=%s ip=%s", n, session["user"], request.remote_addr)
    pw = users.read_password(n)
    if not pw:
        return jsonify(error="This password was saved before it could be shown. Click Edit, type the password again and Save, then it can be shown.")
    return jsonify(password=pw)


# ---------------- leave ----------------
# ---------------- CRM VISIT ----------------
def _crm_iso(v):
    try:
        return date.fromisoformat(str(v or "")).isoformat()
    except ValueError:
        return ""


def _crm_who(n):
    return leave.person(n)["name"] or ("••••" + n[-4:])


@app.route("/crm")
@guard("crm")
def crm_page():
    n, acc = current()
    return render_template("crm.html", title="CRM VISIT", today=date.today(), visitors=crm.visitors(), O=crm,
                           me={"name": leave.person(n)["name"], "mobile4": n[-4:]},
                           points=crm.points(),
                           meta=[[k, h, kind] for k, h, kind, _a in crm.FIELDS])


@app.route("/api/crm/visits", methods=["GET"])
@guard("crm")
def api_crm_list():
    n, acc = current()
    items = crm.rows(_crm_iso(request.args.get("from")), _crm_iso(request.args.get("to")),
                     request.args.get("visitor", "").strip(), request.args.get("q", "").strip().lower())
    for r in items:
        r["can_edit"] = acc["admin"] or r["created_by"] == n
    return jsonify(items=items)


def _crm_save(i=None):
    n, acc = current()
    body = request.get_json(silent=True) or {}
    try:
        v = crm.clean(body)
    except ValueError as e:
        return jsonify(error=str(e)), 400
    kept = i is not None and (crm.get(i) or {}).get("point_name") == v["point_name"]
    if not kept and not crm.listed(v["point_name"]):
        return jsonify(error="Choose the customer care / point from the list."), 400
    if i is None:
        i = crm.add(v, n, _crm_who(n))
        audit.info("CRM add id=%s point=%r by=%s ip=%s", i, v["point_name"], n, request.remote_addr)
        return jsonify(ok=True, id=i), 201
    old = crm.get(i)
    if not old:
        return jsonify(error="This visit doesn't exist."), 404
    if not (acc["admin"] or old["created_by"] == n):
        return jsonify(error="You can only change visits that you entered."), 403
    crm.update(i, v)
    audit.info("CRM edit id=%s point=%r by=%s ip=%s", i, v["point_name"], n, request.remote_addr)
    return jsonify(ok=True, id=i)


@app.route("/api/crm/visits", methods=["POST"])
@guard("crm")
def api_crm_add():
    return _crm_save()


@app.route("/api/crm/visits/<int:i>", methods=["PUT"])
@guard("crm")
def api_crm_edit(i):
    return _crm_save(i)


@app.route("/api/crm/visits/<int:i>", methods=["DELETE"])
@guard("crm")
def api_crm_delete(i):
    n, acc = current()
    old = crm.get(i)
    if not old:
        return jsonify(error="This visit doesn't exist."), 404
    if not (acc["admin"] or old["created_by"] == n):
        return jsonify(error="You can only delete visits that you entered."), 403
    crm.delete(i)
    audit.info("CRM delete id=%s point=%r by=%s ip=%s", i, old["point_name"], n, request.remote_addr)
    return jsonify(ok=True)


@app.route("/api/crm/summary")
@guard("crm")
def api_crm_summary():
    return jsonify(rows=crm.summary(_crm_iso(request.args.get("from")), _crm_iso(request.args.get("to"))))


@app.route("/crm/export.xlsx")
@guard("crm")
def crm_export():
    a, b = _crm_iso(request.args.get("from")), _crm_iso(request.args.get("to"))
    items = crm.rows(a, b, request.args.get("visitor", "").strip(), request.args.get("q", "").strip().lower(), limit=20000)
    audit.info("CRM export rows=%s by=%s ip=%s", len(items), current()[0], request.remote_addr)
    return send_file(crm.export_xlsx(items, a, b), as_attachment=True,
                     download_name=f"CRM_visits_{date.today():%Y-%m-%d}.xlsx",
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")


def _crm_point(i=None):
    body = request.get_json(silent=True) or {}
    try:
        if request.method == "DELETE":
            crm.delete_point(i)
        else:
            crm.save_point(body, i)
    except ValueError as e:
        return _admin_error(e)
    audit.info("CRM point %s id=%s name=%r by=%s ip=%s", request.method, i or "new", body.get("name", ""), session["user"], request.remote_addr)
    return jsonify(ok=True, points=crm.points())


@app.route("/api/crm/points", methods=["POST"])
@guard("admin")
def api_crm_point_add():
    return _crm_point()


@app.route("/api/crm/points/<int:i>", methods=["PUT", "DELETE"])
@guard("admin")
def api_crm_point_change(i):
    return _crm_point(i)


# ---------------- MELA SIM SALE ----------------
@app.route("/mela")
@guard("mela")
def mela_page():
    return render_template("mela.html", title="MELA SIM SALE", url=config.MELA_URL)


@app.template_filter("ordinal")
def _ordinal(text):
    """Escape an address, then raise 3rd / 1st / 2nd as on the printed form."""
    from markupsafe import Markup, escape
    return Markup(re.sub(r"(\d)(st|nd|rd|th)\b", r"\1<sup>\2</sup>", str(escape(text))))


@app.route("/leave")
@guard("leave")
def leave_page():
    n, acc = current()
    today = date.today()
    year = request.args.get("year", today.year, type=int)
    dept = request.args.get("dept", "")
    admin = acc["admin"]
    return render_template("leave.html", title="Leave", me=leave.person(n), bal=leave.summary(n, today.year),
                           mine=leave.rows(n=n), today=today, total=leave.TOTAL, kinds=leave.KINDS,
                           special=leave.SPECIAL, depts=leave.depts(), is_admin=admin, year=year, dept=dept,
                           balances=leave.balances(year, dept) if admin else [],
                           records=leave.rows(year=year, dept=dept) if admin else [],
                           done=request.args.get("done", type=int),
                           pick=leave.approver_pick(), titles=leave.titles(), boss=leave.BOSS,
                           addr_of=leave.address_of)


@app.route("/api/leave", methods=["POST"])
@guard("leave")
def api_leave_apply():
    try:
        i = leave.apply(session["user"], request.get_json(silent=True) or {})
    except ValueError as e:
        return _admin_error(e)
    audit.info("LEAVE apply id=%s user=%s ip=%s", i, session["user"], request.remote_addr)
    return jsonify(ok=True, id=i), 201


@app.route("/api/leave/<int:i>", methods=["PUT"])
@guard("admin")
def api_leave_update(i):
    try:
        old, new = leave.update(i, request.get_json(silent=True) or {})
    except ValueError as e:
        return _admin_error(e)
    changed = {k: (old[k], new[k]) for k in new if old[k] != new[k]}
    audit.info("LEAVE edit id=%s by=%s ip=%s changed=%r", i, session["user"], request.remote_addr, changed)
    return jsonify(ok=True)


@app.route("/api/leave/<int:i>/cancel", methods=["POST"])
@guard("admin")
def api_leave_cancel(i):
    if not request.is_json or not leave.cancel(i):
        return jsonify(error="This leave can't be cancelled."), 400
    audit.info("LEAVE cancel id=%s by=%s ip=%s", i, session["user"], request.remote_addr)
    return jsonify(ok=True)


@app.route("/leave/print/<int:i>")
@guard("leave")
def leave_print(i):
    n, acc = current()
    r = leave.get(i)
    if not r or (r["msisdn"] != n and not acc["admin"]):
        return redirect(url_for("leave_page"))
    return render_template("leave_print.html", r=r, kinds=leave.KINDS, total=leave.TOTAL, addr_of=leave.address_of)


@app.route("/leave/report.xlsx")
@guard("admin")
def leave_excel():
    year = request.args.get("year", date.today().year, type=int)
    dept = request.args.get("dept", "")
    wb = openpyxl.Workbook()
    safe = lambda v: "'" + v if isinstance(v, str) and v[:1] in "=+-@" and v else v   # no formulas from typed text
    ws = wb.active
    ws.title = "Balance"
    ws.append(["Name", "Designation", "Department", "Total leave", "Taken", "Left"])
    for b in leave.balances(year, dept):
        ws.append([safe(b[k]) for k in ("name", "designation", "department", "total", "taken", "left")])
    ws = wb.create_sheet("Leave records")
    cols = ["applied_on", "name", "designation", "department", "kind", "special", "d_from", "d_to", "days",
            "details", "station", "station_days", "address", "approver", "status"]
    ws.append(cols)
    for r in leave.rows(year=year, dept=dept):
        ws.append([safe(r[k]) for k in cols])
    for sheet in wb:
        for col in "ABCDEFGHIJKLMNO"[:sheet.max_column]:
            sheet.column_dimensions[col].width = 18
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return send_file(buf, as_attachment=True, download_name=f"leave_report_{year}.xlsx")


if __name__ == "__main__":
    app.run(debug=False, host="0.0.0.0", port=5162, threaded=True)