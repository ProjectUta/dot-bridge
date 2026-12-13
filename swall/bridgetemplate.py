"""从本机安装的协议文件渲染完整的标准桥。"""
from .executable import ROOT
from .parser import MEMBER_NAME

TEMPLATE = ROOT / "bridge-template"
DOCUMENTS = ("PROTOCOL.md", "TEMPLATE.md", "contracts.md", "README.md", "VERSION")
EMPTY_FILES = (".bridge/archive/.gitkeep", ".bridge/inbox/.gitkeep", ".bridge/status/.gitkeep")
BRIDGE_FILES = frozenset(".bridge/" + name for name in DOCUMENTS).union(EMPTY_FILES)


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
            or any(c in platform for c in "|{}") or platform.strip().startswith(("待填", "已退出"))):
        raise ValueError("请输入有效的平台名称")
    files = {".bridge/" + name: _render(name, me, platform=platform) for name in DOCUMENTS}
    files.update(dict.fromkeys(EMPTY_FILES, b""))
    return files
