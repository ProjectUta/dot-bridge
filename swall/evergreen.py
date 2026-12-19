"""Consent-gated Microsoft Evergreen setup before opening browser windows."""
import ctypes
from pathlib import Path
import subprocess
import tempfile
from threading import Thread
from urllib.request import urlopen

from . import i18n, startup

BOOTSTRAPPER = "https://go.microsoft.com/fwlink/p/?LinkId=2124703"
CLIENT = r"Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"


def available():
    import winreg
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, CLIENT, 0, winreg.KEY_READ | winreg.KEY_WOW64_32KEY) as key:
                version = winreg.QueryValueEx(key, "pv")[0]
                if version and version != "0.0.0.0":
                    return True
        except OSError:
            continue
    return False


def verify(path):
    startup.powershell(r"""
$s = Get-AuthenticodeSignature -LiteralPath $env:DB_BOOTSTRAPPER
if ($s.Status -ne 'Valid' -or $s.SignerCertificate.Subject -notmatch '(^|, )O=Microsoft Corporation(,|$)') {
    throw 'Invalid Microsoft signature'
}
""", DB_BOOTSTRAPPER=path)


def install(root):
    with tempfile.TemporaryDirectory(dir=root / "tmp") as tmp:
        path = Path(tmp) / "MicrosoftEdgeWebview2Setup.exe"
        with urlopen(BOOTSTRAPPER, timeout=60) as response:
            limit = 16 * 2**20
            data = response.read(limit + 1)
            if not data or len(data) > limit:
                raise ValueError("Invalid bootstrapper")
            path.write_bytes(data)
        verify(path)
        subprocess.run([path, "/silent", "/install"], cwd=tmp, check=True, timeout=900)
        if not available():
            raise OSError("WebView2")


def progress(root, caption):
    import clr
    clr.AddReference("System.Windows.Forms")
    from System.Windows.Forms import Application, DockStyle, Form, ProgressBar, ProgressBarStyle
    form = Form()
    form.Text = caption
    form.ControlBox = False
    bar = ProgressBar()
    bar.Style = ProgressBarStyle.Marquee
    bar.Dock = DockStyle.Fill
    form.Controls.Add(bar)
    form.Height = bar.PreferredSize.Height + (form.Height - form.ClientSize.Height)
    errors = []

    def run():
        try:
            install(root)
        except Exception as error:
            errors.append(error)

    thread = Thread(target=run)
    form.Show()
    try:
        thread.start()
        while thread.is_alive():
            Application.DoEvents()
            thread.join(.05)
    finally:
        form.Dispose()
    if errors:
        raise errors[0]


def ensure(root):
    if available():
        return True
    lang = i18n.system_language()
    message = ctypes.windll.user32.MessageBoxW
    if message(None, i18n.t("evergreen_prompt", lang), "Dot Bridge", 0x124) != 6:
        return False
    try:
        progress(root, i18n.t("evergreen_progress", lang))
        return True
    except Exception:
        message(None, i18n.t("evergreen_failed", lang), "Dot Bridge", 16)
        return False
