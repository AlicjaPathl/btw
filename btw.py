import importlib.util
import os
import subprocess
import sys
import venv
from pathlib import Path
from argParese import BtwArgs
from tomlParse import BtwToml


class Btw:
    def __init__(self):
        self.sConfigDir = ".btw/"
        self.sConfigFile = self.sConfigDir + "btw.toml"
        self.oPath = Path(self.sConfigDir)
        self.oVenvPath = self.oPath / "venv"
        self.bDebug = True
        self.oParserArgs = BtwArgs()
        self.sCommand = self.oParserArgs.sGetCommand()
        self.tInstallPip = self.oParserArgs.tGetInstallPip()
        self.oToml = BtwToml(self.sConfigFile)

    def fDebug(self, sFormat, *aArgs):
        if not self.bDebug:
            return
        sMsg = (sFormat % aArgs) if aArgs else str(sFormat)
        print("[debug]: " + sMsg)

    def _oGetVenvPython(self):
        if os.name == "nt":
            return self.oVenvPath / "Scripts" / "python.exe"
        return self.oVenvPath / "bin" / "python"

    def _bCreateVenv(self):
        oVenvPython = self._oGetVenvPython()
        if oVenvPython.exists():
            self.fDebug("venv already exists in %s", self.oVenvPath)
            return True

        self.oPath.mkdir(parents=True, exist_ok=True)
        bWithPip = importlib.util.find_spec("ensurepip") is not None
        try:
            venv.create(self.oVenvPath, with_pip=bWithPip)
            self.fDebug("venv created in %s (with_pip=%s)", self.oVenvPath, bWithPip)
            return True
        except (OSError, subprocess.CalledProcessError) as oErr:
            self.fDebug("venv creation failed: %s", oErr)
            return False

    def _vCreateToml(self):
        sToml = """[projekt]
name = "name"
lang = []
version = "0.0.0v"

[runtime]
run = ""
file = ""
flags = []
"""
        Path(self.sConfigFile).write_text(sToml, encoding="utf-8")
        self.fDebug("btw.toml created")

    def fInit(self):
        if not self.oPath.is_dir():
            self.oPath.mkdir(parents=True)
            self.fDebug("folder initialized")

        if not Path(self.sConfigFile).exists():
            self._vCreateToml()
            self.fDebug("toml initialized")

        self._bCreateVenv()

        if self.oToml.bLoad():
            self.fDebug("toml Loaded")
            self.fDebug("toml name %s", self.oToml.sName)
            self.fDebug("toml lang %s", self.oToml.tLang)
            self.fDebug(
                "uses C: %s, asm: %s, py: %s",
                self.oToml.bUseC,
                self.oToml.bUseAsm,
                self.oToml.bUsePy,
            )
            self.fDebug(
                "runtime -> run: %s, file: %s, flags: %s",
                self.oToml.sRun,
                self.oToml.sFile,
                self.oToml.tFlags,
            )
        else:
            self.fDebug("toml loading failed")

    def fRun(self):
        if not self.oToml.bLoad():
            self.fDebug("toml loading failed")
            return 1

        sRun = self.oToml.sRun.strip()
        sFile = self.oToml.sFile.strip()
        tFlags = self.oToml.tFlags

        if not sRun or not sFile:
            self.fDebug("runtime 'run' or 'file' is missing in btw.toml")
            return 1

        if sRun.lower() in ("py", "python"):
            if not self.oToml.bUsePy:
                self.fDebug("warning: runtime is 'py' but 'py' is not in [projekt].lang")
            oVenvPython = self._oGetVenvPython()
            if not oVenvPython.exists():
                self.fDebug("venv not found in %s, run 'btw init' first", self.oVenvPath)
                return 1
            aCmd = [str(oVenvPython), sFile, *tFlags]
        else:
            aCmd = [sRun, sFile, *tFlags]

        self.fDebug("running: %s", " ".join(aCmd))
        oResult = subprocess.run(aCmd)
        return oResult.returncode

    def fInstallPip(self, tPackages):
        oVenvPython = self._oGetVenvPython()
        if not oVenvPython.exists():
            self.fDebug("venv not found, creating %s", self.oVenvPath)
            if not self._bCreateVenv():
                return 1

        oCheckPip = subprocess.run(
            [str(oVenvPython), "-m", "pip", "--version"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        if oCheckPip.returncode == 0:
            aCmd = [str(oVenvPython), "-m", "pip", "install", *tPackages]
        elif importlib.util.find_spec("pip") is not None:
            aCmd = [sys.executable, "-m", "pip", "--python", str(oVenvPython), "install", *tPackages]
        else:
            self.fDebug("pip is not available (install python3-venv or pip)")
            return 1

        self.fDebug("installing in venv: %s", ", ".join(tPackages))
        oResult = subprocess.run(aCmd)
        return oResult.returncode

    def add(self):
        pass

    def fMain(self):
        if self.tInstallPip:
            iCode = self.fInstallPip(self.tInstallPip)
            if iCode != 0:
                sys.exit(iCode)

        if self.sCommand == "init":
            self.fInit()
        elif self.sCommand == "run":
            iCode = self.fRun()
            if iCode != 0:
                sys.exit(iCode)


btw = Btw()
btw.fMain()