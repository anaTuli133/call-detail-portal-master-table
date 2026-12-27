"""ALARM tab: 2G NOK / 3G NOK alarms from the OSS (OMC) database.
The alarm number is fixed per report (never typed by the user); only the dates come from the page."""
from datetime import datetime, timedelta, date

import config
from utility import _clean, _run

ALARMS = {
    "2g": {"label": "2G-NOK", "title": "2G NOK alarms", "number": 7767},
    "3g": {"label": "3G-NOK", "title": "3G NOK alarms", "number": 7771},
}
COLUMNS = ["Name", "DN", "TEXT", "ALARM_TIME", "CANCEL_TIME"]

# Same query as given, with the date filter written so Oracle can use the ALARM_TIME index
# (ALARM_TIME >= start AND ALARM_TIME < day after end  ==  TRUNC(ALARM_TIME) between start and end).
QUERY = """
SELECT "Name", DN, TEXT, ALARM_TIME, CANCEL_TIME
  FROM (SELECT FM.fx_alarm.*, Nasda.nasda_objects.co_name AS "Name"
          FROM FM.fx_alarm
          LEFT JOIN NASDA.nasda_objects ON DN = co_dn)
 WHERE ALARM_NUMBER = :alarm_no
   AND ALARM_TIME >= :d1
   AND ALARM_TIME <  :d2
 ORDER BY ALARM_TIME DESC
"""


def parse_range(start, end):
    """Like utility.parse_range, but today is allowed (alarms are live)."""
    try:
        d1 = datetime.strptime(start, "%Y-%m-%d")
        d2 = datetime.strptime(end, "%Y-%m-%d")
    except (TypeError, ValueError):
        raise ValueError("Choose a valid start date and end date.")
    if d2 < d1:
        raise ValueError("End date must be on or after the start date.")
    if d2.date() > date.today():
        raise ValueError("You can't pick a date in the future.")
    return d1, d2


def _cell(v):
    if isinstance(v, datetime):
        return v.strftime("%d/%m/%Y %H:%M:%S")
    return _clean(v)


def fetch(key, d1, d2):
    rep = ALARMS[key]
    rows, truncated = _run(QUERY, {"alarm_no": rep["number"], "d1": d1, "d2": d2 + timedelta(days=1)},
                           config.MAX_ROWS, db="oss")
    return COLUMNS, [[_cell(v) for v in r] for r in rows], truncated
