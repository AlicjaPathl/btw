import sys
from pathlib import Path
from btwSrc.args import BtwArgs
from btwSrc.build_cmd import fBuild
from btwSrc.crypt_cmd import fDecrypt, fEncrypt
from btwSrc.debug import BtwLogger
from btwSrc.init_cmd import fInit
from btwSrc.install_cmd import fInstallBuild, fInstallPip
from btwSrc.run_cmd import fRun
from btwSrc.toml_parse import BtwToml


class Btw:
    def __init__(self):
        self.sConfigDir = ".btw/"
        self.sConfigFile = self.sConfigDir + "btw.toml"
        self.oPath = Path(self.sConfigDir)
        self.oVenvPath = self.oPath / "venv"
        self.oObjDir = self.oPath / "oFiles"
        self.oHashesFile = self.oPath / "hashes.json"
        self.oLog = BtwLogger(bDebug=False)
        self.oParserArgs = BtwArgs()
        self.sCommand = self.oParserArgs.sGetCommand()
        self.tInstallPip = self.oParserArgs.tGetInstallPip()
        self.bInstallBuild = self.oParserArgs.bGetInstallBuild()
        self.oToml = BtwToml(self.sConfigFile)

    def _vApplyConfigDebug(self):
        if Path(self.sConfigFile).is_file() and self.oToml.bLoad():
            self.oLog.bDebug = self.oToml.bDebug

    def fMain(self):
        self._vApplyConfigDebug()

        if self.tInstallPip:
            iCode = fInstallPip(self.sConfigDir, self.oVenvPath, self.tInstallPip, self.oLog)
            if iCode != 0:
                sys.exit(iCode)

        if self.bInstallBuild:
            iCode = fInstallBuild(
                self.oToml,
                self.oObjDir,
                self.oHashesFile,
                self.oLog,
                oVenvPath=self.oVenvPath,
            )
            if iCode != 0:
                sys.exit(iCode)

        if self.sCommand == "init":
            fInit(
                self.sConfigDir,
                self.sConfigFile,
                self.oObjDir,
                self.oVenvPath,
                self.oToml,
                self.oLog,
            )
        elif self.sCommand == "build":
            iCode = fBuild(
                self.oToml,
                self.oObjDir,
                self.oHashesFile,
                self.oLog,
                sMode="build",
                oVenvPath=self.oVenvPath,
            )
            if iCode != 0:
                sys.exit(iCode)
        elif self.sCommand == "release":
            iCode = fBuild(
                self.oToml,
                self.oObjDir,
                self.oHashesFile,
                self.oLog,
                sMode="release",
                oVenvPath=self.oVenvPath,
            )
            if iCode != 0:
                sys.exit(iCode)
        elif self.sCommand == "run":
            iCode = fRun(self.oToml, self.oVenvPath, self.oObjDir, self.oHashesFile, self.oLog)
            if iCode != 0:
                sys.exit(iCode)
        elif self.sCommand == "encrypt":
            iCode = fEncrypt(self.oToml, self.oLog)
            if iCode != 0:
                sys.exit(iCode)
        elif self.sCommand == "decrypt":
            iCode = fDecrypt(self.oToml, self.oLog)
            if iCode != 0:
                sys.exit(iCode)


if __name__ == "__main__":
    btw = Btw()
    btw.fMain()
