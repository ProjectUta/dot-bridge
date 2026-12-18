"""从本机安装的协议文件渲染完整的标准桥。"""
import hashlib
import json

from .executable import ROOT
from .parser import MEMBER_NAME

TEMPLATE = ROOT / "bridge-template"
PUBLISHED = json.loads((ROOT / "swall/bridge_templates.json").read_text("utf-8"))
MINOR_FILES = ("PROTOCOL.md", "TEMPLATE.md")
UPGRADE_FILES = (*MINOR_FILES, "VERSION")
MINOR_PATHS = frozenset(".bridge/" + name for name in MINOR_FILES)
UPGRADE_PATHS = MINOR_PATHS | {".bridge/VERSION"}
DOCUMENTS = ("PROTOCOL.md", "TEMPLATE.md", "contracts.md", "README.md", "VERSION")
EMPTY_FILES = (".bridge/archive/.gitkeep", ".bridge/inbox/.gitkeep", ".bridge/status/.gitkeep")
BRIDGE_FILES = frozenset(".bridge/" + name for name in DOCUMENTS).union(EMPTY_FILES)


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


def render_template(me, platform):
    if (not isinstance(platform, str) or not platform.strip() or not platform.isprintable()
            or any(c in platform for c in "|{}") or platform.strip().startswith(("待填", "已退出"))):  # i18n: wire
        raise ValueError("请输入有效的平台名称")
    files = {".bridge/" + name: _render(name, me, platform=platform) for name in DOCUMENTS}
    files.update(dict.fromkeys(EMPTY_FILES, b""))
    return files
