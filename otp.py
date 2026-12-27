import hmac
import secrets
import threading
import time

import config
import sms

_store = {}          # msisdn -> {code, expires, attempts, last_sent, sends:[timestamps]}
_lock = threading.Lock()


class OtpError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message, self.status = message, status


def issue(msisdn: str) -> None:
    now = time.time()
    with _lock:
        rec = _store.setdefault(msisdn, {"sends": [], "last_sent": 0})
        rec["sends"] = [t for t in rec["sends"] if now - t < 3600]
        wait = config.OTP_RESEND_SECONDS - (now - rec["last_sent"])
        if wait > 0:
            raise OtpError(f"Wait {int(wait) + 1} seconds before asking for a new code.", 429)
        if len(rec["sends"]) >= config.OTP_MAX_SENDS_PER_HOUR:
            raise OtpError("Too many codes requested. Try again in an hour.", 429)
        code = "".join(str(secrets.randbelow(10)) for _ in range(config.OTP_LENGTH))
        rec.update(code=code, expires=now + config.OTP_TTL_SECONDS, attempts=0, last_sent=now)
        rec["sends"].append(now)

    text = f"Your Call Detail Portal code is {code}. It is valid for {config.OTP_TTL_SECONDS // 60} minutes."
    if config.OTP_CONSOLE_MODE:
        print(f"\n[OTP] {msisdn}: {code}\n", flush=True)
    else:
        try:
            sms.send_sms(msisdn, text)
        except Exception as e:
            with _lock:
                rec["last_sent"] = 0
                rec.pop("code", None)
            raise OtpError(f"Couldn't send the SMS: {e}", 502)


def verify(msisdn: str, code: str) -> None:
    now = time.time()
    with _lock:
        rec = _store.get(msisdn)
        if not rec or "code" not in rec:
            raise OtpError("Ask for a new code first.")
        if now > rec["expires"]:
            rec.pop("code", None)
            raise OtpError("This code has expired. Ask for a new one.")
        if not hmac.compare_digest(rec["code"], (code or "").strip()):
            rec["attempts"] += 1
            left = config.OTP_MAX_ATTEMPTS - rec["attempts"]
            if left <= 0:
                rec.pop("code", None)
                raise OtpError("Wrong code too many times. Ask for a new one.")
            raise OtpError(f"Wrong code. {left} attempt{'s' if left != 1 else ''} left.")
        rec.pop("code", None)     # one-time use
