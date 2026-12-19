import sys
from pathlib import Path
from btwSrc.args import BtwArgs
from btwSrc.build_cmd import fBuild
from btwSrc.cache_cmd import fCache
from btwSrc.clean_cmd import fClean
from btwSrc.crypt_cmd import fDecrypt, fEncrypt
from btwSrc.debug import BtwLogger
from btwSrc.init_cmd import fInit
from btwSrc.install_cmd import fInstallBuild, fInstallPip
from btwSrc.os_cmd import fBuildOsImages, fOsCommand
from btwSrc.run_cmd import fRun
from btwSrc.service_cmd import fAddSystemd, fServiceCommand
from btwSrc.toml_parse import BtwToml


class Btw:
    def __init__(self):
        self.sConfigDir = ".btw/"
        self.sConfigFile = self.sConfigDir + "btw.toml"
        self.oPath = Path(self.sConfigDir)
        self.oVenvPath = self.oPath / "venv"
        self.oObjDir = self.oPath / "oFiles"
        self.oCacheDir = self.oPath / "cache"
        self.oOsStageDir = self.oPath / "osStage"
        self.oHashesFile = self.oPath / "hashes.json"
        self.oLog = BtwLogger(bDebug=False)
        self.oParserArgs = BtwArgs()
        self.sCommand = self.oParserArgs.sGetCommand()
        self.tInstallPip = self.oParserArgs.tGetInstallPip()
        self.bInstallBuild = self.oParserArgs.bGetInstallBuild()
        self.sAddSystemd = self.oParserArgs.sGetAddSystemd()
        self.tServiceArgs = self.oParserArgs.tGetServiceArgs()
        self.tOsArgs = self.oParserArgs.tGetOsArgs()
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

        if self.sAddSystemd is not None:
            iCode = fAddSystemd(
                self.sAddSystemd,
                self.oToml,
                self.oVenvPath,
                self.oLog,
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
            if self.oToml.bLoad() and self.oToml.bHasOs and not self.oToml.tBuildFiles:
                iCode = 0
            else:
                iCode = fBuild(
                    self.oToml,
                    self.oObjDir,
                    self.oHashesFile,
                    self.oLog,
                    sMode="build",
                    oVenvPath=self.oVenvPath,
                    oCacheDir=self.oCacheDir,
                )
            if iCode != 0:
                sys.exit(iCode)
            if self.oToml.bHasOs:
                iCode = fBuildOsImages(self.oToml, self.oOsStageDir, self.oLog, sMode="build")
                if iCode != 0:
                    sys.exit(iCode)
        elif self.sCommand == "release":
            if self.oToml.bLoad() and self.oToml.bHasOs and not self.oToml.tBuildFiles:
                iCode = 0
            else:
                iCode = fBuild(
                    self.oToml,
                    self.oObjDir,
                    self.oHashesFile,
                    self.oLog,
                    sMode="release",
                    oVenvPath=self.oVenvPath,
                    oCacheDir=self.oCacheDir,
                )
            if iCode != 0:
                sys.exit(iCode)
            if self.oToml.bHasOs:
                iCode = fBuildOsImages(self.oToml, self.oOsStageDir, self.oLog, sMode="release")
                if iCode != 0:
                    sys.exit(iCode)
        elif self.sCommand == "cache":
            iCode = fCache(
                self.oToml,
                self.oObjDir,
                self.oCacheDir,
                self.oHashesFile,
                self.oLog,
            )
            if iCode != 0:
                sys.exit(iCode)
        elif self.sCommand == "clean":
            iCode = fClean(
                self.oObjDir,
                self.oCacheDir,
                self.oHashesFile,
                self.oLog,
                oOsStageDir=self.oOsStageDir,
            )
            if iCode != 0:
                sys.exit(iCode)
        elif self.sCommand == "run":
            iCode = fRun(
                self.oToml,
                self.oVenvPath,
                self.oObjDir,
                self.oHashesFile,
                self.oLog,
                oCacheDir=self.oCacheDir,
                oOsStageDir=self.oOsStageDir,
            )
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
        elif self.sCommand == "service":
            iCode = fServiceCommand(self.tServiceArgs, self.oToml, self.oLog)
            if iCode != 0:
                sys.exit(iCode)
        elif self.sCommand == "os":
            iCode = fOsCommand(
                self.tOsArgs,
                self.sConfigDir,
                self.oObjDir,
                self.oHashesFile,
                self.oCacheDir,
                self.oOsStageDir,
                self.oVenvPath,
                self.oToml,
                self.oLog,
                fBuild,
            )
            if iCode != 0:
                sys.exit(iCode)


if __name__ == "__main__":
    btw = Btw()
    btw.fMain()
