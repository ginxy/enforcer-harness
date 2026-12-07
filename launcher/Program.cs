using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Text;

internal static class Program
{
    private static int Main(string[] args)
    {
        try
        {
            string nearby = AppDomain.CurrentDomain.BaseDirectory;
            string root = File.Exists(Path.Combine(nearby, "scripts", "ehar.py")) ? nearby : Environment.GetEnvironmentVariable("EHAR_ROOT")
                ?? Environment.GetEnvironmentVariable("EHAR_ROOT", EnvironmentVariableTarget.User)
                ?? AppDomain.CurrentDomain.BaseDirectory;
            string script = Path.Combine(root, "scripts", "ehar.py");
            string python = Path.Combine(root, "vendor", "lih", ".venv", "Scripts", "python.exe");
            bool portable = File.Exists(Path.Combine(root, "runtime", "python", "python.exe"));
            if (portable) python = Path.Combine(root, "runtime", "python", "python.exe");
            if (!File.Exists(script) || !File.Exists(python))
                throw new InvalidOperationException("Run scripts/install.ps1 from the Enforcer Harness checkout.");

            var start = new ProcessStartInfo(python, String.Join(" ", new[] { script }.Concat(args).Select(Quote)))
            {
                UseShellExecute = false
            };
            string node = Environment.GetEnvironmentVariable("EHAR_NODE_HOME", EnvironmentVariableTarget.User);
            if (portable)
            {
                string bin = Path.Combine(root, "runtime", "bin");
                start.EnvironmentVariables["EHAR_NODE_HOME"] = bin;
                start.EnvironmentVariables["PATH"] = bin + Path.PathSeparator + start.EnvironmentVariables["PATH"];
                start.EnvironmentVariables["PYTHONNOUSERSITE"] = "1";
            }
            else if (!start.EnvironmentVariables.ContainsKey("EHAR_NODE_HOME") && node != null)
                start.EnvironmentVariables["EHAR_NODE_HOME"] = node;
            Console.CancelKeyPress += (sender, cancel) => { cancel.Cancel = true; };
            using (Process child = Process.Start(start))
            {
                child.WaitForExit();
                return child.ExitCode;
            }
        }
        catch (Exception error)
        {
            Console.Error.WriteLine(error.Message);
            return 1;
        }
    }

    // Match Windows' argv parsing rules, including backslashes before a quote.
    private static string Quote(string value)
    {
        var argument = new StringBuilder("\"");
        int slashes = 0;
        foreach (char character in value)
        {
            if (character == '\\')
            {
                slashes++;
                continue;
            }
            argument.Append('\\', character == '"' ? slashes * 2 + 1 : slashes);
            argument.Append(character);
            slashes = 0;
        }
        argument.Append('\\', slashes * 2);
        return argument.Append('"').ToString();
    }
}
