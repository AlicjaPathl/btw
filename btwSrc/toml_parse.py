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
        self.sBuildType = "auto"
        self.tOutFormat = []

        self.bHasCrypt = False
        self.tCryptFiles = []
        self.bCryptBtwFolder = False

        self.bHasJobs = False
        self.bJobsParallel = False
        self.iJobsCount = 1

        self.bHasOs = False
        self.sOsName = ""
        self.sOsArch = "x86_64"
        self.sOsBootloader = "limine"
        self.sOsKernel = ""
        self.sOsBootloaderDir = ""
        self.tOsExtraFiles = []
        self.tOsImageFormats = []
        self.sOsImageName = ""
        self.sOsVmType = "qemu"
        self.sOsVmMemory = "512M"
        self.iOsVmCpu = 1
        self.tOsVmFlags = []

        self.bHasService = False
        self.sServiceName = ""
        self.sServiceType = "systemd"
        self.sServiceCommand = ""
        self.sServiceUser = ""
        self.sServiceRestart = "always"
        self.bServiceEnabled = True
        self.sServiceWorkingDir = ""
        self.sServiceDescription = ""
        self.tServiceEnv = []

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
            sBuildTypeRaw = dBuild.get("type", "auto")
            vOutFormat = dBuild.get("outFormat", [])
            bHasCrossKey = "crossCompile" in dBuild
            bCrossCompile = dBuild.get("crossCompile", bool(tArch or tOs))

            if isinstance(vOutFormat, str):
                aRawFmt = [vOutFormat] if vOutFormat.strip() else []
            elif isinstance(vOutFormat, list) and all(isinstance(sItem, str) for sItem in vOutFormat):
                aRawFmt = [sItem for sItem in vOutFormat if sItem.strip()]
            else:
                return False

            tOutFormat = [sItem.strip().lower() for sItem in aRawFmt]
            if any(sFmt not in ("elf", "exe", "so", "dll", "shared") for sFmt in tOutFormat):
                return False

            if not isinstance(sBuildTypeRaw, str):
                return False
            sBuildTypeNorm = sBuildTypeRaw.strip().lower()
            dTypeMap = {
                "auto": "auto",
                "exe": "executable",
                "elf": "executable",
                "executable": "executable",
                "bin": "executable",
                "shared": "shared",
                "lib": "shared",
                "so": "shared",
                "dll": "shared",
            }
            if sBuildTypeNorm not in dTypeMap:
                return False
            sBuildType = dTypeMap[sBuildTypeNorm]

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

            bHasOs = "os" in self.dConfig
            dOs = self.dConfig.get("os", {})
            if not isinstance(dOs, dict):
                return False

            sOsName = dOs.get("name", dProject["name"])
            sOsArchRaw = dOs.get("arch", "x86_64")
            sOsBootloaderRaw = dOs.get("bootloader", "limine")
            sOsKernel = dOs.get("kernel", "")
            sOsBootloaderDir = dOs.get("bootloaderDir", "")
            tOsExtraFiles = dOs.get("extraFiles", [])
            if (
                not isinstance(sOsName, str)
                or not isinstance(sOsArchRaw, str)
                or not isinstance(sOsBootloaderRaw, str)
                or not isinstance(sOsKernel, str)
                or not isinstance(sOsBootloaderDir, str)
                or not isinstance(tOsExtraFiles, list)
                or not all(isinstance(sItem, str) for sItem in tOsExtraFiles)
            ):
                return False

            sOsArch = sNormalizeArch(sOsArchRaw) if sOsArchRaw.strip() else "x86_64"
            if bHasOs and sOsArch not in ("x86_64", "x86", "arm64"):
                return False
            sOsBootloader = sOsBootloaderRaw.strip().lower()
            if bHasOs and sOsBootloader not in ("limine", "grub", "raw", "none"):
                return False

            dOsImage = dOs.get("image", {})
            if not isinstance(dOsImage, dict):
                return False
            vImgFormat = dOsImage.get("format", ["iso"])
            if isinstance(vImgFormat, str):
                aRawImgFmt = [vImgFormat] if vImgFormat.strip() else []
            elif isinstance(vImgFormat, list) and all(isinstance(sItem, str) for sItem in vImgFormat):
                aRawImgFmt = [sItem for sItem in vImgFormat if sItem.strip()]
            else:
                return False
            tOsImageFormats = list(dict.fromkeys(sItem.strip().lower() for sItem in aRawImgFmt))
            if bHasOs and any(sFmt not in ("iso", "img") for sFmt in tOsImageFormats):
                return False

            sOsImageName = dOsImage.get("name", sOsName)
            if not isinstance(sOsImageName, str):
                return False
            if bHasOs and not sOsImageName.strip():
                sOsImageName = sOsName.strip() or str(dProject["name"])

            dOsVm = dOs.get("vm", {})
            if not isinstance(dOsVm, dict):
                return False
            sOsVmTypeRaw = dOsVm.get("type", "qemu")
            vOsVmMemory = dOsVm.get("memory", "512M")
            iOsVmCpu = dOsVm.get("cpu", 1)
            tOsVmFlags = dOsVm.get("flags", [])

            if not isinstance(sOsVmTypeRaw, str):
                return False
            sOsVmType = sOsVmTypeRaw.strip().lower()
            if bHasOs and sOsVmType not in ("qemu",):
                return False

            if isinstance(vOsVmMemory, bool):
                return False
            if isinstance(vOsVmMemory, int):
                if vOsVmMemory <= 0:
                    return False
                sOsVmMemory = f"{vOsVmMemory}M"
            elif isinstance(vOsVmMemory, str):
                sOsVmMemory = vOsVmMemory.strip()
                if bHasOs and not sOsVmMemory:
                    return False
            else:
                return False

            if isinstance(iOsVmCpu, bool) or not isinstance(iOsVmCpu, int) or iOsVmCpu < 1:
                return False
            if not isinstance(tOsVmFlags, list) or not all(isinstance(sItem, str) for sItem in tOsVmFlags):
                return False

            bHasService = "service" in self.dConfig
            dService = self.dConfig.get("service", {})
            if not isinstance(dService, dict):
                return False

            sServiceName = dService.get("name", "")
            sServiceTypeRaw = dService.get("type", "systemd")
            sServiceCommand = dService.get("command", "")
            sServiceUser = dService.get("user", "")
            sServiceRestartRaw = dService.get("restart", "always")
            bServiceEnabled = dService.get("enabled", True)
            sServiceWorkingDir = dService.get("workingDir", "")
            sServiceDescription = dService.get("description", "")
            tServiceEnv = dService.get("env", [])

            if (
                not isinstance(sServiceName, str)
                or not isinstance(sServiceTypeRaw, str)
                or not isinstance(sServiceCommand, str)
                or not isinstance(sServiceUser, str)
                or not isinstance(sServiceRestartRaw, str)
                or not isinstance(bServiceEnabled, bool)
                or not isinstance(sServiceWorkingDir, str)
                or not isinstance(sServiceDescription, str)
                or not isinstance(tServiceEnv, list)
                or not all(isinstance(sItem, str) for sItem in tServiceEnv)
            ):
                return False

            sServiceType = sServiceTypeRaw.strip().lower()
            if bHasService and sServiceType not in ("systemd",):
                return False

            sServiceRestart = sServiceRestartRaw.strip().lower()
            if bHasService and sServiceRestart not in (
                "no",
                "always",
                "on-success",
                "on-failure",
                "on-abnormal",
                "on-abort",
                "on-watchdog",
            ):
                return False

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
            self.sBuildType = sBuildType
            self.tOutFormat = tOutFormat

            self.bHasCrypt = bHasCrypt
            self.tCryptFiles = tCryptFiles
            self.bCryptBtwFolder = bCryptBtwFolder

            self.bHasJobs = bHasJobs
            self.bJobsParallel = bJobsParallel
            self.iJobsCount = max(1, iJobsCount)

            self.bHasOs = bHasOs
            self.sOsName = sOsName.strip()
            self.sOsArch = sOsArch
            self.sOsBootloader = sOsBootloader
            self.sOsKernel = sOsKernel.strip()
            self.sOsBootloaderDir = sOsBootloaderDir.strip()
            self.tOsExtraFiles = tOsExtraFiles
            self.tOsImageFormats = tOsImageFormats
            self.sOsImageName = sOsImageName.strip()
            self.sOsVmType = sOsVmType
            self.sOsVmMemory = sOsVmMemory
            self.iOsVmCpu = iOsVmCpu
            self.tOsVmFlags = tOsVmFlags

            self.bHasService = bHasService
            self.sServiceName = sServiceName.strip()
            self.sServiceType = sServiceType
            self.sServiceCommand = sServiceCommand.strip()
            self.sServiceUser = sServiceUser.strip()
            self.sServiceRestart = sServiceRestart
            self.bServiceEnabled = bServiceEnabled
            self.sServiceWorkingDir = sServiceWorkingDir.strip()
            self.sServiceDescription = sServiceDescription.strip()
            self.tServiceEnv = tServiceEnv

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
