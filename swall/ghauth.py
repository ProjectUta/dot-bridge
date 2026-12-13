"""GitHub device login. Keep only typed status fields and the short-lived device code."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
from threading import Timer

from .runtime import SetupError

DEVICE_URL = "https://github.com/login/device"
STATUS = ["auth", "status", "--active", "--hostname", "github.com", "--json", "hosts"]
TOKEN = re.compile(r"(?i)(?:gh[pousr]_|github_pat_)[\w-]+|(?:bearer|oauth_token|token)\s*[:= ]\s*\S+")
CODE = re.compile(r"(?i)\bone[- ]time code:\s*([A-Z0-9]{4}-[A-Z0-9]{4})\b")


def hosts_file():
    # GH_CONFIG_DIR is deliberately removed by toolrun for every call.
    if os.environ.get("XDG_CONFIG_HOME"):
        return Path(os.environ["XDG_CONFIG_HOME"]) / "gh/hosts.yml"
    if os.name == "nt" and os.environ.get("APPDATA"):
        return Path(os.environ["APPDATA"]) / "GitHub CLI/hosts.yml"
    return Path.home() / ".config/gh/hosts.yml"


def plaintext():
    try:
        with hosts_file().open("rb") as hosts:
            return any(re.match(rb"""^\s*["']?oauth_token["']?\s*:\s*\S""", line) for line in hosts)
    except FileNotFoundError:
        return False
    except OSError:
        return None


def _active(raw):
    try:
        document = json.loads(raw)
    except (ValueError, TypeError):
        return None
    hosts = document.get("hosts") if isinstance(document, dict) else None
    rows = hosts.get("github.com") if isinstance(hosts, dict) else None
    for row in rows if isinstance(rows, list) else ():
        if not isinstance(row, dict) or row.get("active") is not True or row.get("state") != "success":
            continue
        login = row.get("login")
        if isinstance(login, str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,100}", login) and not TOKEN.search(login):
            return login, row.get("tokenSource")
    return None


def parse_status(raw):
    account = _active(raw)
    return account[0] if account else None


def status(tools):
    login = source = None
    try:
        result = tools.run("gh", STATUS, timeout=20, cwd=tools.root)
        if result.returncode == 0:
            account = _active(result.stdout)
            if account:
                login, source = account
    except (OSError, SetupError, subprocess.SubprocessError):
        pass
    insecure = plaintext()
    if isinstance(source, str) and source.lower().endswith("hosts.yml"):
        insecure = True
    row = dict(logged_in=bool(login), login=login, plaintext=insecure)
    if insecure:
        row["error"] = "gh 已将令牌明文写入 hosts.yml，请修复系统凭据库后重新登录"
    elif insecure is None:
        row["error"] = "无法确认 gh 凭据存储方式，请检查 hosts.yml 权限"
    return row


def device_code(line):
    # Never send even sanitized free text to the client or logs.
    text = TOKEN.sub("[redacted]", line.decode("utf-8", "replace"))
    match = CODE.search(text)
    return match[1].upper() if match else None


def login(tools, report):
    prior = status(tools)
    if prior["logged_in"] or prior["plaintext"] is not False:
        return prior
    data = tools.root / "data"
    data.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=data) as cwd, tools.login(cwd) as child:
        timer = Timer(900, child.kill)
        timer.start()
        try:
            while line := child.stdout.readline(4096):
                code = device_code(line)
                if code:
                    report(phase="device", code=code, url=DEVICE_URL)
            child.wait()
        finally:
            timer.cancel()
            if child.poll() is None:
                child.kill()
    report(phase="recheck", code=None, url=None)
    final = status(tools)
    if not final["logged_in"] and "error" not in final:
        raise SetupError("GitHub 登录未完成，请检查网络或重新登录")
    return final
