import os

# ---- Oracle (203 / DWH) -------------------------------------------------
DB_USER = os.getenv("DB_USER_203", "db_user")
DB_PASS = os.getenv("DB_PASS_203", "change-me")
DB_DSN  = os.getenv("DB_DSN_203", "db-host-1:1521/service")

# ---- Oracle (202 / DWH) - used ONLY by the Revenue tab -------------------
DB_USER_REV = os.getenv("DB_USER_202", "db_user")
DB_PASS_REV = os.getenv("DB_PASS_202", "change-me")
DB_DSN_REV  = os.getenv("DB_DSN_202", "db-host-2:1521/service")

# ---- Oracle (OSS / OMC) - used ONLY by the ALARM tab ----------------------
DB_USER_OSS = os.getenv("DB_USER_OSS", "oss_user")
DB_PASS_OSS = os.getenv("DB_PASS_OSS", "change-me")
DB_DSN_OSS  = os.getenv("DB_DSN_OSS", "oss-host:1521/service")

# =========================================================================
#  ADMIN  - only this number can open the Admin tab, add / remove users and
#  choose which tabs (Voice / Data / Revenue) each user can see.
#  The admin always sees every tab.
# =========================================================================

# =========================================================================
#  FIRST-TIME USER LIST (only used once, when users.db is created).
#  After that, add / remove users from the Admin tab, NOT from here.
#  These people get the Voice tab only; the admin can give them more.
#  Format: ("number", "name")  - 015xxxxxxxx or 8801xxxxxxxxx both work.
# =========================================================================
ADMIN_NUMBER = "8801700000000"      # change to your own number

ALLOWED_NUMBERS = [
    ("8801700000001", "Sample User"),
]

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
USERS_DB = os.path.join(BASE_DIR, "users.db")     # keep this file when you redeploy
CRM_DB = os.path.join(BASE_DIR, "crm.db")         # CRM VISIT entries: keep this file when you redeploy too
MELA_URL = "http://localhost:7010/"

# ---- OTP settings -------------------------------------------------------
OTP_LENGTH = 4
OTP_TTL_SECONDS = 300          # code is valid for 5 minutes
OTP_RESEND_SECONDS = 30        # wait before asking for a new code
OTP_MAX_ATTEMPTS = 3           # wrong guesses before the code is cancelled
OTP_MAX_SENDS_PER_HOUR = 10     # per number
# Admin sign-in only from these PCs, e.g. ["x.x.x.x", "127.0.0.1"].  Empty list = from any PC.
ADMIN_ALLOWED_IPS = []

SESSION_HOURS = 12              # stay signed in for this long

# ---- Password sign-in (for users the admin sets to "Password" instead of SMS code) ----
PW_MIN_LENGTH = 4
PW_MAX_ATTEMPTS = 5            # wrong passwords before that number is locked for a while
PW_LOCK_SECONDS = 300          # lock time (5 minutes)

# True  -> OTP is printed in the server console only (for testing, no SMS sent)
# False -> OTP is sent as a real SMS through sms.py
OTP_CONSOLE_MODE = False

# ---- SMS gateway (reached by SSH, then curl) --------
SSH_SMS_HOST = os.getenv("SSH_SMS_HOST", "sms-ssh-host")
SSH_SMS_PORT = 22
SSH_SMS_USER = os.getenv("SSH_SMS_USER", "ssh_user")
SSH_SMS_PASS = os.getenv("SSH_SMS_PASS", "change-me")

SMS_GATEWAY_HOST = "sms-gateway-host"
SMS_GATEWAY_PORT = 13000
SMS_GATEWAY_USER = os.getenv("SMS_GATEWAY_USER", "sms_user")
SMS_GATEWAY_PASS = os.getenv("SMS_GATEWAY_PASS", "change-me")
SMS_SENDER_ID = "MY_SENDER"

def _secret():
    """PORTAL_SECRET if set, else a key kept in secret.key (made once). A key that changes at every restart would
    sign everyone out and make the saved passwords unreadable. Keep secret.key with users.db when you redeploy."""
    if os.getenv("PORTAL_SECRET"):
        return os.getenv("PORTAL_SECRET")
    path = os.path.join(BASE_DIR, "secret.key")
    try:
        with open(path) as f:
            key = f.read().strip()
        if key:
            return key
    except OSError:
        pass
    key = os.urandom(24).hex()
    try:
        with open(path, "w") as f:
            f.write(key)
        os.chmod(path, 0o600)
    except OSError:
        pass
    return key


SECRET_KEY = _secret()

# ---- Limits -------------------------------------------------------------
MAX_ROWS = 200_000     # rows returned per search (date range has no limit)
MAX_NUMBERS = 500      # numbers per search (typed or uploaded)
MAX_SITES = 200        # site IDs per revenue search
MAX_UPLOAD_MB = 5      # size limit for the .txt / .csv / .xlsx number file
AUDIT_LOG = "search_audit.log"
