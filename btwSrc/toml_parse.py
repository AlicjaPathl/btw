import os
import tomllib


def sNormalizeArch(sArch):
    """Normalize architecture names such as x86__64 or amd64."""
    sClean = sArch.strip().lower().replace("__", "_")
    dMap = {
        "x86_64": "x86_64",
        "x64": "x86_64",
        "amd64": "x86_64",
        "x86": "x86",
        "i386": "x86",
        "i686": "x86",
        "arm64": "arm64",
        "aarch64": "arm64",
    }
    return dMap.get(sClean, sClean)


def sNormalizeOs(sOs):
    """Normalize target OS names."""
    sClean = sOs.strip().lower()
    dMap = {
        "win": "windows",
        "win32": "windows",
        "win64": "windows",
        "windows": "windows",
        "linux": "linux",
    }
    return dMap.get(sClean, sClean)


class BtwToml:
    """Parser for .btw/btw.toml configuration."""

    def __init__(self, sFileConf):
        self.sFileConf = sFileConf
        self.dConfig = {}

        self.sName = ""
        self.tLang = []
        self.sVersion = ""
        self.bDebug = False

        self.bUseC = False
        self.bUseAsm = False
        self.bUsePy = False

        self.sRun = ""
        self.sFile = ""
        self.sExecute = ""
        self.tFlags = []

        self.sWorkDir = ""
        self.tBuildFiles = []
        self.tInclude = []
        self.sOut = ""
        self.tArch = []
        self.tOs = []
        self.bCrossCompile = False
        self.tCFlags = []
        self.tLdFlags = []
        self.tPyFlags = []
        self.sPyCompiler = "pyinstaller"

        self.bHasCrypt = False
        self.tCryptFiles = []
        self.bCryptBtwFolder = False

        self.bHasJobs = False
        self.bJobsParallel = False
        self.iJobsCount = 1

    def bLoadFromDict(self, dConfig):
        """Populate configuration fields from an already-parsed TOML dict."""
        try:
            self.dConfig = dConfig
            dProject = self.dConfig["projekt"]
            tLang = dProject["lang"]
            if not isinstance(tLang, list) or not all(isinstance(sItem, str) for sItem in tLang):
                return False

            if "debug" in dProject:
                bDebug = dProject["debug"]
            elif "debug" in self.dConfig:
                dDebug = self.dConfig["debug"]
                if not isinstance(dDebug, dict):
                    return False
                bDebug = dDebug.get("enabled", False)
            else:
                bDebug = False

            if not isinstance(bDebug, bool):
                return False

            dRuntime = self.dConfig.get("runtime", {})
            if not isinstance(dRuntime, dict):
                return False

            sRun = dRuntime.get("run", "")
            sFile = dRuntime.get("file", "")
            sExecute = dRuntime.get("execute", "")
            tFlags = dRuntime.get("flags", [])
            if (
                not isinstance(sRun, str)
                or not isinstance(sFile, str)
                or not isinstance(sExecute, str)
                or not isinstance(tFlags, list)
                or not all(isinstance(sItem, str) for sItem in tFlags)
            ):
                return False

            dBuild = self.dConfig.get("build", {})
            if not isinstance(dBuild, dict):
                return False

            sWorkDir = dBuild.get("workDir", "")
            tBuildFiles = dBuild.get("files", [])
            vInclude = dBuild.get("include", "")
            if isinstance(vInclude, str):
                tInclude = [vInclude] if vInclude.strip() else []
            elif isinstance(vInclude, list) and all(isinstance(sItem, str) for sItem in vInclude):
                tInclude = [sItem for sItem in vInclude if sItem.strip()]
            else:
                return False

            sOut = dBuild.get("out", "")
            tArch = dBuild.get("arch", [])
            tOs = dBuild.get("os", [])
            tCFlags = dBuild.get("cFlags", [])
            tLdFlags = dBuild.get("ldFlags", [])
            tPyFlags = dBuild.get("pyFlags", [])
            sPyCompiler = dBuild.get("compiler", "pyinstaller")
            bHasCrossKey = "crossCompile" in dBuild
            bCrossCompile = dBuild.get("crossCompile", bool(tArch or tOs))

            if (
                not isinstance(sWorkDir, str)
                or not isinstance(tBuildFiles, list)
                or not all(isinstance(sItem, str) for sItem in tBuildFiles)
                or not isinstance(sOut, str)
                or not isinstance(tArch, list)
                or not all(isinstance(sItem, str) for sItem in tArch)
                or not isinstance(tOs, list)
                or not all(isinstance(sItem, str) for sItem in tOs)
                or not isinstance(tCFlags, list)
                or not all(isinstance(sItem, str) for sItem in tCFlags)
                or not isinstance(tLdFlags, list)
                or not all(isinstance(sItem, str) for sItem in tLdFlags)
                or not isinstance(tPyFlags, list)
                or not all(isinstance(sItem, str) for sItem in tPyFlags)
                or not isinstance(sPyCompiler, str)
                or sPyCompiler.strip().lower() not in ("pyinstaller", "nuitka")
                or not isinstance(bCrossCompile, bool)
            ):
                return False

            bHasCrypt = "crypt" in self.dConfig
            dCrypt = self.dConfig.get("crypt", {})
            if not isinstance(dCrypt, dict):
                return False

            tCryptFiles = dCrypt.get("files", [])
            bCryptBtwFolder = dCrypt.get("btwFolder", False)
            if (
                not isinstance(tCryptFiles, list)
                or not all(isinstance(sItem, str) for sItem in tCryptFiles)
                or not isinstance(bCryptBtwFolder, bool)
            ):
                return False

            bHasJobs = "jobs" in self.dConfig
            dJobs = self.dConfig.get("jobs", {})
            if not isinstance(dJobs, dict):
                return False

            bJobsParallel = dJobs.get("parallel", bHasJobs)
            if not isinstance(bJobsParallel, bool):
                return False

            vRawCount = None
            for sKey in ("count", "jobs", "workers", "threads"):
                if sKey in dJobs:
                    vRawCount = dJobs[sKey]
                    break

            if vRawCount is None:
                iJobsCount = (os.cpu_count() or 1) if bHasJobs else 1
            elif isinstance(vRawCount, bool) or not isinstance(vRawCount, int) or vRawCount < 0:
                return False
            elif vRawCount == 0:
                iJobsCount = os.cpu_count() or 1
            else:
                iJobsCount = vRawCount

            if not bJobsParallel:
                iJobsCount = 1

            self.sName = dProject["name"]
            self.tLang = tLang
            self.sVersion = dProject["version"]
            self.bDebug = bDebug

            setLangs = {sItem.strip().lower() for sItem in tLang}
            self.bUseC = "c" in setLangs
            self.bUseAsm = "asm" in setLangs
            self.bUsePy = "py" in setLangs

            self.sRun = sRun
            self.sFile = sFile
            self.sExecute = sExecute
            self.tFlags = tFlags

            self.sWorkDir = sWorkDir
            self.tBuildFiles = tBuildFiles
            self.tInclude = tInclude
            self.sOut = sOut
            self.tArch = [sNormalizeArch(sItem) for sItem in tArch if sItem.strip()]
            self.tOs = [sNormalizeOs(sItem) for sItem in tOs if sItem.strip()]
            self.bCrossCompile = bCrossCompile if bHasCrossKey else bool(self.tArch or self.tOs)
            self.tCFlags = tCFlags
            self.tLdFlags = tLdFlags
            self.tPyFlags = tPyFlags
            self.sPyCompiler = sPyCompiler.strip().lower()

            self.bHasCrypt = bHasCrypt
            self.tCryptFiles = tCryptFiles
            self.bCryptBtwFolder = bCryptBtwFolder

            self.bHasJobs = bHasJobs
            self.bJobsParallel = bJobsParallel
            self.iJobsCount = max(1, iJobsCount)

            return True

        except (KeyError, TypeError):
            return False

    def bLoad(self):
        try:
            with open(self.sFileConf, "rb") as fFile:
                dConfig = tomllib.load(fFile)
            return self.bLoadFromDict(dConfig)
        except (FileNotFoundError, tomllib.TOMLDecodeError, OSError):
            return False
