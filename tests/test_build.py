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
version = "0.0.1v"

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


if __name__ == "__main__":
    unittest.main()
