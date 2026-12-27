"""Sends OTP SMS the same way as the Zone Dim Updater project:
SSH into the DWH server, then curl the SMS gateway from there."""
import logging
import re
import shlex

import paramiko

import config

log = logging.getLogger("sms")


def send_sms(msisdn: str, text: str) -> None:
    curl = (
        f'curl -sS --max-time 15 --noproxy "{config.SMS_GATEWAY_HOST}" -G '
        f'"http://{config.SMS_GATEWAY_HOST}:{config.SMS_GATEWAY_PORT}/cgi-bin/sendsms" '
        f"--data-urlencode {shlex.quote('username=' + config.SMS_GATEWAY_USER)} "
        f"--data-urlencode {shlex.quote('password=' + config.SMS_GATEWAY_PASS)} "
        f"--data-urlencode {shlex.quote('from=' + config.SMS_SENDER_ID)} "
        f"--data-urlencode {shlex.quote('to=' + msisdn)} "
        f"--data-urlencode {shlex.quote('text=' + text)}"
    )
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    try:
        ssh.connect(config.SSH_SMS_HOST, port=config.SSH_SMS_PORT,
                    username=config.SSH_SMS_USER, password=config.SSH_SMS_PASS, timeout=10)
        _, stdout, stderr = ssh.exec_command(curl, timeout=25)
        out = stdout.read().decode(errors="replace").strip()
        err = stderr.read().decode(errors="replace").strip()
        code = stdout.channel.recv_exit_status()
    finally:
        ssh.close()

    log.info("SMS gateway reply for %s: exit=%s body=%r", msisdn, code, out[:120])
    if code != 0:
        raise RuntimeError(f"SMS gateway not reachable ({err or 'curl exit ' + str(code)})")
    # Kannel replies "0: Accepted for delivery" / "3: Queued for later delivery"
    m = re.match(r"^(\d+):", out)
    if m and m.group(1) not in ("0", "3"):
        raise RuntimeError(f"SMS gateway rejected the message: {out[:80]}")
