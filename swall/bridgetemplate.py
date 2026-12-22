"""从本机安装的协议文件渲染完整的标准桥。"""
import hashlib
import json

from .bridgeroot import DEFAULT_ROOT, DOCUMENTS, MINOR_FILES, UPGRADE_FILES, paths
from .executable import ROOT
from .parser import MEMBER_NAME

TEMPLATE = ROOT / "bridge-template"
PUBLISHED = json.loads((ROOT / "swall/bridge_templates.json").read_text("utf-8"))


def identify(major, files):
    if not all(name in files for name in MINOR_FILES):
        return None
    hashes = {name: hashlib.sha256(files[name]).hexdigest() for name in MINOR_FILES}
    return next((row for row in reversed(PUBLISHED)
                 if row["major"] == major and row["sha256"] == hashes), None)


def upgrade_template():
    files = {name: (TEMPLATE / name).read_bytes() for name in UPGRADE_FILES}
    latest = PUBLISHED[-1]
    if (files["VERSION"].strip() != str(latest["major"]).encode()
            or identify(latest["major"], files) != latest):
        raise ValueError("本机桥模板与发布清单不一致")
    return files


def _render(name, me, **fields):
    if not isinstance(me, str) or not MEMBER_NAME.fullmatch(me):
        raise ValueError("无效的 GitHub 用户名")
    data = (TEMPLATE / name).read_bytes()
    for key, value in dict(me=me, **fields).items():
        data = data.replace(("{{" + key + "}}").encode(), value.encode())
    if b"{{" in data:
        raise ValueError("桥模板含未替换的占位符")
    return data


def render_status(me, day):
    """按需生成本人的初始档案，建桥时仍只在 status 目录放占位文件。"""
    return _render("status.md", me, date=day.isoformat()).decode("utf-8")


def render_template(me, platform, root=DEFAULT_ROOT):
    """{path: bytes} of everything a new group starts with in the folder root (bridgeroot.paths: bridge_files) but its
    GROUP.md, which holds what the user gives (groupinfo.render)."""
    if (not isinstance(platform, str) or not platform.strip() or not platform.isprintable()
            or any(c in platform for c in "|{}") or platform.strip().startswith(("待填", "已退出", "已静音"))):  # i18n: wire
        raise ValueError("请输入有效的平台名称")
    files = {f"{root}/{name}": _render(name, me, platform=platform) for name in DOCUMENTS}
    files.update(dict.fromkeys(paths(root).empty_files, b""))
    return files
