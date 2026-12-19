import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from btwSrc.debug import BtwLogger
from btwSrc.service_cmd import fAddSystemd, fServiceCommand, sGenerateSystemdUnit
from btwSrc.toml_parse import BtwToml


class TestBtwServiceManager(unittest.TestCase):
    def setUp(self):
        self.oTmpDir = tempfile.TemporaryDirectory()
        self.oRoot = Path(self.oTmpDir.name)
        (self.oRoot / ".btw").mkdir(parents=True)
        self.oTomlPath = self.oRoot / ".btw" / "btw.toml"
        self.oSystemdDir = self.oRoot / "systemd"
        self.oSystemdDir.mkdir()
        self.oLog = BtwLogger(bDebug=False)

        # Mock bin dir for systemctl / journalctl / sudo
        self.oMockBin = self.oRoot / "mockbin"
        self.oMockBin.mkdir()
        self.oCmdLog = self.oRoot / "cmds.log"

        for sTool in ("systemctl", "journalctl"):
            oScript = self.oMockBin / sTool
            oScript.write_text(f"""#!{sys.executable}
import sys
with open({str(self.oCmdLog)!r}, "a") as f:
    f.write({sTool!r} + " " + " ".join(sys.argv[1:]) + "\\n")
""", encoding="utf-8")
            oScript.chmod(oScript.stat().st_mode | stat.S_IEXEC)

        # Pass-through sudo mock so non-root tests never hang on real sudo
        oMockSudo = self.oMockBin / "sudo"
        oMockSudo.write_text(f"""#!{sys.executable}
import subprocess, sys
with open({str(self.oCmdLog)!r}, "a") as f:
    f.write("sudo " + " ".join(sys.argv[1:]) + "\\n")
raise SystemExit(subprocess.run(sys.argv[1:]).returncode)
""", encoding="utf-8")
        oMockSudo.chmod(oMockSudo.stat().st_mode | stat.S_IEXEC)

    def tearDown(self):
        self.oTmpDir.cleanup()

    def test_toml_parses_service_section_and_rejects_invalid(self):
        self.oTomlPath.write_text("""[projekt]
name = "svc"
lang = ["py"]
version = "0.0.2"

[service]
name = "my-app"
type = "systemd"
command = "app.py"
user = "app"
restart = "always"
enabled = true
env = ["PORT=8080"]
""", encoding="utf-8")
        oToml = BtwToml(str(self.oTomlPath))
        self.assertTrue(oToml.bLoad())
        self.assertTrue(oToml.bHasService)
        self.assertEqual(oToml.sServiceName, "my-app")
        self.assertEqual(oToml.sServiceType, "systemd")
        self.assertEqual(oToml.sServiceCommand, "app.py")
        self.assertEqual(oToml.sServiceUser, "app")
        self.assertEqual(oToml.sServiceRestart, "always")
        self.assertTrue(oToml.bServiceEnabled)
        self.assertEqual(oToml.tServiceEnv, ["PORT=8080"])

        for sBad in (
            'type = "launchd"',
            'restart = "whenever"',
            'enabled = "yes"',
            'name = 123',
            'env = "PORT=80"',
        ):
            self.oTomlPath.write_text(f"""[projekt]
name = "svc"
lang = ["py"]
version = "0.0.2"

[service]
{sBad}
""", encoding="utf-8")
            self.assertFalse(BtwToml(str(self.oTomlPath)).bLoad(), f"Expected failure for: {sBad}")

    def test_add_systemd_python_with_venv_and_autostart(self):
        oApp = self.oRoot / "app.py"
        oApp.write_text('print("running")\n', encoding="utf-8")

        # Create symlinked venv python to verify symlink path is preserved (not dereferenced)
        oVenvDir = self.oRoot / ".btw" / "venv"
        (oVenvDir / "bin").mkdir(parents=True)
        oVenvPy = oVenvDir / "bin" / "python"
        oVenvPy.symlink_to(sys.executable)

        oToml = BtwToml(str(self.oTomlPath))
        sOldCwd = os.getcwd()
        sOldPath = os.environ.get("PATH", "")
        try:
            os.chdir(self.oRoot)
            os.environ["PATH"] = str(self.oMockBin) + os.pathsep + sOldPath
            iCode = fAddSystemd(
                "app.py",
                oToml,
                oVenvDir,
                self.oLog,
                sSystemdDir=str(self.oSystemdDir),
            )
        finally:
            os.chdir(sOldCwd)
            os.environ["PATH"] = sOldPath

        self.assertEqual(iCode, 0)
        oUnit = self.oSystemdDir / "app.service"
        self.assertTrue(oUnit.is_file())
        sUnit = oUnit.read_text(encoding="utf-8")
        self.assertIn("[Unit]", sUnit)
        self.assertIn("[Service]", sUnit)
        self.assertIn("[Install]", sUnit)
        self.assertIn(f"WorkingDirectory={self.oRoot.resolve()}", sUnit)
        self.assertIn(f"ExecStart={os.path.abspath(oVenvPy)} {oApp.resolve()}", sUnit)
        self.assertIn("Restart=always", sUnit)
        self.assertIn("WantedBy=multi-user.target", sUnit)

        sCmds = self.oCmdLog.read_text(encoding="utf-8")
        self.assertIn("systemctl daemon-reload", sCmds)
        self.assertIn("systemctl enable app.service", sCmds)

    def test_add_systemd_from_toml_config_and_manage_lifecycle(self):
        oApp = self.oRoot / "app.py"
        oApp.write_text('print("ok")\n', encoding="utf-8")
        oVenvDir = self.oRoot / ".btw" / "venv"
        (oVenvDir / "bin").mkdir(parents=True)
        (oVenvDir / "bin" / "python").write_text("#!/bin/sh\n", encoding="utf-8")

        self.oTomlPath.write_text("""[projekt]
name = "my-proj"
lang = ["py"]
version = "0.0.2"

[service]
name = "my-app"
type = "systemd"
command = "app.py --port 8080"
user = "app"
restart = "on-failure"
enabled = false
env = ["ENV=prod"]
""", encoding="utf-8")

        oToml = BtwToml(str(self.oTomlPath))
        sOldCwd = os.getcwd()
        sOldPath = os.environ.get("PATH", "")
        try:
            os.chdir(self.oRoot)
            os.environ["PATH"] = str(self.oMockBin) + os.pathsep + sOldPath

            iCode = fAddSystemd(
                "__FROM_TOML__",
                oToml,
                oVenvDir,
                self.oLog,
                sSystemdDir=str(self.oSystemdDir),
            )
            self.assertEqual(iCode, 0)

            oUnit = self.oSystemdDir / "my-app.service"
            self.assertTrue(oUnit.is_file())
            sUnit = oUnit.read_text(encoding="utf-8")
            self.assertIn("User=app", sUnit)
            self.assertIn("Restart=on-failure", sUnit)
            self.assertIn("Environment=ENV=prod", sUnit)
            self.assertIn(f"{oApp.resolve()} --port 8080", sUnit)

            # enabled = false must NOT call systemctl enable
            sCmdsAfterAdd = self.oCmdLog.read_text(encoding="utf-8")
            self.assertIn("systemctl daemon-reload", sCmdsAfterAdd)
            self.assertNotIn("systemctl enable", sCmdsAfterAdd)

            # Test all management commands: start, stop, restart, status, logs, remove
            for sAct in ("start", "stop", "restart", "status", "logs"):
                self.assertEqual(
                    fServiceCommand([sAct, "my-app"], oToml, self.oLog, sSystemdDir=str(self.oSystemdDir)),
                    0,
                )

            # Remove uses default name from btw.toml when omitted
            self.assertEqual(
                fServiceCommand(["remove"], oToml, self.oLog, sSystemdDir=str(self.oSystemdDir)),
                0,
            )
            self.assertFalse(oUnit.exists())
        finally:
            os.chdir(sOldCwd)
            os.environ["PATH"] = sOldPath

        sAllCmds = self.oCmdLog.read_text(encoding="utf-8")
        self.assertIn("systemctl start my-app.service", sAllCmds)
        self.assertIn("systemctl stop my-app.service", sAllCmds)
        self.assertIn("systemctl restart my-app.service", sAllCmds)
        self.assertIn("systemctl status my-app.service --no-pager", sAllCmds)
        self.assertIn("journalctl -u my-app.service -n 50 --no-pager", sAllCmds)
        self.assertIn("systemctl disable my-app.service", sAllCmds)

    def test_native_executable_and_security_validation(self):
        oBin = self.oRoot / "build" / "server"
        oBin.parent.mkdir(parents=True)
        oBin.write_text("#!/bin/sh\necho hi\n", encoding="utf-8")
        oBin.chmod(0o755)

        oToml = BtwToml(str(self.oTomlPath))
        sOldCwd = os.getcwd()
        sOldPath = os.environ.get("PATH", "")
        try:
            os.chdir(self.oRoot)
            os.environ["PATH"] = str(self.oMockBin) + os.pathsep + sOldPath

            self.assertEqual(
                fAddSystemd("server", oToml, self.oRoot / ".btw/venv", self.oLog, sSystemdDir=str(self.oSystemdDir)),
                0,
            )
            sUnit = (self.oSystemdDir / "server.service").read_text(encoding="utf-8")
            self.assertIn(f"ExecStart={oBin.resolve()}", sUnit)

            # Reject path traversal in service name
            self.assertEqual(
                fServiceCommand(["start", "../evil"], oToml, self.oLog, sSystemdDir=str(self.oSystemdDir)),
                1,
            )

            # Reject invalid user in [service]
            self.oTomlPath.write_text("""[projekt]
name = "baduser"
lang = ["c"]
version = "0.0.2"

[service]
name = "bad"
command = "server"
user = "root;rm -rf /"
""", encoding="utf-8")
            self.assertEqual(
                fAddSystemd("__FROM_TOML__", oToml, self.oRoot / ".btw/venv", self.oLog, sSystemdDir=str(self.oSystemdDir)),
                1,
            )
        finally:
            os.chdir(sOldCwd)
            os.environ["PATH"] = sOldPath

    def test_systemd_unit_quoting_and_non_linux_message(self):
        sUnit = sGenerateSystemdUnit(
            sServiceName="quoted-app",
            aExecCmd=["/opt/my app/bin", "/opt/my app/cfg.json", "--tag=100%"],
            sWorkingDir="/opt/my app",
            sDescription="Line1\nLine2",
        )
        self.assertIn('WorkingDirectory="/opt/my app"', sUnit)
        self.assertIn('ExecStart="/opt/my app/bin" "/opt/my app/cfg.json" "--tag=100%%"', sUnit)
        self.assertIn("Description=Line1 Line2", sUnit)

        with patch("btwSrc.service_cmd.platform.system", return_value="Windows"):
            oToml = BtwToml(str(self.oTomlPath))
            self.assertEqual(
                fAddSystemd("app.py", oToml, self.oRoot / ".btw/venv", self.oLog),
                1,
            )
            self.assertEqual(
                fServiceCommand(["status", "app"], oToml, self.oLog),
                1,
            )

    def test_cli_service_help_and_validation(self):
        rHelp = subprocess.run(
            [sys.executable, str(ROOT_DIR / "btw.py"), "--help"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(rHelp.returncode, 0)
        self.assertIn("--add-systemd", rHelp.stdout)
        self.assertIn("service", rHelp.stdout)

        rBad = subprocess.run(
            [sys.executable, str(ROOT_DIR / "btw.py"), "service", "invalid"],
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(rBad.returncode, 0)
        self.assertIn("invalid service action", rBad.stderr)


if __name__ == "__main__":
    unittest.main()
