import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from btwSrc.toml_parse import BtwToml


class TestBtwJobsAndBuild(unittest.TestCase):
    def setUp(self):
        self.oTmpDir = tempfile.TemporaryDirectory()
        self.oRoot = Path(self.oTmpDir.name)
        (self.oRoot / ".btw").mkdir(parents=True)
        self.oTomlPath = self.oRoot / ".btw" / "btw.toml"

    def tearDown(self):
        self.oTmpDir.cleanup()

    def test_toml_jobs_parsing(self):
        self.oTomlPath.write_text("""[projekt]
name = "jobs"
lang = ["c"]
version = "0.0.1v"

[jobs]
parallel = true
count = 4
""", encoding="utf-8")
        oToml = BtwToml(str(self.oTomlPath))
        self.assertTrue(oToml.bLoad())
        self.assertTrue(oToml.bHasJobs)
        self.assertTrue(oToml.bJobsParallel)
        self.assertEqual(oToml.iJobsCount, 4)

    def test_toml_jobs_auto_and_disabled(self):
        self.oTomlPath.write_text("""[projekt]
name = "jobs"
lang = ["c"]
version = "0.0.1v"

[jobs]
parallel = true
count = 0
""", encoding="utf-8")
        oAuto = BtwToml(str(self.oTomlPath))
        self.assertTrue(oAuto.bLoad())
        self.assertEqual(oAuto.iJobsCount, os.cpu_count() or 1)

        self.oTomlPath.write_text("""[projekt]
name = "jobs"
lang = ["c"]
version = "0.0.1v"

[jobs]
parallel = false
count = 8
""", encoding="utf-8")
        oDisabled = BtwToml(str(self.oTomlPath))
        self.assertTrue(oDisabled.bLoad())
        self.assertFalse(oDisabled.bJobsParallel)
        self.assertEqual(oDisabled.iJobsCount, 1)

    def test_toml_jobs_rejects_invalid_values(self):
        for sBad in ("count = -1", "count = true", 'count = "4"', 'parallel = "yes"'):
            self.oTomlPath.write_text(f"""[projekt]
name = "jobs"
lang = ["c"]
version = "0.0.1v"

[jobs]
{sBad}
""", encoding="utf-8")
            oToml = BtwToml(str(self.oTomlPath))
            self.assertFalse(oToml.bLoad(), f"Expected failure for: {sBad}")

    def test_parallel_build_and_incremental_cache(self):
        (self.oRoot / "src").mkdir()
        (self.oRoot / "include").mkdir()
        (self.oRoot / "include" / "defs.h").write_text("#define STEP 3\n", encoding="utf-8")

        aFiles = ["main.c"]
        aDecls = []
        aCalls = []
        for iIdx in range(8):
            sFile = f"mod_{iIdx}.c"
            aFiles.append(sFile)
            (self.oRoot / "src" / sFile).write_text(
                f'#include "defs.h"\nint f_{iIdx}(void) {{ return {iIdx} + STEP; }}\n',
                encoding="utf-8",
            )
            aDecls.append(f"int f_{iIdx}(void);")
            aCalls.append(f"f_{iIdx}()")

        (self.oRoot / "src" / "main.c").write_text(
            "#include <stdio.h>\n"
            + "\n".join(aDecls)
            + "\nint main(void) { printf(\"TOTAL=%d\\n\", "
            + " + ".join(aCalls)
            + "); return 0; }\n",
            encoding="utf-8",
        )

        sFilesToml = ", ".join(f'"{sName}"' for sName in aFiles)
        self.oTomlPath.write_text(f"""[projekt]
name = "par"
lang = ["c"]
version = "0.0.2"
debug = true

[runtime]
run = "c"
execute = "par.out"
flags = []

[build]
workDir = "src/"
files = [{sFilesToml}]
include = "include/"
out = "par.out"
crossCompile = false

[jobs]
parallel = true
count = 4
""", encoding="utf-8")

        rBuild = subprocess.run(
            [sys.executable, str(ROOT_DIR / "btw.py"), "build"],
            cwd=self.oRoot,
            capture_output=True,
            text=True,
        )
        self.assertEqual(rBuild.returncode, 0, rBuild.stdout + rBuild.stderr)
        self.assertIn("compiling 9 file(s) in parallel (jobs=4)", rBuild.stdout)

        rExe = subprocess.run([str(self.oRoot / "build" / "par.out")], capture_output=True, text=True)
        self.assertEqual(rExe.stdout.strip(), f"TOTAL={sum(i + 3 for i in range(8))}")

        # Second run uses cache
        rCached = subprocess.run(
            [sys.executable, str(ROOT_DIR / "btw.py"), "build"],
            cwd=self.oRoot,
            capture_output=True,
            text=True,
        )
        self.assertEqual(rCached.returncode, 0, rCached.stdout + rCached.stderr)
        self.assertEqual(rCached.stdout.count("cached (unchanged)"), 9)

    def test_toml_debug_toggle_and_cli_silence(self):
        self.oTomlPath.write_text("""[projekt]
name = "dbg"
lang = ["py"]
version = "0.0.1v"
debug = false

[runtime]
run = "py"
file = "app.py"
flags = []
""", encoding="utf-8")
        oToml = BtwToml(str(self.oTomlPath))
        self.assertTrue(oToml.bLoad())
        self.assertFalse(oToml.bDebug)

        # Also supports [debug] enabled = false and rejects non-bool
        self.oTomlPath.write_text("""[projekt]
name = "dbg"
lang = ["py"]
version = "0.0.1v"

[debug]
enabled = false
""", encoding="utf-8")
        self.assertTrue(oToml.bLoad())
        self.assertFalse(oToml.bDebug)

        self.oTomlPath.write_text("""[projekt]
name = "dbg"
lang = ["py"]
version = "0.0.1v"
debug = "no"
""", encoding="utf-8")
        self.assertFalse(oToml.bLoad())

        # Verify CLI suppresses [debug]: lines when debug = false while preserving program stdout
        (self.oRoot / "app.py").write_text('print("ONLY_APP_OUTPUT")\n', encoding="utf-8")
        (self.oRoot / ".btw" / "venv" / "bin").mkdir(parents=True)
        (self.oRoot / ".btw" / "venv" / "bin" / "python").symlink_to(sys.executable)
        self.oTomlPath.write_text("""[projekt]
name = "dbg"
lang = ["py"]
version = "0.0.1v"
debug = false

[runtime]
run = "py"
file = "app.py"
flags = []
""", encoding="utf-8")
        rRun = subprocess.run(
            [sys.executable, str(ROOT_DIR / "btw.py"), "run"],
            cwd=self.oRoot,
            capture_output=True,
            text=True,
        )
        self.assertEqual(rRun.returncode, 0, rRun.stdout + rRun.stderr)
        self.assertNotIn("[debug]:", rRun.stdout)
        self.assertEqual(rRun.stdout.strip(), "ONLY_APP_OUTPUT")

        # Default when 'debug' is omitted must also be False (OFF)
        self.oTomlPath.write_text("""[projekt]
name = "dbg"
lang = ["py"]
version = "0.0.2"

[runtime]
run = "py"
file = "app.py"
flags = []
""", encoding="utf-8")
        oTomlDefault = BtwToml(str(self.oTomlPath))
        self.assertTrue(oTomlDefault.bLoad())
        self.assertFalse(oTomlDefault.bDebug)

        rDefaultRun = subprocess.run(
            [sys.executable, str(ROOT_DIR / "btw.py"), "run"],
            cwd=self.oRoot,
            capture_output=True,
            text=True,
        )
        self.assertEqual(rDefaultRun.returncode, 0, rDefaultRun.stdout + rDefaultRun.stderr)
        self.assertNotIn("[debug]:", rDefaultRun.stdout)
        self.assertEqual(rDefaultRun.stdout.strip(), "ONLY_APP_OUTPUT")

        # Explicit debug = true enables [debug]: output
        self.oTomlPath.write_text("""[projekt]
name = "dbg"
lang = ["py"]
version = "0.0.2"
debug = true

[runtime]
run = "py"
file = "app.py"
flags = []
""", encoding="utf-8")
        rDbgOn = subprocess.run(
            [sys.executable, str(ROOT_DIR / "btw.py"), "run"],
            cwd=self.oRoot,
            capture_output=True,
            text=True,
        )
        self.assertEqual(rDbgOn.returncode, 0, rDbgOn.stdout + rDbgOn.stderr)
        self.assertIn("[debug]:", rDbgOn.stdout)
        self.assertIn("ONLY_APP_OUTPUT", rDbgOn.stdout)

    def test_python_build_to_elf_and_exe_with_cache(self):
        import stat
        (self.oRoot / "app.py").write_text('print("hello py")\n', encoding="utf-8")
        (self.oRoot / ".btw" / "venv" / "bin").mkdir(parents=True)

        oBinDir = self.oRoot / "mockbin"
        oBinDir.mkdir()
        oPyInstallerLog = self.oRoot / "pyinstaller.log"
        oWineLog = self.oRoot / "wine.log"

        # Mock venv python so real PyInstaller installed on CI runners is not invoked
        oMockVenvPy = self.oRoot / ".btw" / "venv" / "bin" / "python"
        oMockVenvPy.write_text(f"""#!{sys.executable}
import sys
from pathlib import Path
if sys.argv[1:3] == ["-m", "PyInstaller"]:
    if "--version" in sys.argv:
        print("6.0.0")
        raise SystemExit(0)
    with open({str(oPyInstallerLog)!r}, "a") as f:
        f.write(" ".join(sys.argv[1:]) + "\\n")
    dist_dir = Path(sys.argv[sys.argv.index("--distpath") + 1])
    name = sys.argv[sys.argv.index("--name") + 1]
    dist_dir.mkdir(parents=True, exist_ok=True)
    out_file = dist_dir / name
    out_file.write_bytes(b"\\x7fELF-mock-py")
    out_file.chmod(0o755)
    raise SystemExit(0)
raise SystemExit(1)
""", encoding="utf-8")
        oMockVenvPy.chmod(oMockVenvPy.stat().st_mode | stat.S_IEXEC)

        oMockWine = oBinDir / "wine"
        oMockWine.write_text(f"""#!{sys.executable}
import sys
from pathlib import Path
if "--version" in sys.argv:
    print("6.0.0")
    raise SystemExit(0)
with open({str(oWineLog)!r}, "a") as f:
    f.write(" ".join(sys.argv[1:]) + "\\n")
dist_dir = Path(sys.argv[sys.argv.index("--distpath") + 1])
name = sys.argv[sys.argv.index("--name") + 1]
dist_dir.mkdir(parents=True, exist_ok=True)
out_file = dist_dir / f"{{name}}.exe"
out_file.write_bytes(b"MZ-mock-py-exe")
""", encoding="utf-8")
        oMockWine.chmod(oMockWine.stat().st_mode | stat.S_IEXEC)

        self.oTomlPath.write_text("""[projekt]
name = "pyapp"
lang = ["py"]
version = "0.0.2"
debug = true

[runtime]
run = "py"
file = "app.py"
flags = []

[build]
workDir = ""
files = ["app.py"]
out = "pyapp"
crossCompile = true
os = ["linux", "windows"]
pyFlags = ["--noconsole"]
""", encoding="utf-8")

        dEnv = os.environ.copy()
        dEnv["PATH"] = str(oBinDir) + os.pathsep + dEnv["PATH"]

        rRel = subprocess.run(
            [sys.executable, str(ROOT_DIR / "btw.py"), "release"],
            cwd=self.oRoot,
            env=dEnv,
            capture_output=True,
            text=True,
        )
        self.assertEqual(rRel.returncode, 0, rRel.stdout + rRel.stderr)
        self.assertTrue((self.oRoot / "release" / "pyapp").is_file())
        self.assertTrue((self.oRoot / "release" / "pyapp.exe").is_file())
        self.assertIn("--onefile", oPyInstallerLog.read_text())
        self.assertIn("--noconsole", oPyInstallerLog.read_text())
        self.assertIn("PyInstaller --onefile", oWineLog.read_text())

        # Second release uses hash cache and does not re-invoke pyinstaller/wine
        iPyCountBefore = len(oPyInstallerLog.read_text().splitlines())
        iWineCountBefore = len(oWineLog.read_text().splitlines())
        rCached = subprocess.run(
            [sys.executable, str(ROOT_DIR / "btw.py"), "release"],
            cwd=self.oRoot,
            env=dEnv,
            capture_output=True,
            text=True,
        )
        self.assertEqual(rCached.returncode, 0, rCached.stdout + rCached.stderr)
        self.assertEqual(rCached.stdout.count("cached (unchanged)"), 2)
        self.assertEqual(len(oPyInstallerLog.read_text().splitlines()), iPyCountBefore)
        self.assertEqual(len(oWineLog.read_text().splitlines()), iWineCountBefore)

        # Mixing .py and .c in [build].files must fail cleanly
        (self.oRoot / "main.c").write_text("int main(void){return 0;}\n", encoding="utf-8")
        self.oTomlPath.write_text("""[projekt]
name = "mix"
lang = ["py", "c"]
version = "0.0.2"

[build]
workDir = ""
files = ["app.py", "main.c"]
out = "mix"
""", encoding="utf-8")
        rMix = subprocess.run(
            [sys.executable, str(ROOT_DIR / "btw.py"), "build"],
            cwd=self.oRoot,
            env=dEnv,
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(rMix.returncode, 0)
        self.assertIn("cannot mix .py", rMix.stderr)


if __name__ == "__main__":
    unittest.main()
