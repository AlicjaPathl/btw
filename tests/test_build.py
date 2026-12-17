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

    def test_btw_cache_and_btw_clean(self):
        (self.oRoot / "src").mkdir()
        (self.oRoot / "include").mkdir()
        (self.oRoot / ".btw" / "venv" / "bin").mkdir(parents=True)
        (self.oRoot / ".btw" / "venv" / "bin" / "python").write_text("#!/bin/sh\n", encoding="utf-8")
        (self.oRoot / "include" / "api.h").write_text("int get_num(void);\n", encoding="utf-8")
        (self.oRoot / "src" / "lib.c").write_text('#include "api.h"\nint get_num(void) { return 77; }\n', encoding="utf-8")
        (self.oRoot / "src" / "main.c").write_text('#include <stdio.h>\n#include "api.h"\nint main(void) { printf("%d\\n", get_num()); return 0; }\n', encoding="utf-8")

        self.oTomlPath.write_text("""[projekt]
name = "cachetest"
lang = ["c"]
version = "0.0.2"
debug = true

[runtime]
run = "c"
execute = "app.out"
flags = []

[build]
workDir = "src/"
files = ["main.c", "lib.c"]
include = "include/"
out = "app.out"
crossCompile = false
""", encoding="utf-8")

        # 1. Pre-create cache before any build
        rPreCache = subprocess.run(
            [sys.executable, str(ROOT_DIR / "btw.py"), "cache"],
            cwd=self.oRoot,
            capture_output=True,
            text=True,
        )
        self.assertEqual(rPreCache.returncode, 0, rPreCache.stdout + rPreCache.stderr)
        self.assertTrue((self.oRoot / ".btw" / "cache").is_dir())
        self.assertTrue((self.oRoot / ".btw" / "hashes.json").is_file())
        self.assertIn("cache created (2 hash entries, 0 object(s)", rPreCache.stdout)

        # 2. First build compiles and populates .btw/cache/*.o
        rBuild1 = subprocess.run(
            [sys.executable, str(ROOT_DIR / "btw.py"), "build"],
            cwd=self.oRoot,
            capture_output=True,
            text=True,
        )
        self.assertEqual(rBuild1.returncode, 0, rBuild1.stdout + rBuild1.stderr)
        self.assertEqual(len(list((self.oRoot / ".btw" / "cache").glob("*.o"))), 2)

        # 3. `btw cashe` alias also stores objects & updates cache
        rCasheAlias = subprocess.run(
            [sys.executable, str(ROOT_DIR / "btw.py"), "cashe"],
            cwd=self.oRoot,
            capture_output=True,
            text=True,
        )
        self.assertEqual(rCasheAlias.returncode, 0, rCasheAlias.stdout + rCasheAlias.stderr)
        self.assertIn("cache created (2 hash entries, 2 object(s)", rCasheAlias.stdout)

        # 4. Switch to release (overwrites oFiles with release .o), then back to build -> restores from cache without gcc -c
        rRel = subprocess.run(
            [sys.executable, str(ROOT_DIR / "btw.py"), "release"],
            cwd=self.oRoot,
            capture_output=True,
            text=True,
        )
        self.assertEqual(rRel.returncode, 0, rRel.stdout + rRel.stderr)
        self.assertTrue((self.oRoot / "release" / "app.out").is_file())

        rBuild2 = subprocess.run(
            [sys.executable, str(ROOT_DIR / "btw.py"), "build"],
            cwd=self.oRoot,
            capture_output=True,
            text=True,
        )
        self.assertEqual(rBuild2.returncode, 0, rBuild2.stdout + rBuild2.stderr)
        self.assertEqual(rBuild2.stdout.count("restored from cache"), 2)
        self.assertNotIn("compiling (build", rBuild2.stdout)

        # 5. btw clean removes build/, release/, oFiles/, cache/, hashes.json while keeping btw.toml & venv/
        rClean = subprocess.run(
            [sys.executable, str(ROOT_DIR / "btw.py"), "clean"],
            cwd=self.oRoot,
            capture_output=True,
            text=True,
        )
        self.assertEqual(rClean.returncode, 0, rClean.stdout + rClean.stderr)
        self.assertFalse((self.oRoot / "build").exists())
        self.assertFalse((self.oRoot / "release").exists())
        self.assertFalse((self.oRoot / ".btw" / "oFiles").exists())
        self.assertFalse((self.oRoot / ".btw" / "cache").exists())
        self.assertFalse((self.oRoot / ".btw" / "hashes.json").exists())
        self.assertTrue(self.oTomlPath.is_file())
        self.assertTrue((self.oRoot / ".btw" / "venv").is_dir())

    def test_wildcards_in_build_files_and_include(self):
        (self.oRoot / "src" / "sub" / "deep").mkdir(parents=True)
        (self.oRoot / "inc" / "mod_a").mkdir(parents=True)
        (self.oRoot / "inc" / "mod_a" / "a.h").write_text("int fn_a(void);\n", encoding="utf-8")
        (self.oRoot / "src" / "sub" / "a.c").write_text('#include "a.h"\nint fn_a(void) { return 11; }\n', encoding="utf-8")
        (self.oRoot / "src" / "sub" / "deep" / "b.c").write_text("int fn_b(void) { return 31; }\n", encoding="utf-8")
        (self.oRoot / "src" / "main.c").write_text('#include <stdio.h>\n#include "a.h"\nint fn_b(void);\nint main(void) { printf("W=%d\\n", fn_a() + fn_b()); return 0; }\n', encoding="utf-8")

        # Include overlapping literal + wildcard to ensure deduplication works cleanly
        self.oTomlPath.write_text("""[projekt]
name = "wild"
lang = ["c"]
version = "0.0.2"
debug = true

[build]
workDir = "src/"
files = ["main.c", "**/*.c"]
include = ["inc/*"]
out = "wild.out"
crossCompile = false
""", encoding="utf-8")

        rCache = subprocess.run(
            [sys.executable, str(ROOT_DIR / "btw.py"), "cache"],
            cwd=self.oRoot,
            capture_output=True,
            text=True,
        )
        self.assertEqual(rCache.returncode, 0, rCache.stdout + rCache.stderr)
        self.assertIn("cache created (3 hash entries", rCache.stdout)

        rBuild = subprocess.run(
            [sys.executable, str(ROOT_DIR / "btw.py"), "build"],
            cwd=self.oRoot,
            capture_output=True,
            text=True,
        )
        self.assertEqual(rBuild.returncode, 0, rBuild.stdout + rBuild.stderr)
        rExe = subprocess.run([str(self.oRoot / "build" / "wild.out")], capture_output=True, text=True)
        self.assertEqual(rExe.stdout.strip(), "W=42")

        # Non-matching wildcard fails cleanly
        self.oTomlPath.write_text("""[projekt]
name = "wild"
lang = ["c"]
version = "0.0.2"

[build]
workDir = "src/"
files = ["*.missing"]
out = "wild.out"
crossCompile = false
""", encoding="utf-8")
        rBad = subprocess.run(
            [sys.executable, str(ROOT_DIR / "btw.py"), "build"],
            cwd=self.oRoot,
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(rBad.returncode, 0)
        self.assertIn("wildcard pattern matched no files", rBad.stderr)

    def test_shared_library_so_and_dll_build(self):
        import ctypes
        import shutil

        (self.oRoot / "src").mkdir()
        (self.oRoot / "include").mkdir()
        (self.oRoot / "include" / "calc.h").write_text("int mul_add(int a, int b);\n", encoding="utf-8")
        (self.oRoot / "src" / "calc.c").write_text("""#include "calc.h"
#ifdef _WIN32
__declspec(dllexport)
#endif
int mul_add(int a, int b) {
    return a * b + 10;
}
""", encoding="utf-8")
        (self.oRoot / "src" / "asm_part.asm").write_text("""section .text
global asm_double
%ifidn __OUTPUT_FORMAT__, win64
asm_double:
    lea eax, [ecx + ecx]
    ret
%else
asm_double:
    lea eax, [edi + edi]
    ret
section .note.GNU-stack noalloc noexec nowrite progbits
%endif
""", encoding="utf-8")

        bHasMingw = shutil.which("x86_64-w64-mingw32-gcc") is not None
        bHasNasm = shutil.which("nasm") is not None
        aFiles = ["calc.c", "asm_part.asm"] if bHasNasm else ["calc.c"]
        aOs = ["linux", "windows"] if bHasMingw else ["linux"]
        sFilesToml = ", ".join(f'"{sF}"' for sF in aFiles)
        sOsToml = ", ".join(f'"{sO}"' for sO in aOs)

        self.oTomlPath.write_text(f"""[projekt]
name = "sharedlib"
lang = ["c", "asm"]
version = "0.0.2"
debug = true

[build]
workDir = "src/"
files = [{sFilesToml}]
include = "include/"
out = "libcalc.so"
type = "shared"
crossCompile = true
os = [{sOsToml}]
""", encoding="utf-8")

        rBuild = subprocess.run(
            [sys.executable, str(ROOT_DIR / "btw.py"), "release"],
            cwd=self.oRoot,
            capture_output=True,
            text=True,
        )
        self.assertEqual(rBuild.returncode, 0, rBuild.stdout + rBuild.stderr)
        oSoPath = self.oRoot / "release" / "libcalc.so"
        self.assertTrue(oSoPath.is_file())
        self.assertIn("-fPIC", rBuild.stdout)
        self.assertIn("-shared", rBuild.stdout)

        # Load and invoke the compiled .so via ctypes
        oLib = ctypes.CDLL(str(oSoPath))
        oLib.mul_add.argtypes = [ctypes.c_int, ctypes.c_int]
        oLib.mul_add.restype = ctypes.c_int
        self.assertEqual(oLib.mul_add(3, 4), 22)
        if bHasNasm:
            oLib.asm_double.argtypes = [ctypes.c_int]
            oLib.asm_double.restype = ctypes.c_int
            self.assertEqual(oLib.asm_double(21), 42)

        if bHasMingw:
            oDllPath = self.oRoot / "release" / "libcalc.dll"
            self.assertTrue(oDllPath.is_file())
            rFile = subprocess.run(["file", str(oSoPath), str(oDllPath)], capture_output=True, text=True)
            self.assertIn("shared object", rFile.stdout)
            self.assertIn("DLL", rFile.stdout)

        # Also verify outFormat = ["so", "dll"] and invalid type rejection
        self.oTomlPath.write_text(f"""[projekt]
name = "sharedlib2"
lang = ["c"]
version = "0.0.2"

[build]
workDir = "src/"
files = ["calc.c"]
include = "include/"
out = "mylib"
outFormat = ["so", "dll"]
crossCompile = true
os = [{sOsToml}]
""", encoding="utf-8")
        rBuild2 = subprocess.run(
            [sys.executable, str(ROOT_DIR / "btw.py"), "build"],
            cwd=self.oRoot,
            capture_output=True,
            text=True,
        )
        self.assertEqual(rBuild2.returncode, 0, rBuild2.stdout + rBuild2.stderr)
        self.assertTrue((self.oRoot / "build" / "mylib.so").is_file())
        if bHasMingw:
            self.assertTrue((self.oRoot / "build" / "mylib.dll").is_file())

    def test_dep_files_d_selective_header_recompilation(self):
        (self.oRoot / "src").mkdir()
        (self.oRoot / "include").mkdir()
        (self.oRoot / "include" / "a.h").write_text("#define VAL_A 10\n", encoding="utf-8")
        (self.oRoot / "include" / "b.h").write_text("#define VAL_B 20\n", encoding="utf-8")
        (self.oRoot / "src" / "a.c").write_text('#include "a.h"\nint get_a(void) { return VAL_A; }\n', encoding="utf-8")
        (self.oRoot / "src" / "b.c").write_text('#include "b.h"\nint get_b(void) { return VAL_B; }\n', encoding="utf-8")
        (self.oRoot / "src" / "main.c").write_text('#include <stdio.h>\nint get_a(void);\nint get_b(void);\nint main(void) { printf("%d\\n", get_a() + get_b()); return 0; }\n', encoding="utf-8")

        self.oTomlPath.write_text("""[projekt]
name = "deptest"
lang = ["c"]
version = "0.0.2"
debug = true

[build]
workDir = "src/"
files = ["main.c", "a.c", "b.c"]
include = "include/"
out = "deptest.out"
crossCompile = false
""", encoding="utf-8")

        rB1 = subprocess.run(
            [sys.executable, str(ROOT_DIR / "btw.py"), "build"],
            cwd=self.oRoot,
            capture_output=True,
            text=True,
        )
        self.assertEqual(rB1.returncode, 0, rB1.stdout + rB1.stderr)
        oObjDir = self.oRoot / ".btw" / "oFiles" / "linux-x86_64"
        self.assertTrue((oObjDir / "a.c.d").is_file())
        self.assertTrue((oObjDir / "b.c.d").is_file())
        self.assertTrue((oObjDir / "main.c.d").is_file())

        # Modify ONLY include/a.h -> ONLY a.c must recompile; main.c and b.c must be cached!
        (self.oRoot / "include" / "a.h").write_text("#define VAL_A 100\n", encoding="utf-8")
        rB2 = subprocess.run(
            [sys.executable, str(ROOT_DIR / "btw.py"), "build"],
            cwd=self.oRoot,
            capture_output=True,
            text=True,
        )
        self.assertEqual(rB2.returncode, 0, rB2.stdout + rB2.stderr)
        self.assertIn("cached (unchanged) [linux-x86_64]: src/main.c", rB2.stdout)
        self.assertIn("cached (unchanged) [linux-x86_64]: src/b.c", rB2.stdout)
        self.assertIn("compiling (build, linux-x86_64): gcc -c", rB2.stdout)
        self.assertEqual(rB2.stdout.count("compiling (build"), 1)
        self.assertIn("src/a.c", rB2.stdout)

        rExe = subprocess.run([str(self.oRoot / "build" / "deptest.out")], capture_output=True, text=True)
        self.assertEqual(rExe.stdout.strip(), "120")


if __name__ == "__main__":
    unittest.main()
