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
            Process.Start(new ProcessStartInfo(python, command) {
                UseShellExecute = false, WorkingDirectory = root, CreateNoWindow = true
            });
        } catch (Exception e) {
            MessageBox.Show(e.Message, "Dot Bridge", MessageBoxButtons.OK, MessageBoxIcon.Error);
        }
    }
}
