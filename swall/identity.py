"""Initialize Dot Bridge's private commit identity without inheriting other Git settings."""
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

from . import locations
from .state import _mutex

MISSING = dict(name=None, email=None, source="missing")
PROMPT = "缺少有效的 Git 提交身份，请打开 Dot Bridge 安装引导，检查 Git 配置并登录 GitHub。"


def _valid(field, value):
    if not isinstance(value, str) or not value or not value.isprintable() or value != value.strip():
        return False
    if "<" in value or ">" in value:
        return False
    if field == "name":
        return len(value) <= 128 and any(c not in " .,:;\"\\'" for c in value)
    return len(value) <= 254 and bool(re.fullmatch(r"[^@\s]+@[^@\s]+", value))


def _private(tools, path):
    if not path.exists():
        return {}
    result = tools.run("git", ["config", "--global", "--null", "--get-regexp",
                               r"^(user\.(name|email)|(dotbridge|sage)\.identitysource|core\.(attributesfile|excludesfile))$"],
                       timeout=5, cwd=tools.root)
    if result.returncode not in (0, 1):
        raise ValueError("无法读取私有 Git 配置")
    values = {}
    for line in result.stdout.split(b"\0"):
        key, _, raw = line.partition(b"\n")
        field = key.decode("utf-8").partition(".")[2]
        value = raw.decode("utf-8")
        if field in ("name", "email") and _valid(field, value):
            values[field] = value
        elif field == "identitysource" and value == "github":
            values["source"] = "github"
        elif field in ("attributesfile", "excludesfile"):
            values[field] = value
    return values


def _import(tools, field):
    # The sole exception to global config isolation. No arbitrary keys or inherited Git variables.
    env = tools.environment(import_identity=True)
    del env["GIT_CONFIG_GLOBAL"], env["GIT_CONFIG_NOSYSTEM"]
    result = tools.run("git", ["config", "--global", "--get", "user." + field],
                       env=env, timeout=5, cwd=tools.root)
    if result.returncode == 0:
        value = result.stdout.removesuffix(b"\n").decode("utf-8", "replace")
        if "\ufffd" not in value and _valid(field, value):
            return value


def _github(tools, login):
    result = tools.run("gh", ["api", "user"], timeout=20, cwd=tools.root)
    account = json.loads(result.stdout) if result.returncode == 0 else None
    if not isinstance(account, dict):
        return None
    name, number = account.get("login"), account.get("id")
    if (isinstance(name, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,100}", name)
            and name.casefold() == login.casefold() and type(number) is int and 0 < number < 2**63):
        return dict(name=name, email=f"{number}+{name}@users.noreply.github.com", source="github")


def _save(tools, path, row, empty):
    # Use Git's own escaping, then publish the pair and its provenance together.
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        staged = Path(tmp) / "gitconfig"
        staged.write_bytes(path.read_bytes() if path.exists() else b"")
        for key, value in (("user.name", row["name"]), ("user.email", row["email"]),
                           ("dotbridge.identitySource", row["source"]),
                           ("core.attributesFile", empty), ("core.excludesFile", empty)):
            tools.run("git", ["config", "--file", str(staged), "--replace-all", key, value],
                      timeout=5, cwd=tools.root, check=True)
        staged.chmod(0o600)
        os.replace(staged, path)


def existing(tools):
    """Inspect the private identity without importing settings or writing a guard."""
    path = locations.gitconfig(tools.root)
    try:
        if path.resolve() == path:
            row = _private(tools, path)
            if "name" in row and "email" in row:
                return dict(name=row["name"], email=row["email"], source=row.get("source", "imported"))
    except subprocess.TimeoutExpired:
        return dict(MISSING, late=True)  # Not known to be missing (setupapi.unfinished).
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        pass  # An unreadable identity cannot be used to commit.
    return MISSING.copy()


def ensure(tools, login=None):
    """Use an existing pair, import missing fields once, or derive a matched GitHub pair."""
    path = locations.gitconfig(tools.root)
    try:
        if path.resolve() != path:
            return MISSING.copy()
        with _mutex(path.parent / ".identity.guard"):
            current = _private(tools, path)
            name = current.get("name") or _import(tools, "name")
            email = current.get("email") or _import(tools, "email")
            if name and email:
                row = dict(name=name, email=email, source=current.get("source", "imported"))
            elif login:
                row = _github(tools, login)
            else:
                row = None
            if row:
                portable = locations.bundled(tools.root)
                empty = path.parent / ("git-home/git-empty" if portable else "git-empty")
                if empty.resolve() != empty:
                    raise PermissionError
                if not empty.exists():
                    empty.touch(mode=0o600, exist_ok=False)
                if not empty.is_file() or empty.stat().st_size:
                    raise ValueError
                target = "~/git-empty" if portable else empty.as_posix()
                # Migrate older private configurations under the same identity lock.
                if not ("name" in current and "email" in current and
                        current.get("attributesfile") == current.get("excludesfile") == target):
                    _save(tools, path, row, target)
                return row
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        # Do not expose command lines, account responses or config contents in errors/logs.
        pass
    return MISSING.copy()
