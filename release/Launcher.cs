using System;
using System.Diagnostics;
using System.IO;
using System.Windows.Forms;

class Launcher {
    [STAThread]
    static void Main(string[] args) {
        string root = AppDomain.CurrentDomain.BaseDirectory;
        string python = Path.Combine(root, @"runtime\cpython\pythonw.exe");
        try {
            if (!File.Exists(python)) throw new FileNotFoundException(python);
#if UNINSTALL
            string command = "-IB main.py uninstall";
#else
            string command = args.Length == 1 && args[0] == "--autostart"
                ? "-IB main.py tray --autostart" : "-IB main.py open";
#endif
#if !UNINSTALL
            Guid token;
            if (args.Length == 2 && args[0] == "--updated" && Guid.TryParseExact(args[1], "N", out token)) {
                string id = token.ToString("N");
                string ready = Path.Combine(root, "data", "update-ready-" + id);
                var start = new ProcessStartInfo(python, "-IB main.py tray") {
                    UseShellExecute = false, WorkingDirectory = root, CreateNoWindow = true
                };
                start.EnvironmentVariables["DOTBRIDGE_UPDATE_TOKEN"] = id;
                start.EnvironmentVariables["DOTBRIDGE_TRAY_OPEN"] = "1";
                using (var child = Process.Start(start)) {
                    for (int i = 0; i < 300 && !child.WaitForExit(200); i++) {
                        if (File.Exists(ready)) {
                            try { File.Delete(ready); } catch (IOException) {}
                            return;
                        }
                    }
                    if (!child.HasExited) { child.Kill(); child.WaitForExit(); }
                    Environment.ExitCode = 1;
                    return;
                }
            }
#endif
            Process.Start(new ProcessStartInfo(python, command) {
                UseShellExecute = false, WorkingDirectory = root, CreateNoWindow = true
            });
        } catch (Exception e) {
            Environment.ExitCode = 1;
            MessageBox.Show(e.Message, "Dot Bridge", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }
}
