"""安装目录隔离的系统凭据。只有 HTTP 适配器需要内部的明文读取接口。"""
import base64
from contextlib import contextmanager
import ctypes as ct
import hashlib
import os
import re
import subprocess
import sys
import warnings

from .executable import ROOT
from .state import _mutex


PROVIDERS = ("api-anthropic", "api-openai", "api-gemini")
_GENERIC = 1
_LOCAL_MACHINE = 2
_NOT_FOUND = 1168


_BRAND = "Dot Bridge"
_LEGACY = "Sage"


def _target(provider, brand=_BRAND, *, root=None):
    if provider not in PROVIDERS:
        raise ValueError("无效的 API 服务商")
    root = os.path.normcase(str((root or ROOT).resolve()))
    return f"{brand} API {provider} " + hashlib.sha256(os.fsencode(root)).hexdigest()[:24]


class _Credential(ct.Structure):
    # CREDENTIALW. FILETIME consists of two DWORDs, not an aligned uint64.
    _fields_ = [
        ("Flags", ct.c_uint32), ("Type", ct.c_uint32), ("TargetName", ct.c_wchar_p),
        ("Comment", ct.c_wchar_p), ("LastWritten", ct.c_uint32 * 2),
        ("CredentialBlobSize", ct.c_uint32), ("CredentialBlob", ct.c_void_p),
        ("Persist", ct.c_uint32), ("AttributeCount", ct.c_uint32),
        ("Attributes", ct.c_void_p), ("TargetAlias", ct.c_wchar_p), ("UserName", ct.c_wchar_p),
    ]


def _windows(action, target, blob):
    api = ct.WinDLL("advapi32.dll", use_last_error=True)
    pointer = ct.POINTER(_Credential)
    api.CredWriteW.argtypes = [pointer, ct.c_uint32]
    api.CredReadW.argtypes = [ct.c_wchar_p, ct.c_uint32, ct.c_uint32, ct.POINTER(pointer)]
    api.CredDeleteW.argtypes = [ct.c_wchar_p, ct.c_uint32, ct.c_uint32]
    api.CredFree.argtypes = [ct.c_void_p]
    api.CredFree.restype = None
    if action == "save":
        buf = ct.create_string_buffer(blob)
        credential = _Credential(Type=_GENERIC, TargetName=target, UserName=_BRAND,
                                 Persist=_LOCAL_MACHINE, CredentialBlobSize=len(blob),
                                 CredentialBlob=ct.addressof(buf))
        if api.CredWriteW(ct.byref(credential), 0):
            return
    elif action == "delete":
        if api.CredDeleteW(target, _GENERIC, 0):
            return
    else:
        result = pointer()
        if api.CredReadW(target, _GENERIC, 0, ct.byref(result)):
            try:
                row = result.contents
                return ct.string_at(row.CredentialBlob, row.CredentialBlobSize)
            finally:
                api.CredFree(result)
    if action != "save" and ct.get_last_error() == _NOT_FOUND:
        return None
    raise OSError


def _mac(action, target, blob):
    # security -i parses its own command line from stdin. The target is generated
    # locally and the blob uses only hex/base64, never shell or command syntax.
    account = _LEGACY if target.startswith(_LEGACY + " API ") else _BRAND
    args = ["/usr/bin/security"]
    stdin = b""
    if action == "save":
        # Even a previously stored blob (rollback) is untrusted input.
        if not re.fullmatch(rb"[0-9a-f]{64}\.[A-Za-z0-9+/=]{1,2400}", blob):
            raise ValueError
        args.append("-i")
        stdin = f'add-generic-password -U -a "{account}" -s "{target}" -w '.encode() + blob + b"\n"
    else:
        args.extend(["find-generic-password", "-w"] if action == "load" else ["delete-generic-password"])
        args.extend(["-a", account, "-s", target])
    proc = subprocess.run(args, input=stdin, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=15)
    if proc.returncode == 44 and action != "save":  # errSecItemNotFound
        return None
    if proc.returncode:
        raise OSError
    if action == "load":
        return proc.stdout.rstrip(b"\r\n")


def _access(provider, action, blob=None, *, root=None):
    root = root or ROOT
    target = _target(provider, root=root)
    if sys.platform not in ("darwin", "win32"):
        raise ValueError("当前系统不支持 Dot Bridge API 凭据库")
    legacy = _target(provider, _LEGACY, root=root)
    native = _windows if sys.platform == "win32" else _mac
    try:
        # Serialize first-use migration with saves and explicit deletion. Copy
        # the original bytes so even a changed endpoint cannot rebind a key.
        with _mutex(root / "data" / f".{provider}.guard"):
            if action == "delete":
                native("delete", legacy, None)
                return native("delete", target, None)
            if action == "load":
                current = native("load", target, None)
                if current is not None:
                    return current
                blob = native("load", legacy, None)
                if blob is None:
                    return None
            try:
                native("save", target, blob)
                # security -i may return success for an unsuccessful command.
                if native("load", target, None) != blob:
                    raise OSError
            except Exception:
                if action != "load":
                    raise
                warnings.warn("凭据迁移失败，继续使用旧凭据", RuntimeWarning)  # i18n: log
                return blob
            try:
                native("delete", legacy, None)
            except Exception:
                warnings.warn("已保存凭据，但未能清理旧凭据", RuntimeWarning)  # i18n: log
            return blob if action == "load" else None
    except Exception:
        # Native/subprocess errors (including TimeoutExpired) can carry secrets.
        pass
    raise ValueError("系统凭据库操作失败，请检查访问权限或解锁钥匙串")


def remove_install_credentials(root):
    """Called only for a confirmed full uninstall, possibly from a newer release."""
    if root.resolve() != root or (root / "data").resolve() != root / "data":
        raise ValueError("无法核对凭据所属的安装目录")
    for provider in PROVIDERS:
        _access(provider, "delete", root=root)


def validate(key):
    # The complete encoded blob must fit CredWriteW's 2560-byte limit.
    if not isinstance(key, str) or not re.fullmatch(r"[!-~]{5,1800}", key):
        raise ValueError("API 密钥格式无效，请检查长度、空格或换行")


def _binding(base_url):
    # Do not send an existing key to a different server after config edits.
    return hashlib.sha256(base_url.encode()).hexdigest().encode()


def save(provider, key, base_url=""):
    validate(key)
    blob = _binding(base_url) + b"." + base64.b64encode(key.encode())
    _access(provider, "save", blob)
    return f"尾号 {key[-4:]}"


def _load(provider, base_url=""):
    blob = _access(provider, "load")
    if blob is None:
        return None
    binding, _, encoded = blob.partition(b".")
    if binding != _binding(base_url):
        raise ValueError("API 地址已更改，请重新保存密钥")
    try:
        key = base64.b64decode(encoded, validate=True).decode("ascii")
        validate(key)
        return key
    except ValueError:
        pass
    raise ValueError("系统凭据无效，请重新保存密钥")


def load(provider, base_url=""):
    key = _load(provider, base_url)
    return f"尾号 {key[-4:]}" if key else None


def delete(provider):
    _access(provider, "delete")


@contextmanager
def replacing(provider, key, base_url):
    """Restore the previous credential if the atomic config write fails."""
    previous = _access(provider, "load")
    tail = save(provider, key, base_url)
    try:
        yield tail
    except Exception:
        if previous is None:
            delete(provider)
        else:
            _access(provider, "save", previous)
        raise
