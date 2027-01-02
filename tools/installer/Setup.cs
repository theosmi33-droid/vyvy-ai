// Installation und Deinstallation von Vyvy für den angemeldeten Benutzer, ohne Administratorrechte und ohne fremdes Installer-Werkzeug.
// Gebaut mit dem C#-Compiler, den Windows mitbringt (.NET Framework 4), deshalb C# 5. Dieselbe Quelle ergibt beide Programme:
// mit eingebettetem Paket „Vyvy-Setup.exe“, ohne „Deinstallieren.exe“.
//
//   Vyvy-Setup.exe [/S]
//   Deinstallieren.exe [/S] [/DATEN-LOESCHEN]
//
// Programm:   %LOCALAPPDATA%\Vyvy\App    (gehört ganz dem Installer, wird bei einem Update ersetzt)
// Daten:      %LOCALAPPDATA%\Vyvy\Daten  (Modelle, Gespräche, Protokolle; bleibt, wenn die Person nichts anderes wählt)
// Rückgabe:   0 erledigt, 1 Fehler, 2 abgebrochen oder Vyvy läuft noch
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Text;
using System.Windows.Forms;
using Microsoft.Win32;

[assembly: System.Runtime.Versioning.TargetFramework(".NETFramework,Version=v4.8")]
[assembly: AssemblyTitle("Vyvy")]
[assembly: AssemblyProduct("Vyvy")]
[assembly: AssemblyCompany("Vyvy AI")]

namespace Vyvy
{
    internal static class Setup
    {
        private const string Schluessel = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\Vyvy";
        private const string Merkmal = "vyvy-installation.txt";
        private const string Start = "-X utf8 -m vyvy_core.paketstart --fenster";  // ohne schwarzes Fenster: Einrichtung und Beenden auf der Seite
        private static readonly string Wurzel = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "Vyvy");
        private static readonly string App = Path.Combine(Wurzel, "App");
        private static readonly string Daten = Path.Combine(Wurzel, "Daten");
        private static readonly string Startmenue = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.Programs), "Vyvy");
        private static readonly string[] Verknuepfungen = { "Vyvy.lnk", "Vyvy messen.lnk", "Vyvy deinstallieren.lnk" };
        private static bool still;

        [STAThread]
        private static int Main(string[] args)
        {
            var wahl = new HashSet<string>(args, StringComparer.OrdinalIgnoreCase);
            still = wahl.Contains("/S");
            Application.EnableVisualStyles();
            try
            {
                using (Stream paket = Assembly.GetExecutingAssembly().GetManifestResourceStream("vyvy.paket"))
                {
                    return paket == null ? Deinstalliere(wahl.Contains("/DATEN-LOESCHEN")) : Installiere(paket);
                }
            }
            catch (Exception e)
            {
                Protokoll(e.ToString());
                Melde("Das hat nicht geklappt: " + e.Message, MessageBoxIcon.Error);
                return 1;
            }
        }

        // ------------------------------------------------------------ Installation
        private static int Installiere(Stream paket)
        {
            if (!still && MessageBox.Show("Vyvy für diesen Benutzer installieren?\n\nProgramm: " + App + "\nEs sind keine Administratorrechte nötig. Die Sprachmodelle werden erst beim ersten Start und nur nach Ihrer Zustimmung geladen.", "Vyvy installieren", MessageBoxButtons.OKCancel, MessageBoxIcon.Question) != DialogResult.OK)
                return 2;
            if (Laeuft()) return NochOffen();
            string neu = App + ".neu", alt = App + ".alt";
            Directory.CreateDirectory(Wurzel);
            Entferne(neu);
            Entferne(alt);
            using (var fortschritt = still ? null : new Fortschritt("Vyvy wird installiert …"))
            using (var archiv = new ZipArchive(paket, ZipArchiveMode.Read))
            {
                Directory.CreateDirectory(neu);
                string grenze = Path.GetFullPath(neu) + Path.DirectorySeparatorChar;
                int n = 0;
                foreach (ZipArchiveEntry eintrag in archiv.Entries)
                {
                    string ziel = Path.GetFullPath(Path.Combine(neu, eintrag.FullName));
                    if (!ziel.StartsWith(grenze, StringComparison.OrdinalIgnoreCase)) throw new InvalidDataException("Das Paket enthält einen Pfad außerhalb des Ziels.");
                    Directory.CreateDirectory(Path.GetDirectoryName(ziel));
                    using (Stream von = eintrag.Open())
                    using (var nach = new FileStream(ziel, FileMode.CreateNew))
                        von.CopyTo(nach);
                    if (fortschritt != null && ++n % 50 == 0) fortschritt.Setze(n, archiv.Entries.Count);
                }
            }
            bool vorhanden = Directory.Exists(App);
            if (vorhanden) Directory.Move(App, alt);
            try
            {
                Directory.Move(neu, App);
            }
            catch
            {
                if (vorhanden) Directory.Move(alt, App);
                throw;
            }
            Entferne(alt);
            Verknuepfe();
            Trage_ein();
            if (!still && Fertig())
                Process.Start(new ProcessStartInfo(Path.Combine(App, "python", "pythonw.exe"), Start) { WorkingDirectory = App, UseShellExecute = false });
            return 0;
        }

        /// „Jetzt starten“ oder später: zwei klar beschriftete Knöpfe.
        private static bool Fertig()
        {
            using (var f = new Form { Text = "Vyvy", FormBorderStyle = FormBorderStyle.FixedDialog, MaximizeBox = false, MinimizeBox = false, StartPosition = FormStartPosition.CenterScreen, ClientSize = new System.Drawing.Size(420, 120), AutoScaleMode = AutoScaleMode.Font })
            {
                var jetzt = new Button { Text = "Jetzt starten", DialogResult = DialogResult.Yes, Left = 176, Top = 74, Width = 120, Height = 30 };
                var spaeter = new Button { Text = "Später", DialogResult = DialogResult.No, Left = 304, Top = 74, Width = 100, Height = 30 };
                f.Controls.Add(new Label { Text = "Vyvy ist installiert und steht im Startmenü.", Left = 16, Top = 24, Width = 388, Height = 40 });
                f.Controls.Add(jetzt);
                f.Controls.Add(spaeter);
                f.AcceptButton = jetzt;
                f.CancelButton = spaeter;
                return f.ShowDialog() == DialogResult.Yes;
            }
        }

        private static void Verknuepfe()
        {
            Directory.CreateDirectory(Startmenue);
            string[] ziele = { Path.Combine("python", "pythonw.exe"), "Vyvy messen.cmd", "Deinstallieren.exe" };
            string[] zusatz = { Start, "", "" };
            string symbol = Path.Combine(App, "vyvy.ico");
            Type art = Type.GetTypeFromProgID("WScript.Shell");
            object shell = Activator.CreateInstance(art);
            for (int i = 0; i < ziele.Length; i++)
            {
                object lnk = art.InvokeMember("CreateShortcut", BindingFlags.InvokeMethod, null, shell, new object[] { Path.Combine(Startmenue, Verknuepfungen[i]) });
                lnk.GetType().InvokeMember("TargetPath", BindingFlags.SetProperty, null, lnk, new object[] { Path.Combine(App, ziele[i]) });
                lnk.GetType().InvokeMember("Arguments", BindingFlags.SetProperty, null, lnk, new object[] { zusatz[i] });
                lnk.GetType().InvokeMember("WorkingDirectory", BindingFlags.SetProperty, null, lnk, new object[] { App });
                if (i == 0 && File.Exists(symbol)) lnk.GetType().InvokeMember("IconLocation", BindingFlags.SetProperty, null, lnk, new object[] { symbol });
                lnk.GetType().InvokeMember("Save", BindingFlags.InvokeMethod, null, lnk, null);
            }
        }

        private static void Trage_ein()
        {
            string entferner = "\"" + Path.Combine(App, "Deinstallieren.exe") + "\"";
            using (RegistryKey k = Registry.CurrentUser.CreateSubKey(Schluessel))
            {
                k.SetValue("DisplayName", "Vyvy");
                k.SetValue("DisplayVersion", File.ReadAllText(Path.Combine(App, Merkmal), Encoding.UTF8).Trim());
                k.SetValue("Publisher", "Vyvy AI");
                k.SetValue("InstallLocation", App);
                k.SetValue("UninstallString", entferner);
                k.SetValue("QuietUninstallString", entferner + " /S");
                k.SetValue("EstimatedSize", (int)(Groesse(App) / 1024), RegistryValueKind.DWord);
                k.SetValue("NoModify", 1, RegistryValueKind.DWord);
                k.SetValue("NoRepair", 1, RegistryValueKind.DWord);
            }
        }

        // ------------------------------------------------------------ Deinstallation
        private static int Deinstalliere(bool datenLoeschen)
        {
            if (!still)
            {
                if (MessageBox.Show("Vyvy deinstallieren?", "Vyvy deinstallieren", MessageBoxButtons.OKCancel, MessageBoxIcon.Question) != DialogResult.OK) return 2;
                datenLoeschen = MessageBox.Show("Auch die Daten von Vyvy löschen?\n\nGeladene Sprachmodelle, Gespräche und Protokolle unter\n" + Daten + "\n\nIhre eigenen Unterlagen bleiben in jedem Fall unberührt.",
                    "Vyvy deinstallieren", MessageBoxButtons.YesNo, MessageBoxIcon.Question, MessageBoxDefaultButton.Button2) == DialogResult.Yes;
            }
            if (Laeuft()) return NochOffen();
            if (Directory.Exists(App) && !File.Exists(Path.Combine(App, Merkmal))) throw new InvalidOperationException("Der Ordner " + App + " stammt nicht von diesem Installationsprogramm und bleibt stehen.");

            // Ein laufendes Programm lässt sich verschieben, aber nicht löschen: erst hinaus aus dem Programmordner, nach dem Ende weg.
            string ich = Assembly.GetExecutingAssembly().Location, ablage = null;
            if (ich.StartsWith(App + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase))
            {
                ablage = Path.Combine(Path.GetTempPath(), "vyvy-deinstallieren-" + Guid.NewGuid().ToString("N") + ".exe");
                File.Move(ich, ablage);
            }
            foreach (string o in new[] { App, App + ".neu", App + ".alt" }) Entferne(o);
            if (datenLoeschen) Entferne(Daten);
            foreach (string name in Verknuepfungen) File.Delete(Path.Combine(Startmenue, name));
            if (Directory.Exists(Startmenue) && Directory.GetFileSystemEntries(Startmenue).Length == 0) Directory.Delete(Startmenue);
            Registry.CurrentUser.DeleteSubKeyTree(Schluessel, false);
            if (Directory.Exists(Wurzel) && Directory.GetFileSystemEntries(Wurzel).Length == 0) Directory.Delete(Wurzel);
            Melde(datenLoeschen ? "Vyvy und seine Daten sind entfernt." : "Vyvy ist entfernt. Die Daten liegen weiter unter\n" + Daten, MessageBoxIcon.Information);
            if (ablage != null)
                Process.Start(new ProcessStartInfo(Path.Combine(Environment.SystemDirectory, "cmd.exe"), "/c ping -n 3 127.0.0.1 >nul & del /f /q \"" + ablage + "\"") { CreateNoWindow = true, UseShellExecute = false, WorkingDirectory = Path.GetTempPath() });
            return 0;
        }

        // ------------------------------------------------------------ Hilfen
        private static bool Laeuft()
        {
            int eigene = Process.GetCurrentProcess().Id;
            foreach (Process p in Process.GetProcesses())
            {
                try
                {
                    if (p.Id != eigene && p.MainModule.FileName.StartsWith(App + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase)) return true;
                }
                catch (System.ComponentModel.Win32Exception) { }  // fremde oder geschützte Prozesse: sie stammen nicht aus unserem Ordner
                catch (InvalidOperationException) { }             // inzwischen beendet
            }
            return false;
        }

        private static int NochOffen()
        {
            Protokoll("Vyvy läuft noch.");
            Melde("Vyvy läuft noch. Bitte zuerst Vyvy beenden (auf der Seite unten unter „Einstellungen“) und dann noch einmal beginnen.", MessageBoxIcon.Warning);
            return 2;
        }

        /// Löscht einen Ordner samt Inhalt. Verweise auf andere Orte (Junctions, Verknüpfungen) werden entfernt, nie verfolgt.
        private static void Entferne(string ordner)
        {
            var info = new DirectoryInfo(ordner);
            if (!info.Exists) return;
            if ((info.Attributes & FileAttributes.ReparsePoint) == 0)
            {
                foreach (DirectoryInfo unter in info.GetDirectories()) Entferne(unter.FullName);
                foreach (FileInfo datei in info.GetFiles())
                {
                    datei.Attributes = FileAttributes.Normal;
                    datei.Delete();
                }
            }
            info.Delete(false);
        }

        private static long Groesse(string ordner)
        {
            long summe = 0;
            foreach (FileInfo f in new DirectoryInfo(ordner).GetFiles("*", SearchOption.AllDirectories)) summe += f.Length;
            return summe;
        }

        private static void Melde(string text, MessageBoxIcon zeichen)
        {
            if (!still) MessageBox.Show(text, "Vyvy", MessageBoxButtons.OK, zeichen);
        }

        private static void Protokoll(string text)
        {
            try { File.AppendAllText(Path.Combine(Path.GetTempPath(), "vyvy-setup.log"), DateTime.Now.ToString("s") + " " + text + Environment.NewLine, Encoding.UTF8); }
            catch (IOException) { }
        }

        private sealed class Fortschritt : Form
        {
            private readonly ProgressBar balken = new ProgressBar();

            public Fortschritt(string text)
            {
                Text = "Vyvy";
                FormBorderStyle = FormBorderStyle.FixedDialog;
                ControlBox = false;
                StartPosition = FormStartPosition.CenterScreen;
                ClientSize = new System.Drawing.Size(420, 90);
                Controls.Add(new Label { Text = text, Left = 16, Top = 16, Width = 388 });
                balken.SetBounds(16, 46, 388, 22);
                Controls.Add(balken);
                Show();
                Application.DoEvents();
            }

            public void Setze(int n, int von)
            {
                balken.Maximum = von;
                balken.Value = n;
                Application.DoEvents();
            }
        }
    }
}
