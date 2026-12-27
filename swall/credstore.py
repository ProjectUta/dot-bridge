"""安装目录隔离的系统凭据。只有 HTTP 适配器需要内部的明文读取接口。"""
import base64
from contextlib import contextmanager
import ctypes as ct
import hashlib
import json
import os
import re
import subprocess
import sys
import warnings

from .executable import ROOT
from .state import _mutex, write_text_atomic
from .locations import bundled, config_path, data_dir
from .api_providers import LABELS, is_entry_id


PROVIDERS = tuple(LABELS)  # credential names predating the per-entry catalog
_GENERIC = 1
_LOCAL_MACHINE = 2
_NOT_FOUND = 1168


_BRAND = "Dot Bridge"
_LEGACY = "Sage"


def _target(provider, brand=_BRAND, *, root=None):
    if not is_entry_id(provider):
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


class _Blob(ct.Structure):
    _fields_ = [("size", ct.c_uint32), ("data", ct.c_void_p)]


def _dpapi(value, encrypt):
    api = ct.WinDLL("crypt32.dll", use_last_error=True)
    free = ct.WinDLL("kernel32.dll").LocalFree
    free.argtypes = [ct.c_void_p]
    free.restype = ct.c_void_p
    crypt = api.CryptProtectData if encrypt else api.CryptUnprotectData
    crypt.argtypes = [ct.POINTER(_Blob), ct.c_void_p, ct.c_void_p, ct.c_void_p,
                      ct.c_void_p, ct.c_uint32, ct.POINTER(_Blob)]
    buf = ct.create_string_buffer(value)
    source = _Blob(len(value), ct.addressof(buf))
    result = _Blob()
    # CRYPTPROTECT_UI_FORBIDDEN only. Never use LOCAL_MACHINE.
    if not crypt(ct.byref(source), None, None, None, None, 1, ct.byref(result)):
        raise ct.WinError(ct.get_last_error())
    try:
        return ct.string_at(result.data, result.size)
    finally:
        ct.memset(result.data, 0, result.size)
        free(result.data)


class Unreadable(ValueError):
    pass


def _file(root, provider):
    if provider != "github" and not is_entry_id(provider):
        raise ValueError("无效的 API 服务商")
    if sys.platform not in ("darwin", "win32"):
        raise ValueError("当前系统不支持 Dot Bridge API 凭据库")
    path = data_dir(root) / (provider + ".enc")
    if path.resolve() != path or (path.parent / ".vault.guard").resolve() != path.parent / ".vault.guard":
        raise ValueError("凭据目录不允许链接")
    return path


def _read(path):
    if not path.exists():
        return None
    try:
        stored = path.read_bytes()
        if stored == b"deleted":
            return None
        raw = base64.b64decode(stored, validate=True)
        value = _dpapi(raw, False)
        prefix = path.stem.encode() + b"\0"
        if value.startswith(prefix):
            return value[len(prefix):]
    except Exception:
        pass
    raise Unreadable("无法解密凭据，请重新输入密钥或重新登录")


def _write(path, blob):
    previous = path.read_bytes() if path.exists() else None
    raw = _dpapi(path.stem.encode() + b"\0" + blob, True)
    write_text_atomic(path, base64.b64encode(raw).decode())
    try:
        if _read(path) != blob:
            raise OSError
    except Exception:
        if previous is None:
            path.unlink()
        else:
            write_text_atomic(path, previous.decode("ascii", "surrogateescape"), errors="surrogateescape")
        raise


def _local_access(provider, action, blob=None, *, root=None):
    path = _file(root or ROOT, provider)
    try:
        with _mutex(path.parent / ".vault.guard"):
            if action == "load":
                return _read(path)
            if action == "delete":
                path.unlink(missing_ok=True)
            elif action == "save":
                _write(path, blob)
            else:
                raise ValueError
            return
    except Unreadable:
        raise
    except Exception:
        pass
    raise ValueError("系统凭据库操作失败，请检查访问权限或解锁钥匙串")


def _access(provider, action, blob=None, *, root=None):
    root = root or ROOT
    if sys.platform == "win32" and bundled(root):
        return _local_access(provider, "load" if action == "peek" else action, blob, root=root)
    target = _target(provider, root=root)
    if sys.platform not in ("darwin", "win32"):
        raise ValueError("当前系统不支持 Dot Bridge API 凭据库")
    legacy = _target(provider, _LEGACY, root=root)
    native = _windows if sys.platform == "win32" else _mac
    try:
        if action == "peek":
            # Reading an old config must never copy, re-encrypt or remove a credential.
            current = native("load", target, None)
            return current if current is not None else native("load", legacy, None)
        # Serialize first-use migration with saves and explicit deletion. Copy
        # the original bytes so even a changed endpoint cannot rebind a key.
        with _mutex(data_dir(root) / f".{provider}.guard"):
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


def install_ids(root):
    """Also include legacy names when a config predates the catalog or is gone."""
    try:
        config = json.loads(config_path(root).read_text("utf-8-sig"))
    except (OSError, ValueError):
        config = {}
    rows = config.get("api_backends") if isinstance(config, dict) else None
    ids = set(PROVIDERS)
    if isinstance(rows, dict):
        ids.update(name for name in rows if is_entry_id(name))
    return sorted(ids)


def remove_install_credentials(root):
    """Called only for a confirmed full uninstall, possibly from a newer release."""
    if root.resolve() != root or data_dir(root).resolve() != data_dir(root):
        raise ValueError("无法核对凭据所属的安装目录")
    for provider in install_ids(root):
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


def _load(provider, base_url="", *, migrate=True):
    blob = _access(provider, "load" if migrate else "peek")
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
def _rollback_on_error(provider):
    """Keep the old credential until the corresponding config change succeeds."""
    try:
        previous = _access(provider, "load")
    except Unreadable:
        # A portable copy moved to another Windows account can't decrypt the old
        # file. Allow an explicit repair or deletion and retain the encrypted bytes.
        path = _file(ROOT, provider)
        encrypted = path.read_bytes()
        try:
            yield
        except Exception:
            with _mutex(path.parent / ".vault.guard"):
                write_text_atomic(path, encrypted.decode("ascii", "surrogateescape"), errors="surrogateescape")
            raise
        return
    try:
        yield
    except Exception:
        if previous is None:
            delete(provider)
        else:
            _access(provider, "save", previous)
        raise


@contextmanager
def deleting(provider):
    with _rollback_on_error(provider):
        delete(provider)
        yield


@contextmanager
def replacing(provider, key, base_url):
    with _rollback_on_error(provider):
        yield save(provider, key, base_url)
