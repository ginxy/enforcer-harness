"""Assemble the Windows x64 offline runtime from the installed, tested components."""
import importlib.metadata as metadata
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIH = ROOT / "vendor/lih"
OUT = ROOT / "logic-in-harness-lih.zip"
LIBRARIES = (
    "attrs", "colorama", "iniconfig", "jsonschema", "jsonschema-specifications",
    "linkify-it-py", "markdown-it-py", "mdit-py-plugins", "mdurl",
    "packaging", "platformdirs", "pluggy", "Pygments", "pytest",
    "referencing", "rich", "rpds-py", "textual", "typing_extensions",
)


def pack():
    if os.name != "nt" or sys.maxsize <= 2**32:
        raise SystemExit("Build this package with the project's 64-bit Windows Python.")
    node = Path(os.environ.get("EHAR_NODE_HOME") or Path(os.environ["LOCALAPPDATA"]) / "Programs/node-v22.23.5-win-x64")
    cache = Path.home() / ".cache/eh"
    OUT.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=OUT.parent) as tmp:
        stage = Path(tmp)
        launcher = stage / "ehar.exe"
        compiler = Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
        subprocess.run([str(compiler), "/nologo", "/optimize+", f"/out:{launcher}", str(ROOT / "launcher/Program.cs")], check=True)
        archive = stage / "release.zip"
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=2) as z:
            def add(path, name):
                z.write(path, Path(name).as_posix())

            def tree(source, dest, exclude=()):
                ignored = {"__pycache__", ".pytest_cache", ".lean-ctx", *exclude}
                for directory, dirs, files in os.walk(source):
                    dirs[:] = [d for d in dirs if d not in ignored]
                    for f in files:
                        path = Path(directory) / f
                        if path.suffix not in (".pyc", ".pyo"):
                            add(path, Path(dest) / path.relative_to(source))

            add(launcher, "ehar.exe")
            for path in ("README.md", "PROJECT.md", "WORK.md", "pytest.ini", "launcher/Program.cs", "scripts/install.ps1",
                         "scripts/ehar.py", "scripts/cockpit.py", "scripts/eh_mcp.py", "scripts/ehar_drafts.py",
                         "scripts/package_windows.py","scripts/project_job.py"):
                add(ROOT / path, path)
            # Review notes and scratch instructions name this PC's folders. They stay out of the release.
            for directory in ("src/eh", "tests", "docs/decisions", "documentation"):
                tree(ROOT / directory, directory)
            for directory in ("src/lih", "logic", "schemas", "policies", "profiles", "examples", "conformance",
                              "contracts", "maps", "bindings", "ci", "docs", "scripts", "tests", "models"):
                tree(LIH / directory, "vendor/lih/" + directory)
            for name in ("project.json", "tools.json", ".tools/opa.exe", "README.md", "pyproject.toml", "uv.lock",
                         "package.json", "package-lock.json", "lih", "AGENTS.md", "CONCEPT.md", "RESEARCH.md", "MEMORY.md", ".gitignore"):
                add(LIH / name, "vendor/lih/" + name)
            base = Path(sys.base_prefix)
            for path in [base / "python.exe", base / "LICENSE.txt", *base.glob("*.dll")]:
                add(path, Path("runtime/python") / path.name)
            tree(base / "DLLs", "runtime/python/DLLs")
            tree(base / "Lib", "runtime/python/Lib", ("site-packages", "test", "tests", "idlelib", "tkinter", "ensurepip"))
            for name in LIBRARIES:
                dist = metadata.distribution(name)
                for path in dist.files:
                    if ".." not in path.parts and "__pycache__" not in path.parts and path.suffix != ".pyc":
                        add(dist.locate_file(path), Path("runtime/python/Lib/site-packages") / path)
            add(node / "node.exe", "runtime/bin/node.exe")
            add(node / "LICENSE", "runtime/bin/LICENSE-Node")
            lean = node / "node_modules/lean-ctx-bin"
            add(lean / "bin/lean-ctx.exe", "runtime/bin/lean-ctx.exe")
            add(lean / "README.md", "runtime/bin/README-lean-ctx.md")
            for path in (cache / "llama-b12977").iterdir():
                if path.suffix == ".dll" or path.name.startswith("LICENSE") or path.name in ("llama-cli.exe", "llama-server.exe"):
                    add(path, Path("runtime/llama") / path.name)
            for model_name in ("qwen3-4b-instruct-2507-q4.gguf", "qwen3-0.6b-q4.gguf"):
                if (cache / model_name).is_file():
                    add(cache / model_name, f"runtime/models/{model_name}")
                    break
        archive.replace(OUT)
        distribution=ROOT/"dist/enforcer-harness-0.2.0-windows-x64.zip"
        distribution.parent.mkdir(exist_ok=True)
        copy=stage/"distribution.zip"
        shutil.copyfile(OUT,copy)
        copy.replace(distribution)
    return OUT


if __name__ == "__main__":
    print(pack())
