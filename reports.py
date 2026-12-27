"""SIM reports shown on their own tabs (Channel / DLR / Zone activation, Dereg). One definition per report:
the table, the date column and what to group by. Month-wise / Day-wise and the date range are added here,
and 'pivot' reports get their channel / zone names turned into columns (with a TOTAL column).
Each report runs on its own DB: '203' (Voice / Data DB) or '202' (Revenue DB), see config.py."""
import logging
import threading
import time
from datetime import datetime

import config
from utility import _run

REPORTS = {
    "chnl": {
        "label": "Chnl-Total SIM Activation", "title": "Chnl-Total SIM activation", "db": "203",
        "table": "VW_REGINFO_WITH_ACTIV_CHANNEL@DWH05TOETSAF", "date": "registrationdate", "date_label": "Registration date",
        "hint": "", "dims": [("NVL(activationchannel, 'UNKNOWN')", "CHANNEL")], "value": ("COUNT(saf_msisdn)", "ACTIVATION_COUNT"),
        "pivot": "CHANNEL", "order": "asc", "total_label": "Total activations",
    },
    "dlr": {
        "label": "DLR wise SIM Activation", "title": "DLR wise SIM activation", "db": "202",
        "table": "TTALK_DMS.DM_ALL_MSISDN_ACTIVATION_V@DWH01TODMS", "date": "ACTIVATE_DTTM", "date_label": "Activation date",
        "hint": "/*+ PARALLEL(8) */",
        "dims": [("LFTPOINT_NAME", "LFTPOINT_NAME"), ("CUSTOMER_NAME", "CUSTOMER_NAME"), ("MST_SIM_NO", "MST_SIM_NO")],
        "value": ("COUNT(*)", "ACTIVATION_COUNT"), "pivot": None, "order": "asc", "total_label": "Total activations",
        "month_pivot": True,        # Month-wise: one row per DLR, one column per month, plus TOTAL (Day-wise stays as rows)
        "search_hint": "e.g. Dhaka, a customer name, a SIM number or a date like 07/11/2026",
    },
    "zone": {
        "label": "Zone (DLR) wise SIM Activation", "title": "Zone (DLR) wise SIM activation", "db": "202",
        "table": "TTALK_DMS.DM_ALL_MSISDN_ACTIVATION_V@DWH01TODMS", "date": "ACTIVATE_DTTM", "date_label": "Activation date",
        "hint": "/*+ PARALLEL(8) */", "dims": [("NVL(LFTPOINT_NAME, 'UNKNOWN')", "ZONE")], "value": ("COUNT(*)", "ACTIVATION_COUNT"),
        "pivot": "ZONE", "order": "asc", "total_label": "Total activations",
    },
    "dereg": {
        "label": "SIM Dereg", "title": "SIM Dereg", "db": "203",
        "table": "VW_REGINFO_ON_DEREG@DWH05TOETSAF", "date": "deregistrationdate", "date_label": "Deregistration date",
        "hint": "", "dims": [("NVL(activationchannel, 'UNKNOWN')", "ACTIVATED_CHANNEL")], "value": ("COUNT(saf_msisdn)", "DEREG_COUNT"),
        "pivot": "ACTIVATED_CHANNEL", "order": "desc", "total_label": "Total dereg", "total_row": True,
    },
}

HEADINGS = {"MONTH": "Month", "DAY": "Date", "CHANNEL": "Channel", "ACTIVATION_COUNT": "Activation count",
            "LFTPOINT_NAME": "Zone / LFT point", "CUSTOMER_NAME": "Customer name", "MST_SIM_NO": "Master SIM no",
            "ACTIVATED_CHANNEL": "Activated channel", "DEREG_COUNT": "Dereg count", "ZONE": "Zone", "TOTAL": "Total"}


def build_sql(rep, period):
    d = rep["date"]
    key, label, pcol = (f"TRUNC({d}, 'MM')", f"TO_CHAR(TRUNC({d}, 'MM'), 'YYYY-MM')", "MONTH") if period == "month" \
        else (f"TRUNC({d})", f"TO_CHAR(TRUNC({d}), 'DD/MM/YYYY')", "DAY")
    dims = ", ".join(f"{e} AS {a}" for e, a in rep["dims"])
    group = ", ".join([key] + [e for e, _ in rep["dims"]])
    way = " DESC" if rep["order"] == "desc" else ""
    order = ", ".join([key + way] + [e for e, _ in rep["dims"]])
    value_expr, value_alias = rep["value"]
    return pcol, f"""
SELECT {rep['hint']} {label} AS {pcol}, {dims}, {value_expr} AS {value_alias}
  FROM {rep['table']}
 WHERE {d} >= :d1 AND {d} < :d2 + 1
 GROUP BY {group}
 ORDER BY {order}"""


def _period_key(period, s):
    return datetime.strptime(s, "%Y-%m" if period == "month" else "%d/%m/%Y")


def _pivot(rows, period, rep):
    """rows: [period, name, count] -> [period, <one column per name>, TOTAL]; names alphabetical, UNKNOWN last."""
    names = sorted({r[1] for r in rows}, key=lambda n: (n == "UNKNOWN", str(n).lower()))
    by = {}
    for p, n, v in rows:
        by.setdefault(p, {})[n] = by.setdefault(p, {}).get(n, 0) + (v or 0)
    periods = sorted(by, key=lambda s: _period_key(period, s), reverse=rep["order"] == "desc")
    out = [[p] + [by[p].get(n, 0) for n in names] + [sum(by[p].values())] for p in periods]
    return names, out


def _month_pivot(rows, rep):
    """rows: [month, <dims...>, count] -> [<dims...>, <one column per month>, TOTAL]; months oldest first, rows sorted by the dims."""
    months = sorted({r[0] for r in rows})
    n = len(rep["dims"])
    by = {}
    for r in rows:
        key = tuple("" if v is None else v for v in r[1:1 + n])
        by.setdefault(key, {})[r[0]] = by.setdefault(key, {}).get(r[0], 0) + (r[1 + n] or 0)
    keys = sorted(by, key=lambda k: tuple(str(v).lower() for v in k))
    out = [list(k) + [by[k].get(m, 0) for m in months] + [sum(by[k].values())] for k in keys]
    return months, out


_cache, _cache_lock = {}, threading.Lock()
CACHE_SECONDS, CACHE_ENTRIES = 600, 8     # data is up to yesterday, so a result stays valid for a while


def run(key, period, d1, d2):
    """Same as _run_report, but a result for the same report / view / dates is kept for 10 minutes. Download Excel / CSV
    after a Search then reuses it instead of running the (slow) query again."""
    ck, now = (key, period, d1, d2), time.time()
    with _cache_lock:
        hit = _cache.get(ck)
        if hit and now - hit[0] < CACHE_SECONDS:
            logging.getLogger("audit").info("QUERYCACHE hit report=%s period=%s", key, period)
            return hit[1]
    res = _run_report(key, period, d1, d2)
    with _cache_lock:
        _cache[ck] = (time.time(), res)
        for k in sorted(_cache, key=lambda k: _cache[k][0])[:max(0, len(_cache) - CACHE_ENTRIES)]:
            del _cache[k]
    return res


def _run_report(key, period, d1, d2):
    """Returns dict(columns, rows, numeric, truncated, total_col). Rows are final: pivoted when the report asks for it."""
    rep = REPORTS[key]
    pcol, sql = build_sql(rep, period)
    rows, truncated = _run(sql, {"d1": d1, "d2": d2}, config.MAX_ROWS, db=rep["db"])
    if rep.get("month_pivot") and period == "month":
        months, rows = _month_pivot(rows, rep)
        dims = [a for _, a in rep["dims"]]
        columns, numeric, total_col = dims + months + ["TOTAL"], months + ["TOTAL"], "TOTAL"
    elif rep["pivot"]:
        names, rows = _pivot(rows, period, rep)
        columns, numeric, total_col = [pcol] + names + ["TOTAL"], names + ["TOTAL"], "TOTAL"
    else:
        columns = [pcol] + [a for _, a in rep["dims"]] + [rep["value"][1]]
        numeric, total_col = [rep["value"][1]], rep["value"][1]
    return {"columns": columns, "rows": rows, "numeric": numeric, "truncated": truncated, "total_col": total_col, "period_col": pcol}


def active_subscribers():
    rows, _ = _run("SELECT COUNT(DISTINCT SUB_IDENTITY) FROM BC_SUBCRIBER_L2_SUMMARY2 WHERE FINAL_STATUS = 'Active'",
                   {}, 1, db="202")
    return int(rows[0][0]) if rows else 0
