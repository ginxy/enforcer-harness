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
            string root = File.Exists(Path.Combine(nearby, "pyproject.toml")) ? nearby
                : Environment.GetEnvironmentVariable("EHAR_ROOT")
                ?? Environment.GetEnvironmentVariable("EHAR_ROOT", EnvironmentVariableTarget.User)
                ?? AppDomain.CurrentDomain.BaseDirectory;

            string python = Path.Combine(root, ".venv", "Scripts", "python.exe");
            if (!File.Exists(python))
                throw new InvalidOperationException("Run scripts/install.ps1 from the Enforcer Harness checkout.");

            var fullArgs = new[] { "-m", "enforcer.cli" }.Concat(args).Select(Quote);
            var start = new ProcessStartInfo(python, String.Join(" ", fullArgs))
            {
                UseShellExecute = false
            };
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
