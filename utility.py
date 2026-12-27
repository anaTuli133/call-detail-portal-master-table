import io
import logging
import re
import time
from datetime import date, datetime, timedelta

import oracledb

import config

# ---------------------------------------------------------------- VOICE
# DATE_DIM and ZONE_DIM are joined as de-duplicated views: if either table holds the same key twice (same date key / same CGI),
# a plain join would repeat every call or data record. The CDR tables themselves are not touched.
VOICE_OUT_COLUMNS = [
    "DATE", "CALLING_NUMBER", "CALLED_NUMBER", "CALL_TYPE",
    "CALLING_SITE_ID", "CELL_CODE", "CALLING_CELL_ID",
    "CALL_DURATION_SEC", "CHARGED_AMOUNT", "MAIN_BALANCE", "SITE_ADDRESS",
]
VOICE_OUT_QUERY = """
SELECT /*+ parallel(p,8) */
       TO_CHAR(DATE_VALUE, 'DD/MM/YYYY') || ' ' || V387_CHARGINGTIME_HOUR AS "DATE",
       V372_CALLINGPARTYNUMBER,
       V373_CALLEDPARTYNUMBER,
       DECODE(V378_SERVICEFLOW, '1', 'OUTGOING', '2', 'INCOMING', 'OTHER') AS CALL_TYPE,
       a.site_id   AS CALLING_SITE_ID,
       a.cell_code,
       p.v381_callingcellid,
       P.V35_RATE_USAGE       AS CALL_DURATION_SEC,
       V41_DEBIT_AMOUNT       AS CHARGED_AMOUNT,
       P.V457_PREPAID_BALANCE AS MAIN_BALANCE,
       a.show_address         AS SITE_ADDRESS
  FROM L3_VOICE P,
       (SELECT DISTINCT DATE_KEY, DATE_VALUE FROM DATE_DIM),
       (SELECT CGI, MAX(SITE_ID) AS SITE_ID, MAX(CELL_CODE) AS CELL_CODE, MAX(SHOW_ADDRESS) AS SHOW_ADDRESS
          FROM DWH_USER.ZONE_DIM GROUP BY CGI) A
 WHERE P.V387_CHARGINGTIME_KEY IN (SELECT DATE_KEY
                                     FROM DATE_DIM
                                    WHERE DATE_VALUE BETWEEN :d1 AND :d2)
   AND V378_SERVICEFLOW = '1'
   AND V372_CALLINGPARTYNUMBER IN ({binds})
   AND P.V387_CHARGINGTIME_KEY = DATE_KEY
   AND p.v381_callingcellid = A.CGI(+)
 ORDER BY V372_CALLINGPARTYNUMBER, DATE_VALUE, V387_CHARGINGTIME_HOUR
"""

VOICE_IN_COLUMNS = [
    "DATE", "CALLED_NUMBER", "CALLING_NUMBER", "CALL_TYPE",
    "CALLED_SITE_ID", "CELL_CODE", "CALLED_CELL_ID",
    "CALL_DURATION_SEC", "CHARGED_AMOUNT", "MAIN_BALANCE", "SITE_ADDRESS",
]
VOICE_IN_QUERY = """
SELECT /*+ parallel(p,8) */
       TO_CHAR(DATE_VALUE, 'DD/MM/YYYY') || ' ' || V387_CHARGINGTIME_HOUR AS "DATE",
       V373_CALLEDPARTYNUMBER,
       V372_CALLINGPARTYNUMBER,
       DECODE(V378_SERVICEFLOW, '1', 'OUTGOING', '2', 'INCOMING', 'OTHER') AS CALL_TYPE,
       A.SITE_ID   AS CALLED_SITE_ID,
       A.CELL_CODE,
       p.v383_calledcellid,
       P.V35_RATE_USAGE       AS CALL_DURATION_SEC,
       V41_DEBIT_AMOUNT       AS CHARGED_AMOUNT,
       P.V457_PREPAID_BALANCE AS MAIN_BALANCE,
       A.Show_Address         AS SITE_ADDRESS
  FROM L3_VOICE P,
       (SELECT DISTINCT DATE_KEY, DATE_VALUE FROM DATE_DIM),
       (SELECT CGI, MAX(SITE_ID) AS SITE_ID, MAX(CELL_CODE) AS CELL_CODE, MAX(SHOW_ADDRESS) AS SHOW_ADDRESS
          FROM DWH_USER.ZONE_DIM GROUP BY CGI) A
 WHERE P.V387_CHARGINGTIME_KEY IN (SELECT DATE_KEY
                                     FROM DATE_DIM
                                    WHERE DATE_VALUE BETWEEN :d1 AND :d2)
   AND V378_SERVICEFLOW = '2'
   AND P.V373_CALLEDPARTYNUMBER IN ({binds})
   AND P.V387_CHARGINGTIME_KEY = DATE_KEY
   AND P.V383_CALLEDCELLID = A.CGI(+)
 ORDER BY V373_CALLEDPARTYNUMBER, DATE_VALUE, V387_CHARGINGTIME_HOUR
"""

# ---------------------------------------------------------------- DATA
DATA_COLUMNS = [
    "DATE", "CALLING_NUMBER", "IMSI", "SITE_ID", "CELL_CODE", "CALLING_CELL_ID",
    "PAY_TYPE", "RAT_TYPE", "IMEI", "TOTAL_USAGE_BYTE", "USAGE_FROM_DATA_ACCOUNT",
    "CHARGE_AMOUNT", "PREPAID_BALANCE", "SITE_ADDRESS",
]
DATA_QUERY = """
SELECT /*+ parallel(p,8) */
       TO_CHAR(DATE_VALUE, 'DD/MM/YYYY') || ' ' || G383_CHARGINGTIME_HOUR AS "DATE",
       G372_CALLINGPARTYNUMBER,
       G375_CALLINGPARTYIMSI,
       SITE_ID, CELL_CODE,
       SUBSTR(G379_CALLINGCELLID, -15, 15) AS G379_CALLINGCELLID,
       G403_PAYTYPE,
       G429_RATTYPE,
       G388_IMEI,
       G384_TOTALFLUX                 AS TOTAL_USAGE_BYTE,
       G51_FREE_UNIT_AMOUNT_OF_FLUX   AS USAGE_FROM_DATA_ACCOUNT,
       G41_DEBIT_AMOUNT               AS CHARGE_AMOUNT,
       G450_PAY_PREPAID_BALANCE       AS PREPAID_BALANCE,
       SHOW_ADDRESS                   AS SITE_ADDRESS
  FROM DATA_CDR P,
       (SELECT DISTINCT DATE_KEY, DATE_VALUE FROM DATE_DIM),
       (SELECT CGI, MAX(SITE_ID) AS SITE_ID, MAX(CELL_CODE) AS CELL_CODE, MAX(SHOW_ADDRESS) AS SHOW_ADDRESS
          FROM DWH_USER.ZONE_DIM GROUP BY CGI)
 WHERE G383_CHARGINGTIME_KEY IN (SELECT DATE_KEY
                                   FROM DATE_DIM
                                  WHERE DATE_VALUE BETWEEN :d1 AND :d2)
   AND G372_CALLINGPARTYNUMBER IN ({binds})
   AND G383_CHARGINGTIME_KEY = DATE_KEY
   AND SUBSTR(G379_CALLINGCELLID, -15, 15) = CGI(+)
 ORDER BY G372_CALLINGPARTYNUMBER, DATE_VALUE, G383_CHARGINGTIME_HOUR
"""

# ---------------------------------------------------------------- REVENUE
REVENUE_SUMS = """ROUND(NVL(SUM(total_revenue_moc_mtc), 0)) AS total_revenue,
       ROUND(NVL(SUM(voice_revenue), 0))         AS voice_revenue,
       ROUND(NVL(SUM(data_rev_tot), 0))          AS data_revenue,
       ROUND(NVL(SUM(SMS_REV_tot), 0))           AS sms_revenue"""
REVENUE_PERIODS = {   # period -> (label, text shown, group expression)
    "month": ("MONTH", "TO_CHAR(TRUNC(date_value, 'MM'), 'YYYY-MM')", "TRUNC(date_value, 'MM')"),
    "day":   ("DAY",   "TO_CHAR(TRUNC(date_value), 'DD/MM/YYYY')",    "TRUNC(date_value)"),
}
REVENUE_SCOPES = ("per_site", "combined", "all")
_SITE_RE = re.compile(r"[A-Z0-9_\-]{3,32}")


def normalize_msisdn(raw: str) -> str:
    """Accepts 015xxxxxxxx, 8801xxxxxxxxx, +8801xxxxxxxxx, 1xxxxxxxxx -> 8801xxxxxxxxx."""
    d = re.sub(r"\D", "", raw or "")
    if d.startswith("00880"):
        d = d[2:]
    if d.startswith("880"):
        pass
    elif d.startswith("0"):
        d = "880" + d[1:]
    elif d.startswith("1") and len(d) == 10:
        d = "880" + d
    if not re.fullmatch(r"8801\d{9}", d):
        raise ValueError("Enter a valid number, e.g. 01XXXXXXXXX or 8801XXXXXXXXX.")
    return d


_BD_MOBILE = re.compile(r"8801[3-9]\d{8}")


def _try_msisdn(text: str, strict: bool):
    try:
        n = normalize_msisdn(text)
    except ValueError:
        return None
    if strict and not _BD_MOBILE.fullmatch(n):
        return None
    return n


def parse_numbers(fields, strict: bool = False):
    """fields: iterable of strings (one number per field, or a few separated by spaces).
    Returns (valid_unique_in_order, rejected_fields).
    strict=True (used for uploaded files) only accepts real BD mobile numbers 01[3-9]xxxxxxxx."""
    valid, bad, seen = [], [], set()

    def add(n):
        if n not in seen:
            seen.add(n)
            valid.append(n)

    for f in fields:
        f = str(f).strip()
        if not f:
            continue
        n = _try_msisdn(f, strict)           # "880 1550 155162" / "+880-1550-155162"
        if n:
            add(n)
            continue
        parts = f.split()                      # "01XXXXXXXXX 01XXXXXXXXX"
        if len(parts) > 1:
            for p in parts:
                n = _try_msisdn(p, strict)
                add(n) if n else bad.append(p)
        else:
            bad.append(f)
    return valid, bad


def parse_typed_numbers(text: str):
    """Numbers typed/pasted in the box: separated by comma, semicolon or new line."""
    valid, bad = parse_numbers(re.split(r"[,;\n\r\t]+", text or ""))
    if bad:
        shown = ", ".join(bad[:5]) + (" ..." if len(bad) > 5 else "")
        raise ValueError(f"Not a valid number: {shown}. Use 01XXXXXXXXX or 8801XXXXXXXXX, separated by commas.")
    if not valid:
        raise ValueError("Enter at least one mobile number.")
    if len(valid) > config.MAX_NUMBERS:
        raise ValueError(f"Too many numbers ({len(valid)}). The limit is {config.MAX_NUMBERS} per search.")
    return valid


def _decode(data: bytes) -> str:
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", errors="ignore")
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1", errors="ignore")


def _xlsx_fields(data: bytes):
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    try:
        for ws in wb.worksheets:
            for row in ws.iter_rows(values_only=True):
                for v in row:
                    if v is None or isinstance(v, (bool, datetime, date)):
                        continue
                    if isinstance(v, float):
                        if not v.is_integer():
                            continue
                        v = int(v)
                    yield str(v)
    finally:
        wb.close()


def _file_fields(filename: str, data: bytes):
    """Cells / fields of an uploaded .txt / .csv / .xlsx file."""
    ext = (filename or "").rsplit(".", 1)[-1].lower() if "." in (filename or "") else ""
    if ext in ("xlsx", "xlsm"):
        try:
            return list(_xlsx_fields(data))
        except Exception:
            raise ValueError("Couldn't read this Excel file. Make sure it's a valid .xlsx file.")
    if ext == "xls":
        raise ValueError("Old .xls files aren't supported. Open it in Excel and use Save As > .xlsx or .csv.")
    if ext in ("txt", "csv", "tsv", "text"):
        return re.split(r"[,;\t\r\n|]+", _decode(data))     # commas, tabs, new lines - works for txt and csv
    raise ValueError("Unsupported file type. Upload a .txt, .csv or .xlsx file.")


def numbers_from_file(filename: str, data: bytes):
    """Pull only the phone numbers out of a .txt / .csv / .xlsx file.
    Returns (numbers, ignored_cell_count)."""
    valid, bad = parse_numbers(_file_fields(filename, data), strict=True)
    return valid, len(bad)


def sites_from_file(filename: str, data: bytes):
    """Pull the Site IDs / CGIs out of a .txt / .csv / .xlsx file (Revenue tab).
    A Site ID must contain at least one digit, so header cells such as SITE_ID or "Site Name" are skipped.
    Returns (site_ids, ignored_count)."""
    out, ignored, seen = [], 0, set()
    for field in _file_fields(filename, data):
        for t in re.split(r"[\s,;|]+", str(field).upper()):
            if not t:
                continue
            if _SITE_RE.fullmatch(t) and re.search(r"\d", t):
                if t not in seen:
                    seen.add(t)
                    out.append(t)
            else:
                ignored += 1
    return out, ignored


def parse_range(start: str, end: str):
    try:
        d1 = datetime.strptime(start, "%Y-%m-%d")
        d2 = datetime.strptime(end, "%Y-%m-%d")
    except (TypeError, ValueError):
        raise ValueError("Choose a valid start date and end date.")
    if d2 < d1:
        raise ValueError("End date must be on or after the start date.")
    if d2.date() > date.today() - timedelta(days=1):
        raise ValueError("Data is available up to yesterday. The latest date you can pick is yesterday.")
    return d1, d2


def _clean(v):
    if v is None:
        return ""
    if hasattr(v, "is_integer") or type(v).__name__ == "Decimal":
        f = float(v)
        return int(f) if f == int(f) else round(f, 4)
    return v


def parse_sites(text: str):
    """Site IDs / CGIs typed in the revenue box: comma, semicolon, space or new line separated."""
    out, bad, seen = [], [], set()
    for t in re.split(r"[,;\s]+", (text or "").upper()):
        if not t:
            continue
        if not _SITE_RE.fullmatch(t):
            bad.append(t)
        elif t not in seen:
            seen.add(t)
            out.append(t)
    if bad:
        raise ValueError("Not a valid Site ID: " + ", ".join(bad[:5]) + (" ..." if len(bad) > 5 else ""))
    if not out:
        raise ValueError("Enter at least one Site ID.")
    if len(out) > config.MAX_SITES:
        raise ValueError(f"Too many Site IDs ({len(out)}). The limit is {config.MAX_SITES} per search.")
    return out


def _run(sql: str, params: dict, limit: int, db: str = "203"):
    """db='203' -> Voice / Data database.  db='202' -> Revenue database.  db='oss' -> ALARM database."""
    if db == "oss":
        user, password, dsn = config.DB_USER_OSS, config.DB_PASS_OSS, config.DB_DSN_OSS
    elif db == "202":
        user, password, dsn = config.DB_USER_REV, config.DB_PASS_REV, config.DB_DSN_REV
    else:
        user, password, dsn = config.DB_USER, config.DB_PASS, config.DB_DSN
    t0 = time.time()
    with oracledb.connect(user=user, password=password, dsn=dsn) as conn:
        t1 = time.time()
        with conn.cursor() as cur:
            cur.arraysize = 5000
            date_type = getattr(oracledb, "DB_TYPE_DATE", None)
            if date_type is not None:
                # python datetime is bound as TIMESTAMP by default; against a DATE column Oracle then converts the COLUMN,
                # which stops it using an index / partition for the date filter. Bind as DATE so the filter stays fast.
                cur.setinputsizes(**{k: date_type for k in ("d1", "d2") if k in params})
            cur.execute(sql, params)
            t2 = time.time()
            rows = cur.fetchmany(limit + 1)
            if db == "oss":      # a CLOB column (alarm TEXT) must be read while the connection is still open
                rows = [[v.read() if hasattr(v, "read") else v for v in r] for r in rows]
    t3 = time.time()
    # timing line in the audit log: tells whether the time goes to connecting, running the query or fetching rows
    logging.getLogger("audit").info("QUERYTIME db=%s connect=%.1fs execute=%.1fs fetch=%.1fs rows=%d sql=%s", db, t1 - t0,
                                    t2 - t1, t3 - t2, len(rows), " ".join(sql.split())[:90])
    truncated = len(rows) > limit
    return [[_clean(v) for v in r] for r in rows[:limit]], truncated


def _in_binds(values):
    binds = {f"m{i}": v for i, v in enumerate(values)}
    return binds, ", ".join(f":{k}" for k in binds)


def _fetch_list(query, columns, values, d1, d2):
    if isinstance(values, str):
        values = [values]
    binds, marks = _in_binds(values)
    rows, truncated = _run(query.format(binds=marks), {"d1": d1, "d2": d2, **binds}, config.MAX_ROWS)
    return columns, rows, truncated


def fetch_voice(direction, msisdns, d1, d2):
    if direction == "incoming":
        return _fetch_list(VOICE_IN_QUERY, VOICE_IN_COLUMNS, msisdns, d1, d2)
    return _fetch_list(VOICE_OUT_QUERY, VOICE_OUT_COLUMNS, msisdns, d1, d2)


def fetch_data(msisdns, d1, d2):
    return _fetch_list(DATA_QUERY, DATA_COLUMNS, msisdns, d1, d2)


def fetch_revenue(period, scope, sites, d1, d2):
    """period: month|day.  scope: per_site (one row per site) | combined (sum of the given sites) |
    all (sum of every site).  Returns (columns, rows, truncated)."""
    label, shown, group = REVENUE_PERIODS[period]
    params = {"d1": d1, "d2": d2}
    if scope == "all":
        site_sel, site_grp, site_flt, order = "'ALL SITES'", "", "", f"{group} DESC"
    elif scope == "combined":
        binds, marks = _in_binds(sites)
        params.update(binds)
        site_sel, site_grp, order = f"'COMBINED ({len(sites)})'", "", f"{group} DESC"
        site_flt = f"AND SITE_OR_CGI IN ({marks})"
    else:
        binds, marks = _in_binds(sites)
        params.update(binds)
        site_sel, site_grp, site_flt = "SITE_OR_CGI", "SITE_OR_CGI, ", f"AND SITE_OR_CGI IN ({marks})"
        order = f"SITE_OR_CGI DESC, {group} DESC"
    days = ",\n       COUNT(DISTINCT TRUNC(date_value)) AS no_of_days" if period == "month" else ""
    sql = f"""
SELECT {site_sel} AS SITE_ID,
       {shown} AS "{label}"{days},
       {REVENUE_SUMS}
  FROM voice_data_details_final
 WHERE date_value >= :d1 AND date_value < :d2 + 1
   {site_flt}
 GROUP BY {site_grp}{group}
 ORDER BY {order}"""
    cols = ["SITE_ID", label] + (["NO_OF_DAYS"] if period == "month" else []) + \
           ["TOTAL_REVENUE", "VOICE_REVENUE", "DATA_REVENUE", "SMS_REVENUE"]
    rows, truncated = _run(sql, params, config.MAX_ROWS, db="202")   # revenue lives on 202
    return cols, rows, truncated


def fetch_revenue_sites(d1, d2):
    """Every site that is inside the 'All sites total' for this range, with its own revenue (biggest first).
    Used by the downloads so the file shows WHICH sites make up the total."""
    sql = f"""
SELECT NVL(SITE_OR_CGI, '(UNKNOWN)') AS SITE_ID,
       {REVENUE_SUMS}
  FROM voice_data_details_final
 WHERE date_value >= :d1 AND date_value < :d2 + 1
 GROUP BY NVL(SITE_OR_CGI, '(UNKNOWN)')
 ORDER BY total_revenue DESC, SITE_ID"""
    cols = ["SITE_ID", "TOTAL_REVENUE", "VOICE_REVENUE", "DATA_REVENUE", "SMS_REVENUE"]
    rows, truncated = _run(sql, {"d1": d1, "d2": d2}, config.MAX_ROWS, db="202")
    return cols, rows, truncated


def add_avg_revenue(cols, rows, d1, d2):
    """'All sites total' + Month-wise only: adds AVG_REV after TOTAL_REVENUE = total revenue / days of that month.
    A full month uses its calendar days (January = 31). A month cut short by the dates chosen (this month up to
    yesterday, or a custom start/end) uses only the days inside the date range."""
    import calendar
    i_m, i_t = cols.index("MONTH"), cols.index("TOTAL_REVENUE")
    out = []
    for r in rows:
        y, m = map(int, str(r[i_m]).split("-"))
        first, last = datetime(y, m, 1), datetime(y, m, calendar.monthrange(y, m)[1])
        days = (min(last, d2) - max(first, d1)).days + 1
        avg = int(round(float(r[i_t] or 0) / days)) if days > 0 else 0
        out.append(list(r[:i_t + 1]) + [avg] + list(r[i_t + 1:]))
    return cols[:i_t + 1] + ["AVG_REV"] + cols[i_t + 1:], out
