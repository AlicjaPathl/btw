import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from btwSrc.gui_core import BtwGuiController, aSplitCsv, bIsEncryptedToml


class TestBtwGui(unittest.TestCase):
    def setUp(self):
        self.oTmpDir = tempfile.TemporaryDirectory()
        self.oRoot = Path(self.oTmpDir.name)
        self.oCtrl = BtwGuiController()

    def tearDown(self):
        self.oTmpDir.cleanup()

    def test_split_csv_and_inspect_empty_project(self):
        self.assertEqual(aSplitCsv("c, asm , py,"), ["c", "asm", "py"])
        dInfo = self.oCtrl.dInspectProject(str(self.oRoot))
        self.assertTrue(dInfo["exists"])
        self.assertFalse(dInfo["initialized"])
        self.assertFalse(dInfo["valid"])

    def test_save_validate_and_preserve_extra_toml_sections(self):
        (self.oRoot / ".btw").mkdir()
        sInitial = """[projekt]
name = "GuiProj"
lang = ["c", "asm"]
version = "0.0.2"
debug = false

[crypt]
files = ["secrets.txt"]
btwFolder = false

[os]
name = "GuiOS"
arch = "x86_64"
bootloader = "limine"
"""
        bOk, _ = self.oCtrl.tSaveRawToml(str(self.oRoot), sInitial)
        self.assertTrue(bOk)

        # Reject invalid TOML or invalid schema
        bBadSyntax, sErr1 = self.oCtrl.tSaveRawToml(str(self.oRoot), "[projekt\nbroken")
        self.assertFalse(bBadSyntax)
        self.assertIn("syntax", sErr1.lower())

        bBadSchema, _ = self.oCtrl.tSaveRawToml(str(self.oRoot), '[projekt]\nname = "x"\nlang = "c"\nversion = "1"')
        self.assertFalse(bBadSchema)

        # Build from quick form fields while preserving [crypt] and [os]
        dInfo = self.oCtrl.dInspectProject(str(self.oRoot))
        self.assertTrue(dInfo["valid"])
        self.assertTrue(dInfo["hasOs"])

        sUpdated = self.oCtrl.sBuildTomlFromFields(
            {
                "name": "UpdatedProj",
                "version": "0.1.0",
                "langs": ["c", "asm"],
                "debug": True,
                "run": "c",
                "file": "",
                "execute": "app.out",
                "flags": ["--v"],
                "workDir": "src/",
                "files": ["*.c", "*.asm"],
                "include": ["include/"],
                "out": "app.out",
                "crossCompile": False,
                "arch": ["x86_64"],
                "os": ["linux"],
                "jobsParallel": True,
                "jobsCount": 4,
            },
            dInfo["raw_toml"],
        )
        bOk2, _ = self.oCtrl.tSaveRawToml(str(self.oRoot), sUpdated)
        self.assertTrue(bOk2)

        dAfter = self.oCtrl.dInspectProject(str(self.oRoot))
        self.assertTrue(dAfter["valid"])
        self.assertEqual(dAfter["name"], "UpdatedProj")
        self.assertTrue(dAfter["debug"])
        self.assertEqual(dAfter["files"], ["*.c", "*.asm"])
        self.assertIn("[crypt]", dAfter["raw_toml"])
        self.assertIn("[os]", dAfter["raw_toml"])

    def test_detects_encrypted_btw_toml(self):
        (self.oRoot / ".btw").mkdir()
        oToml = self.oRoot / ".btw" / "btw.toml"
        oToml.write_bytes(b"BTWCRYPT\x01encrypted-bytes")
        self.assertTrue(bIsEncryptedToml(oToml))
        dInfo = self.oCtrl.dInspectProject(str(self.oRoot))
        self.assertTrue(dInfo["encrypted"])
        self.assertFalse(dInfo["valid"])

    def test_async_command_execution_init_and_clean(self):
        aLines = []
        dRes = {"code": None}
        oDone = threading.Event()

        def _vRunSync(aArgs):
            aLines.clear()
            dRes["code"] = None
            oDone.clear()
            bStarted = self.oCtrl.bRunCommandAsync(
                str(self.oRoot),
                aArgs,
                lambda sLine: aLines.append(sLine),
                lambda iCode: (dRes.__setitem__("code", iCode), oDone.set()),
            )
            self.assertTrue(bStarted)
            self.assertTrue(oDone.wait(timeout=15))
            return dRes["code"]

        self.assertEqual(_vRunSync(["init"]), 0)
        self.assertTrue((self.oRoot / ".btw" / "btw.toml").is_file())
        self.assertEqual(_vRunSync(["clean"]), 0)

    def test_gui_entrypoints_headless_and_cli_worker(self):
        import subprocess
        for sScript in ("btwLinuxGui.py", "btwWindowsGui.py"):
            rHelp = subprocess.run(
                [sys.executable, str(ROOT_DIR / sScript), "--help"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(rHelp.returncode, 0, rHelp.stderr)

            rHeadless = subprocess.run(
                [sys.executable, str(ROOT_DIR / sScript), "--headless-check"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(rHeadless.returncode, 0, rHeadless.stderr)

            rCli = subprocess.run(
                [sys.executable, str(ROOT_DIR / sScript), "--cli", "--help"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(rCli.returncode, 0, rCli.stderr)
            self.assertIn("BTW Build System", rCli.stdout)


if __name__ == "__main__":
    unittest.main()
