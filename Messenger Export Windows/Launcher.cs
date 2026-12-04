using System;
using System.IO;
using System.Diagnostics;
using System.Windows.Forms;
class MessengerLauncher {
    [STAThread] static void Main() {
        string root = AppDomain.CurrentDomain.BaseDirectory;
        if (!Directory.Exists(Path.Combine(root, "app"))) root = Path.Combine(root, "Messenger Export Windows");
        try {
            var start = new ProcessStartInfo(Path.Combine(root, "runtime", "pythonw.exe"), "-I -c \"import sys,runpy;sys.path.insert(0,'app');runpy.run_path('app/MessengerExport.pyw',run_name='__main__')\"");
            start.WorkingDirectory = root;
            start.UseShellExecute = false;
            Process.Start(start);
        } catch(Exception ex) { MessageBox.Show(ex.Message, "Messenger Export"); }
    }
}
