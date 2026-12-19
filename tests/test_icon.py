"""窗口图标：标题栏、任务栏各按各的深浅选文件；任务栏拿到它要的那一档；图标文件与 docs/icon 的源稿一致。"""
from importlib import util
import json
from pathlib import Path
import re
import struct
import sys
import types
import unittest
from unittest.mock import Mock, patch
import zlib

from swall import webui

SOURCE = Path(__file__).resolve().parents[1] / "docs" / "icon"  # 设计文档不装进安装目录


def frame_sizes(path):
    data = path.read_bytes()
    reserved, kind, count = struct.unpack_from("<HHH", data)
    if (reserved, kind) != (0, 1):
        raise AssertionError(f"{path.name} 不是 .ico")
    return [data[6 + 16 * i] or 256 for i in range(count)]  # 宽度一字节，0 表示 256


def png_pixels(blob):
    pos, header, idat = 8, b"", b""
    while pos < len(blob):
        size, kind = struct.unpack_from(">I4s", blob, pos)
        if kind == b"IHDR":
            header = blob[pos + 8:pos + 8 + size]
        elif kind == b"IDAT":
            idat += blob[pos + 8:pos + 8 + size]
        pos += 12 + size
    return header + zlib.decompress(idat)


def frame_pixels(data):
    """每一档的内容：BMP 档原样；PNG 档解压出像素行（压缩字节随 zlib 版本而变，像素不变）。"""
    count = struct.unpack_from("<H", data, 4)[0]
    frames = []
    for i in range(count):
        length, offset = struct.unpack_from("<II", data, 6 + 16 * i + 8)
        blob = data[offset:offset + length]
        if blob.startswith(b"\x89PNG"):
            blob = png_pixels(blob)
        frames.append(blob)
    return frames


def fake_winreg(values, error=None):
    """values：Personalize 下各项的值；不在里面的项当作不存在。"""
    module = types.ModuleType("winreg")
    module.HKEY_CURRENT_USER = object()

    class Key:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def open_key(root, path):
        if error:
            raise error
        assert root is module.HKEY_CURRENT_USER
        assert path == r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
        return Key()

    def query_value(key, name):
        if name not in values:
            raise FileNotFoundError(2, "没有这一项")
        return values[name], 4

    module.OpenKey, module.QueryValueEx = open_key, query_value
    return module


class FakeUser32:
    """记下调用的 user32；dpi 为 None 时任务栏找不到，没有 GetDpiForWindow 时删掉该属性。"""

    def __init__(self, dpi=96, icon_metric=32, handle=0x1234):
        self.FindWindowW = Mock(return_value=0x77 if dpi is not None else None)
        self.GetDpiForWindow = Mock(return_value=dpi)
        self.GetSystemMetrics = Mock(return_value=icon_metric)
        self.LoadImageW = Mock(return_value=handle)
        self.SendMessageW = Mock(return_value=0)


class IconTests(unittest.TestCase):
    def test_tray_artwork_matches_the_source_at_every_size(self):
        folder = webui._ICON.parent / "tray"
        states = ("normal", "red")
        names = {state + suffix for state in states for suffix in (".ico", "-dark.ico")}
        names.add("blank.ico")
        names.update("mac-" + state + suffix for state in states for suffix in (".png", "@2x.png"))
        self.assertEqual({p.name for p in folder.iterdir()}, names)
        blank = folder / "blank.ico"
        for size, frame in zip(frame_sizes(blank), frame_pixels(blank.read_bytes())):
            end = 40 + 4 * size * size
            self.assertEqual(frame[40:end], bytes(4 * size * size))
            stride = 4 * ((size + 31) // 32)
            for y in range(size):
                for x in range(size):
                    self.assertTrue(frame[end + y * stride + x // 8] & (128 >> (x % 8)))
        if not SOURCE.is_dir():
            self.skipTest("安装目录不带源稿")
        with patch.object(sys, "path", [str(SOURCE), *sys.path]):
            import make_tray_icons
        design = json.loads((SOURCE / "dotbridge-vase.json").read_text("utf-8"))
        expected = dict(make_tray_icons.assets(design))
        self.assertEqual(set(expected), names)
        for name, generated in expected.items():
            with self.subTest(name=name):
                path = folder / name
                if name.endswith(".ico"):
                    self.assertEqual(frame_sizes(path), [16, 20, 24, 32, 40, 48])
                    self.assertEqual(path.read_bytes(), generated)
                else:
                    self.assertEqual(png_pixels(path.read_bytes()), png_pixels(generated))
        for state in states:
            self.assertNotEqual((folder / f"{state}.ico").read_bytes(), (folder / f"{state}-dark.ico").read_bytes())
        for suffix in (".png", "@2x.png"):
            normal = png_pixels((folder / ("mac-normal" + suffix)).read_bytes())
            self.assertEqual(normal, png_pixels((folder / ("mac-red" + suffix)).read_bytes()))

    def test_title_bar_and_taskbar_each_follow_their_own_theme_setting(self):
        # 标题栏跟“应用模式”（AppsUseLightTheme），任务栏跟“Windows 模式”（SystemUsesLightTheme）；0 为深色。
        light, dark = webui._ICON, webui._ICON_DARK
        cases = [
            ({"AppsUseLightTheme": 1, "SystemUsesLightTheme": 1}, (light, light)),
            ({"AppsUseLightTheme": 0, "SystemUsesLightTheme": 0}, (dark, dark)),
            ({"AppsUseLightTheme": 1, "SystemUsesLightTheme": 0}, (light, dark)),  # 默认的“自定义”配色
            ({"AppsUseLightTheme": 0, "SystemUsesLightTheme": 1}, (dark, light)),
            ({}, (light, dark)),  # 老版 Windows 10 没有这两项：任务栏只有深色，标题栏当浅色（同 pywebview）
        ]
        for values, expected in cases:
            with patch.dict(sys.modules, {"winreg": fake_winreg(values)}):
                self.assertEqual(webui._window_icons(), expected, values)
        with patch.dict(sys.modules, {"winreg": fake_winreg({}, error=PermissionError(5, "拒绝访问"))}):
            self.assertEqual(webui._window_icons(), (light, dark))

    def test_without_the_dark_file_both_use_the_light_one(self):
        with patch.dict(sys.modules, {"winreg": fake_winreg({"AppsUseLightTheme": 0, "SystemUsesLightTheme": 0})}), \
                patch.object(webui, "_ICON_DARK", webui._ICON.with_name("missing-dark.ico")):
            self.assertEqual(webui._window_icons(), (webui._ICON, webui._ICON))

    @unittest.skipUnless(sys.platform == "win32", "只在 Windows 上换任务栏图标")
    def test_taskbar_gets_the_exact_frame_at_100_and_200_percent_and_the_old_size_otherwise(self):
        window = Mock()
        window.native.Handle.ToInt64.return_value = 0x5150
        icon = webui._ICON_DARK
        # 任务栏 DPI → 给的尺寸：96 → 24、192 → 48（.ico 里现成）；其余沿用 WinForms 的 SM_CXICON（这里假定 32）。
        for dpi, size in ((96, 24), (192, 48), (120, 32), (144, 32), (None, 32)):
            user32 = FakeUser32(dpi=dpi)
            with patch("ctypes.WinDLL", return_value=user32):
                webui._set_taskbar_icon(window, icon)
            if dpi is not None:
                user32.FindWindowW.assert_called_once_with("Shell_TrayWnd", None)
                user32.GetDpiForWindow.assert_called_once_with(0x77)  # 问的是任务栏，不是自己的窗口
            user32.LoadImageW.assert_called_once_with(None, str(icon), 1, size, size, 0x10)
            user32.SendMessageW.assert_called_once_with(0x5150, 0x80, 1, 0x1234)  # WM_SETICON, ICON_BIG
        user32 = FakeUser32()
        del user32.GetDpiForWindow  # Windows 10 1607 之前
        with patch("ctypes.WinDLL", return_value=user32):
            webui._set_taskbar_icon(window, icon)
        user32.LoadImageW.assert_called_once_with(None, str(icon), 1, 32, 32, 0x10)

    @unittest.skipUnless(sys.platform == "win32", "只在 Windows 上换任务栏图标")
    def test_a_failed_taskbar_icon_change_keeps_the_window_icon(self):
        window = Mock()
        window.native.Handle.ToInt64.return_value = 0x5150
        user32 = FakeUser32(handle=None)  # 读不出图标
        with patch("ctypes.WinDLL", return_value=user32):
            webui._set_taskbar_icon(window, webui._ICON)
        user32.SendMessageW.assert_not_called()
        broken = Mock()
        broken.native = None  # 拿不到窗体：什么都不做，也不抛
        user32 = FakeUser32()
        with patch("ctypes.WinDLL", return_value=user32):
            webui._set_taskbar_icon(broken, webui._ICON)
        user32.SendMessageW.assert_not_called()

    def test_icons_carry_the_taskbar_size_and_match_their_source(self):
        for icon in (webui._ICON, webui._ICON_DARK):
            self.assertEqual(frame_sizes(icon), [16, 24, 32, 48, 256], icon.name)
        self.assertNotEqual(webui._ICON.read_bytes(), webui._ICON_DARK.read_bytes())
        if not (SOURCE / "make_icon.py").is_file():
            self.skipTest("没有 docs/icon（安装目录里不带设计文档）")
        spec = util.spec_from_file_location("make_icon", SOURCE / "make_icon.py")
        make_icon = util.module_from_spec(spec)
        spec.loader.exec_module(make_icon)
        design = json.loads((SOURCE / "dotbridge-vase.json").read_text("utf-8"))
        for icon, dark in ((webui._ICON, False), (webui._ICON_DARK, True)):
            self.assertEqual(frame_pixels(icon.read_bytes()), frame_pixels(make_icon.build(design, dark=dark)),
                             icon.name)


class MacIdentityTests(unittest.TestCase):
    """macOS 窗口进程在 Dock 上用 Dot Bridge 的图标，而不是空白的 python 图标。"""

    def test_app_ico_carries_the_256_png_used_for_the_dock(self):
        png = webui._ico_png(webui._ICON)
        self.assertTrue(png.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertEqual(struct.unpack(">II", png[16:24]), (256, 256))
        self.assertIsNone(webui._ico_png(webui._ICON, side=7))
        self.assertIsNone(webui._ico_png(Path("/nonexistent/app.ico")))

    def test_dock_image_is_set_after_pywebview_builds_the_app_and_never_raises(self):
        order, app = [], Mock()
        app.setApplicationIconImage_.side_effect = lambda image: order.append(("icon", image))
        foundation = types.SimpleNamespace(
            NSData=Mock(**{"dataWithBytes_length_.side_effect": lambda data, size: (data, size)}))
        appkit = types.SimpleNamespace(
            NSImage=Mock(**{"alloc.return_value.initWithData_.side_effect": lambda data: ("image", data[1])}),
            NSApplication=Mock(**{"sharedApplication.return_value": app}))
        cocoa = types.ModuleType("webview.platforms.cocoa")
        order.append(("cocoa imported", None))  # 模块对象先建好；导入即代表 pywebview 已建 NSApplication
        platforms = types.ModuleType("webview.platforms")
        platforms.cocoa = cocoa
        with patch.dict(sys.modules, {"AppKit": appkit, "Foundation": foundation, "webview": types.ModuleType("webview"),
                                      "webview.platforms": platforms, "webview.platforms.cocoa": cocoa}):
            webui._set_mac_dock_icon()
        self.assertEqual(order, [("cocoa imported", None), ("icon", ("image", len(webui._ico_png(webui._ICON))))])
        with patch.dict(sys.modules, {"AppKit": None, "Foundation": None}):
            webui._set_mac_dock_icon()  # 没有 pyobjc 也不报错


class SetupMarkTests(unittest.TestCase):
    """安装引导左上角的图标与源稿逐格一致，深色主题只换描边。"""
    def test_the_setup_page_draws_the_same_icon(self):
        source = json.loads((SOURCE / "dotbridge-vase.json").read_text("utf-8"))
        web = Path(webui.__file__).with_name("web") / "v2"
        page, css = (web / "setup.html").read_text("utf-8"), (web / "setup.css").read_text("utf-8")
        svg = page[page.index('<svg class="setup-brand-mark"'):]
        svg = svg[:svg.index("</svg>")]
        self.assertIn('viewBox="2 0 12 16" shape-rendering="crispEdges"', svg)
        cells = {}
        theme = (web / "dotbridge.css").read_text("utf-8")
        colors = dict(re.findall(r"(--df-[\w-]+):\s*(#\w{6});", theme))
        for part, runs in re.findall(r'<path class="setup-brand-(\w+)" d="([^"]+)"/>', svg):
            self.assertIn(f".setup-brand-{part} {{ fill: var(--df-brand-{part}); }}", css)
            fill = colors[f"--df-brand-{part}"]
            self.assertEqual(part == "outline", fill == source["palette"]["o"])
            for x, y, wide, back in re.findall(r"M(\d+) (\d+)h(\d+)v1h-(\d+)z", runs):
                self.assertEqual(wide, back)
                for at in range(int(x), int(x) + int(wide)):
                    self.assertNotIn((at, int(y)), cells)
                    cells[at, int(y)] = fill
        want = {(x, y): source["palette"][c] for y, row in enumerate(source["rows16"]) for x, c in enumerate(row) if c != "."}
        self.assertEqual(cells, want)
        self.assertEqual((min(x for x, _ in want), max(x for x, _ in want)), (2, 13))  # what the viewBox shows
        self.assertEqual(list(source["palette_dark"]), ["o"])
        self.assertRegex(css, r'html\[data-theme="dark"\] \.setup-brand-outline \{\s*fill: var\(--df-color-brand-outline-dark\);')
        self.assertEqual(colors["--df-color-brand-outline-dark"], source["palette_dark"]["o"])


if __name__ == "__main__":
    unittest.main()
